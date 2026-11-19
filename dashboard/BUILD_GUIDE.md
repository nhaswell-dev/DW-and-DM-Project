# Building the Tableau dashboard

This builds the five-page dashboard for spec §9 in **Tableau Public 2026.3** from the CSV files in
`dashboard/extracts/`, which are already committed. Tableau doesn't need MySQL. It takes about
2–3 hours the first time.

**You don't need to refresh the extracts.** Only re-export if you rebuilt the warehouse or re-ran the
models; that step needs MySQL and overwrites the committed files:

```bash
.venv/bin/python -m etl.export_extracts
```

Each part ends with a **checkpoint** number. If what you see doesn't match, stop and fix it before
moving on: it usually means a wrong aggregation, such as SUM where AVG is needed.

**Two Tableau habits that prevent most problems:**
1. **Filtering on a number field.** When you drag a number field (a green "measure") to Filters,
   Tableau asks how to aggregate it. **Always choose "All values"**, then set the range. Any other
   choice filters the totals instead of the rows.
2. **"Null" items.** Some charts show a **Null** bar or column for listings with a missing value. The
   guide says when to expect one. Remove it by right-clicking it → **Exclude**.

---

## Part 0: Save locally first (do this before anything else)

1. Open Tableau Public. Under **Connect → To a File**, click **Text file**. Choose
   `dashboard/extracts/listings.csv`.
2. Open the **File** menu. If you see **Save As…** (or **Save to Local**), save as
   `dashboard/cargurus_inventory_aging.twbx` now, then press **Cmd+S** often.
3. **If the only save option is "Save to Tableau Public"**, stop and tell Claude. Saving there
   would make the workbook public on the web.

## Part 1: Data sources and fields

**1.1 Add the other files.** Each file is its own data source, and no joins are needed. Use
**Data → New Data Source → Text file** for each of:
- `cohort_drift.csv`
- `segment_concentration.csv`
- `price_position.csv`
- `slow_dealers.csv`
- `model_metrics.csv`
- `confusion_long.csv`
- `drivers_top.csv`

**1.2 Fix the field types in `listings`.** Tableau shows underscores as spaces, so
`high_inventory_age` appears as **High Inventory Age**. On the data source page, click the type icon
above a column to change it:
- **Seller State:** click the globe/Abc icon → **Geographic Role → State/Province**.
- **Listing Id, Seller Id, Model Year:** change them to **String** (Abc). They are labels, not
  numbers to add up.
- **First Seen Date:** make it a **Date**.
- **Deal Rating Key:** "NA" is a real rating (no price estimate), not a missing value. If Tableau
  shows it as **Null**, that is the same group (3.5% aged). Keep it.

In `slow_dealers`: this part happens on a **worksheet**, not on the Data Source page. Click a sheet
tab at the bottom (e.g. **Sheet 1**), choose `slow_dealers` at the top of the **Data** pane on the
left, then right-click the field in that list. The **Default Properties** steps in 1.4 and 1.5 work
the same way.
- **Seller Id:** change it to **String**.
- **Aged Rank:** **Convert to Dimension**. It moves up into the dimensions group (with Seller Id and
  Seller State) and becomes discrete, so it acts as a label and not a sum. If you right-click it
  again and the menu only offers **Convert to Continuous**, it is already discrete: leave it.

**1.3 Create the calculated fields in `listings`.** Use **Analysis → Create Calculated Field**:

| Name | Formula | Format |
|---|---|---|
| `Aged share` | `AVG([High Inventory Age])` | Percentage, 1 decimal |
| `Listings` | `COUNT([Listing Id])` | Number, thousands separator |
| `Median days on market` | `MEDIAN([Days On Market])` | Number, 0 decimals |

To format a calculated field, right-click it in the Data pane, choose **Default Properties → Number
Format…**, then pick Percentage or Number.

**1.4 Sort the bands by their order fields, not alphabetically.** Right-click **Age Band** →
**Default Properties → Sort**. In the dialog:
1. Open the **Sort By** dropdown, which starts out as "Data source order", and choose **Field**.
2. Set **Ascending**, Field Name **Age Band Order**, Aggregation **Minimum**.
3. Close the dialog.

If **Field** isn't offered, choose **Manual** and drag the bands into order. Do the same for:
- **Mileage Band** with **Mileage Band Order**
- **Price Diff Band** with **Price Band Order**

In `price_position`, sort **Price Diff Band** by **Price Band Order** too.

**1.5 Format the share fields in the other sources as percentages, with 1 decimal place.** That
means **Share Aged** and **Top Dealer Share** in every file that has them, and **Share Of Actual** in
`confusion_long`. Those columns are already 0–1 fractions. Tableau's default is 2 decimals, which
would show 66.67% where the checkpoints say 66.7%.

