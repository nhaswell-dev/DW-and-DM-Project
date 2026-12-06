# Building the Tableau dashboard: click-by-click

This builds the five-page dashboard (spec §9) in **Tableau Public 2026.3** from the CSV files in
`dashboard/extracts/`. Tableau doesn't need MySQL. Work through it top to bottom and save with
**⌘S** after every sheet.

**Time left:** about 2–2.5 hours. Part A takes 10 min, Part B 75–90 min, Part C 30–40 min, and
Part D 10 min.

---

## Where you are (from your saved workbook, Dec 2)

| Step | Status |
|---|---|
| Workbook saved locally as `dashboard/cargurus_inventory_aging.twbx` | ✅ done |
| All 9 data sources connected (listings, slow_dealers, cohort_drift, …) | ✅ done |
| Field types: Listing Id, Seller Id and Model Year → text; Seller State → map field; First Seen Date → date; Aged Rank → dimension | ✅ done |
| Calculated fields `Aged share`, `Listings`, `Median days on market`, with formats | ✅ done |
| Age Band sorted in order (you used Manual) | ✅ done |
| **Mileage Band and Price Diff Band sorting** | ⏭ **start here: Part A1** |

---

## The Tableau screen: names used in this guide

```
┌────────────────────────────────────────────────────────────────────────────┐
│ Mac menu bar:  Tableau Public  File  Data  Worksheet  Dashboard  Analysis …│
├────────────────────────────────────────────────────────────────────────────┤
│ Toolbar: ← → save … [sort ↑][sort ↓] … [Standard ▾]        [Show Me]     │
├───────────────┬──────────┬─────────────────────────────────────────────────┤
│ DATA PANE     │ Pages    │ Columns shelf  ▢▢▢                               │
│ (data source  │ Filters  │ Rows shelf     ▢▢▢                               │
│  list at top, │  shelf   ├─────────────────────────────────────────────────┤
│  then fields) │ Marks    │                                                 │
│               │  card    │            CANVAS (the chart)                   │
│               │ [Auto ▾] │                                                 │
│               │ Color    │                                                 │
│               │ Size     │                                                 │
│               │ Label    │                                                 │
│               │ Detail   │                                                 │
│               │ Tooltip  │                                                 │
├───────────────┴──────────┴─────────────────────────────────────────────────┤
│ Data Source │ Sheet 1 │ … │ [new sheet] [new dashboard] [new story]  icons │
└────────────────────────────────────────────────────────────────────────────┘
```

- **The Data pane (left).** The top part lists the 9 data sources; **click one to switch** to it.
  Below that are its fields:
  - **dimensions** (blue icons, labels and categories) sit above the grey line
  - **measures** (green icons, numbers) sit below it
  - your calculated fields are among the measures
- **Pill.** When you drag a field onto a shelf it becomes a rounded "pill". Every pill has a small
  **▾** at its right end; click it to change the pill (Average, Exclude, Format, …).
- **Marks card.** The **[Automatic ▾]** dropdown at its top sets the chart type (Bar, Line, Square,
  Map, Text, …). Below it, drop fields onto **Color**, **Label** or **Tooltip** to style the chart.
- **New sheet / new dashboard icons.** These are at the bottom, right of the sheet tabs. Hover over
  each to see its name. The first is **New Worksheet**, the second **New Dashboard**.
- **Renaming a sheet.** Double-click its tab at the bottom, type the name and press Return.
- **Field names.** Tableau shows `high_inventory_age` as **High Inventory Age**, `n_listings` as
  **N Listings**, and so on. The guide uses those display names.

## Six moves you'll repeat (learn these once)

