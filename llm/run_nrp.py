"""Text-to-SQL evaluation on the NRP JupyterHub GPU server (KSU CS 7050 project, optional LLM component).

Runs every question in questions.jsonl through Qwen/Qwen2.5-Coder-1.5B-Instruct (fp16, greedy decoding)
under two prompt conditions, executes the generated SQL on cargurus_dw.sqlite, and scores it against the
gold SQL by execution accuracy:

    zero_shot   system prompt with the schema (schema.sql), then the question
    few_shot    the same, plus the 3 question/SQL pairs in examples.jsonl as earlier chat turns

Put these files in one folder (for example ~/project/text2sql/) and run `python run_nrp.py`:
    run_nrp.py  text2sql_eval.py  cargurus_dw.sqlite  schema.sql  questions.jsonl  examples.jsonl
Outputs go to ./results/: predictions.jsonl, summary.csv, run_info.json.

Options: --limit 3 (smoke test), --conditions zero_shot, --model <id or path>, --no-record-run.
Requires Python 3.11+, torch with CUDA, transformers. Logic tested locally with a fake model; the full run
was done on the NRP server (NVIDIA TITAN Xp, 12 GB) on 2026-12-06.

NOTE (2026-12-06): the course's ~/project/common.py turned out to have no record_run (it holds load_splits,
build_messages, score and report), so the script runs unwrapped and records the run in run_info.json. The
record_run handling below is kept in case a later copy of common.py adds it.

=====================================================================================================
record_run ASSUMPTION  (edit RECORD_RUN_MODE or call_record_run() below if it does not fit)
-----------------------------------------------------------------------------------------------------
The course requires every NRP run to be wrapped in record_run(...) from ~/project/common.py. Its exact
signature was NOT known when this file was written. The script imports it with
`from common import record_run` (it adds ~/project to sys.path first), prints its signature and docstring,
and then calls it according to RECORD_RUN_MODE:

  "auto"       (default) look at the parameter names and pick one of the modes below:
                 a parameter named fn/func/function/target/callable -> "function"
                 a parameter named metrics/results/summary/scores   -> "after"
                 otherwise                                         -> "context"
  "context"    with record_run(<args>) as run:  evaluate()
               (if the call returns a decorator instead of a context manager, it is used as one)
  "function"   record_run(<args incl. evaluate>)       record_run calls our evaluate() itself
  "after"      evaluate(); then record_run(<args incl. metrics>)
  "off"        do not call record_run

<args> are filled by parameter NAME: name/run_name/experiment/... -> RUN_NAME, config/params/... -> CONFIG,
metrics/results/... -> the score dict, model/model_name -> model id, fn/func/... -> evaluate.
If record_run is missing, raises, or has a required parameter we cannot fill, the evaluation still runs
(unwrapped) and writes its results, and a WARNING is printed. To see the real signature first:
    python -c "import sys; sys.path.insert(0, '$HOME/project'); import common, inspect; \
print(inspect.signature(common.record_run)); print(common.record_run.__doc__)"
=====================================================================================================
"""

from __future__ import annotations

import argparse
import csv
import inspect
import json
import os
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from text2sql_eval import execute, extract_sql, results_match, score  # noqa: E402

RECORD_RUN_MODE = "auto"          # "auto" | "context" | "function" | "after" | "off"
RUN_NAME = "text2sql_qwen2.5-coder-1.5b"
MODEL_ID = "Qwen/Qwen2.5-Coder-1.5B-Instruct"
MAX_NEW_TOKENS = 256
CONDITIONS = ("zero_shot", "few_shot")
COMMON_DIRS = (Path.home() / "project", HERE.parent, HERE)   # where common.py may live

SYSTEM_PROMPT = (
    "You are an expert data analyst who writes SQLite queries. Answer each question with exactly one "
    "SQLite SELECT statement for the database below, inside a ```sql code block, with no explanation.\n\n"
    "Database schema:\n{schema}"
)


# ---- inputs ------------------------------------------------------------------------------------------------

def find_file(name: str, explicit: str | None = None) -> Path:
    """explicit path, else the script folder, else the repo layout (llm/ or data/ next to it)."""
    candidates = [Path(explicit)] if explicit else [HERE / name, HERE.parent / "data" / name, HERE.parent / name]
    for path in candidates:
        if path.exists():
            return path
    raise SystemExit(f"Cannot find {name}; looked in: {', '.join(str(p) for p in candidates)}")


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---- prompts -----------------------------------------------------------------------------------------------