**1.6 Set up the page filters now,** before building charts. They have to sit on a worksheet before a
dashboard can show them.
1. Open a new worksheet on `listings` and name it **Filters setup**.
2. Drag **Census Region**, **Body Style** and **Vehicle Condition** onto its **Filters** shelf. Click
   **All** in each dialog, then **OK**.
3. Right-click each filter pill → **Apply to Worksheets → All Using This Data Source**.

From then on, every `listings` sheet obeys these three filters. Sheets built on the other files
(price heatmap, dealer concentration, model results) are not affected, which is expected.

> **Checkpoint 1:** drag `Listings` and `Aged share` onto a blank sheet. You should see
> **66,103** and **8.6%**.

## Part 2: Sheets

Create each sheet with the **New Worksheet** tab at the bottom, named as shown. *Rows* and *Columns*
are the shelves above the chart. *Color*, *Label* and *Tooltip* are on the Marks card.

### Page 1: Aging overview (data source `listings`)

| Sheet | How to build it |
|---|---|
| **KPI Listings** | Drag `Listings` to Text. Set Format → Font to size 28. |
| **KPI Aged share** | Drag `Aged share` to Text, the same way. Checkpoint: **8.6%**. |
| **KPI Median DOM** | Drag `Median days on market` to Text, the same way. Checkpoint: **7**. |
| **DOM histogram** | Right-click Days On Market → **Create → Bins**, bin size 5. Put the bins on Columns and `Listings` on Rows; the mark is Bar. Drag Days On Market to Filters → **All values** → **At most 120**, so the 2,688-day tail doesn't flatten the chart, and say so in the title. Add a reference line at 30: right-click the axis → **Add Reference Line**, Constant 30, label "30-day threshold". |
| **Aged by vehicle age** | Age Band on Columns, `Aged share` on Rows, `Aged share` on Label. Checkpoint: 0–2 years **17.1%**, 16+ years **0.8%**. |
| **Aged by mileage** | The same, with Mileage Band. Expect a **Null** bar (876 listings with no mileage, 15.2%): Exclude it. Checkpoint: 0–25k **16.6%**, 150k+ **2.8%**. |
| **Aged by condition** | Vehicle Condition on Rows, `Aged share` on Columns and Label. Checkpoint: CPO **24.2%**, USED **7.6%**. |

### Page 2: Pricing position (data sources `listings`, `price_position`)

| Sheet | How to build it |
|---|---|
| **Aged by deal rating** (`listings`) | Deal Rating Key on Rows, `Aged share` on Columns and Label, sorted descending by `Aged share`. Checkpoint: GREAT_PRICE **16.5%**, NA **3.5%**. |
| **Aged by price band** (`listings`) | Price Diff Band on Columns (sorted by Price Band Order), `Aged share` on Rows and Label. Exclude Null. Checkpoint: below_market_2k+ **14.9%**, above_market_0-2k **7.6%**. |
| **Rating × band heatmap** (`price_position`) | Deal Rating Key on Rows, Price Diff Band on Columns, mark Square. **AVG(Share Aged)** on Color (an orange sequential palette) and on Label. Expect a **Null** column (NA-rated listings have no price band): Exclude it. The page filters don't apply to this sheet. |

**Caption for this page** (add a Text object on the dashboard):
> A positive price differential means the car is priced **below** market. Cars priced furthest below
> market age the most, and cars priced $2k+ above market also age more than average. Dealers often
> cut prices on cars that sit, so price position may partly result from aging. These are
> associations, not causes.

### Page 3: Geography (data source `listings`)

| Sheet | How to build it |
|---|---|
| **Aged share map** | Double-click Seller State, which draws a map. If no map appears, use **Map → Edit Locations → Country: United States**. Change the mark to **Map** (filled). Put `Aged share` on Color (sequential) and `Listings` + `Aged share` on Tooltip. Hover over Kentucky: **13.0%** of 921. A "61 unknown" badge (listings with no state) is expected; ignore it. Add this note under the map: "Small states (Vermont 88 listings, Hawaii 70, Alaska 41) look dark but rest on few cars; Kentucky is the slowest state with 500+ listings." |
| **Aged by region** | Census Region on Rows, `Aged share` on Columns and Label, sorted descending. Expect a **Null** bar (61 listings with no state): Exclude it. Checkpoint: Midwest **9.1%**, West **7.4%**. |
| **Body × mileage × region** | Body Style on Rows, Mileage Band on Columns, mark Square, `Aged share` on Color and Label. Exclude the Null mileage column. The page's Census Region filter (from step 1.6) narrows it to one region. |

### Page 4: Dealer concentration (data sources `slow_dealers`, `segment_concentration`, `cohort_drift`)

