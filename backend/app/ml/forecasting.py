from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error


@dataclass
class ForecastModelResult:
    predicted_daily_demand: float
    model_name: str
    mae: Optional[float]
    rmse: Optional[float]
    confidence_note: str
    model_comparison: List[Dict[str, Optional[float]]]


def _build_lag_features(series: pd.Series) -> Tuple[pd.DataFrame, pd.Series]:
    df = pd.DataFrame({"y": series.astype(float).values})
    df["lag_1"] = df["y"].shift(1)
    df["lag_3"] = df["y"].shift(3)
    df["lag_7"] = df["y"].shift(7)
    df["roll_7"] = df["y"].shift(1).rolling(window=7).mean()
    df["roll_14"] = df["y"].shift(1).rolling(window=14).mean()
    df["trend_idx"] = np.arange(len(df), dtype=float)
    df = df.dropna().reset_index(drop=True)
    X = df[["lag_1", "lag_3", "lag_7", "roll_7", "roll_14", "trend_idx"]]
    y = df["y"]
    return X, y


def forecast_daily_demand(daily_quantities: List[int]) -> ForecastModelResult:
    """
    Forecast next-period average daily demand using chronological train/test split.
    Compares:
      1. Moving Average (7-day baseline)
      2. Random Forest Regressor
      3. Gradient Boosting Regressor
    Falls back to transparent Moving Average when < 21 observations exist.
    """
    if not daily_quantities:
        return ForecastModelResult(
            predicted_daily_demand=0.0,
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note="No consumption history available; demand estimated as 0.0 units/day.",
            model_comparison=[],
        )

    series = pd.Series(daily_quantities, dtype=float)
    recent_window = series.tail(min(14, len(series)))
    ma_pred = float(max(0.0, recent_window.mean()))

    if len(series) < 21:
        return ForecastModelResult(
            predicted_daily_demand=round(ma_pred, 2),
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note=(
                f"Insufficient historical data for ML training ({len(series)} days < 21 required); "
                "using transparent Moving Average baseline."
            ),
            model_comparison=[
                {"model": "Moving Average (Baseline)", "mae": None, "rmse": None}
            ],
        )

    X, y = _build_lag_features(series)
    if len(X) < 6:
        return ForecastModelResult(
            predicted_daily_demand=round(ma_pred, 2),
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note="Insufficient lagged samples after feature construction; using Moving Average baseline.",
            model_comparison=[
                {"model": "Moving Average (Baseline)", "mae": None, "rmse": None}
            ],
        )

    # Time-based chronological split (80% train, 20% test) - NO random shuffling
    split_idx = max(4, int(len(X) * 0.8))
    X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
    y_train, y_test = y.iloc[:split_idx], y.iloc[split_idx:]

    if len(X_test) == 0:
        return ForecastModelResult(
            predicted_daily_demand=round(ma_pred, 2),
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note="Test split empty; using Moving Average baseline.",
            model_comparison=[],
        )

    # 1. Moving Average Baseline evaluation on test set (using roll_7 feature)
    ma_test_preds = X_test["roll_7"].values
    ma_mae = float(mean_absolute_error(y_test, ma_test_preds))
    ma_rmse = float(root_mean_squared_error(y_test, ma_test_preds))

    candidates: List[Tuple[str, float, float, float]] = [
        ("Moving Average (Baseline)", ma_mae, ma_rmse, float(series.tail(7).mean()))
    ]

    # Latest feature row for next-day prediction
    latest_row = pd.DataFrame(
        [
            {
                "lag_1": float(series.iloc[-1]),
                "lag_3": float(series.iloc[-3]),
                "lag_7": float(series.iloc[-7]),
                "roll_7": float(series.tail(7).mean()),
                "roll_14": float(series.tail(14).mean()),
                "trend_idx": float(len(series)),
            }
        ]
    )

    # 2. Random Forest Regressor
    rf = RandomForestRegressor(n_estimators=40, max_depth=6, random_state=42)
    rf.fit(X_train, y_train)
    rf_test_preds = rf.predict(X_test)
    rf_mae = float(mean_absolute_error(y_test, rf_test_preds))
    rf_rmse = float(root_mean_squared_error(y_test, rf_test_preds))
    rf_next = float(max(0.0, rf.predict(latest_row)[0]))
    candidates.append(("Random Forest Regressor", rf_mae, rf_rmse, rf_next))

    # 3. Gradient Boosting Regressor
    gb = GradientBoostingRegressor(n_estimators=40, max_depth=3, learning_rate=0.08, random_state=42)
    gb.fit(X_train, y_train)
    gb_test_preds = gb.predict(X_test)
    gb_mae = float(mean_absolute_error(y_test, gb_test_preds))
    gb_rmse = float(root_mean_squared_error(y_test, gb_test_preds))
    gb_next = float(max(0.0, gb.predict(latest_row)[0]))
    candidates.append(("Gradient Boosting Regressor", gb_mae, gb_rmse, gb_next))

    # Select best model by lowest validation RMSE
    best_name, best_mae, best_rmse, best_pred = min(candidates, key=lambda c: c[2])

    comparison = [
        {"model": name, "mae": round(mae, 3), "rmse": round(rmse, 3)}
        for name, mae, rmse, _ in candidates
    ]

    return ForecastModelResult(
        predicted_daily_demand=round(best_pred, 2),
        model_name=best_name,
        mae=round(best_mae, 3),
        rmse=round(best_rmse, 3),
        confidence_note=(
            f"Validated on {len(X_test)}-day chronological holdout "
            f"(MAE={best_mae:.2f}, RMSE={best_rmse:.2f} units/day)."
        ),
        model_comparison=comparison,
    )
