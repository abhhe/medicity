from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.algorithms.optimization import estimate_transport_days, haversine_km
from app.core.permissions import get_current_user
from app.database.session import get_db
from app.models import Facility, Inventory, Medicine, MedicineBatch, Recommendation, User
from app.schemas import RedistributionAnalyzeRequest, RedistributionProposalOut
from app.services.intelligence_service import analyze_redistribution, get_usable_stock
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps

router = APIRouter(prefix="/api/redistribution", tags=["Redistribution"])


@router.post("/analyze", response_model=List[RedistributionProposalOut])
def run_redistribution_analysis(
    payload: RedistributionAnalyzeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    proposals = analyze_redistribution(db, payload)
    log_audit(
        db,
        current_user.id,
        "REDISTRIBUTION_ANALYZED",
        "recommendation",
        None,
        f"Generated {len(proposals)} OR-Tools optimized redistribution proposals.",
    )
    db.commit()
    return proposals


@router.get("/recommendations", response_model=List[RedistributionProposalOut])
def get_redistribution_recommendations(
    medicine_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Recommendation).filter(Recommendation.recommendation_type == "redistribution")
    if medicine_id is not None:
        q = q.filter(Recommendation.medicine_id == medicine_id)
    recs = q.order_by(Recommendation.id.desc()).all()

    ref_date = date.today()
    fac_map, med_map = get_facility_and_medicine_maps(db)
    out: List[RedistributionProposalOut] = []
    for r in recs:
        src = fac_map.get(r.source_facility_id) if r.source_facility_id else None
        dst = fac_map.get(r.facility_id)
        med = med_map.get(r.medicine_id)
        batch = db.query(MedicineBatch).filter(MedicineBatch.id == r.batch_id).first()
        if not (src and dst and med and batch):
            continue

        src_inv = (
            db.query(Inventory)
            .filter(Inventory.facility_id == src.id, Inventory.medicine_id == med.id)
            .first()
        )
        dst_inv = (
            db.query(Inventory)
            .filter(Inventory.facility_id == dst.id, Inventory.medicine_id == med.id)
            .first()
        )
        d_before = get_usable_stock(db, src_inv, ref_date) if src_inv else 0
        r_before = get_usable_stock(db, dst_inv, ref_date) if dst_inv else 0
        dist_km = haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)
        t_days = estimate_transport_days(dist_km)
        days_exp = (batch.expiry_date - ref_date).days

        out.append(
            RedistributionProposalOut(
                id=r.id,
                source_facility_id=src.id,
                source_facility_name=src.facility_name,
                destination_facility_id=dst.id,
                destination_facility_name=dst.facility_name,
                medicine_id=med.id,
                medicine_name=med.medicine_name,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                batch_expiry_date=batch.expiry_date,
                recommended_quantity=r.recommended_quantity,
                distance_km=dist_km,
                estimated_transport_days=t_days,
                donor_stock_before=d_before,
                donor_stock_after=max(0, d_before - r.recommended_quantity),
                donor_safety_stock=med.minimum_safety_stock,
                receiver_stock_before=r_before,
                receiver_stock_after=r_before + r.recommended_quantity,
                expiry_validation=f"Valid ({days_exp}d remaining)",
                expected_benefit="Prevents shortage while preserving donor safety stock",
                validation_status="Validated" if days_exp > 7 else "Review",
                reason=r.explanation,
                priority=r.priority,
                status=r.status,
            )
        )
    return out