| Sheet | How to build it |
|---|---|
| **Slow dealers** (`slow_dealers`) | Put Aged Rank, Seller Id and Seller State on Rows (all blue after step 1.2). Then double-click **N Listings** and **Share Aged**: Tableau builds a text table with a column for each. To keep the top 15, drag Aged Rank to Filters → **Condition** tab → **By formula** `MIN([Aged Rank]) <= 15` → OK. Checkpoint: rank 1 is dealer 65345, KY, 21 listings, **66.7%**. |
| **Segment dealer share** (`segment_concentration`) | Body Style, Fuel Type and Vehicle Condition on Rows; AVG(Top Dealer Share) on Columns; N Listings on Tooltip. Drag N Listings to Filters → **All values** → **At least 100**. You should see 37 bars, the longest about **9.5%**. Subtitle: "Largest single dealer's share of each segment (100+ listings): no segment is dominated (max 9.5%)". |
| **Cohort drift** (`cohort_drift`) | First Seen Date (exact date, continuous) on Columns, AVG(Share Aged) on Rows, Line mark. Add an average reference line. Subtitle: "Daily aged share swings 0–28% with no downward trend: no censoring evidence". |

### Page 5: Model results (data sources `model_metrics`, `confusion_long`, `drivers_top`)

| Sheet | How to build it |
|---|---|
| **PR-AUC by model** (`model_metrics`) | Model Label then Split Label on Rows, so each split gets its own bar instead of stacking. Split Label on Color too; AVG(Pr Auc) on Columns and Label (3 decimals). Checkpoint: Random forest is **0.423** / **0.375** / **0.466**, and the majority baseline is about **0.08–0.10**. |
| **Confusion matrix** (`confusion_long`) | Filter Model Label = Random forest and Split Label = Unseen dealers. Actual on Rows, Predicted on Columns, mark Square. SUM(Count) on Label, AVG(Share Of Actual) on Color. Checkpoint: Aged/Aged = **506**, Aged/Not aged = **556**. |
| **Top drivers** (`drivers_top`) | Filter Model Label = Random forest, Split Label = Unseen dealers, Method = permutation. Feature on Rows, sorted by AVG(Value) descending; AVG(Value) on Columns. Title: "What drives aging: drop in PR-AUC when the feature is shuffled". Checkpoint: top 3 are images_count, vehicle_age, is_franchise_dealer. |

**Caption for this page:**
> PR-AUC is the main score; guessing scores the share of aged listings, about 0.09. "Unseen dealers"
> tests only on dealers the model never saw. These are associations, not causes: every feature is a
> snapshot taken when the listing was first seen, and image count and the history-report flag may
> partly result from a car sitting.

## Part 3: Dashboards (one per page)

For each page, click **New Dashboard** (the bottom tab). Then:
1. Set **Size → Fixed, 1200 × 800**.
2. Drag the page's sheets in.
3. Add a **Title** (Dashboard → Show Title):
   1. "Inventory aging overview"
   2. "Pricing position"
   3. "Geography"
   4. "Dealer concentration"
   5. "Model results"
4. **On pages 1–3, show the filters:** click any `listings` chart on the page, open its ▾ menu →
   **Filters**, and tick Census Region, Body Style and Vehicle Condition. They appear because of step
   1.6, and each one drives every `listings` chart.
5. **Footer.** Drag a **Text** object to the bottom of every page and paste:
   > Data: CarGurus.com US Vehicle Listings Dataset, Rebrowser (2026), free research sample. Not
   > affiliated with CarGurus. CS 7050 project, Nicholas Haswell.

## Part 4: Save and export

1. **Cmd+S** to save `dashboard/cargurus_inventory_aging.twbx`.
2. For each dashboard tab, use **Dashboard → Export Image…** and save as
   `dashboard/screenshots/page1.png` … `page5.png`.
3. Tell Claude. Claude checks each screenshot against the checkpoint numbers above, plus the band
   order, the price-sign caption and the footer.

## Self-check before you hand it over

- [ ] Overview KPIs: 66,103 listings, 8.6% aged, median 7 days
- [ ] Bands run in order: 0-2 … 16+, 0-25k … 150k+, below_market_2k+ … above_market_2k+
- [ ] CPO 24.2% vs USED 7.6%, GREAT_PRICE 16.5%
- [ ] Midwest is the highest region (9.1%) and West the lowest (7.4%)
- [ ] No unexplained Null bars (excluded on mileage, region and the price heatmap)
- [ ] Slow dealers: rank 1 is 66.7%
- [ ] Random-forest PR-AUC is 0.423 / 0.375 / 0.466
- [ ] The price-sign caption is on page 2, and the associations caption on page 5
- [ ] The attribution footer is on all five pages
- [ ] Saved locally as `.twbx`, not published to Tableau Public
