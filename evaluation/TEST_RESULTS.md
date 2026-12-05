# MediSaarthi AI — Automated Test Results

**Execution Date:** 2026-12-05

---

## 1. Backend Test Suite (Pytest)
- **Command**: `cd backend; .\.venv\Scripts\python.exe -m pytest -v`
- **Total Executed**: 11
- **Passed**: 11
- **Failed**: 0
- **Skipped**: 0
- **Duration**: 41.84s

| Test Name | Result | Coverage |
|---|---|---|
| `test_stockout_normal_and_zero_cases` | PASSED | Normal DOS, zero consumption, zero stock |
| `test_stockout_incoming_stock_and_demand_spike` | PASSED | Incoming POs, supplier lead-time delay |
| `test_expiry_fefo_and_categories` | PASSED | Expired, Critical, Approaching, Safe, FEFO at-risk |
| `test_redistribution_constraints_and_optimization` | PASSED | Expired batch exclusion, OR-Tools donor-receiver match |
| `test_procurement_calculations` | PASSED | Planning horizon formula, incoming PO adjustment |
| `test_ml_forecasting_baseline_and_ml_comparison` | PASSED | `<21` day fallback, 3-model chronological MAE/RMSE |
| `test_security_auth_and_rbac` | PASSED | 401 unauth, invalid login, SQLi validation, 403 cross-facility & approval |
| `test_end_to_end_redistribution_and_procurement_workflow` | PASSED | Predictions -> Redistribution -> Transfer Approve/Dispatch/Receive -> Procurement -> Simulation -> Assistant -> Audit |
| `test_inventory_batch_reconciliation_and_transfer_guards` | PASSED | Zero qty, same-facility guard, FEFO consumption deduction & PUT reconciliation |
| `test_health_and_prediction_model_comparison` | PASSED | `/health` 200 & simulated DB outage 503, `/api/predictions/{id}/compare` |
| `test_medicine_y_no_donor_procurement_and_po_lifecycle` | PASSED | Scenario 2 MED-Y no-donor procurement, PO creation & receipt |

## 2. Frontend Test Suite (Vitest + React Testing Library)
- **Command**: `cd frontend; npm test`
- **Total Executed**: 4
- **Passed**: 4
- **Failed**: 0
- **Skipped**: 0
- **Duration**: 2.93s

| Test Name | Result | Coverage |
|---|---|---|
| `renders login page with demo role quick-fill buttons` | PASSED | Role quick-fill & form state |
| `displays API error banner when login fails` | PASSED | Mocked API rejection & error UI |
| `renders StatCard, Badge, ErrorBanner, and ConfirmDialog accurately` | PASSED | Reusable UI components & confirm callback |

## 3. Production Build Verification
- **Command**: `cd frontend; npm run build`
- **Result**: PASSED (`tsc && vite build`, exit code 0; main chunk `349.12 kB` / `110.93 kB` gzipped)
