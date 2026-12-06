"""The question set, the gold SQL and the NRP runner's logic (with a fake model; no GPU needed)."""

import csv
import json
import sqlite3
from contextlib import closing, contextmanager

import pytest

from etl.db import REPO_ROOT
from llm.run_nrp import build_messages, call_record_run, run_eval
from llm.text2sql_eval import execute

LLM = REPO_ROOT / "llm"
SQLITE = REPO_ROOT / "data" / "cargurus_dw.sqlite"
DIFFICULTIES = {"single_table", "one_join", "multi_join", "aggregation"}


def load(name):
    return [json.loads(l) for l in (LLM / name).read_text(encoding="utf-8").splitlines() if l.strip()]


# ---- question files ----------------------------------------------------------------------------------------

def test_question_files_are_well_formed():
    questions, examples = load("questions.jsonl"), load("examples.jsonl")
    assert 20 <= len(questions) <= 40 and len(examples) == 3
    for item in questions + examples:
        assert set(item) == {"id", "question", "gold_sql", "difficulty", "ordered"}
        assert item["difficulty"] in DIFFICULTIES and isinstance(item["ordered"], bool)
        upper = item["gold_sql"].upper()
        assert item["ordered"] == ("ORDER BY" in upper)
        assert "LIMIT" not in upper or "ORDER BY" in upper
        assert "ROUND(" not in upper and ";" not in item["gold_sql"]
    assert len({i["id"] for i in questions + examples}) == len(questions) + len(examples)
    assert {q["difficulty"] for q in questions} == DIFFICULTIES


def test_examples_never_overlap_test_questions():
    questions, examples = load("questions.jsonl"), load("examples.jsonl")
    assert not {e["question"] for e in examples} & {q["question"] for q in questions}
    assert not {e["gold_sql"] for e in examples} & {q["gold_sql"] for q in questions}


@pytest.mark.skipif(not SQLITE.exists(), reason="run python -m etl.export_sqlite first")
def test_gold_sql_runs_on_the_sqlite_export():
    for item in load("questions.jsonl") + load("examples.jsonl"):
        rows, error = execute(SQLITE, item["gold_sql"])
        assert error is None and rows, item["id"]


@pytest.mark.integration
@pytest.mark.skipif(not SQLITE.exists(), reason="run python -m etl.export_sqlite first")
def test_gold_sql_matches_on_mysql_and_sqlite():
    from etl.db import connect
    from llm.validate_gold import validate

    try:
        conn = connect()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"cargurus_dw not reachable: {exc}")
    with closing(conn):
        report = validate(load("questions.jsonl") + load("examples.jsonl"), conn, SQLITE)
    assert [r["id"] for r in report if not r["ok"]] == []


# ---- prompts and the evaluation loop -----------------------------------------------------------------------

def test_build_messages_zero_and_few_shot():
    examples = [{"question": "Q1?", "gold_sql": "SELECT 1"}, {"question": "Q2?", "gold_sql": "SELECT 2"}]
    zero = build_messages("How many?", "CREATE TABLE t (x INTEGER);")
    assert [m["role"] for m in zero] == ["system", "user"]
    assert "CREATE TABLE t" in zero[0]["content"] and zero[1]["content"] == "Question: How many?"
    few = build_messages("How many?", "CREATE TABLE t (x INTEGER);", examples)
    assert [m["role"] for m in few] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert few[2]["content"] == "```sql\nSELECT 1\n```" and few[-1] == zero[-1]


@pytest.fixture
def tiny_db(tmp_path):
    path = tmp_path / "tiny.sqlite"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE t (k TEXT, v INTEGER)")
        conn.executemany("INSERT INTO t VALUES (?, ?)", [("a", 1), ("b", 2), ("b", 3)])
        conn.commit()
    return path


