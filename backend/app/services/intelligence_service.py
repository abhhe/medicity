from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.algorithms.expiry import analyze_fefo_batches, classify_expiry_category
from app.algorithms.optimization import (
    DonorBatchOption,
    ReceiverNeed,
    optimize_redistribution,
)
from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.ml.forecasting import forecast_daily_demand
from app.models import (
    Alert,
    ConsumptionHistory,
    Facility,
    Inventory,
    Medicine,
    MedicineBatch,
    Prediction,
    PurchaseOrder,
    Recommendation,
    Supplier,
    Transfer,
)
from app.schemas import (
    RedistributionAnalyzeRequest,
    RedistributionProposalOut,
    SimulationMetrics,
    SimulationRequest,
    SimulationResponse,
)


def get_usable_stock(db: Session, inv: Inventory, ref_date: date) -> int:
    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    if batches:
        non_expired_qty = sum(b.quantity for b in batches if b.expiry_date > ref_date)
        return max(0, non_expired_qty - inv.reserved_quantity)
    return max(0, inv.total_quantity - inv.reserved_quantity)


def get_average_lead_time(db: Session) -> int:
    avg_lt = db.query(func.avg(Supplier.average_lead_time_days)).filter(Supplier.is_active.is_(True)).scalar()
    return max(3, int(round(avg_lt))) if avg_lt else 7


def _get_consumption_series(db: Session, facility_id: int, medicine_id: int) -> List[int]:
    rows = (
        db.query(ConsumptionHistory.quantity_consumed)
        .filter(
            ConsumptionHistory.facility_id == facility_id,
            ConsumptionHistory.medicine_id == medicine_id,
        )
        .order_by(ConsumptionHistory.consumption_date.asc())
        .all()
    )
    return [r[0] for r in rows]


def _get_incoming_orders(db: Session, facility_id: int, medicine_id: int, ref_date: date) -> List[IncomingStock]:
    pos = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.facility_id == facility_id,
            PurchaseOrder.medicine_id == medicine_id,
            PurchaseOrder.status.in_(["confirmed", "approved"]),
            PurchaseOrder.expected_delivery_date >= ref_date,
        )
        .all()
    )
    return [IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity) for po in pos]


def run_predictions(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
) -> List[Prediction]:
    ref_date = date.today()
    lead_time = get_average_lead_time(db)

    query = db.query(Inventory).join(Facility).join(Medicine).filter(
        Facility.is_active.is_(True),
        Medicine.is_active.is_(True),
    )
    if facility_id is not None:
        query = query.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        query = query.filter(Inventory.medicine_id == medicine_id)

    inventories = query.all()
    generated: List[Prediction] = []

    for inv in inventories:
        series = _get_consumption_series(db, inv.facility_id, inv.medicine_id)
        forecast = forecast_daily_demand(series)
        usable = get_usable_stock(db, inv, ref_date)
        incoming = _get_incoming_orders(db, inv.facility_id, inv.medicine_id, ref_date)

        stockout = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=forecast.predicted_daily_demand,
            lead_time_days=lead_time,
            safety_stock=inv.medicine.minimum_safety_stock,
            ref_date=ref_date,
            criticality=inv.medicine.criticality,
            incoming_orders=incoming,
        )

        # Upsert latest prediction per (facility_id, medicine_id)
        existing = (
            db.query(Prediction)
            .filter(
                Prediction.facility_id == inv.facility_id,
                Prediction.medicine_id == inv.medicine_id,
            )
            .first()
        )
        if existing:
            pred = existing
        else:
            pred = Prediction(facility_id=inv.facility_id, medicine_id=inv.medicine_id)
            db.add(pred)

        pred.predicted_daily_demand = stockout.average_daily_demand
        pred.days_of_stock = stockout.days_of_stock
        pred.predicted_stockout_date = stockout.predicted_stockout_date
        pred.risk_level = stockout.risk_level
        pred.model_name = forecast.model_name
        pred.mae = forecast.mae
        pred.rmse = forecast.rmse
        pred.reorder_point = stockout.reorder_point
        pred.confidence_note = forecast.confidence_note
        pred.contributing_factors = stockout.contributing_factors
        pred.generated_at = datetime.now(timezone.utc)
        generated.append(pred)

        if stockout.risk_level in ("Critical", "High"):
            existing_alert = (
                db.query(Alert)
                .filter(
                    Alert.facility_id == inv.facility_id,
                    Alert.medicine_id == inv.medicine_id,
                    Alert.alert_type == "stockout_risk",
                    Alert.is_resolved.is_(False),
                )
                .first()
            )
            if not existing_alert:
                db.add(
                    Alert(
                        facility_id=inv.facility_id,
                        medicine_id=inv.medicine_id,
                        alert_type="stockout_risk",
                        severity=stockout.risk_level.lower(),
                        title=f"{stockout.risk_level} Stockout Risk: {inv.medicine.medicine_name} at {inv.facility.facility_code}",
                        message=(
                            f"Usable stock: {usable} {inv.medicine.unit} | "
                            f"Demand: {stockout.average_daily_demand}/day | DOS: {stockout.days_of_stock} days."
                        ),
                        is_resolved=False,
                    )
                )

    db.commit()
    for p in generated:
        db.refresh(p)
    return generated


