# SQL

SQLite query library: Used_Car_Market_Intelligence_SQL.sql. scripts/verify_outputs.py loads the two CSVs as used_cars and vahan_raw in an in-memory SQLite database and executes all eight SELECT statements. Inventory and expansion scoring remain in Python because they require percentile clipping and the brand-price crosswalk.
