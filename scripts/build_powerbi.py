"""Generate the Used-Car Market Intelligence Power BI project (PBIP) in powerbi/.

The report reads the locally supplied CarDekho listings (data/) and the verified outputs in
outputs/reproduced/ through one Power Query parameter, ProjectRoot. No data is written into the
project files. Scores and model results are displayed as calculated by scripts/reproduce.py; the
semantic model does not re-score anything.

    python scripts/build_powerbi.py                      # placeholder ProjectRoot, for committing
    python scripts/build_powerbi.py --root D:\\clone\\  --out <folder>   # local runtime copy
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
from pbip_lib import (AQUA, BLUE, GREEN, GREY, INK, NAVY, ORANGE, RED, Page, Table, col, csv_query,  # noqa: E402
                      in_filter, mea, measure_table, write_project)

ap = argparse.ArgumentParser()
ap.add_argument("--root", default="C:\\Used-Car-Market-Intelligence\\")
ap.add_argument("--out", default=str(ROOT / "powerbi"))
args = ap.parse_args()
NAME = "UsedCarMarketIntelligence"

LISTINGS = "data\\cardekho_cleaned_for_project.csv"
SEGMENTS = "outputs\\reproduced\\inventory_attractiveness_matrix.csv"
RETENTION = "outputs\\reproduced\\retention_analysis.csv"
STATES = "outputs\\reproduced\\expansion_opportunity_snapshot.csv"


INR = "\u20b9#,0"


def c(name, kind="string", **kw):
    return {"name": name, "type": kind, **kw}


# ------------------------------------------------------------------ tables
listings_cols = [c("brand"), c("model"), c("vehicle_age", "int64"), c("km_driven", "int64"), c("seller_type"),
                 c("fuel_type"), c("transmission_type"), c("selling_price", "int64"), c("age_band")]
listings = Table("Listings", listings_cols, csv_query(LISTINGS, listings_cols))

seg_cols = [c("brand"), c("age_band"), c("fuel_type"), c("listings", "int64", fmt="#,0"), c("median_price", "double", fmt=INR),
            c("cv", "double", fmt="0.00"), c("pricing_risk"), c("retention_proxy", "double", fmt="0.0%"), c("retention_score", "double", fmt="0.0"),
            c("price_score", "double", fmt="0.0"), c("volume_score", "double", fmt="0.0"), c("stability_score", "double", fmt="0.0"),
            c("attractiveness_score", "double"), c("priority"), c("segment", derived=True)]
segments = Table("Segments", seg_cols, csv_query(SEGMENTS, seg_cols, [
    ("Labelled", 'Table.AddColumn({prev}, "segment", each [brand] & " | " & [age_band] & " | " & [fuel_type], type text)')]))

ret_cols = [c("brand"), c("younger_age_band"), c("older_age_band"), c("younger_n", "int64"), c("older_n", "int64"),
            c("younger_median", "double"), c("older_median", "double"),
            c("retention_proxy", "double", src="Observed Price Retention Proxy"), c("age_step", derived=True)]
retention = Table("Retention", ret_cols, csv_query(RETENTION, ret_cols, [
    ("Labelled", 'Table.AddColumn({prev}, "age_step", each [brand] & ": " & [younger_age_band] & " to " & [older_age_band], type text)')]))

state_cols = [c("state"), c("vahan_registration_count", "int64", fmt="#,0"), c("registration_share_pct", "double", fmt="0.00"),
              c("matched_car_registration_count", "int64", fmt="#,0"), c("pricing_attractiveness_proxy", "double", fmt=INR),
              c("car_registration_coverage_pct", "double"), c("matched_car_registration_count_score", "double"),
              c("pricing_attractiveness_proxy_score", "double"),
              c("expansion_score", "double", src="Expansion Opportunity Score")]
states = Table("States", state_cols, csv_query(STATES, state_cols))

models_m = r'''let
    Read = (file as text, target as text) =>
        let
            Source = Csv.Document(File.Contents(ProjectRoot & file), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
            Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
            Tagged = Table.AddColumn(Promoted, "target", each target, type text)
        in
            Tagged,
    Combined = Table.Combine({Read("outputs\price_model_raw.csv", "Raw price"), Read("outputs\price_model_log_target.csv", "Log price (sensitivity)")}),
    Typed = Table.TransformColumnTypes(Combined, {{"model", type text}, {"target", type text}, {"baseline_mae", type number}, {"baseline_rmse", type number}, {"baseline_r2", type number}, {"mae", type number}, {"rmse", type number}, {"r2", type number}, {"mae_improvement_pct", type number}, {"rmse_improvement_pct", type number}}, "en-US")
in
    Typed'''.replace("outputs\\price", "outputs\\reproduced\\price")
models = Table("PriceModels", [c("model"), c("target"), c("baseline_mae", "double"), c("baseline_rmse", "double"),
                          c("baseline_r2", "double"), c("mae", "double", fmt=INR), c("rmse", "double", fmt=INR), c("r2", "double", fmt="0.000"),
                          c("mae_improvement_pct", "double"), c("rmse_improvement_pct", "double")], models_m)


def dim(name, column, files, sort=None):
    reads = " & ".join(f'Read("{f}", "{column}")' for f in files)
    steps = [
        "let",
        '    Read = (file as text, column as text) => Table.Column(Table.PromoteHeaders(Csv.Document(File.Contents(ProjectRoot & file), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv])), column),',
        f"    Values = List.Sort(List.Distinct({reads}, Comparer.OrdinalIgnoreCase)),",
        f'    Source = Table.FromList(Values, Splitter.SplitByNothing(), {{"{column}"}}),',
        f'    Typed = Table.TransformColumnTypes(Source, {{{{"{column}", type text}}}})' + ("," if sort else ""),
    ]
    cols = [c(column, sort=sort[0] if sort else None)]
    last = "Typed"
    if sort:
        steps.append(f'    Sorted = Table.AddColumn(Typed, "{sort[0]}", each {sort[1]}, Int64.Type)')
        cols.append(c(sort[0], "int64", hidden=True))
        last = "Sorted"
    steps += ["in", f"    {last}"]
    return Table(name, cols, "\n".join(steps))


dim_brand = dim("DimBrand", "brand", [LISTINGS, SEGMENTS, RETENTION])
dim_fuel = dim("DimFuel", "fuel_type", [LISTINGS, SEGMENTS])
dim_age = dim("DimAgeBand", "age_band", [LISTINGS, SEGMENTS],
              ("age_band_order", 'Number.FromText(Text.Select(Text.BeforeDelimiter(Text.BeforeDelimiter([age_band], " "), "-"), {"0".."9"}))'))

relationships = [("Listings.brand", "DimBrand.brand"), ("Segments.brand", "DimBrand.brand"),
                 ("Retention.brand", "DimBrand.brand"), ("Listings.fuel_type", "DimFuel.fuel_type"),
                 ("Segments.fuel_type", "DimFuel.fuel_type"), ("Listings.age_band", "DimAgeBand.age_band"),
                 ("Segments.age_band", "DimAgeBand.age_band")]

# ------------------------------------------------------------------ measures
k = measure_table("KPI")
GB_RAW = 'PriceModels[model] = "Gradient Boosting", PriceModels[target] = "Raw price"'
(k.measure("Total Listings", "COUNTROWS ( Listings )", "#,0", "1 Market")
  .measure("Median Selling Price", "MEDIAN ( Listings[selling_price] )", INR, "1 Market")
  .measure("Median Price 30+ Listings", "IF ( [Total Listings] >= 30, [Median Selling Price] )", INR, "1 Market",
           "Median price shown only where at least 30 listings support it.")
  .measure("Average Vehicle Age", "AVERAGE ( Listings[vehicle_age] )", "0.0", "1 Market")
  .measure("Brands Listed", "DISTINCTCOUNT ( Listings[brand] )", "#,0", "1 Market")
  .measure("Dealer Listing Share", 'DIVIDE ( CALCULATE ( [Total Listings], Listings[seller_type] <> "Individual" ), [Total Listings] )', "0.0%", "1 Market")
  .measure("Listings Top 10 Brands", """VAR r = RANKX ( ALLSELECTED ( DimBrand[brand] ), [Total Listings], , DESC, DENSE )