def get_expiry_overview(db: Session, facility_id: Optional[int] = None) -> Dict:
    ref_date = date.today()
    query = db.query(MedicineBatch).join(Inventory).join(Facility).join(Medicine)
    if facility_id is not None:
        query = query.filter(Inventory.facility_id == facility_id)

    batches = query.all()
    counts = {"Expired": 0, "Critical": 0, "Approaching Expiry": 0, "Safe": 0}
    units = {"Expired": 0, "Critical": 0, "Approaching Expiry": 0, "Safe": 0}
    at_risk_items = []

    # Group by inventory for FEFO analysis
    by_inv: Dict[int, List[MedicineBatch]] = {}
    for b in batches:
        by_inv.setdefault(b.inventory_id, []).append(b)

    for inv_id, inv_batches in by_inv.items():
        inv = inv_batches[0].inventory
        pred = (
            db.query(Prediction)
            .filter(
                Prediction.facility_id == inv.facility_id,
                Prediction.medicine_id == inv.medicine_id,
            )
            .first()
        )
        daily_demand = pred.predicted_daily_demand if pred else 2.0

        batch_dicts = [
            {
                "id": b.id,
                "batch_number": b.batch_number,
                "quantity": b.quantity,
                "expiry_date": b.expiry_date,
            }
            for b in inv_batches
        ]
        fefo_results = analyze_fefo_batches(batch_dicts, daily_demand, ref_date)

        for b_obj, fefo in zip(sorted(inv_batches, key=lambda x: x.expiry_date), fefo_results):
            counts[fefo.expiry_category] += 1
            units[fefo.expiry_category] += fefo.quantity
            if fefo.expiry_category != "Safe" or fefo.quantity_at_risk > 0:
                at_risk_items.append(
                    {
                        "batch_id": b_obj.id,
                        "batch_number": b_obj.batch_number,
                        "facility_id": inv.facility_id,
                        "facility_name": inv.facility.facility_name,
                        "medicine_id": inv.medicine_id,
                        "medicine_name": inv.medicine.medicine_name,
                        "quantity": b_obj.quantity,
                        "expiry_date": b_obj.expiry_date,
                        "days_remaining": fefo.days_remaining,
                        "expiry_category": fefo.expiry_category,
                        "expected_consumed_before_expiry": fefo.expected_consumed_before_expiry,
                        "quantity_at_risk": fefo.quantity_at_risk,
                        "storage_requirements": b_obj.storage_requirements,
                    }
                )

    at_risk_items.sort(key=lambda x: x["days_remaining"])
    return {
        "counts": counts,
        "units": units,
        "total_batches": len(batches),
        "at_risk_batches": at_risk_items,
    }


