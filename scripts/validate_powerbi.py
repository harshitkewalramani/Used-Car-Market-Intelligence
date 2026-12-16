"""Compare DAX results from the Power BI model with independent pandas calculations.

1. Open powerbi/UsedCarMarketIntelligence.pbip in Power BI Desktop and refresh.
2. Run powerbi/validation/validation_queries.dax (DAX query view, or any XMLA client) and save the
   results as JSON: {query name: [row objects]} with the column names Power BI returns.
3. python scripts/validate_powerbi.py <results.json>

Writes powerbi/validation/expected_values.json and powerbi/validation/runtime_validation.json.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi" / "validation"
R = ROOT / "outputs" / "reproduced"
TOL = 1e-9
CASE_NOTE = "Brand checks group text case-insensitively, matching the Power BI engine."

listings = pd.read_csv(ROOT / "data" / "cardekho_cleaned_for_project.csv")
seg = pd.read_csv(R / "inventory_attractiveness_matrix.csv")
seg["segment"] = seg.brand + " | " + seg.age_band + " | " + seg.fuel_type
ret = pd.read_csv(R / "retention_analysis.csv").rename(columns={"Observed Price Retention Proxy": "retention_proxy"})
states = pd.read_csv(R / "expansion_opportunity_snapshot.csv")
ver = json.loads((R / "verification.json").read_text())
gb = ver["gradient_boosting_raw"]


def by(df, key, **aggs):
    g = df.groupby(df[key].str.lower() if df[key].dtype == object else df[key])
    return {str(k): {name: float(f(g)[k]) for name, f in aggs.items()} for k in g.groups}


top = seg.loc[seg.attractiveness_score.idxmax()]
expected = {
    "headline": {
        "Total Listings": len(listings), "Median Selling Price": float(listings.selling_price.median()),
        "Average Vehicle Age": float(listings.vehicle_age.mean()), "Brands Listed": int(listings.brand.str.lower().nunique()),  # see CASE_NOTE
        "Dealer Listing Share": float((listings.seller_type != "Individual").mean()),
        "Eligible Segments": len(seg), "Top Segment Score": float(top.attractiveness_score), "Top Segment": top.segment,
        "Green Segments": int((seg.priority == "Green").sum()), "Median Price Retention": float(ret.retention_proxy.median()),
        "Baseline MAE": gb["baseline_mae"], "Gradient Boosting MAE": gb["mae"],
        "Gradient Boosting MAE Reduction": gb["mae_improvement_pct"] / 100, "Gradient Boosting R2": gb["r2"],
        "States Scored": len(states), "Top State Score": ver["top_state"]["score"], "Top State": ver["top_state"]["state"],
    },
    "listings_by_brand": by(listings, "brand", listings=lambda g: g.size(), median_price=lambda g: g.selling_price.median()),
    "listings_by_fuel": by(listings, "fuel_type", listings=lambda g: g.size(), median_price=lambda g: g.selling_price.median()),
    "listings_by_vehicle_age": by(listings, "vehicle_age", listings=lambda g: g.size(), median_price=lambda g: g.selling_price.median()),
    "median_by_age_band": by(listings, "age_band", listings=lambda g: g.size(), median_price=lambda g: g.selling_price.median()),
    "segment_scores": {s.lower(): {"score": float(v)} for s, v in zip(seg.segment, seg.attractiveness_score)},
    "state_scores": {s.lower(): {"score": float(v), "registrations": float(n)} for s, v, n in
                     zip(states.state, states["Expansion Opportunity Score"], states.vahan_registration_count)},
    "retention_by_brand": by(ret, "brand", avg_retention=lambda g: g.retention_proxy.mean()),
}
models = []
for f, target in [("price_model_raw.csv", "Raw price"), ("price_model_log_target.csv", "Log price (sensitivity)")]:
    m = pd.read_csv(R / f)
    models += [((r.model + "|" + target).lower(), {"mae": float(r.mae), "mae_reduction": float(r.mae_improvement_pct) / 100})
               for r in m.itertuples()]
expected["model_mae"] = dict(models)
tl = listings[(listings.brand == "Toyota") & (listings.fuel_type == "Diesel")]
ts = seg[(seg.brand == "Toyota") & (seg.fuel_type == "Diesel")]
expected["filter_diesel_toyota"] = {"listings": len(tl), "median_price": float(tl.selling_price.median()), "segments": len(ts),
                                    "top_segment": ts.loc[ts.attractiveness_score.idxmax()].segment,
                                    "top_score": float(ts.attractiveness_score.max())}
al, as_ = listings[listings.age_band == "3-5 years"], seg[seg.age_band == "3-5 years"]
expected["filter_age_3_5"] = {"listings": len(al), "median_price": float(al.selling_price.median()), "segments": len(as_),
                              "top_segment": as_.loc[as_.attractiveness_score.idxmax()].segment}

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "expected_values.json").write_text(json.dumps(expected, indent=2, default=float), encoding="utf-8")
if len(sys.argv) < 2:
    sys.exit("expected_values.json written; pass a DAX results JSON to compare")

actual = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
clean = lambda k: k.split("[")[-1].rstrip("]")  # noqa: E731


def same(a, e):
    if isinstance(e, str) or isinstance(a, str):
        return str(a) == str(e)
    return a is not None and abs(float(a) - float(e)) <= TOL * max(1.0, abs(float(e)))


checks, notes = [], [CASE_NOTE]
for name, exp in expected.items():
    rows = actual.get(name)
    if not isinstance(rows, list):
        checks.append({"query": name, "item": "*", "status": "missing", "actual": rows}); continue
    if name.startswith("headline") or name.startswith("filter"):
        row = {clean(k): v for k, v in rows[0].items()}
        for key, e in exp.items():
            checks.append({"query": name, "item": key, "expected": e, "actual": row.get(key),
                           "status": "match" if same(row.get(key), e) else "MISMATCH"})
        continue
    got = {}
    for r in rows:
        keys = [v for k, v in r.items() if not k.startswith("[")]
        got["|".join(str(int(v)) if isinstance(v, float) and v.is_integer() else str(v) for v in keys).lower()] = \
            {clean(k): v for k, v in r.items() if k.startswith("[")}
    for key, vals in exp.items():
        for metric, e in vals.items():
            a = got.get(key, {}).get(metric)
            checks.append({"query": name, "item": f"{key}.{metric}", "expected": e, "actual": a,
                           "status": "match" if same(a, e) else "MISMATCH"})
    extra = set(got) - set(exp)
    if extra:
        notes.append(f"{name}: rows only in Power BI: {sorted(extra)}")

summary = {"checks": len(checks), "matches": sum(c["status"] == "match" for c in checks),
           "mismatches": [c for c in checks if c["status"] != "match"], "notes": notes}
(OUT / "runtime_validation.json").write_text(json.dumps({"summary": summary, "checks": checks}, indent=2, default=float),
                                             encoding="utf-8")
print(json.dumps(summary, indent=2, default=float)[:3000])