def build_messages(question: str, schema: str, examples: list[dict] | None = None) -> list[dict]:
    """Chat messages: system prompt with the schema, optional few-shot turns, then the question."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT.format(schema=schema.strip())}]
    for ex in examples or []:
        messages.append({"role": "user", "content": f"Question: {ex['question']}"})
        messages.append({"role": "assistant", "content": f"```sql\n{ex['gold_sql']}\n```"})
    messages.append({"role": "user", "content": f"Question: {question}"})
    return messages


# ---- model -------------------------------------------------------------------------------------------------

def hide_unused_torch_extras(modules: dict | None = None) -> list[str]:
    """Mark torchaudio and torchvision as missing unless they are already imported.

    On the NRP server a user-installed torch 2.14 sits in front of the server's older torchaudio and
    torchvision builds, and transformers crashes importing them (undefined symbol in libtorchaudio.so).
    No 2.14 torchaudio exists, and a text-only model needs neither package. A None entry in sys.modules
    makes importlib.util.find_spec() report the package as absent, so transformers skips it.
    """
    modules = sys.modules if modules is None else modules
    hidden = []
    for name in ("torchaudio", "torchvision"):
        if name not in modules:
            modules[name] = None
            hidden.append(name)
    return hidden


def load_generator(model_id: str, max_new_tokens: int):
    """Load the model in fp16 on CUDA; return generate(messages) -> reply text (greedy decoding)."""
    hide_unused_torch_extras()
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, GenerationConfig

    if not torch.cuda.is_available():
        raise SystemExit("No CUDA GPU is visible. Start the JupyterHub server with the 1x GPU option.")
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    try:
        model = AutoModelForCausalLM.from_pretrained(model_id, dtype=torch.float16)
    except TypeError:   # older transformers
        model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=torch.float16)
    model.to("cuda").eval()
    eos = model.generation_config.eos_token_id or tokenizer.eos_token_id
    pad = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else (eos[0] if isinstance(eos, list) else eos)
    # A fresh GenerationConfig: pure greedy, without the model's default temperature/top_p/repetition_penalty.
    gen_config = GenerationConfig(do_sample=False, max_new_tokens=max_new_tokens, eos_token_id=eos,
                                  pad_token_id=pad)

    def generate(messages: list[dict]) -> str:
        text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(text, return_tensors="pt").to(model.device)
        with torch.inference_mode():
            output = model.generate(**inputs, generation_config=gen_config)
        return tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)

    info = {"model": model_id, "dtype": "float16", "torch": torch.__version__,
            "gpu": torch.cuda.get_device_name(0), "max_new_tokens": max_new_tokens}
    try:
        import transformers
        info["transformers"] = transformers.__version__
    except Exception:  # noqa: BLE001
        pass
    return generate, info


# ---- evaluation --------------------------------------------------------------------------------------------

def run_eval(questions: list[dict], examples: list[dict], schema: str, db_path: Path, generate,
             conditions=CONDITIONS, out_dir: Path = HERE / "results") -> dict:
    """Generate, execute and score every question under every condition; write the result files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    gold = {}
    for q in questions:
        rows, error = execute(db_path, q["gold_sql"])
        if error:
            print(f"WARNING: gold SQL for {q['id']} fails on this database: {error}")
        gold[q["id"]] = rows
    records = []
    total = len(questions) * len(conditions)
    start = time.time()
    with (out_dir / "predictions.jsonl").open("w", encoding="utf-8") as handle:
        for condition in conditions:
            shots = examples if condition == "few_shot" else None
            for q in questions:
                t0 = time.time()
                raw = generate(build_messages(q["question"], schema, shots))
                sql = extract_sql(raw)
                rows, error = execute(db_path, sql)
                matched = error is None and results_match(rows, gold[q["id"]], ordered=q.get("ordered", False))
                record = {"id": q["id"], "condition": condition, "difficulty": q["difficulty"],
                          "question": q["question"], "raw_output": raw, "sql": sql, "matched": matched,
                          "error": error, "gold_sql": q["gold_sql"], "seconds": round(time.time() - t0, 2)}
                records.append(record)
                handle.write(json.dumps(record) + "\n")
                handle.flush()
                print(f"[{len(records):>3}/{total}] {condition:<9} {q['id']} "
                      f"{'MATCH' if matched else ('ERROR' if error else 'wrong')}  {record['seconds']}s", flush=True)
    metrics = {c: score([r for r in records if r["condition"] == c]) for c in conditions}
    write_summary(metrics, out_dir / "summary.csv")
    print(f"done in {time.time() - start:.0f}s")
    return metrics