RETURN IF ( r <= 10 && [Total Listings] > 0, [Total Listings] )""", "#,0", "1 Market")
  .measure("Vahan Registrations", "SUM ( States[vahan_registration_count] )", "#,0", "1 Market",
           "Vehicle registrations in the undated Vahan snapshot; a directional proxy, not used-car sales.")
  .measure("Registrations Top 10 States", """VAR r = RANKX ( ALL ( States[state] ), [Vahan Registrations], , DESC, DENSE )
RETURN IF ( r <= 10, [Vahan Registrations] )""", "#,0", "1 Market")
  .measure("Eligible Segments", "COUNTROWS ( Segments )", "#,0", "2 Inventory")
  .measure("Segment Score", "MAX ( Segments[attractiveness_score] )", "0.00", "2 Inventory",
           "Inventory attractiveness score (0-100) as calculated by scripts/reproduce.py.")
  .measure("Top Segment", """VAR t = TOPN ( 1, Segments, Segments[attractiveness_score], DESC )
RETURN MAXX ( t, Segments[segment] )""", None, "2 Inventory")
  .measure("Average Segment Score", "AVERAGE ( Segments[attractiveness_score] )", "0.00", "2 Inventory")
  .measure("Green Segments", 'CALCULATE ( COUNTROWS ( Segments ), Segments[priority] = "Green" )', "#,0", "2 Inventory")
  .measure("Top 10 Segment Score", """VAR r = RANKX ( ALLSELECTED ( Segments[segment] ), [Segment Score], , DESC, DENSE )