def analyze_redistribution(
    db: Session,
    req: RedistributionAnalyzeRequest,
) -> List[RedistributionProposalOut]:
    ref_date = date.today()
    # Ensure predictions exist
    if db.query(Prediction).count() == 0:
        run_predictions(db, medicine_id=req.medicine_id)

    med_query = db.query(Medicine).filter(Medicine.is_active.is_(True))
    if req.medicine_id is not None:
        med_query = med_query.filter(Medicine.id == req.medicine_id)
    medicines = med_query.all()

    # Clear old pending redistribution recommendations for targeted medicines
    del_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "redistribution",
        Recommendation.status == "pending",
    )
    if req.medicine_id is not None:
        del_q = del_q.filter(Recommendation.medicine_id == req.medicine_id)
    del_q.delete(synchronize_session=False)

    all_proposals: List[RedistributionProposalOut] = []

    for med in medicines:
        inventories = (
            db.query(Inventory)
            .join(Facility)
            .filter(Inventory.medicine_id == med.id, Facility.is_active.is_(True))
            .all()
        )
        donors: List[DonorBatchOption] = []
        receivers: List[ReceiverNeed] = []

        for inv in inventories:
            usable = get_usable_stock(db, inv, ref_date)
            pred = (
                db.query(Prediction)
                .filter(
                    Prediction.facility_id == inv.facility_id,
                    Prediction.medicine_id == med.id,
                )
                .first()
            )
            daily_demand = pred.predicted_daily_demand if pred else 2.0
            risk = pred.risk_level if pred else "Medium"

            # Receiver if Critical/High or DOS < planning_days
            dos = (usable / daily_demand) if daily_demand > 0 else 999.0
            if risk in ("Critical", "High") or dos < req.planning_days:
                target_stock = int(round(daily_demand * req.planning_days)) + med.minimum_safety_stock
                req_qty = max(0, target_stock - usable)
                if req_qty > 0:
                    receivers.append(
                        ReceiverNeed(
                            facility_id=inv.facility_id,
                            facility_name=inv.facility.facility_name,
                            latitude=inv.facility.latitude,
                            longitude=inv.facility.longitude,
                            usable_stock=usable,
                            safety_stock=med.minimum_safety_stock,
                            daily_demand=daily_demand,
                            requirement_qty=req_qty,
                            storage_requirements=med.storage_requirements,
                        )
                    )
            else:
                # Potential donor: must retain safety_stock + 7 days of own demand
                reserve_buffer = med.minimum_safety_stock + int(round(daily_demand * 7))
                eligible_surplus = max(0, usable - reserve_buffer)
                if eligible_surplus > 0:
                    batches = (
                        db.query(MedicineBatch)
                        .filter(
                            MedicineBatch.inventory_id == inv.id,
                            MedicineBatch.quantity > 0,
                            MedicineBatch.expiry_date > ref_date,
                        )
                        .order_by(MedicineBatch.expiry_date.asc())
                        .all()
                    )
                    for b in batches:
                        donors.append(
                            DonorBatchOption(
                                facility_id=inv.facility_id,
                                facility_name=inv.facility.facility_name,
                                latitude=inv.facility.latitude,
                                longitude=inv.facility.longitude,
                                total_usable_stock=usable,
                                safety_stock=med.minimum_safety_stock,
                                eligible_surplus=eligible_surplus,
                                batch_id=b.id,
                                batch_number=b.batch_number,
                                batch_quantity=b.quantity,
                                batch_expiry_date=b.expiry_date,
                                storage_requirements=b.storage_requirements,
                            )
                        )

        plans = optimize_redistribution(
            donors=donors,
            receivers=receivers,
            ref_date=ref_date,
            weight_transport_cost=req.weight_transport_cost,
            weight_unmet_demand=req.weight_unmet_demand,
            weight_expiry_saving=req.weight_expiry_saving,
        )

        for p in plans:
            rec = Recommendation(
                facility_id=p.destination_facility_id,
                medicine_id=med.id,
                recommendation_type="redistribution",
                recommended_quantity=p.recommended_quantity,
                priority=p.priority,
                explanation=f"{p.reason} {p.expected_benefit}",
                status="pending",
                source_facility_id=p.source_facility_id,
                batch_id=p.batch_id,
            )
            db.add(rec)
            db.flush()

            all_proposals.append(
                RedistributionProposalOut(
                    id=rec.id,
                    source_facility_id=p.source_facility_id,
                    source_facility_name=p.source_facility_name,
                    destination_facility_id=p.destination_facility_id,
                    destination_facility_name=p.destination_facility_name,
                    medicine_id=med.id,
                    medicine_name=med.medicine_name,
                    batch_id=p.batch_id,
                    batch_number=p.batch_number,
                    batch_expiry_date=p.batch_expiry_date,
                    recommended_quantity=p.recommended_quantity,
                    distance_km=p.distance_km,
                    estimated_transport_days=p.estimated_transport_days,
                    donor_stock_before=p.donor_stock_before,
                    donor_stock_after=p.donor_stock_after,
                    donor_safety_stock=p.donor_safety_stock,
                    receiver_stock_before=p.receiver_stock_before,
                    receiver_stock_after=p.receiver_stock_after,
                    expiry_validation=p.expiry_validation,
                    expected_benefit=p.expected_benefit,
                    validation_status=p.validation_status,
                    reason=p.reason,
                    priority=p.priority,
                    status="pending",
                )
            )

    db.commit()
    return all_proposals


