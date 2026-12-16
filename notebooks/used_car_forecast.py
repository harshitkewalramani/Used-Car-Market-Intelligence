"""Segment-level used-car price projection by vehicle age.

Reconstructs the figures in the 'Forecast Evaluation' and 'Forecast Results'
sheets of the Power BI workbook. The data has no sale dates, so the series is
indexed by vehicle age, not calendar time.

Needs: pandas, numpy. Input: cardekho_cleaned_for_project.csv
"""
from pathlib import Path
import numpy as np
import pandas as pd

SEGMENTS = [("Toyota", "Diesel"), ("Maruti", "Diesel"), ("Maruti", "Petrol"),
            ("Mahindra", "Diesel"), ("Hyundai", "Diesel")]
HOLDOUT = 3  # last three age points are held out


def median_by_age(df, brand, fuel):
    seg = df[(df["brand"] == brand) & (df["fuel_type"] == fuel)]
    return seg.groupby("vehicle_age")["selling_price"].median().sort_index()


def ses_fit(values):
    """Simple exponential smoothing: pick alpha and starting level with the
    lowest one-step squared error. Returns (alpha, final level)."""
    best = None
    for alpha in np.linspace(0, 1, 1001):
        # each one-step prediction equals a + b * start_level
        a, b, parts = 0.0, 1.0, []
        for y in values:
            parts.append((y - a, b))
            a, b = alpha * y + (1 - alpha) * a, (1 - alpha) * b
        resid, coef = map(np.array, zip(*parts))
        start = resid @ coef / (coef @ coef)
        sse = ((resid - coef * start) ** 2).sum()
        if best is None or sse < best[0]:
            best = (sse, alpha, a + b * start)
    return best[1], best[2]


def errors(actual, pred):
    diff = np.asarray(actual, float) - np.asarray(pred, float)
    return np.abs(diff).mean(), np.sqrt((diff ** 2).mean())


def evaluate(series):
    y = series.to_numpy(float)
    train, test = y[:-HOLDOUT], y[-HOLDOUT:]
    start = len(train)
    # Moving average, updated with each actual value (one step ahead)
    ma_rolling = [y[i - 3:i].mean() for i in range(start, len(y))]
    # Moving average, fixed at the end of the training data
    ma_fixed = [train[-3:].mean()] * HOLDOUT
    # Smoothing, fitted once on the training data and then held flat
    _, level = ses_fit(train)
    ses_fixed = [level] * HOLDOUT
    return {
        "ma_rolling": errors(test, ma_rolling),
        "ma_fixed": errors(test, ma_fixed),
        "ses_fixed": errors(test, ses_fixed),
    }


def main():
    df = pd.read_csv(Path(__file__).resolve().parents[1] / "data/cardekho_cleaned_for_project.csv")
    rows, future = [], []
    for brand, fuel in SEGMENTS:
        series = median_by_age(df, brand, fuel)
        result = evaluate(series)
        row = {"brand": brand, "fuel_type": fuel}
        for name, (mae, rmse) in result.items():
            row[f"{name}_mae"] = round(mae)
            row[f"{name}_rmse"] = round(rmse)
        rows.append(row)
        alpha, level = ses_fit(series.to_numpy(float))
        last_age = int(series.index.max())
        for age in (last_age + 1, last_age + 2):
            future.append({"brand": brand, "fuel_type": fuel, "vehicle_age": age,
                           "forecast_price": round(level), "alpha": round(alpha, 3)})
    print(pd.DataFrame(rows).to_string(index=False))
    print()
    print(pd.DataFrame(future).to_string(index=False))


if __name__ == "__main__":
    main()
