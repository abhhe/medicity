# MediSaarthi AI — Initial Project Evaluation Report (Baseline)

**Evaluation Date:** 2026-12-05  
**Git Branch:** `main` (HEAD `009c4ca`)  
**Scope:** Complete code, database, ML, optimization, security, UI/UX, and test inspection prior to Phase 8 improvements.

---

## 1. Executive Summary & Baseline Weighted Score

| Evaluation Category | Weight | Baseline Score | Weighted Contribution | Priority |
|---|---:|---:|---:|---|
| Problem Statement Alignment | 10% | 90 / 100 | 9.00 | Low |
| AI/ML Implementation & Evaluation | 15% | 82 / 100 | 12.30 | Medium |
| Prediction Accuracy & Business Logic | 10% | 84 / 100 | 8.40 | High |
| Medicine Redistribution Optimization | 10% | 86 / 100 | 8.60 | Medium |
| Backend & API Quality | 10% | 85 / 100 | 8.50 | Medium |
| Database Design & Data Integrity | 10% | 76 / 100 | 7.60 | **Critical** |
| Frontend UI/UX & Accessibility | 10% | 82 / 100 | 8.20 | High |
| Security & Authorization | 10% | 88 / 100 | 8.80 | High |
| Testing & Reliability | 5% | 74 / 100 | 3.70 | High |
| Performance & Efficiency | 5% | 80 / 100 | 4.00 | Medium |
| Deployment & Production Readiness | 5% | 84 / 100 | 4.20 | Medium |
| **Total Weighted Score** | **100%** | — | **83.30 / 100** | — |

---

## 2. Project Inspection Summary

### Working Functionality
- **Authentication & RBAC**: Argon2 password hashing (`argon2-cffi`), JWT tokens (`PyJWT`), 4 roles (`System Administrator`, `Network Administrator`, `Facility Manager`, `Procurement Officer`), SlowAPI login rate limiting (`15/minute`).
- **Central Command Dashboard**: Live SQL aggregations for 12 facilities, 32 medicines, 39,945 inventory units, risk distribution, 30/90-day consumption trends, facility stock comparison, expiry breakdown, alerts, and audit logs.
- **Stockout & ML Engine**: 892 facility-medicine predictions persisted (`Moving Average (Baseline): 493`, `Random Forest Regressor: 242`, `Gradient Boosting Regressor: 157`; avg MAE `0.843`, avg RMSE `1.008` on chronological 80/20 holdout).
- **Redistribution & Transfers**: Google OR-Tools CBC MIP solver enforcing safety stock, expiry buffer, and storage compatibility; human-in-the-loop approval, dispatch, and receipt workflow.
- **What-If Simulation & AI Assistant**: Non-destructive scenario simulation and grounded Q&A with Gemini API + deterministic fallback.

### Weaknesses, Bugs & Gaps Identified

1. **[CRITICAL — Data Integrity] Inventory vs. Batch Desynchronization**
   - **Affected Files**: `backend/app/api/inventory.py` (`update_inventory`, `record_consumption`), `backend/app/services/intelligence_service.py` (`get_usable_stock`)
   - **Issue**: `record_consumption` deducts `Inventory.total_quantity` without deducting from `MedicineBatch` records in FEFO order, and `update_inventory` updates `total_quantity` without reconciling batch quantities. Because `get_usable_stock` sums non-expired `MedicineBatch.quantity`, usable stock becomes stale after consumption or manual adjustment.

2. **[HIGH — Security / Concurrency] Missing `TrustedHostMiddleware` & Row Locking**
   - **Affected Files**: `backend/app/main.py`, `backend/app/services/transfer_service.py`
   - **Issue**: `TRUSTED_HOSTS` is configured in `config.py` and `.env.example` but not enforced via `TrustedHostMiddleware`. `approve_transfer` does not use row-level locking (`with_for_update()`) on PostgreSQL.

3. **[HIGH — Backend Workflow] Demo Reset Clears Predictions**
   - **Affected Files**: `backend/app/api/reports.py` (`reset_demo_data`)
   - **Issue**: Resetting demo data deletes `Prediction` rows and does not immediately re-run `run_predictions(db)`, causing a delay on the next dashboard load.

4. **[HIGH — Frontend UI/UX] Missing Operational Actions & Simulation Control**
   - **Affected Files**: `frontend/src/pages/ExpiryPage.tsx`, `frontend/src/pages/ProcurementPage.tsx`, `frontend/src/pages/SimulationPage.tsx`
   - **Issue**:
     - `ExpiryPage.tsx` lacks an **Add Batch** form to create new batches from the UI.
     - `ProcurementPage.tsx` lacks a **Create Purchase Order** workflow from approved recommendations or supplier selection.
     - `SimulationPage.tsx` does not expose `expiry_days_shift` in the UI even though the backend supports it.

5. **[MEDIUM — AI/ML Transparency] 3-Model Comparison Not Surfaced**
   - **Affected Files**: `backend/app/ml/forecasting.py`, `backend/app/models/models.py`, `frontend/src/pages/PredictionsPage.tsx`
   - **Issue**: `forecast_daily_demand` computes MAE/RMSE for all 3 models, but only the winning model's metrics are persisted/displayed.

6. **[MEDIUM — Performance] Monolithic Frontend Bundle (850.30 kB)**
   - **Affected Files**: `frontend/src/App.tsx`
   - **Issue**: All 15 pages and Recharts are bundled into a single 850 kB chunk without `React.lazy` route-level code splitting.

7. **[HIGH — Testing] Incomplete Coverage of Required Edge Cases**
   - **Affected Files**: `backend/tests/`, `frontend/src/test/`
   - **Issue**: Currently 8 backend tests and 2 frontend tests; missing automated tests for DB `/health` failure, negative/invalid transfer quantities, safety-stock violation API rejections, FEFO batch consumption deduction, and frontend API error state rendering.
