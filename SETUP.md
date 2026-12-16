# Local setup

## Python and SQL

Use Python 3.12. Install the retained requirements in a local environment:

~~~powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
~~~

The SQL file expects tables named used_cars and vahan_raw. It is a SQLite-oriented query library, not a populated database.

## Required local inputs

No data is downloaded or embedded in this publication. Obtain appropriate permission before using or sharing any source or derived inputs.

| Local path | Required by |
|---|---|
| data/cardekho_cleaned_for_project.csv | Python models, projections and Power BI Listings |
| data/vahan_snapshot_with_brand_match.csv | Python regional supply calculations |
| tableau/reference_inventory.csv | Reproduction script's frozen aggregate comparison |
| tableau/reference_state.csv | Reproduction script's frozen aggregate comparison |

The original private project holds these inputs. They are not supplied or cleared for redistribution in this candidate. After supplying them, scripts/reproduce.py creates the local outputs/reproduced tables used by Power BI. The unchanged script also writes local PNGs. These outputs must remain private pending clearance.

~~~powershell
.venv/Scripts/python.exe scripts/reproduce.py
~~~

scripts/update_artifacts.py is optional: it requires a separately supplied existing Excel workbook and can update a locally supplied Tableau package. Neither artifact is included. It is not part of a fresh-checkout setup.

## Power BI project

1. Use Power BI Desktop with support for PBIP, TMDL and PBIR.
2. Open powerbi/UsedCarMarketIntelligence.pbip.
3. Set the ProjectRoot Power Query parameter to the local clone root with a trailing backslash. The committed path is an illustrative placeholder, not a private machine path.
4. Provide the authorised input and locally generated CSVs listed below, then refresh.

The semantic model reads Listings from data/cardekho_cleaned_for_project.csv; Segments, Retention and States from their corresponding outputs/reproduced CSVs; and PriceModels from price_model_raw.csv and price_model_log_target.csv. Dimensions are computed from those inputs. DAX measures evaluate dynamically, and the measure table has only an empty placeholder partition.

The public report has three pages: Executive Market Overview, Inventory & Acquisition, and Pricing & Geographic Expansion. Inspectable evidence includes visual definitions, field bindings, filters, slicers, relationships and measures. Screenshots and loaded results are withheld.

To regenerate definitions, use scripts/build_powerbi.py. That overwrites local report-definition edits; do not run it over changes you want to preserve.

Run powerbi/validation/validation_queries.dax in a locally refreshed model and export results as the query-name-to-row-list JSON structure documented in scripts/validate_powerbi.py. Then run that script with the JSON file path. It compares values against local pandas calculations. Keep the results private. No successful runtime-validation claim is made for this stripped candidate.

Power BI Desktop may create .pbi/cache.abf containing loaded records. That cache and PBIX exports are excluded by the ignore rules and must not be added.
