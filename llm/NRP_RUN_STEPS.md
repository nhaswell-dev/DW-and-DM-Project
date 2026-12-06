# Running the text-to-SQL evaluation on NRP

This runs 25 questions under 2 prompt conditions (zero-shot and few-shot) through
`Qwen/Qwen2.5-Coder-1.5B-Instruct` on one V100 GPU. It should take about 5 to 10 minutes, and
under 20. You need the 6 files listed in step 1 and a browser.

## Before you start (on the Mac)

1. Check that these 6 files exist in the repo (`~/Documents/GitHub/DW-and-DM-Project`):
   - `data/cargurus_dw.sqlite` (about 20 MB). If it's missing, run
     `.venv/bin/python -m etl.export_sqlite --out data/cargurus_dw.sqlite`.
   - `llm/schema.sql`
   - `llm/questions.jsonl`
   - `llm/examples.jsonl`
   - `llm/text2sql_eval.py`
   - `llm/run_nrp.py`

## Log in and start a GPU server

2. Open <https://cs7050-ksu.nrp-nautilus.io> in your browser.
3. Click **Sign in with CILogon**. Pick **Kennesaw State University** as the identity provider,
   click **Log On**, and complete the KSU sign-in (with Duo, if it asks).
4. On the **Server Options** page, choose the **1x GPU** option, then click **Start**. Wait for
   JupyterLab to open. This can take a few minutes while a GPU is assigned.
   - If a server is already running without a GPU, go to **File → Hub Control Panel →
     Stop My Server**, then **Start My Server** and choose **1x GPU**.

## Upload the files

5. In the file browser on the left, double-click the **project** folder. If it doesn't exist,
   click the **New Folder** icon (a folder with a +), name it `project`, then open it.
6. Inside `project`, click **New Folder** again, name it `text2sql`, then double-click it to open
   it. The path above the file list should read `/project/text2sql/`.
7. Click the **Upload** icon (an arrow pointing up) above the file list. In the Finder dialog,
   press **Cmd+Shift+G**, paste `~/Documents/GitHub/DW-and-DM-Project/llm`, and press Return.
   Select `schema.sql`, `questions.jsonl`, `examples.jsonl`, `text2sql_eval.py` and `run_nrp.py`
   (Cmd-click each one), then click **Upload**.
8. Click **Upload** again. Press **Cmd+Shift+G**, paste
   `~/Documents/GitHub/DW-and-DM-Project/data`, select `cargurus_dw.sqlite`, then click
   **Upload**. Wait until its progress bar at the bottom finishes.
9. Check that all 6 files are now listed in `project/text2sql/`.

## Open a terminal and check the GPU

10. Click **File → New → Terminal**.
11. Run:

    ```bash
    cd ~/project/text2sql
    ls -la
    nvidia-smi
    ```

    `ls` should list the 6 files. `nvidia-smi` should show one **Tesla V100** with almost all of
    its 32 GB free.

## Check how `record_run` is called (required by the course)

The course requires every NRP run to be wrapped in `record_run(...)` from `~/project/common.py`.
Its exact signature wasn't known when `run_nrp.py` was written, so the script guesses from the
parameter names. Check the guess before the real run.

12. Run:

    ```bash
    grep -n "def record_run" -A 25 ~/project/common.py
    ```

13. Read what it prints and pick the matching mode:
    - It's used as `with record_run(...):`, or it's decorated with `@contextmanager` and uses
      `yield`: mode `"context"`.
    - It takes a function argument (`fn`, `func`, `target`, ...) and calls it: mode `"function"`.
    - It takes results or metrics and only logs them: mode `"after"`.
    - With mode `"auto"` (the default), the script picks one of these from the parameter names.
14. If you need a different mode, open `run_nrp.py` (double-click it in the file browser), find
    the line `RECORD_RUN_MODE = "auto"`, change it, and save with **Cmd+S**. If a required
    parameter has a name the script can't fill, edit `call_record_run()` in the same file. The
    comment block at the top of the file explains each mode.
15. If `common.py` isn't in `~/project`, the script prints
    `WARNING: could not import record_run` and runs without it. Copy `common.py` into
    `~/project` (or into `~/project/text2sql`) and run again.

## Run

16. Optional smoke test with 2 questions, to check that the model loads (about 1 minute):

    ```bash
    python run_nrp.py --limit 2 --conditions zero_shot --out results_smoke
    ```

17. The full run:

    ```bash
    python run_nrp.py 2>&1 | tee run.log
    ```

    Keep the browser tab open until it finishes. If you need to close the laptop, use
    `nohup python run_nrp.py > run.log 2>&1 &` instead, then check progress with
    `tail -f run.log`.

### What success looks like

- First you see `25 questions x 2 conditions`, the `record_run signature: ...` line, and
  `record_run mode: ...`.
- Then 50 progress lines such as `[ 17/50] zero_shot q17 MATCH  2.3s`. `wrong` and `ERROR` lines
  are normal. They are model mistakes, which the evaluation measures.
- At the end you see `done in ...s`, then one accuracy line per condition, for example
  `few_shot: execution accuracy 52.0%, valid SQL 96.0% (n=25)`.
- `~/project/text2sql/results/` contains:
  - `predictions.jsonl` (50 lines)
  - `summary.csv` (a header plus 10 rows: 2 conditions × overall and 4 difficulty levels)
  - `run_info.json` (model, GPU, versions, time taken and metrics)

## Download the results

18. In the file browser, open `project/text2sql/results/`. Right-click each file
    (`predictions.jsonl`, `summary.csv`, `run_info.json`) and choose **Download**. Also download
    `project/text2sql/run.log`.
    - To download a single file instead, first run
      `cd ~/project/text2sql && python -m zipfile -c results.zip results run.log`, then
      right-click `results.zip` and choose **Download**.
19. On the Mac, move the files into `~/Documents/GitHub/DW-and-DM-Project/llm/results/` (create
    that folder if it doesn't exist). If you downloaded the zip, unzip it there.
20. Stop the GPU server so it's free for others: **File → Hub Control Panel → Stop My Server**.

## If something goes wrong

- **`No CUDA GPU is visible`:** the server was started without a GPU. Repeat step 4 and choose
  **1x GPU**.
- **CUDA out of memory** (unlikely: the 1.5B model in fp16 uses about 4 GB of the 32 GB):
  1. Run `nvidia-smi` and look for other processes.
  2. Close other notebooks: on the **Running Terminals and Kernels** tab (the square icon on the
     left), click **Shut Down All** next to Kernels.
  3. Run again.
  4. If it still fails, add `--max-new-tokens 128`.
- **The model download hangs or fails:** the model should already be cached on the server.
  Run `export HF_HUB_OFFLINE=1`, then run the script again. If the cache is in a non-default
  folder, the course notes give its location. Set `export HF_HOME=<that folder>`, or pass
  `--model /path/to/the/model/folder`.
- **`Cannot find cargurus_dw.sqlite`:** you aren't in the folder that holds the files. Run
  `cd ~/project/text2sql`, or pass `--db /path/to/cargurus_dw.sqlite`.
- **A `bf16` error:** the script uses fp16 only, which the V100 supports, so this shouldn't
  happen. Check that you're running this `run_nrp.py` and not a course script.
- **A `record_run` warning:** the evaluation still runs and writes its results. Fix the mode as
  described in steps 12 to 14, then run again so the run is recorded.