RETURN IF ( r <= 10, [Segment Score] )""", "0.00", "2 Inventory")
  .measure("Median Price Retention", "MEDIAN ( Retention[retention_proxy] )", "0.0%", "2 Inventory",
           "Older-band median price as a share of the next younger band (cross-sectional proxy).")
  .measure("Average Price Retention", "AVERAGE ( Retention[retention_proxy] )", "0.0%", "2 Inventory")
  .measure("Average Stability Score", "AVERAGE ( Segments[stability_score] )", "0.0", "2 Inventory")
  .measure("Baseline MAE", 'CALCULATE ( MAX ( PriceModels[baseline_mae] ), PriceModels[target] = "Raw price" )', INR, "3 Pricing")
  .measure("Gradient Boosting MAE", f"CALCULATE ( MAX ( PriceModels[mae] ), {GB_RAW} )", INR, "3 Pricing")
  .measure("Gradient Boosting MAE Reduction", "DIVIDE ( [Baseline MAE] - [Gradient Boosting MAE], [Baseline MAE] )", "0.00%", "3 Pricing",
           "Recomputed from the two MAE values; equals mae_improvement_pct in price_model_raw.csv.")
  .measure("Gradient Boosting R2", f"CALCULATE ( MAX ( PriceModels[r2] ), {GB_RAW} )", "0.000", "3 Pricing")
  .measure("Model MAE", "MAX ( PriceModels[mae] )", INR, "3 Pricing")
  .measure("Model MAE Reduction", "DIVIDE ( MAX ( PriceModels[mae_improvement_pct] ), 100 )", "0.0%", "3 Pricing")
  .measure("States Scored", "COUNTROWS ( States )", "#,0", "4 Expansion")
  .measure("Expansion Score", "MAX ( States[expansion_score] )", "0.00", "4 Expansion",
           "Expansion opportunity score (0-100): 65% matched registration volume, 35% brand-price proxy.")
  .measure("Top State", """VAR t = TOPN ( 1, States, States[expansion_score], DESC )
RETURN MAXX ( t, States[state] )""", None, "4 Expansion")
  .measure("Top 15 State Score", """VAR r = RANKX ( ALL ( States[state] ), [Expansion Score], , DESC, DENSE )
