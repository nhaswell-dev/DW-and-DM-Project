# Video demo script (about 15–17 minutes)

The assignment asks for a **video demo**. The slides and the report are uploaded separately, so this video walks through the working system in the order it was built: the data, the warehouse, the ETL and its checks, the OLAP views, the analysis, the models and the dashboard.

## How to use this script

- Record each clip as its own QuickTime screen recording (File > New Screen Recording, microphone on).
- Save the clips in `~/Movies/DWDM_clips`, numbered in order: `01_intro.mov`, `02_warehouse.mov`, and so on. Claude joins them into one MP4.
- **Read the plain text aloud.** Text in [brackets] is what to do on screen, not what to say.
- Each clip has a **Set up** list (do it before you press record), a **START** and a **STOP**. After you press record, wait two seconds before talking, and wait two seconds after your last line before you stop. The joins will sound clean.
- Every clip opens by saying where we are, and ends with a line that leads into the next clip. Keep those lines; they make the joined video flow.
- If you stumble, stop and re-record that clip. Clips are short, so a redo costs a minute or two.
- Clip 09 (text-to-SQL) is optional. Skipping it saves about a minute; the closing still works without it.

## Before you record anything

- Open these and leave them ready:
  - the slide deck in Present mode, on the title slide (clips 01 and 10 only)
  - VS Code on the repo folder, with the file explorer showing
  - a terminal that is already in the repo folder. Run this before clip 04, off camera:
    `cd /Users/nhaswell/Documents/GitHub/DW-and-DM-Project`
  - `notebooks/01_eda.ipynb` and `notebooks/02_models.ipynb`, already run, so every output shows
  - Tableau Public with `dashboard/cargurus_inventory_aging.twbx` open on page 1, no filters set
- Close `.env` and anything else that shows a password. Never open `.env` on camera.
- Turn on Do Not Disturb, so no notifications pop up.

---

## Clip 01: Introduction (about 1 minute 30 seconds)

**Set up:** slide deck on the title slide.

**START**

Hi, I'm Nicholas Haswell, and this is the demo for my CS 7050 project, "A DW and DM Approach to Used Vehicle Inventory Aging and Market Positioning."

The problem is simple to state. When a used car sits on a dealer's lot, it ties up money, it loses value and it takes up space. So dealers want to know ahead of time which cars are likely to sit. In this project, a listing counts as "aged" if it stays on the market for more than 30 days, and the question is which features of a listing go along with that.

The data is a free research sample of CarGurus listings: 66,103 used-car listings from 71 days, between August 11 and October 20, 2026. Only 8.6 percent of those listings are aged, so this is an imbalanced problem, and that shapes how I evaluate the models later.

Here's the plan for the demo. First I'll show the data warehouse design. Then the ETL pipeline that loads it, and the tests and reconciliation that prove the load is complete. Then the OLAP views, the exploratory analysis, the classification models, and finally the Tableau dashboard that puts it all together.

Let's start with the warehouse.

**STOP**

---

## Clip 02: The warehouse design (about 2 minutes)

**Set up:** VS Code, `sql/01_schema.sql` open at the top.

**START**

This is the schema file for the warehouse. It's a star schema in MySQL, built the Kimball way: one fact table in the middle, surrounded by dimension tables.

[Scroll to `dim_vehicle`.]

Starting with the dimensions. The vehicle dimension holds one row per vehicle configuration: model year, make, model, trim, body style, fuel type, drivetrain, transmission, engine and condition. I key it by a hash of those attributes, so two listings for the same configuration share one row.

[Scroll to `dim_dealer`, then `dim_location`.]

The dealer dimension holds the seller's type, the franchise flag, the rating and the review count. The location dimension holds city, state, ZIP code, and a census region that I added, so the data can roll up from city to state to region to the whole country. There's also a date dimension for the day each listing was first seen.

[Scroll to `fact_listing`.]

And this is the fact table, fact_listing. Its grain is one row per listing, taken from the day the listing was first seen. Each listing shows up in exactly one daily file, so listing_id has a unique key. It holds the measures, like mileage, days on market, price differential and the photo count, and five foreign keys: one to each dimension, plus one to the lineage table.