def test_run_eval_with_a_fake_model(tiny_db, tmp_path):
    questions = [
        {"id": "q1", "question": "count?", "gold_sql": "SELECT COUNT(*) FROM t", "difficulty": "single_table",
         "ordered": False},
        {"id": "q2", "question": "sum by k?", "gold_sql": "SELECT k, SUM(v) FROM t GROUP BY k",
         "difficulty": "aggregation", "ordered": False},
        {"id": "q3", "question": "top k?", "gold_sql": "SELECT k FROM t GROUP BY k ORDER BY SUM(v) DESC",
         "difficulty": "aggregation", "ordered": True},
    ]
    examples = [{"id": "ex1", "question": "max v?", "gold_sql": "SELECT MAX(v) FROM t"}]
    replies = {
        "count?": "```sql\nSELECT COUNT(*) FROM t;\n```",                 # right
        "sum by k?": "SELECT k, SUM(v) FROM t GROUP BY k ORDER BY k DESC", # right (order ignored)
        "top k?": "```sql\nSELECT k FROM nope\n```",                       # error
    }
    seen = []

    def fake_generate(messages):
        seen.append(len(messages))
        return replies[messages[-1]["content"].removeprefix("Question: ")]

    out = tmp_path / "results"
    metrics = run_eval(questions, examples, "CREATE TABLE t (k TEXT, v INTEGER);", tiny_db, fake_generate,
                       ("zero_shot", "few_shot"), out)
    assert seen == [2, 2, 2, 4, 4, 4]
    for condition in ("zero_shot", "few_shot"):
        assert metrics[condition]["execution_accuracy"] == pytest.approx(2 / 3)
        assert metrics[condition]["valid_sql_rate"] == pytest.approx(2 / 3)
    predictions = [json.loads(l) for l in (out / "predictions.jsonl").read_text().splitlines()]
    assert len(predictions) == 6
    assert {"id", "condition", "raw_output", "sql", "matched", "error"} <= set(predictions[0])
    assert predictions[0]["sql"] == "SELECT COUNT(*) FROM t" and predictions[0]["matched"] is True
    assert predictions[2]["error"] and predictions[2]["matched"] is False
    with (out / "summary.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert {(r["condition"], r["difficulty"]) for r in rows} == {
        (c, d) for c in ("zero_shot", "few_shot") for d in ("overall", "single_table", "aggregation")}
    overall = next(r for r in rows if r["condition"] == "zero_shot" and r["difficulty"] == "overall")
    assert overall["n"] == "3" and overall["execution_accuracy"] == "0.6667"


# ---- record_run wrapper ------------------------------------------------------------------------------------

def make_evaluate(calls):
    def evaluate():
        calls.append("evaluate")
        return {"zero_shot": {"execution_accuracy": 0.5}}
    return evaluate


def test_record_run_as_context_manager():
    calls = []

    @contextmanager
    def record_run(name, config=None):
        calls.append(("enter", name, config["model"]))
        yield
        calls.append("exit")

    metrics = call_record_run(record_run, make_evaluate(calls), {"model": "m"}, "auto")
    assert calls == [("enter", "text2sql_qwen2.5-coder-1.5b", "m"), "evaluate", "exit"]
    assert metrics["zero_shot"]["execution_accuracy"] == 0.5


def test_record_run_called_after_with_metrics():
    calls = []

    def record_run(run_name, config, metrics):
        calls.append(("record", metrics["zero_shot"]["execution_accuracy"]))

    call_record_run(record_run, make_evaluate(calls), {"model": "m"}, "auto")
    assert calls == ["evaluate", ("record", 0.5)]


def test_record_run_that_calls_our_function():
    calls = []

    def record_run(name, fn):
        calls.append("start")
        return fn()

    assert call_record_run(record_run, make_evaluate(calls), {}, "auto") is not None
    assert calls == ["start", "evaluate"]


def test_record_run_as_decorator_factory():
    calls = []

    def record_run(name):
        def deco(fn):
            def wrapper():
                calls.append("wrapped")
                return fn()
            return wrapper
        return deco

    call_record_run(record_run, make_evaluate(calls), {}, "auto")
    assert calls == ["wrapped", "evaluate"]


def test_record_run_unknown_signature_or_failure_still_evaluates_once():
    for record_run in (lambda gpu_hours: None, lambda name: 1 / 0, None):
        calls = []
        assert call_record_run(record_run, make_evaluate(calls), {}, "auto") is not None
        assert calls == ["evaluate"]


def test_record_run_off_and_evaluation_errors_propagate():
    calls = []
    call_record_run(lambda name: 1 / 0, make_evaluate(calls), {}, "off")
    assert calls == ["evaluate"]

    @contextmanager
    def record_run(name):
        yield

    def broken():
        raise RuntimeError("CUDA out of memory")

    with pytest.raises(RuntimeError, match="CUDA"):
        call_record_run(record_run, broken, {}, "auto")


# ---- NRP environment workaround ----------------------------------------------------------------------------

def test_hide_unused_torch_extras_marks_audio_and_vision_missing():
    from llm.run_nrp import hide_unused_torch_extras
    modules = {}
    assert hide_unused_torch_extras(modules) == ["torchaudio", "torchvision"]
    assert modules == {"torchaudio": None, "torchvision": None}


def test_hide_unused_torch_extras_leaves_already_imported_modules():
    from llm.run_nrp import hide_unused_torch_extras
    real = object()
    modules = {"torchvision": real}
    assert hide_unused_torch_extras(modules) == ["torchaudio"]
    assert modules["torchvision"] is real
