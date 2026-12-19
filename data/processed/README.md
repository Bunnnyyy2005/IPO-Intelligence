# Historical backfill

The original files remain authoritative for existing observations. Run `python -m scripts.extract_covers`, `python -m scripts.backfill_subscriptions`, `python -m scripts.extend_market` and `python -m scripts.supplement_market` in order from the project root with pandas, requests and pypdf. Cached archive inputs are under data/raw. The scripts target the current source files and row order.

## IPOs

Use train_enriched.csv with subscription_audit.csv and subscription_sources.json. Match on listing date and issue price with a unique candidate, plus a normalized six-character company prefix or agreement on at least two existing demand ratios. Reject archives with conflicting observed categories beyond 0.011x. The source labels describe matching archives, which may share upstream data. Treat backfilled values as provisional. The IDs 10 and 1 refer to raw/10.zip and raw/1.zip and the corresponding Kaggle dataset URLs. No synthetic timestamps or totals were calculated.

scheduled_close_rhp is a planned date from the first PDF page. Extensions and updated bids may change the actual date. Never use it as proof of data availability. Only the original 350 rows have subscription timestamps. Review review_note before training. Exclude audit columns, dates used only for joins, post-listing fields and outcomes from predictors.

## Market

market_extended.csv contains daily index closes in local trading dates. market_sources.json maps each series to Yahoo Finance and the historical CSV supplements (raw/m0.zip for NIFTY and raw/m5.zip for sectors). Existing values take precedence, followed by Yahoo then supplemental observations. The IT base change was normalized before 28 May 2004. For overlapping pre-October 2020 data, market_disagreements.csv lists differences exceeding 0.1% relative to retained prices. One NSE daily report (raw/nse) checks eleven series on 1 January 2015. This is a spot check only. Early index history may include retrospective calculations. Verify publication dates before point-in-time backtests. Missing values remain blank.