[Scroll back up to `etl_source_file`.]

That lineage table, etl_source_file, records every source file: its name, its SHA-256 hash, how many rows it had and how many were loaded. So every row in the warehouse can be traced back to the exact file and row it came from.

[Scroll to the comment at the bottom of the file.]

One more thing here. The target, high_inventory_age, is 1 when days on market is over 30 and 0 otherwise. Because days on market defines the target, it can never be used as a model feature.

That's the design. Next, how the data gets into it.

**STOP**

---

## Clip 03: The ETL pipeline (about 1 minute 30 seconds)

**Set up:** VS Code, the `etl` folder expanded in the file explorer.

**START**

The ETL is written in Python, and it runs in four stages. These are the files.

[Click `materialize.py`.]

Stage one is materialize. The raw files came as three overlapping export folders, 90 files in all, covering 71 distinct days. This step reads every file with retries, checks that the overlapping copies are byte-for-byte identical, and copies one clean file per day into the project with a manifest of hashes and row counts. If any file fails, it writes nothing, so you never end up with half a manifest.

[Click `loader.py`.]

Stage two is the loader. Each file loads inside a single database transaction, so if anything goes wrong, that whole file rolls back. If the same file is loaded twice, it's skipped by its hash. The free sample hides some fields, like the asking price and the VIN, behind the word "PREMIUM". Those become NULL. They are never turned into zero.

[Click `batch.py`.]

Stage three, batch, loads every file in the manifest in date order and stops at the first failure. It's safe to run again, because files already loaded are skipped.

[Click `reconcile.py`.]

And stage four, reconcile, checks the finished warehouse against the source files and writes a report. One command runs all of this and rebuilds the warehouse from scratch.

So how do I know the load is actually right? That's what the tests and the reconciliation report are for.

**STOP**

---

## Clip 04: Tests and reconciliation (about 2 minutes)

**Set up:** the terminal, already in the repo folder, with a clear screen. VS Code ready in the background with `docs/reconciliation_report.md` in a tab.

**START**

I'm going to run the full test suite live.

[Type `.venv/bin/python -m pytest -q` and press Return. It takes about a minute, so keep talking.]

There are 197 automated tests, and I wrote them before the code they test. They cover the rules for parsing each value, the loader, the reconciliation checks, the OLAP views, the model pipeline and the text-to-SQL scoring. The tests that need a database use a separate test database, so running them never touches the real warehouse.

While that runs, here's why testing matters for a warehouse. A single bad parsing rule, like failing to read a mileage written as "25413.0" as the whole number 25,413, would quietly break every chart and model built on top of it. The tests pin those rules down.

[Wait for the result line.]

And there it is: 197 passed.

[Switch to VS Code, `docs/reconciliation_report.md`.]

This is the reconciliation report from the last clean rebuild. Each row is a check, and the first six are blocking: if any one fails, the rebuild fails.

[Point at the rows as you read them.]

All 71 files are in the manifest with no missing days. All 71 loaded. The row counts match for every file. The fact table has 66,103 rows, exactly the total in the source files. There are zero duplicate listing IDs, and zero orphaned foreign keys on all five keys.

So every row from the source files is in the warehouse, exactly once. With the data loaded and checked, I can start asking questions of it.

**STOP**

---

## Clip 05: OLAP views (about 1 minute 30 seconds)

**Set up:** VS Code, `sql/02_views_olap.sql` open at the top.

**START**

The OLAP analysis lives in ten SQL views in this file. Each view reports the number of listings, the number of distinct dealers and the share that aged.

[Scroll to `v_aging_rollup_geo`.]

This one is a roll-up, from state to census region to the national total. Nationally, 8.56 percent of listings age. The Midwest is the slowest region at about 9.2 percent, and the West is the fastest at about 7.4.

[Scroll to `v_aging_drill_vehicle`.]

This one is a drill-down, from make to model to trim. Volvo is the slowest large make at 14.3 percent, and drilling into Volvo, the XC40 reaches 28 percent.