RETURN IF ( r <= 15, [Expansion Score] )""", "0.00", "4 Expansion"))

tables = [k, listings, segments, retention, states, models, dim_brand, dim_fuel, dim_age]
K = lambda m, d=None: mea("KPI", m, d)  # noqa: E731

# ------------------------------------------------------------------ pages
FOOT = 10
p1 = Page("market_overview", "Executive Market Overview")
p1.header("Used-Car Market Intelligence  |  Executive Market Overview",
          "Locally supplied historical CarDekho listings  |  Vahan registration snapshot for regional context  |  Prices in INR")
for i, (t, cl, disp) in enumerate([("DimBrand", "brand", "Brand"), ("DimFuel", "fuel_type", "Fuel type"),
                                    ("DimAgeBand", "age_band", "Age band"), ("Listings", "seller_type", "Seller type")]):
    p1.slicer(16 + i * 262, 86, 250, 58, col(t, cl, disp))
cards = [("Total Listings", "Total records"), ("Median Selling Price", "Median selling price"),
         ("Average Vehicle Age", "Average vehicle age (years)"), ("Brands Listed", "Brands listed"),
         ("Dealer Listing Share", "Dealer-listed share")]
for i, (m, t) in enumerate(cards):
    p1.card(16 + i * 316, 154, 304, 92, K(m), t)
p1.chart("clusteredBarChart", 16, 258, 520, 340, "Listings by brand (top 10)", col("DimBrand", "brand", "Brand"),
         [K("Listings Top 10 Brands", "Listings")], [BLUE], sort=(K("Listings Top 10 Brands")["field"], "Descending"))
p1.donut(548, 258, 500, 340, "Listings by fuel type", col("DimFuel", "fuel_type", "Fuel"), K("Total Listings", "Listings"))
p1.chart("clusteredColumnChart", 1060, 258, 524, 340, "Vehicle-age distribution (listings)",
         col("Listings", "vehicle_age", "Vehicle age (years)"), [K("Total Listings", "Listings")], [AQUA])
p1.chart("clusteredBarChart", 16, 610, 780, 290, "Regional overview: Vahan vehicle registrations, top 10 states",
         col("States", "state", "State"), [K("Registrations Top 10 States", "Registrations")], [NAVY],
         sort=(K("Registrations Top 10 States")["field"], "Descending"))
p1.chart("clusteredColumnChart", 808, 610, 776, 290, "Median selling price by age band (INR)",
         col("DimAgeBand", "age_band", "Age band"), [K("Median Selling Price", "Median price")], [ORANGE],
         sort=(col("DimAgeBand", "age_band")["field"], "Ascending"))
p1.textbox(16, 908, 1568, 44, [
    ("Slicers filter listing visuals only. Registrations come from an undated Vahan snapshot (all vehicle classes) and are a regional context proxy, not measured used-car sales; they are not filtered by the listing slicers.", FOOT, GREY, False)],
    background=False)

p2 = Page("inventory", "Inventory & Acquisition")
p2.header("Inventory & Acquisition Intelligence",
          "55 eligible brand x age-band x fuel segments  |  Attractiveness score = retention, price level, volume and price stability, as calculated by scripts/reproduce.py")
for i, (t, cl, disp) in enumerate([("DimBrand", "brand", "Brand"), ("DimFuel", "fuel_type", "Fuel type"),
                                    ("DimAgeBand", "age_band", "Age band"), ("Segments", "priority", "Priority"),
                                    ("Segments", "pricing_risk", "Pricing risk")]):
    p2.slicer(16 + i * 316, 86, 304, 58, col(t, cl, disp))
cards = [("Eligible Segments", "Eligible segments", 22), ("Segment Score", "Top segment score (0-100)", 22),
         ("Top Segment", "Top acquisition segment", 14), ("Green Segments", "Green-priority segments (score > 70)", 22),
         ("Median Price Retention", "Median price retention", 22)]
for i, (m, t, size) in enumerate(cards):
    p2.card(16 + i * 316, 154, 304, 92, K(m), t, size=size)
p2.chart("clusteredBarChart", 16, 258, 620, 330, "Ranked acquisition opportunities: top 10 segments",
         col("Segments", "segment", "Segment"), [K("Top 10 Segment Score", "Score")], [GREEN],
         sort=(K("Top 10 Segment Score")["field"], "Descending"))
seg = lambda p, d: col("Segments", p, d)  # noqa: E731
p2.table(648, 258, 936, 642, "Segment scorecard (sorted by attractiveness score)",
         [seg("segment", "Segment"), K("Segment Score", "Score"), seg("priority", "Priority"),
          seg("listings", "Listings"), seg("median_price", "Median price"), seg("retention_proxy", "Retention"),
          seg("cv", "Price CV"), seg("stability_score", "Stability"), seg("pricing_risk", "Pricing risk")],
         sort=(K("Segment Score")["field"], "Descending"))
p2.chart("clusteredBarChart", 16, 600, 620, 300, "Average price retention by brand (younger to next older band)",
         col("DimBrand", "brand", "Brand"), [K("Average Price Retention", "Retention")], [BLUE],
         sort=(K("Average Price Retention")["field"], "Descending"))
p2.textbox(16, 908, 1568, 44, [
    ("Retention is a cross-sectional proxy (older-band median / younger-band median), not a tracked depreciation curve. Stability falls as the coefficient of variation (CV) of selling price rises. Scores are not recalculated in Power BI.", FOOT, GREY, False)],
    background=False)

p3 = Page("pricing_expansion", "Pricing & Geographic Expansion")
p3.header("Pricing & Geographic Expansion",
          "Hold-out price-model comparison (raw-price target)  |  State expansion scores from a matched Vahan registration proxy and brand-price proxy")
cards = [("Baseline MAE", "Baseline MAE", 20), ("Gradient Boosting MAE", "Gradient Boosting MAE", 20),
         ("Gradient Boosting MAE Reduction", "MAE reduction vs baseline", 20), ("Gradient Boosting R2", "Gradient Boosting R\u00b2", 20),
         ("Expansion Score", "Top state score (0-100)", 20), ("Top State", "Top expansion state", 16)]
for i, (m, t, size) in enumerate(cards):
    p3.card(16 + i * 263, 86, 251, 92, K(m), t, size=size)
p3.chart("lineChart", 16, 190, 520, 340, "Median price by vehicle age (30+ listings; not a forecast)",
         col("Listings", "vehicle_age", "Vehicle age (years)"), [K("Median Price 30+ Listings", "Median price")], [BLUE], labels=False)
p3.chart("clusteredColumnChart", 548, 190, 500, 340, "Hold-out MAE by model and target (INR)",
         col("PriceModels", "model", "Model"), [K("Model MAE", "MAE")], [BLUE, ORANGE], series=col("PriceModels", "target", "Target"),
         labels=True)
p3.table(1060, 190, 524, 340, "Model performance comparison",
         [col("PriceModels", "model", "Model"), col("PriceModels", "target", "Target"), K("Model MAE", "MAE"),
          col("PriceModels", "rmse", "RMSE"), col("PriceModels", "r2", "R\u00b2"), K("Model MAE Reduction", "MAE vs baseline")])
p3.chart("clusteredBarChart", 16, 542, 780, 358, "State expansion opportunity score: top 15",
         col("States", "state", "State"), [K("Top 15 State Score", "Score")], [NAVY],
         sort=(K("Top 15 State Score")["field"], "Descending"))
st = lambda p, d: col("States", p, d)  # noqa: E731
p3.table(808, 542, 776, 358, "State inputs (directional proxies, not measured sales)",
         [st("state", "State"), K("Expansion Score", "Score"), st("matched_car_registration_count", "Matched car registrations"),
          st("registration_share_pct", "Registration share %"), st("pricing_attractiveness_proxy", "Brand-price proxy (INR)")],
         sort=(K("Expansion Score")["field"], "Descending"))
p3.textbox(16, 908, 1568, 44, [
    ("Price by age compares listings of different ages at one point in time; it is not a calendar forecast. State scores weight matched registrations 65% and the brand-price proxy 35% (5th/95th percentile clipping); the snapshot is undated, so no growth is measured.", FOOT, GREY, False)],
    background=False)

write_project(Path(args.out), NAME, "UsedCarMarketIntelligence", tables, relationships, [p1, p2, p3], args.root)
print(f"{sum(len(t.measures) for t in tables)} measures, {sum(len(p.visuals) for p in (p1, p2, p3))} visuals -> {args.out}")
