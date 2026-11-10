# Findings: the project's questions, answered

- **Source:** the `cargurus_dw` warehouse (66,103 listings first seen 2026-08-11 → 2026-10-20), the OLAP views in `sql/02_views_olap.sql`, and the Plan 2 notebooks and `results/*.csv`.
- **"Aged"** means more than 30 days on market. The national aged share is **8.56%**.
- **Thresholds:** segments under a minimum size are left out so small samples don't dominate. Each section states its minimum.
- **Caveat:** these are associations, not causes. Every attribute is a snapshot taken when the listing was first seen, often weeks into its life.

## 1. Where and in what does inventory age? (OLAP views)

**Roll-up: national → region → state** (`v_aging_rollup_geo`)

| Level | Listings | Aged share |
|---|---|---|
| National | 66,103 | 8.56% |
| Midwest | 12,344 | 9.15% |
| Northeast | 10,120 | 8.83% |
| South | 29,565 | 8.76% |
| West | 14,013 | 7.44% |

Among states with at least 500 listings:
- **Slowest:** Kentucky 13.0%, Illinois 12.0%, Louisiana 11.9%, Alabama 10.9%, Arizona 10.8%.
- **Fastest:** Oklahoma 5.2%, Idaho 5.6%, Nevada 5.7%, Virginia 5.8%, California 6.4%.

**Drill-down: make → model → trim** (`v_aging_drill_vehicle`)

Among makes with at least 500 listings:
- **Slowest:** Volvo 14.3%, Mercedes-Benz 11.5%, BMW 10.8%, Cadillac 10.8%, Subaru 10.7%.
- **Fastest:** Tesla 4.9%, Dodge 5.9%, Nissan 6.7%, Honda 7.3%, Toyota 7.7%.

Drilling into Volvo:
- XC40: 28.4% (67 listings)
- XC60: 16.5%
- XC90: 14.1%
- S60: 5.7%

Slowest models overall (at least 200 listings):
- Ford Bronco Sport: 23.8%
- Mercedes-Benz GLC: 16.5%
- BMW 5 Series: 15.6%
- Hyundai Tucson: 13.3%
- BMW X3: 13.2%

**Slices**
- **Electric vehicles** (`v_slice_electric_by_state`): 9.5% aged overall (1,659 listings). Among states with at least 50 EV listings, Georgia 11.8% and Texas 11.6% are slowest, and California is 9.2%.
- **CPO only** (`v_slice_cpo_by_make`): certified cars age far more than average. Among makes with at least 100 CPO listings:
  - Hyundai 32.2%
  - Jeep 31.8%
  - Chevrolet 31.3%
  - Subaru 31.0%
  - Mercedes-Benz 28.3%

**Dice: body style × mileage band × region** (`v_dice_body_mileage_region`, at least 200 listings)
- **Slowest:** low-mileage trucks and SUVs in the Midwest and South.
  - SUV, 0–25k miles, Midwest: 21.6%
  - SUV, 0–25k miles, South: 20.9%
  - Pickup, 0–25k miles, Midwest: 20.9%
  - Pickup, 0–25k miles, South: 20.0%
  - Crossover, 0–25k miles, South: 19.9%
- **Fastest:** high-mileage cars.
  - SUV, 150k+ miles, South: 1.3%
  - Sedan, 150k+ miles, West: 1.7%
  - Crossover, 150k+ miles, Northeast: 1.8%

**Price position** (`v_aging_by_price_position`). A positive price differential means priced *below* market.

| Deal rating | Aged share |
|---|---|
| GREAT_PRICE | 16.5% |
| OVERPRICED | 12.4% |
| OUTLIER | 10.5% |
| GOOD_PRICE | 10.0% |
| POOR_PRICE | 8.8% |
| FAIR_PRICE | 7.4% |
| NA (no price estimate) | 3.5% |

By price-difference band:
- $2k+ below market: 14.9%
- $0–2k below market: 10.4%
- $0–2k above market: 7.6%
- $2k+ above market: 10.9%

The likely reading is reverse causality: dealers cut the price on cars that sit, which pushes them below market.

**Dealer concentration** (`top_dealer_share` on every segment view)
- No body × fuel × condition segment with at least 100 listings is dominated by one dealer. The largest single-dealer share is 9.5%, so the segment patterns are broad, not one dealer.
- **Exception:** in Virginia, one dealer holds **52.9%** of the state's 119 EV listings. Virginia's EV aging figure (0.8%) mostly describes that one dealer.

**Slow dealers** (`v_slow_dealers`, dealers with at least 20 listings, ranked by aged share)

| Rank | Dealer | State | Listings | Aged share |
|---|---|---|---|---|
| 1 | 65345 | KY | 21 | 66.7% |
| 2 | 347529 | AZ | 41 | 43.9% |
| 3 | 272279 | MN | 21 | 38.1% |
| 4 | 65075 | FL | 34 | 35.3% |
| 5 | 125395 | IL | 29 | 34.5% |

Of the 257 dealers with at least 20 listings, the median aged share is 1.7%, and 9 exceed 25%.

**Cohort drift** (`v_cohort_drift`)
- The daily aged share swings from 0.0% to 27.8%.
- There is no downward trend (Spearman ρ = 0.19, p = 0.11), so there is no evidence of right-censoring in late cohorts.

## 2. What is associated with a listing aging? (models, `notebooks/02_models.ipynb`)

- **Top drivers** (random forest, the same top 9 on the random and dealer splits):
  1. image count
  2. vehicle age
  3. franchise-dealer flag
  4. mileage
  5. owner count
  6. price differential
  7. deal rating
  8. history-report flag
  9. options count
- **Effect sizes** (logistic regression, other features held fixed):
  - each SD of vehicle age: **0.51×** the odds
  - each SD of image count: 1.48×
  - CPO vs used: **1.59×**
  - franchise not-flagged vs flagged: 0.82×
- **How well aging can be flagged:**
  - The random forest finds **48.7%** of aged listings at **39.7%** precision, against a base rate of 8.6%.
  - Its PR-AUC is 0.423, which is 4.9× chance.
- **Unseen dealers:** PR-AUC is 0.375, only 11% lower. Most of the signal is not dealer memorization.
- **Contribution of price:** removing the price features costs 0.036–0.042 PR-AUC, so price adds modestly.
- **Do the drivers agree with the aggregates?**
  - **Yes** for image count and vehicle age.
  - **Mileage and owner count disagree.** Raw aging falls with both, but once vehicle age is held fixed the effect is flat or slightly up, so their raw pattern is mostly the age effect.
  - **Vehicle condition** shows a big raw gap but adds little to the forest, because it overlaps with age, mileage and the franchise flag.

## 3. Can the numbers be trusted? (`docs/reconciliation_report.md`)

- **All checks pass.** The warehouse holds all 71 manifest files and 66,103 rows, with no date gaps, no duplicate listing IDs and no orphaned keys.
- **It is reproducible.** One command (`python -m etl.reconcile --rebuild`) rebuilds it from the raw files, and the models are seeded, so a re-run gives identical results.

## 4. What these data cannot answer

- **Whether asking price itself drives aging.** Price is premium-masked; only the price *difference* from market is available.
- **What causes aging.** Image count and the history-report flag may *result from* a car sitting.
- **Day-one forecasts.** Features are snapshots taken when a listing is first seen, often weeks in.
- **Whether a car sold or was just removed.** The data does not say why a listing ended.
- **One car's path across days.** Each listing appears once, and VINs are masked.