[Scroll to `v_slice_cpo_by_make`.]

This is a slice on certified pre-owned cars. They age at 24 percent, about three times the rate of other used cars.

[Scroll to `v_dice_body_mileage_region`.]

And this is a dice across body style, mileage band and region. Low-mileage SUVs and pickups in the Midwest and South are the slowest, at around 20 percent, while cars with over 150,000 miles almost never age.

The big takeaway from the views is that aging depends much more on the vehicle than on the location: from 1 to 24 percent across vehicle segments, but only 7.4 to 9.2 percent across regions. You'll see these same views as charts in the dashboard. Before modeling, though, I had to check the data for traps.

**STOP**

---

## Clip 06: Exploratory analysis and the leakage check (about 2 minutes)

**Set up:** `notebooks/01_eda.ipynb`, scrolled to section 2, "Target".

**START**

This is the exploratory analysis notebook. It's where I checked the data before training anything.

[Show the section 2 finding.]

First, the target. Days on market is very skewed: the median listing is gone in 7 days, but a few sit for years. About 1 listing in 12 is aged, which means a model that always says "not aged" is already 91 percent accurate while being useless. So accuracy is the wrong score here, and I use PR-AUC instead, which focuses on how well the model finds the rare aged listings.

[Scroll to section 3, the leakage check, and show its finding.]

Second, and most important: leakage. I wanted to know what days on market actually measures. It turns out it counts from when the listing first went up, not from when this dataset first saw it, because it's always at least as long as the time the dataset watched the listing. That means the first-seen and last-seen timestamps give away part of the answer. Days at dealer does too. So all four of those columns are excluded from the models, and the model's input view doesn't even contain them.

[Scroll to section 4, the censoring check.]

Third, censoring. If listings seen near the end of the window simply hadn't had time to age, the aged share would drop toward the end. It doesn't. There's no downward trend.

[Scroll to section 5, dealer checks.]

And fourth, dealers. The top 1 percent of dealers hold about 17 percent of all aged listings. So a model could look good just by recognizing slow dealers. That's why, in the next notebook, I also test the models on dealers they've never seen.

**STOP**

---

## Clip 07: The models (about 2 minutes 30 seconds)

**Set up:** `notebooks/02_models.ipynb`, scrolled to section 1, "Data".

**START**

This is the modeling notebook. All of the modeling code is in a tested Python package, and this notebook runs it.

The models use 20 features: 9 numeric ones, like vehicle age, mileage, photo count and price differential, and 11 categorical ones, like make, body style, condition, state and the franchise flag. None of the leaky columns from the last notebook are included.

[Scroll to section 2.]

I trained five models. Two are baselines: one always predicts "not aged," and one is a logistic regression that only knows the price position. Then a full logistic regression, a random forest, and a random forest with the price features removed, to see how much the model leans on price.

Each model is scored three ways. A random 80/20 split. A split by dealer, where the test dealers never appear in training. And a split by date, where the model trains on earlier days and is tested on the last two weeks.

[Scroll to the "Finding: models vs baselines" table under section 3.]

Here are the results, in PR-AUC. The random forest wins on every split: 0.42 on the random split, 0.38 on unseen dealers and 0.47 on later dates. Compare that with about 0.09 for the always-"not aged" baseline, and about 0.12 for price alone. So the forest does four to five times better than guessing, and price position on its own tells you very little.

The unseen-dealer number is the one I care about most. The forest only drops about 11 percent when it meets dealers it has never seen, so most of its skill comes from the cars, not from memorizing dealers.

[Scroll up to the confusion matrix table, cell 8, and point at the random_forest dealer row.]

Here's what that looks like in counts, for the forest on unseen dealers. There were 1,062 aged listings in the test set, and it caught 506 of them, about half. About 36 percent of the cars it flags really are aged, which is more than four times the base rate.

[Scroll to section 4, Drivers.]

As for what drives the predictions: the most important features are photo count, vehicle age, the franchise flag and mileage. Newer, low-mileage cars at franchise dealers are the ones that sit.

