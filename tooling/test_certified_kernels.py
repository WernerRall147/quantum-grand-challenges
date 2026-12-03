"""docs/estimates/certified-kernels.json must say only what the files it names and a re-run show.

The record holds the certified counts of the kernels the optimisation loop planned in #298 works on.
It must match its schema, and certified-kernels.md must be what it renders to. tooling/kernel_opt/
record.py's `check` finds what is wrong without a simulator: a record its schema rejects, a source or
reference whose hash is not the one certified, a published baseline without its attribution, a G_TQ
that is not the ratio of recorded counts, an entry without a passed held-out attempt of its own in
the attempts log, or with more than one unless each was an exhaustive check that passed, counts or
provenance that are not the latest attempt's, and a claim the record cannot support. Each of those
is watched failing here, on a copy of the record changed the way the check guards against, and so is
the rule that the attempts log only grows. Then every entry runs through the evaluator again: every
input at each width it is checked at, and inputs drawn from a fresh seed at the scoring width, whose
counts and gates must equal the record's. QGC_RECHECK_EXHAUSTIVE=1 tests every input at the scoring
width too, which takes about two minutes.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tooling.kernel_opt import record  # noqa: E402
from tooling.kernel_opt.task import Task  # noqa: E402

RECORD = json.loads(record.RESULTS.read_text(encoding="utf-8"))
ATTEMPTS = record.read_attempts()
LADDER, OURS = "clean-ancilla-ladder", "problem-18-increment-site"
TASK_REFERENCE = REPO_ROOT / "tooling" / "kernel_opt" / "tasks" / "controlled_increment" / "reference.py"


def entry(document: dict, entry_id: str) -> dict:
    return next(e for task in document["tasks"] for e in task["entries"] if e["id"] == entry_id)


def at(document: dict, entry_id: str, width: int) -> dict:
    return next(result for result in entry(document, entry_id)["results"] if result["width"] == width)


def test_the_record_matches_its_schema():
    schema = json.loads(record.SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft7Validator.check_schema(schema)
    jsonschema.Draft7Validator(schema).validate(RECORD)


def test_the_markdown_is_what_the_record_renders_to():
    assert record.MARKDOWN.read_text(encoding="utf-8") == record.render_markdown(RECORD), (
        "docs/estimates/certified-kernels.md is not what its JSON renders to. Run "
        "`python -m tooling.kernel_opt.record render`.")


def test_the_record_passes_every_check():
    assert {task["id"] for task in RECORD["tasks"]} == {"controlled-increment"}
    assert {e["id"] for task in RECORD["tasks"] for e in task["entries"]} >= {LADDER, OURS}
    assert record.check(RECORD, ATTEMPTS) == []


def _toffoli_plus_one(document, attempts):
    # Changed consistently, T x Q and the comparison too, so only the attempts log can tell.
    result = at(document, LADDER, 16)
    result["toffoli"] += 1
    result["tq"] = result["toffoli"] * result["qubits"]
    comparison = document["tasks"][0]["comparisons"][0]
    comparison["entry_tq"] = result["tq"]
    comparison["g_tq"] = round(comparison["against_tq"] / result["tq"], 6)


def _changed_source(document, attempts):
    entry(document, LADDER)["sources"][1]["sha256"] = "0" * 64


def _removed_attribution(document, attempts):
    entry(document, LADDER)["attribution"] = None


def _certified_after_a_failed_attempt(document, attempts):
    candidate = at(document, LADDER, 16)["candidate"]
    first = next(i for i, a in enumerate(attempts) if a["candidate"] == candidate)
    failed = [dict(attempts[first]), {**attempts[first + 1], "accepted": False, "reason": "FAILED on 1 of 131072"}]
    attempts[first:first] = failed


def _mistyped_g_tq(document, attempts):
    document["tasks"][0]["comparisons"][0]["g_tq"] = 7.3


def _claim_word(document, attempts):
    entry(document, LADDER)["label"] += ", a quantum advantage"


def _sampled_called_exhaustive(document, attempts):
    at(document, LADDER, 16)["correctness"]["k"] = 7000


def _width_left_out(document, attempts):
    entry(document, LADDER)["results"].pop()


def _reference_changed(document, attempts):
    # The record and its attempts agree with each other, and not with reference.py as it is now.
    entry(document, LADDER)["checked_with"]["reference_sha256"] = "1" * 64
    ours = {result["candidate"] for result in entry(document, LADDER)["results"]}
    for attempt in attempts:
        if attempt["candidate"] in ours and attempt["event"] == "attempt":
            attempt["reference_sha256"] = "1" * 64


def _evaluator_hash_zeroed(document, attempts):
    entry(document, LADDER)["checked_with"]["evaluator_sha256"] = "0" * 64


def _one_attempt_two_entries(document, attempts):
    again = copy.deepcopy(entry(document, LADDER))
    again.update(id="ladder-again", role="candidate", label="The published baseline, recorded again", attribution=None)
    document["tasks"][0]["entries"].append(again)


def _attribution_as_text(document, attempts):
    entry(document, LADDER)["attribution"] = "Khattar and Gidney"


def _repeated_after_a_sampled_attempt(document, attempts):
    # The log holds two attempts per baseline candidate, both exhaustive and passed. Had the first
    # been sampled, the second would be a second draw.
    candidate = at(document, LADDER, 16)["candidate"]
    first = next(a for a in attempts if a["candidate"] == candidate and a["event"] == "attempt")
    first["method"] = "sampled"


@pytest.mark.parametrize("tamper, expected", [
    pytest.param(_toffoli_plus_one, "not the held-out attempt's T = 30", id="toffoli-plus-one"),
    pytest.param(_changed_source, "is not the file's", id="changed-source"),
    pytest.param(_removed_attribution, "attribution: None is not of type 'object'", id="removed-attribution"),
    pytest.param(_certified_after_a_failed_attempt, "not one attempt and its result", id="after-a-failed-attempt"),
    pytest.param(_mistyped_g_tq, "G_TQ 7.3 is not 6975 / 960 = 7.265625", id="mistyped-g-tq"),
    pytest.param(_claim_word, "the record says 'advantage'", id="claim-word"),
    pytest.param(_sampled_called_exhaustive, "an exhaustive check tests all 131072 inputs", id="sampled-called-exhaustive"),
    pytest.param(_width_left_out, "not at every width of the task", id="width-left-out"),
    pytest.param(_reference_changed, "reference.py has changed since this entry was certified", id="reference-changed"),
    pytest.param(_evaluator_hash_zeroed, "checked_with evaluator_sha256 is not the one the held-out attempt logged",
                 id="evaluator-hash-zeroed"),
    pytest.param(_one_attempt_two_entries, "rest on the same held-out attempt", id="one-attempt-two-entries"),
    pytest.param(_attribution_as_text, "schema: tasks/0/entries/1/attribution", id="attribution-as-text"),
    pytest.param(_repeated_after_a_sampled_attempt, "only an exhaustive check that passed may be repeated",
                 id="repeated-after-a-sampled-attempt"),
])
def test_each_check_fails_on_what_it_guards_against(tamper, expected):
    document, attempts = copy.deepcopy(RECORD), copy.deepcopy(ATTEMPTS)
    tamper(document, attempts)
    found = record.check(document, attempts)
    assert any(expected in problem for problem in found), found


def test_every_entry_holds_when_run_again():
    problems, ran = record.recheck(RECORD, exhaustive=os.environ.get("QGC_RECHECK_EXHAUSTIVE") == "1")
    assert not problems, "\n".join(problems)
    results = [result for task in RECORD["tasks"] for e in task["entries"] for result in e["results"]]
    assert len(ran) == len(results)
    # The scoring width is checked on inputs drawn from a fresh seed each time, so each run is new evidence.
    if os.environ.get("QGC_RECHECK_EXHAUSTIVE") != "1":
        assert all(", seed " in line for line in ran if "at n = 16" in line), ran


def test_a_recheck_finds_counts_the_trace_no_longer_gives():
    """The recheck compares with the record, so a record that claims too few Toffolis fails it."""
    document = copy.deepcopy(RECORD)
    task = document["tasks"][0]
    task["entries"] = [entry(document, LADDER)]
    task["entries"][0]["results"] = [r for r in task["entries"][0]["results"] if r["width"] == 3]
    task["entries"][0]["results"][0]["toffoli"] -= 1
    problems, _ = record.recheck(document)
    assert len(problems) == 1 and "the trace now gives T = 4" in problems[0], problems


def test_the_attempts_log_only_grows():
    """A removed or rewritten attempt could free a barred candidate. CI compares the log with the
    branch a pull request merges into."""
    base = "".join(json.dumps({"event": "attempt", "n": n}) + "\n" for n in range(3))
    assert record.log_problems("", base) == [] and record.log_problems(base, base + '{"event": "result"}\n') == []
    assert "line 2 of the attempts log was rewritten" in record.log_problems(base, base.replace('"n": 1', '"n": 9'))[0]
    assert "lost 1 line:" in record.log_problems(base, "".join(base.splitlines(True)[:2]))[0]
    assert "not a JSON object" in record.log_problems(base, base + "[1, 2]\n")[0]


def test_an_attempt_added_must_be_made_by_the_evaluator_already_merged():
    """Otherwise one change could alter the evaluator and certify with it, and every automated check,
    which runs the changed evaluator, would agree."""
    merged = {"evaluator_sha256": "e" * 64, "harness_sha256": "h" * 64}
    base = json.dumps({"event": "attempt", **merged}) + "\n"
    by_merged = json.dumps({"event": "attempt", **merged}) + "\n" + json.dumps({"event": "result"}) + "\n"
    by_changed = json.dumps({"event": "attempt", **merged, "evaluator_sha256": "f" * 64}) + "\n"
    assert record.log_problems(base, base + by_merged, merged) == []
    found = record.log_problems(base, base + by_changed, merged)
    assert len(found) == 1 and "not made by the base branch's evaluator" in found[0], found


def test_attempts_added_where_the_base_has_no_evaluator_are_refused(tmp_path, monkeypatch, capsys):
    """A change that moves the evaluator finds none at the base to compare with. It must merge the move
    before certifying, or it could move, change and certify with the evaluator at once."""
    root = tmp_path.resolve()
    log = root / record.LOG_PATH
    log.parent.mkdir(parents=True)
    attempt = json.dumps({"event": "attempt", "evaluator_sha256": "e" * 64, "harness_sha256": "h" * 64}) + "\n"
    log.write_text(attempt, encoding="utf-8")
    for arguments in (["init", "-q"], ["add", "."], ["-c", "user.name=test", "-c", "user.email=test@example.com",
                                                     "commit", "-q", "--no-gpg-sign", "-m", "base"]):
        subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True)
    monkeypatch.setattr(record, "REPO_ROOT", root)
    monkeypatch.setattr(record, "ATTEMPTS", log)
    assert record._log_grows("HEAD") == 0  # a change that adds no attempt is not held up
    log.write_text(attempt * 2, encoding="utf-8")
    assert record._log_grows("HEAD") == 1
    assert "the base branch has no evaluator" in capsys.readouterr().out


def test_a_kernel_certified_again_carries_the_provenance_of_its_latest_attempt(tmp_path):
    """A passed exhaustive check may be repeated, as when a kernel is certified again under a new
    evaluator. The entry must then carry what that attempt logged, not what the first did, which here,
    like the log's first lines, predates the evaluator and harness fields. A small copy of the task,
    at n = 2 and 3, keeps it quick."""
    folder = tmp_path / "small_increment"
    folder.mkdir()
    shutil.copyfile(TASK_REFERENCE, folder / "reference.py")
    data = {**json.loads((REPO_ROOT / "tooling" / "kernel_opt" / "tasks" / "controlled_increment" / "task.json")
                         .read_text(encoding="utf-8")),
            "id": "small-increment", "widths": {"checked": [2], "target": 3}, "baselines": []}
    task = Task(folder, data)
    ladder = REPO_ROOT / entry(RECORD, LADDER)["project"]
    log = tmp_path / "attempts.jsonl"
    first = record.certify_entry(task, "ladder", "candidate", "the ladder", ladder, entry(RECORD, LADDER)["operation"],
                                 log=log)
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    for line in lines:
        line.pop("evaluator_sha256", None), line.pop("harness_sha256", None)
    log.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    again = record.certify_entry(task, "ladder", "candidate", "the ladder", ladder, entry(RECORD, LADDER)["operation"],
                                 log=log)
    assert again["checked_with"] == first["checked_with"] and set(again["checked_with"]) == set(record.PROVENANCE)
    assert [result["candidate"] for result in again["results"]] == [result["candidate"] for result in first["results"]]
    assert len(log.read_text(encoding="utf-8").splitlines()) == 8  # two passed attempts at each of two widths


def test_the_log_check_runs_against_a_commit_and_refuses_one_it_cannot_find():
    """As CI runs it. A ref it cannot resolve is an error, not an empty log that anything grows from."""
    def log_grows(base):
        return subprocess.run([sys.executable, "-m", "tooling.kernel_opt.record", "log-grows", "--base", base],
                              cwd=REPO_ROOT, capture_output=True, text=True)

    at_head = log_grows("HEAD")
    assert at_head.returncode == 0 and "it only grew" in at_head.stdout, at_head.stdout + at_head.stderr
    missing = log_grows("no-such-commit-anywhere")
    assert missing.returncode == 2 and "not a commit" in missing.stdout, missing.stdout
