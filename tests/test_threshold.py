import json
import sys

import pytest

from counterfact.budget import Budget
from counterfact.reference import answer
from counterfact.render import BarRenderer
from counterfact.schemas import Question
from counterfact.store import Store
from counterfact.threshold import (
    boundary_cases,
    challenge_cases,
    evaluate_threshold,
    main,
    read_numeric_value,
    regression_cases,
    run_study,
)
from tests.test_phase2 import FakeAdapterForTests
from tests.test_phase2c import failure_spec


@pytest.mark.parametrize(
    "raw",
    [
        '{"answer":"1040"}',
        '{"answer":true}',
        '{"answer":null}',
        '{"answer":-0.1}',
        '{"answer":1000000.1}',
        '{"answer":1e999}',
        '{"answer":[1040]}',
        'Here is the value: {"answer":1040}',
    ],
)
def test_value_extraction_abstains_on_invalid_values(raw):
    assert read_numeric_value(raw) is None


def test_boundary_cases_are_deterministic_and_cover_strict_equality():
    cases = boundary_cases(73)
    assert cases == boundary_cases(73)
    assert cases != boundary_cases(74)
    assert [answer(case.chart, case.question) for case in cases] == [False, False, True]


def test_challenge_cases_cover_each_precision_and_relation():
    cases = challenge_cases(181)
    assert cases == challenge_cases(181)
    assert cases != challenge_cases(182)
    assert len(cases) == len({case.id for case in cases}) == 9
    assert [answer(case.chart, case.question) for case in cases] == [False, False, True] * 3


def test_study_resumes_only_its_own_slots_and_tracks_matched_coverage(tmp_path):
    cases = boundary_cases(73)[:1]
    store = Store(tmp_path)
    variants = ("baseline", "labeled_direct")
    correct = '{"answer":"no"}'
    partial = run_study(
        cases, variants, FakeAdapterForTests([correct] * 4), store, Budget(4), study_id="first"
    )
    assert partial["matched_cases"] == []
    assert partial["matched_correct"] == {variant: 0 for variant in variants}
    run_study(
        cases,
        variants,
        FakeAdapterForTests(['{"answer":"yes"}'] * 6),
        store,
        Budget(6),
        study_id="independent",
    )
    adapter = FakeAdapterForTests([correct] * 2)
    resumed = run_study(cases, variants, adapter, store, Budget(2), study_id="first")
    assert adapter.calls == 2
    assert resumed["matched_cases"] == [cases[0].id]
    assert resumed["matched_correct"] == {variant: 3 for variant in variants}
    assert [resumed["variants"][variant]["cached"] for variant in variants] == [3, 1]
    ordinary = run_study(cases, variants, adapter, store, Budget(0))
    assert all(row["acquired"] == 0 for row in ordinary["variants"].values())


def test_threshold_line_and_labels_change_only_opt_in_images():
    case = regression_cases()[0]
    renderer = BarRenderer()
    baseline = renderer.render(case.chart)
    assert baseline == renderer.render(case.chart, threshold_line=None)
    labeled = renderer.render(case.chart, show_value_labels=True)
    line = renderer.render(case.chart, threshold_line=case.question.threshold)
    assert len({baseline, labeled, line}) == 3
    with pytest.raises(ValueError, match="finite chart value"):
        renderer.render(case.chart, threshold_line=float("inf"))


def test_exact_value_and_threshold_accuracy_are_measured_separately(tmp_path):
    case = boundary_cases(73)[1]
    cutoff = case.question.threshold
    responses = [
        json.dumps({"answer": cutoff}),
        json.dumps({"answer": cutoff - 1}),
        '{"answer":"cannot read chart"}',
    ]

    class RecordingAdapterForTests(FakeAdapterForTests):
        def complete(self, image, question, *, budget):
            assert question == 'What is the value of category "Group J"?'
            assert image == BarRenderer().render(case.chart, show_value_labels=True)
            return super().complete(image, question, budget=budget)

    store = Store(tmp_path)
    store.initialize()
    adapter = RecordingAdapterForTests(responses)
    outcome = evaluate_threshold(case, "extract_compare", adapter, store, Budget(3))
    assert outcome["expected_answer"] is False
    assert outcome["verdict"] == "passes"
    rows = outcome["observations"]
    assert [row["status"] for row in rows] == ["correct", "correct", "invalid_output"]
    assert [row["exact_value_correct"] for row in rows] == [True, False, False]
    assert [row["prediction"] for row in rows] == [False, False, None]


def test_extraction_study_acquires_all_boundary_cases_and_reuses_cached_values(tmp_path):
    cases = boundary_cases(73)
    replies = []
    for case in cases:
        lookup = Question(type="value_lookup", target_id=case.question.target_id)
        replies.extend([json.dumps({"answer": answer(case.chart, lookup)})] * 3)
    adapter = FakeAdapterForTests(replies)
    store = Store(tmp_path)
    budget = Budget(9)
    first = run_study(cases, ("extract_compare",), adapter, store, budget)
    assert first["variants"]["extract_compare"] == {
        "planned_checks": 3,
        "completed_checks": 3,
        "planned_observations": 9,
        "acquired": 9,
        "cached": 0,
        "correct": 9,
        "incorrect": 0,
        "invalid_output": 0,
        "exact_values_correct": 9,
    }
    cached = run_study(cases, ("extract_compare",), adapter, store, Budget(0))
    assert cached["variants"]["extract_compare"]["cached"] == 9
    assert cached["budget"]["used"] == 0
    assert adapter.calls == 9


def test_incomplete_comparison_does_not_count_missing_slots_as_wrong(tmp_path):
    adapter = FakeAdapterForTests([{"error_type": "server"}])
    report = run_study(
        regression_cases(), ("extract_compare",), adapter, Store(tmp_path), Budget(1)
    )
    summary = report["variants"]["extract_compare"]
    assert summary["planned_observations"] == 6 and summary["acquired"] == 0
    assert summary["incorrect"] == 0
    assert report["checks"][0]["errors"] == {"server": 1}


def test_cli_validates_and_reports_a_custom_threshold_pair_without_dispatch(tmp_path, monkeypatch):
    spec = failure_spec()
    path = tmp_path / "input.json"
    path.write_text(spec.model_dump_json(), encoding="utf-8")
    output = tmp_path / "report.json"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMMA_API_KEY", "test-key")
    monkeypatch.setenv("COUNTERFACT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "counterfact.threshold",
            "--spec",
            str(path),
            "--variant",
            "extract_compare",
            "--cap",
            "0",
            "--out",
            str(output),
        ],
    )
    assert main() == 1
    report = json.loads(output.read_bytes())
    assert report["cases"] == "pair_spec"
    assert report["budget"]["used"] == 0
    assert [row["case"] for row in report["checks"]] == [
        f"{spec.id}_original",
        f"{spec.id}_transformed",
    ]
    assert report["variants"]["extract_compare"]["acquired"] == 0