**M1. Change a number pill from SUM to AVERAGE.** Click the pill's **▾ → Measure (Sum) → Average**.
The pill now starts with **AVG(**. Your calculated fields (`Aged share`, `Listings`, `Median days on
market`) already aggregate themselves, so they show **AGG(** and need no change.

**M2. Filter on a number field.** Drag the green field onto the **Filters** shelf.
1. A box asks "How do you want to filter on…?". Click **All values**, then **Next >**.
2. Choose the **At least** or **At most** tab, type the number and click **OK**.

Never pick Sum here: that filters totals, not rows.

**M3. Filter to one category.** Drag the blue field onto **Filters**.
1. In the **General** tab, click **None** (it clears every box).
2. Tick the one value you want and click **OK**.

**M4. Remove a "Null" bar or column.** Right-click the word **Null** on the chart's axis or header,
then choose **Exclude**. It moves onto the Filters shelf as an exclusion; that's fine.

**Exception:** if the Null belongs to **Census Region**, **Body Style** or **Vehicle Condition** (the
three shared page filters), choose **Hide**, not Exclude. Exclude would change the shared filter and
silently drop those listings from every `listings` sheet; KPI Listings would then show 65,954
instead of 66,103.

**M5. Show values on the chart.** Drag the same measure from the Data pane onto **Label** on the
Marks card.

**M6. Sort bars by size.** Click inside the chart first, then click the **Sort Descending** button
in the toolbar: the icon with bars and a down arrow. Hover over the icons to find it.

**Duplicating a sheet** saves time: right-click a sheet tab → **Duplicate**, then rename it and
change what differs.

---

## Part A: finish the setup (10 min)

### A1. Sort Mileage Band and Price Diff Band (`listings`)

1. Click any sheet tab, e.g. **Sheet 1** (not "Data Source"). In the Data pane, click **listings**.
2. Find **Mileage Band** among the blue dimensions. Right-click it → **Default Properties → Sort…**
3. In the dialog, click the **Sort By** dropdown (it says "Data source order") and choose **Manual**.
4. A list of values appears. Select a value and use the **up/down arrows** on the right, or drag it,
   until the order is exactly:
   `0-25k`, `25-50k`, `50-75k`, `75-100k`, `100-150k`, `150k+`.
   Leave **Null** at the bottom if it's there.
5. Close the dialog (the X, or OK).
6. Do the same for **Price Diff Band**, in this order:
   `below_market_2k+`, `below_market_0-2k`, `above_market_0-2k`, `above_market_2k+`.
7. In the Data pane, click **price_position** and sort its **Price Diff Band** the same way.

> If Manual is missing, choose **Field** instead: Field Name **Mileage Band Order** (or **Price
> Band Order**), Aggregation **Minimum**, Ascending.

### A2. Percentages in the small data sources

For each field below:
1. Click the data source name in the Data pane.
2. Right-click the field → **Default Properties → Number Format…**
3. Click **Percentage**, set **Decimal places** to **1**, and click **OK**.

| Data source | Fields |
|---|---|
| slow_dealers | Share Aged |
| cohort_drift | Share Aged |
| segment_concentration | Share Aged, Top Dealer Share |
| price_position | Share Aged, Top Dealer Share |
| confusion_long | Share Of Actual |

Also in **model_metrics**: right-click **Pr Auc** → **Default Properties → Number Format… → Number
(Custom)** → Decimal places **3** → OK.

### A3. The page filters (`listings`)

1. Click the **New Worksheet** icon at the bottom. Double-click the new tab and rename it
   **Filters setup**.
2. In the Data pane, click **listings**.
3. Drag **Census Region** onto the **Filters** shelf. In the box, click **All** (the button under
   the list), then **OK**.
4. Do the same with **Body Style**, then **Vehicle Condition**.
5. On the Filters shelf, right-click the **Census Region** pill → **Apply to Worksheets → All Using
   This Data Source**. Repeat for the other two pills.
   - You should see: each pill gets a small **database icon**, which means it's shared by every
     `listings` sheet.

> **✅ Checkpoint A.** Make a new worksheet. Drag **Listings** onto **Text** on the Marks card, then
> drag **Aged share** onto Text as well. The canvas should show **66,103** and **8.6%**. You can
> delete this sheet afterwards (right-click its tab → **Delete**).

---

## Part B: the sheets (75–90 min)

Make each sheet with **New Worksheet**, then rename its tab exactly as written. Before you start
each block, click the data source named in its heading.

### Page 1 sheets: data source `listings`

**B1. KPI Listings**
1. Drag **Listings** onto **Text** (Marks card). A number appears.
2. Make it big: click **Text** on the Marks card → click the **…** button → select the text in the
   box → set the size to **28** → **OK**.
3. ✅ It reads **66,103**.

**B2. KPI Aged share** and **B3. KPI Median DOM**
- Duplicate **KPI Listings** twice and rename the copies.
- On each copy, drag the old field off the Marks card (drop it onto the Data pane) and drag the new
  one onto Text: **Aged share** and **Median days on market**.
- ✅ They read **8.6%** and **7**.

**B4. DOM histogram**
1. In the Data pane, right-click **Days On Market** → **Create → Bins…** → set **Size of bins** to
   **5** → **OK**. A new blue field, **Days On Market (bin)**, appears.
2. Drag **Days On Market (bin)** onto **Columns**. Then click its pill's **▾ → Continuous**; the pill
   turns green.
3. Drag **Listings** onto **Rows**. Set the Marks dropdown to **Bar**.
4. Drag **Days On Market** (the green measure, not the bin) onto **Filters**, using move **M2**: All
   values → **At most** → **120** → OK.
5. Add the threshold line. The bins axis's right-click menu has no reference-line option, so use
   the **Analytics** pane:
   1. Click the **Analytics** tab, next to **Data** at the top left.
   2. Under **Summarize**, drag **Constant Line** onto the chart and drop it on the **Days On Market
      (bin)** choice in the box that pops up.
   3. Type **30** and press Return.
   4. Right-click the line → **Edit…** → set Label to **Custom** and type `30-day threshold` → OK.
   5. Click **Data** to return to your fields.

   If only "Listings" is offered, skip the line and end the title with "— aged = over 30 days".
6. Double-click the sheet title above the chart and type:
   `Days on market at first sighting (listings over 120 days not shown)`.

**B5. Aged by vehicle age**
1. Drag **Age Band** onto **Columns** and **Aged share** onto **Rows**. The bars appear.
2. Drag **Aged share** onto **Label** (M5).
3. ✅ The bars run 0-2 → 16+. 0-2 shows **17.1%** and 16+ shows **0.8%**.

**B6. Aged by mileage**
1. Duplicate **Aged by vehicle age**. On the copy, drag **Age Band** off Columns and drag **Mileage
   Band** on.
2. If there's a **Null** bar (876 listings with no mileage, about 15.2%), remove it with M4.
3. ✅ 0-25k shows **16.6%** and 150k+ shows **2.8%**, in band order.

**B7. Aged by condition**
1. Drag **Vehicle Condition** onto **Rows** and **Aged share** onto **Columns**, then onto **Label**.
2. ✅ CPO shows **24.2%** and USED shows **7.6%**.

### Page 2 sheets

**B8. Aged by deal rating** (`listings`)
1. Drag **Deal Rating Key** onto **Rows** and **Aged share** onto **Columns** and **Label**. Sort
   descending (M6).
2. ✅ GREAT_PRICE is **16.5%** (top) and NA is **3.5%** (bottom). NA is a real rating ("no price
   estimate"), so keep it. If it shows as **Null** at 3.5%, that's the same group.

**B9. Aged by price band** (`listings`)
1. Drag **Price Diff Band** onto **Columns** and **Aged share** onto **Rows** and **Label**. Remove
   the Null bar (M4).
2. ✅ The order is below_market_2k+ **14.9%**, below_market_0-2k **10.4%**, above_market_0-2k
   **7.6%** and above_market_2k+ **10.9%**.

**B10. Rating × band heatmap** (click **price_position** first)
1. Drag **Deal Rating Key** onto **Rows** and **Price Diff Band** onto **Columns**.
2. Set the Marks dropdown to **Square**.
3. Drag **Share Aged** onto **Color**, then apply M1 to its pill (→ AVG). Drag **Share Aged** onto
   **Label** and apply M1 again.
4. To change the colours, click **Color** on the Marks card → **Edit Colors…** → pick **Orange** →
   OK.
5. Remove the **Null** column (M4).
6. Hide tiny cells: filter **N Listings** with M2 → All values → **At least 50**. This removes a
   single-listing cell (GREAT_PRICE × above_market_2k+ at 100%) that would otherwise stretch the
   colour scale, and a 30-listing cell.
7. This sheet is not affected by the page filters; that's expected.
8. ✅ The darkest cells are GREAT_PRICE × below_market at **16.3%** and **17.0%**.

### Page 3 sheets: data source `listings`

**B11. Aged share map**
1. Double-click **Seller State** in the Data pane, and a US map appears.
   - If you get a list or a world map instead: **Map** menu → **Edit Locations…** → set Country to
     **United States** → OK.
2. Set the Marks dropdown to **Map** to fill the states.
3. Drag **Aged share** onto **Color**. Drag **Listings** and **Aged share** onto **Tooltip**.
4. A **"61 unknown"** note at the bottom right means 61 listings have no state. Leave it.
5. ✅ Hover over Kentucky: **13.0%** of **921**.

**B12. Aged by region**
1. Drag **Census Region** onto **Rows** and **Aged share** onto **Columns** and **Label**. Sort
   descending (M6). Remove the Null bar with **Hide**, not Exclude (see the M4 exception).
2. ✅ Midwest is at the top with **9.1%**, and West at the bottom with **7.4%**.

**B13. Body × mileage × region**
1. Drag **Body Style** onto **Rows** and **Mileage Band** onto **Columns**. Set the Marks dropdown to
   **Square**.
2. Drag **Aged share** onto **Color** and **Label**. Remove the Null mileage column (M4).
3. No extra filter is needed: the page's Census Region filter will drive it.

### Page 4 sheets

**B14. Slow dealers** (click **slow_dealers** first)
1. Drag **Aged Rank**, then **Seller Id**, then **Seller State** onto **Rows**, in that order.
2. In the Data pane, double-click **N Listings**, then double-click **Share Aged**. Tableau builds a
   text table with a column for each.
3. Keep the top 15:
   1. Drag **Aged Rank** onto **Filters**.
   2. Click the **Condition** tab, then **By formula**, and type: `MIN([Aged Rank]) <= 15`.
   3. Click **OK**.
4. ✅ The first row is rank **1**, dealer **65345**, **KY**, **21** listings, **66.7%**.

**B15. Segment dealer share** (click **segment_concentration** first)
1. Drag **Body Style**, **Fuel Type** and **Vehicle Condition** onto **Rows**.
2. Drag **Top Dealer Share** onto **Columns** and apply M1 (→ AVG). Drag it onto **Label** too.
3. Filter with M2: **N Listings** → All values → **At least** → **100** → OK.
4. Drag **N Listings** onto **Tooltip**. Sort descending (M6).
5. Double-click the title and type:
   `Largest single dealer's share of each segment (100+ listings): no segment is dominated (max 9.5%)`.
6. ✅ There are about **37** bars, and the longest is about **9.5%**.

**B16. Cohort drift** (click **cohort_drift** first)
1. Drag **First Seen Date** onto **Columns**. Click its pill's **▾**. The menu has two lists of date
   parts. In the **lower** list, the one with example dates like "May 8, 2015", choose **Day**. The
   pill turns green.
2. Drag **Share Aged** onto **Rows** and apply M1 (→ AVG). Set the Marks dropdown to **Line**.
3. Right-click the **left axis** → **Add Reference Line…** → set Value to **Average** → **OK**.
4. Double-click the title and type:
   `Daily aged share swings 0–28% with no downward trend: no sign of censoring`.

### Page 5 sheets

**B17. PR-AUC by model** (click **model_metrics** first)
1. Drag **Model Label** onto **Rows**, then drag **Split Label** onto **Rows** to its right.
2. Drag **Pr Auc** onto **Columns** and apply M1 (→ AVG).
3. Drag **Split Label** onto **Color**, and **Pr Auc** onto **Label**.
4. ✅ Random forest shows **0.423** (Random 80/20), **0.375** (Unseen dealers) and **0.466** (Later
   dates). The majority baseline is about **0.08–0.10**.

**B18. Confusion matrix** (click **confusion_long** first)
1. Filter with M3: **Model Label** → only **Random forest**. Then **Split Label** → only **Unseen
   dealers**.
2. Drag **Actual** onto **Rows** and **Predicted** onto **Columns**. Set the Marks dropdown to
   **Square**.
3. Drag **Count** onto **Label**. Drag **Share Of Actual** onto **Color** and apply M1 (→ AVG).
4. ✅ Actual Aged / Predicted Aged = **506**. Actual Aged / Predicted Not aged = **556**.

**B19. Top drivers** (click **drivers_top** first)
1. Filter with M3: **Model Label** → Random forest, **Split Label** → Unseen dealers, and **Method**
   → permutation.
2. Drag **Feature** onto **Rows** and **Value** onto **Columns**, then apply M1 (→ AVG). Sort
   descending (M6).
3. Double-click the title and type:
   `What drives aging: drop in PR-AUC when each feature is shuffled`.
4. ✅ The top three are **images_count**, **vehicle_age** and **is_franchise_dealer**.

---

## Part C: the five dashboard pages (30–40 min)

Do this once for each page:

1. Click the **New Dashboard** icon at the bottom: the second icon after the sheet tabs.
2. In the **Dashboard** pane on the left, find **Size**. Open its dropdown, choose **Fixed size**,
   pick **Custom**, and type **1200** × **800**.
3. Turn on the title: **Dashboard** menu → **Show Title**. Double-click the title to edit it.
4. Drag the sheets from the **Sheets** list (left) onto the canvas. A grey box shows where each will
   land; drop beside or below the ones already there.
5. **Text boxes** (captions and footer): in the **Objects** section (bottom left), drag **Text** onto
   the canvas. Type or paste the text, then click **OK**.
6. **Footer on every page:** drag a **Text** object to the very bottom and paste:
   > Data: CarGurus.com US Vehicle Listings Dataset, Rebrowser (2026), free research sample. Not
   > affiliated with CarGurus. CS 7050 project, Nicholas Haswell.
7. Rename the dashboard tab, e.g. **1 Overview**.

| Page | Title | Sheets (suggested layout) | Extra text box |
|---|---|---|---|
| **1 Overview** | Inventory aging overview | Top row: the three KPI sheets side by side. Middle: DOM histogram. Bottom: Aged by vehicle age, Aged by mileage, Aged by condition | none |
| **2 Pricing** | Pricing position | Aged by deal rating and Aged by price band side by side; heatmap below | The pricing caption below |
| **3 Geography** | Geography | Map (large, left); Aged by region (right); Body × mileage × region (bottom) | none |
| **4 Dealers** | Dealer concentration | Slow dealers (left); Segment dealer share (right); Cohort drift (bottom) | none |
| **5 Models** | Model results | PR-AUC by model (top left); Confusion matrix (top right); Top drivers (bottom) | The models caption below |

**Pricing caption (page 2):**
> A positive price differential means the car is priced **below** market. Cars priced furthest below
> market age the most, and cars priced $2k+ above market also age more than average. Dealers often
> cut prices on cars that sit, so price position may partly result from aging. These are
> associations, not causes.

**Models caption (page 5):**
> PR-AUC is the main score; guessing scores the share of aged listings, about 0.09. "Unseen dealers"
> tests only on dealers the model never saw. These are associations, not causes: every feature is a
> snapshot taken when the listing was first seen, and image count and the history-report flag may
> partly result from a car sitting.

**Showing the filters on pages 1–3:**
1. Click any `listings` chart on the page; a grey border appears around it.
2. Click the small **▾** on that border (top right) → **Filters** → tick **Census Region**, **Body
   Style** and **Vehicle Condition**.

The three filter boxes appear on the right side, and each one controls every `listings` chart on the
page.

> **If a chart is squashed:** click it, then in the toolbar's **Standard ▾** dropdown choose **Entire
> View**. Or drag the chart's edge to give it more room.

---

## Part D: save and export (10 min)

1. Press **⌘S**.
2. For each dashboard tab, use **Dashboard** menu → **Export Image…** → **Save**. Name the files
   `page1.png` to `page5.png` and save them in a new folder, `dashboard/screenshots/`. Create that
   folder in the save dialog with **New Folder**.
   - If Export Image is missing: show the dashboard full screen, press **⌘⇧4**, then **Space**, and
     click the Tableau window. The screenshot lands on your Desktop; move and rename it.
3. Tell Claude the screenshots are saved. Claude checks every checkpoint number, the band order,
   both captions and the footer on all five pages.

---

## If something goes wrong

| Problem | Fix |
|---|---|
| A number is far too big (e.g. 1,234,567 instead of 8.6%) | The pill says SUM. Use M1 to switch to AVG, or use the calculated `Aged share`. |
| Bands are in the wrong order (100-150k before 25-50k) | Redo step A1 for that field. |
| The field you need isn't in the Data pane | You're on another data source. Click the right one at the top of the Data pane. |
| A filter removes everything | You picked Sum in the filter box. Right-click the filter pill → **Remove**, then redo it with **All values** (M2). |
| A map shows a world map, or none | **Map → Edit Locations… → Country: United States**. |
| An "Abc" grid instead of a chart | A measure landed on Text. Move it to Rows or Columns, or change the Marks dropdown to **Bar**. |
| Tableau freezes or spins when opening, or says it can't find `listings.csv` | The project is in iCloud-synced Documents, and iCloud offloads files you haven't used lately. In Finder, right-click the **DW-and-DM-Project** folder → **Keep Downloaded** (or **Download Now**), wait for the cloud icons to disappear, then reopen the workbook. Your `.twbx` also carries its own copy of the data. |
| Undo anything | **⌘Z**: Tableau undoes as many steps as you need. |
| Lost the dialog or messed up a sheet | Right-click its tab → **Clear Sheet**, then rebuild it from the recipe. |

## Self-check before handing over

- [ ] Overview KPIs: **66,103** listings, **8.6%** aged, median **7** days
- [ ] Bands run in order: 0-2 … 16+, 0-25k … 150k+, below_market_2k+ … above_market_2k+
- [ ] CPO **24.2%** vs USED **7.6%**, GREAT_PRICE **16.5%**
- [ ] Midwest is the highest region (**9.1%**) and West the lowest (**7.4%**)
- [ ] Slow dealers: rank 1 is **66.7%**
- [ ] Random-forest PR-AUC is **0.423 / 0.375 / 0.466**
- [ ] No unexplained Null bars
- [ ] The pricing caption is on page 2 and the models caption on page 5
- [ ] The attribution footer is on all five pages
- [ ] Saved locally (⌘S), not published to Tableau Public

---

### Only if the data changes

The extracts are committed, so you don't need to refresh them. If the warehouse is rebuilt or the
models are re-run, re-export with the command below (it needs MySQL), then use **Data → Refresh All
Extracts** or reopen the workbook:

```bash
.venv/bin/python -m etl.export_extracts
```