def analyze_procurement(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    planning_period_days: int = 30,
) -> List[Recommendation]:
    ref_date = date.today()
    lead_time = get_average_lead_time(db)

    if db.query(Prediction).count() == 0:
        run_predictions(db, facility_id=facility_id, medicine_id=medicine_id)

    inv_q = db.query(Inventory).join(Facility).join(Medicine).filter(
        Facility.is_active.is_(True),
        Medicine.is_active.is_(True),
    )
    if facility_id is not None:
        inv_q = inv_q.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        inv_q = inv_q.filter(Inventory.medicine_id == medicine_id)

    results: List[Recommendation] = []
    for inv in inv_q.all():
        usable = get_usable_stock(db, inv, ref_date)
        pred = (
            db.query(Prediction)
            .filter(
                Prediction.facility_id == inv.facility_id,
                Prediction.medicine_id == inv.medicine_id,
            )
            .first()
        )
        daily_demand = pred.predicted_daily_demand if pred else 2.0
        stockout_date = pred.predicted_stockout_date if pred else None

        incoming_qty = (
            db.query(func.coalesce(func.sum(PurchaseOrder.quantity), 0))
            .filter(
                PurchaseOrder.facility_id == inv.facility_id,
                PurchaseOrder.medicine_id == inv.medicine_id,
                PurchaseOrder.status.in_(["pending", "approved", "confirmed"]),
            )
            .scalar()
        )
        planned_in_transfers = (
            db.query(func.coalesce(func.sum(Transfer.quantity), 0))
            .filter(
                Transfer.destination_facility_id == inv.facility_id,
                Transfer.medicine_id == inv.medicine_id,
                Transfer.status.in_(["proposed", "approved", "in_transit"]),
            )
            .scalar()
        )

        plan = calculate_procurement(
            usable_stock=usable,
            daily_demand=daily_demand,
            safety_stock=inv.medicine.minimum_safety_stock,
            lead_time_days=lead_time,
            planning_period_days=planning_period_days,
            confirmed_incoming_qty=int(incoming_qty or 0),
            planned_redistribution_in_qty=int(planned_in_transfers or 0),
            unit_price=inv.medicine.unit_price,
            ref_date=ref_date,
            predicted_stockout_date=stockout_date,
        )

        # Prevent duplicate pending procurement recommendations
        existing = (
            db.query(Recommendation)
            .filter(
                Recommendation.facility_id == inv.facility_id,
                Recommendation.medicine_id == inv.medicine_id,
                Recommendation.recommendation_type == "procurement",
                Recommendation.status == "pending",
            )
            .first()
        )

        if plan.recommended_quantity > 0:
            if existing:
                existing.recommended_quantity = plan.recommended_quantity
                existing.priority = plan.urgency
                existing.explanation = plan.explanation
                existing.estimated_cost = plan.estimated_cost
                existing.required_by_date = plan.required_by_date
                results.append(existing)
            else:
                rec = Recommendation(
                    facility_id=inv.facility_id,
                    medicine_id=inv.medicine_id,
                    recommendation_type="procurement",
                    recommended_quantity=plan.recommended_quantity,
                    priority=plan.urgency,
                    explanation=plan.explanation,
                    status="pending",
                    estimated_cost=plan.estimated_cost,
                    required_by_date=plan.required_by_date,
                )
                db.add(rec)
                results.append(rec)
        elif existing:
            db.delete(existing)

    db.commit()
    for r in results:
        db.refresh(r)
    return results