def write_summary(metrics: dict, path: Path) -> Path:
    """summary.csv: one row per condition x difficulty (plus 'overall')."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["condition", "difficulty", "n", "execution_accuracy", "valid_sql_rate"])
        for condition, s in metrics.items():
            writer.writerow([condition, "overall", s["n"], f"{s['execution_accuracy']:.4f}",
                             f"{s['valid_sql_rate']:.4f}"])
            for difficulty, d in s["by_difficulty"].items():
                writer.writerow([condition, difficulty, d["n"], f"{d['execution_accuracy']:.4f}",
                                 f"{d['valid_sql_rate']:.4f}"])
    return path


# ---- record_run wrapper ------------------------------------------------------------------------------------

NAME_KEYS = {"name", "run_name", "run", "experiment", "experiment_name", "exp", "exp_name", "tag", "label",
             "title", "run_id", "task"}
CONFIG_KEYS = {"config", "cfg", "params", "hparams", "hyperparams", "args", "settings", "meta", "metadata"}
METRIC_KEYS = {"metrics", "results", "result", "summary", "scores", "score", "outputs"}
FN_KEYS = {"fn", "func", "function", "target", "callable", "main", "train_fn", "run_fn", "f"}
MODEL_KEYS = {"model", "model_name", "model_id"}


def import_record_run():
    for directory in COMMON_DIRS:
        if directory.is_dir() and str(directory) not in sys.path:
            sys.path.append(str(directory))
    try:
        from common import record_run  # type: ignore
        return record_run
    except Exception as exc:  # noqa: BLE001
        print(f"note: no record_run in common.py ({type(exc).__name__}: {exc}). Running without it; "
              "the run is recorded in results/run_info.json.")
        return None


def _fill_args(sig, config: dict, metrics, evaluate):
    """Keyword arguments for record_run by parameter name; None if a required one cannot be filled."""
    kwargs = {}
    for p in sig.parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        n = p.name.lower()
        if n in NAME_KEYS:
            kwargs[p.name] = RUN_NAME
        elif n in CONFIG_KEYS:
            kwargs[p.name] = config
        elif n in METRIC_KEYS and metrics is not None:
            kwargs[p.name] = metrics
        elif n in FN_KEYS:
            kwargs[p.name] = evaluate
        elif n in MODEL_KEYS:
            kwargs[p.name] = config.get("model", MODEL_ID)
        elif p.default is p.empty:
            print(f"WARNING: record_run needs parameter '{p.name}', which this script cannot fill.")
            return None
    return kwargs


def _log_to_run(run, metrics) -> None:
    """Best effort: hand the metrics to the object a record_run context yields."""
    for method in ("log_metrics", "log", "record", "update", "set_metrics"):
        if run is not None and callable(getattr(run, method, None)):
            try:
                getattr(run, method)(metrics)
                print(f"record_run: metrics passed to run.{method}()")
                return
            except Exception:  # noqa: BLE001
                continue


def call_record_run(record_run, evaluate, config: dict, mode: str = RECORD_RUN_MODE):
    """Run evaluate() wrapped in record_run as RECORD_RUN_MODE says; evaluate always runs exactly once."""
    state = {"metrics": None, "ran": False, "error": None}

    def tracked(*_args, **_kwargs):                 # ignores anything record_run passes in
        state["ran"] = True
        try:
            state["metrics"] = evaluate()
        except BaseException as exc:
            state["error"] = exc
            raise
        return state["metrics"]

    def unwrapped(reason: str):
        print(f"WARNING: {reason} Running WITHOUT record_run. Edit RECORD_RUN_MODE / call_record_run() "
              "at the top of run_nrp.py to match common.record_run.")
        return state["metrics"] if state["ran"] else tracked()

    if record_run is None or mode == "off":
        return tracked()
    try:
        sig = inspect.signature(record_run)
    except (TypeError, ValueError):
        sig = None
    print(f"record_run signature: {sig}")
    doc = (inspect.getdoc(record_run) or "").strip()
    if doc:
        print("record_run doc: " + doc.splitlines()[0])
    if sig is None:
        return unwrapped("could not read record_run's signature.")
    names = {n.lower() for n in sig.parameters}
    if mode == "auto":
        mode = "function" if names & FN_KEYS else "after" if names & METRIC_KEYS else "context"
    print(f"record_run mode: {mode}")
    try:
        if mode == "function":
            kwargs = _fill_args(sig, config, None, tracked)
            if kwargs is None:
                return unwrapped("record_run arguments could not be filled.")
            result = record_run(**kwargs)
            return state["metrics"] if state["ran"] else unwrapped(f"record_run returned {result!r} "
                                                                   "without calling evaluate().")
        if mode == "after":
            metrics = tracked()
            kwargs = _fill_args(sig, config, metrics, tracked)
            if kwargs is None:
                return unwrapped("record_run arguments could not be filled.")
            record_run(**kwargs)
            return metrics
        # context
        kwargs = _fill_args(sig, config, None, tracked)
        if kwargs is None:
            return unwrapped("record_run arguments could not be filled.")
        handle = record_run(**kwargs)
        if hasattr(handle, "__enter__") and hasattr(handle, "__exit__"):
            with handle as run:
                metrics = tracked()
                _log_to_run(run, metrics)
            return metrics
        if callable(handle):                        # record_run(...) returned a decorator
            handle(tracked)()
            return state["metrics"] if state["ran"] else tracked()
        return unwrapped(f"record_run(...) returned {type(handle).__name__}, not a context manager; "
                         "it was called once before the run.")
    except Exception as exc:  # noqa: BLE001 - never lose the evaluation because of the logger
        if state["error"] is not None:              # the evaluation itself failed: do not hide it
            raise
        return unwrapped(f"record_run raised {type(exc).__name__}: {exc}.")


# ---- main --------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Text-to-SQL evaluation on NRP (Qwen2.5-Coder, fp16, greedy).")
    parser.add_argument("--model", default=MODEL_ID)
    parser.add_argument("--db", default=None, help="SQLite file (default: ./cargurus_dw.sqlite)")
    parser.add_argument("--schema", default=None)
    parser.add_argument("--questions", default=None)
    parser.add_argument("--examples", default=None)
    parser.add_argument("--out", default=str(HERE / "results"))
    parser.add_argument("--conditions", nargs="+", default=list(CONDITIONS), choices=list(CONDITIONS))
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions (smoke test)")
    parser.add_argument("--max-new-tokens", type=int, default=MAX_NEW_TOKENS)
    parser.add_argument("--no-record-run", action="store_true")
    args = parser.parse_args(argv)

    db = find_file("cargurus_dw.sqlite", args.db)
    schema = find_file("schema.sql", args.schema).read_text(encoding="utf-8")
    questions = load_jsonl(find_file("questions.jsonl", args.questions))[: args.limit]
    examples = load_jsonl(find_file("examples.jsonl", args.examples))
    overlap = {e["question"] for e in examples} & {q["question"] for q in questions}
    if overlap:
        raise SystemExit(f"few-shot examples overlap the test questions: {overlap}")
    out_dir = Path(args.out)
    print(f"{len(questions)} questions x {len(args.conditions)} conditions, db={db}, out={out_dir}")

    config = {"model": args.model, "conditions": args.conditions, "n_questions": len(questions),
              "decoding": "greedy", "max_new_tokens": args.max_new_tokens, "dtype": "float16",
              "n_few_shot_examples": len(examples)}
    record_run = None if args.no_record_run else import_record_run()

    def evaluate():
        generate, info = load_generator(args.model, args.max_new_tokens)
        started = time.time()
        metrics = run_eval(questions, examples, schema, db, generate, args.conditions, out_dir)
        info.update({"python": platform.python_version(), "host": platform.node(),
                     "seconds": round(time.time() - started, 1), "config": config, "metrics": metrics,
                     "record_run": "off" if record_run is None else RECORD_RUN_MODE,
                     "finished_at": time.strftime("%Y-%m-%d %H:%M:%S %Z")})
        (out_dir / "run_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        return metrics

    metrics = call_record_run(record_run, evaluate, config, "off" if args.no_record_run else RECORD_RUN_MODE)
    for condition, s in (metrics or {}).items():
        print(f"{condition}: execution accuracy {s['execution_accuracy']:.1%}, "
              f"valid SQL {s['valid_sql_rate']:.1%} (n={s['n']})")
    print(f"results in {out_dir}: predictions.jsonl, summary.csv, run_info.json")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    raise SystemExit(main())