Those are the results. The dashboard is where all of this comes together for a dealer.

**STOP**

---

## Clip 08: The Tableau dashboard (about 2 minutes 30 seconds)

**Set up:** Tableau Public, page 1, no filters.

**START**

This is the Tableau dashboard. It has five pages, and it reads CSV extracts exported from the warehouse, so anyone can open it without a database connection.

[Page 1, Overview.]

Page one is the overview. At the top are the headline numbers: 66,103 listings, 8.6 percent aged, and a median of 7 days on market. The histogram shows how days on market are spread out, with a line at 30 days, the cutoff for "aged." Below it, you can see aging falls steadily as cars get older and as mileage goes up.

[Set the Vehicle Condition filter to CPO.]

The filters drive every chart on the page. If I set Vehicle Condition to certified pre-owned, the aged share jumps to about 24 percent.

[Clear the filter. Go to page 2, Pricing.]

Page two is pricing. Listings that CarGurus rates as a GREAT_PRICE actually age the most, at 16.5 percent. That sounds backward, and the caption explains it: dealers tend to cut the price on cars that have already been sitting, which pushes them below market. So here, a low price is often a result of aging, not a cause.

[Go to page 3, Geography.]

Page three is geography. The map shows the aged share by state. Kentucky is one of the slowest, at 13 percent.

[Set Census Region to Midwest.]

Setting the region to Midwest filters every chart on the page. The Midwest is the slowest region overall.

[Clear the filter. Go to page 4, Dealers.]

Page four looks at dealers. The slowest dealer has two-thirds of its listings aged. But no single dealer holds more than 9.5 percent of any segment, so none of the patterns on the other pages comes from just one dealer. The daily aged-share line also shows no downward drift over the 71 days.

[Go to page 5, Models.]

And page five shows the model results from the last clip: PR-AUC for each model and split, the confusion matrix on unseen dealers, and the top drivers.

That's the core project. There's one more optional piece I tested.

(If you're skipping clip 09, end with just: "That's the core project.")

**STOP**

---

## Clip 09: Optional text-to-SQL test (about 1 minute)

**Set up:** VS Code, `llm/results/summary.csv` open.

**START**

As an optional extra, I tested whether a small language model could answer plain-English questions about this warehouse by writing SQL. I ran Qwen 2.5 Coder, a 1.5-billion-parameter model, on the course GPU server, with 25 questions. Each query it wrote was run, and its result was compared with a hand-checked answer.

[Point at the two `overall` rows in `summary.csv`: zero_shot and few_shot.]

With just the schema, 52 percent of its queries returned the right answer. When I added three worked examples to the prompt, that rose to 64 percent. The examples helped a lot on multi-join questions, which went from 0 to 80 percent. But they hurt on simple aggregations, which fell from 50 percent to zero, because the model started copying the joins from the examples even when it didn't need them.

[Open `llm/results/predictions.jsonl` and search for `"q20", "condition": "few_shot"`.]

Here's an example of that copying: it took the Northeast filter from one of the examples and added it to a question that never mentioned a region.

**STOP**

---

## Clip 10: Closing (about 45 seconds)

**Set up:** slide deck on the title slide.

**START**

To sum up: I built a star-schema warehouse in MySQL, loaded all 66,103 listings with a tested ETL pipeline, and proved the load complete with a reconciliation report. The OLAP views, the exploratory analysis and the models all tell the same story: newer, low-mileage, certified and franchise-dealer cars are the ones most likely to sit past 30 days, while older, high-mileage cars sell fast. The random forest finds about half of the aged listings, and it holds up on dealers it has never seen.

All of the code, the SQL, the notebooks and the dashboard are on GitHub at github.com/nhaswell-dev/DW-and-DM-Project. Thanks for watching.

**STOP**

---

## After recording

- Tell Claude the clips are in `~/Movies/DWDM_clips`. It joins them into one 1080p MP4 and checks the length and file size.
- Watch the result once at 1.5× speed and check that no password or `.env` content appears.
- If the file is over D2L's upload limit, upload it to YouTube (Unlisted) or OneDrive and submit the link instead.