def run_simulation(db: Session, req: SimulationRequest) -> Optional[SimulationResponse]:
    ref_date = date.today()
    inv = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == req.facility_id,
            Inventory.medicine_id == req.medicine_id,
        )
        .first()
    )
    if not inv:
        return None

    lead_time = get_average_lead_time(db)
    pred = (
        db.query(Prediction)
        .filter(
            Prediction.facility_id == req.facility_id,
            Prediction.medicine_id == req.medicine_id,
        )
        .first()
    )
    orig_demand = pred.predicted_daily_demand if pred else 2.0
    orig_usable = get_usable_stock(db, inv, ref_date)
    orig_safety = inv.medicine.minimum_safety_stock
    incoming = _get_incoming_orders(db, req.facility_id, req.medicine_id, ref_date)
    incoming_qty = sum(o.quantity for o in incoming)

    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()

    def build_metrics(
        usable: int,
        demand: float,
        lt: int,
        safety: int,
        exp_shift: int,
    ) -> SimulationMetrics:
        so = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=demand,
            lead_time_days=lt,
            safety_stock=safety,
            ref_date=ref_date,
            criticality=inv.medicine.criticality,
            incoming_orders=incoming,
        )
        proc = calculate_procurement(
            usable_stock=usable,
            daily_demand=demand,
            safety_stock=safety,
            lead_time_days=lt,
            planning_period_days=30,
            confirmed_incoming_qty=incoming_qty,
            planned_redistribution_in_qty=0,
            unit_price=inv.medicine.unit_price,
            ref_date=ref_date,
            predicted_stockout_date=so.predicted_stockout_date,
        )
        exp_30_qty = sum(
            b.quantity
            for b in batches
            if 0 < ((b.expiry_date + timedelta(days=exp_shift)) - ref_date).days <= 30
        )

        # Check network donors for this medicine
        other_invs = (
            db.query(Inventory)
            .filter(Inventory.medicine_id == req.medicine_id, Inventory.facility_id != req.facility_id)
            .all()
        )
        best_donor_name = None
        best_surplus = 0
        for oi in other_invs:
            o_usable = get_usable_stock(db, oi, ref_date)
            surplus = max(0, o_usable - inv.medicine.minimum_safety_stock - 10)
            if surplus > best_surplus:
                best_surplus = surplus
                best_donor_name = oi.facility.facility_name

        need = max(0, int(round(demand * 14)) + safety - usable)
        suggested_qty = min(best_surplus, need) if (so.risk_level in ("Critical", "High") and best_surplus > 0) else 0

        return SimulationMetrics(
            usable_stock=usable,
            daily_demand=round(demand, 2),
            days_of_stock=so.days_of_stock,
            predicted_stockout_date=so.predicted_stockout_date,
            risk_level=so.risk_level,
            reorder_point=so.reorder_point,
            recommended_procurement_qty=proc.recommended_quantity,
            redistribution_possible=suggested_qty > 0,
            suggested_transfer_qty=suggested_qty,
            suggested_donor_facility=best_donor_name if suggested_qty > 0 else None,
            expiring_within_30d_qty=exp_30_qty,
        )

    original = build_metrics(orig_usable, orig_demand, lead_time, orig_safety, 0)

    sim_usable = req.current_inventory_override if req.current_inventory_override is not None else orig_usable
    base_demand = req.daily_demand_override if req.daily_demand_override is not None else orig_demand
    sim_demand = max(0.1, round(base_demand * (1.0 + req.demand_multiplier_pct / 100.0), 2))
    sim_lt = req.lead_time_days_override if req.lead_time_days_override is not None else lead_time
    sim_safety = req.safety_stock_override if req.safety_stock_override is not None else orig_safety

    simulated = build_metrics(sim_usable, sim_demand, sim_lt, sim_safety, req.expiry_days_shift)

    delta_dos = round(simulated.days_of_stock - original.days_of_stock, 2)
    delta_proc = simulated.recommended_procurement_qty - original.recommended_procurement_qty

    summary = (
        f"Simulated scenario changes Days of Stock from {original.days_of_stock}d ({original.risk_level}) "
        f"to {simulated.days_of_stock}d ({simulated.risk_level}), a {delta_dos:+.1f} day shift. "
        f"30-day procurement requirement changes by {delta_proc:+d} units."
    )

    return SimulationResponse(
        facility_id=inv.facility_id,
        facility_name=inv.facility.facility_name,
        medicine_id=inv.medicine_id,
        medicine_name=inv.medicine.medicine_name,
        original=original,
        simulated=simulated,
        delta_days_of_stock=delta_dos,
        delta_procurement_qty=delta_proc,
        summary=summary,
    )
