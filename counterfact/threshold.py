"""Compare direct chart reading with value extraction and Python threshold judgment."""

import argparse
import hashlib
import json
import random
import re
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from counterfact.adapter import InferenceConfig, OpenAICompatibleAdapter
from counterfact.budget import Budget
from counterfact.check import generation_params, run_check
from counterfact.config import Settings
from counterfact.reference import answer, question_text
from counterfact.render import BarRenderer, image_hash
from counterfact.schemas import Category, Chart, PairSpec, Question
from counterfact.score import SCORER_VERSION, observation_verdict, parse_answer, score_response
from counterfact.store import Store
from counterfact.suites import build_suite

Variant = Literal["baseline", "labeled_direct", "threshold_line", "extract_compare"]
VARIANTS: tuple[Variant, ...] = ("baseline", "labeled_direct", "threshold_line", "extract_compare")


@dataclass(frozen=True)
class ThresholdCase:
    id: str
    chart: Chart
    question: Question


def pair_cases(spec: PairSpec, case_name: str) -> list[ThresholdCase]:
    if spec.question.type != "above_threshold":
        raise ValueError("The chart pair must ask a threshold question")
    return [
        ThresholdCase(f"{case_name}_original", spec.chart, spec.question),
        ThresholdCase(f"{case_name}_transformed", spec.transformed(), spec.question),
    ]


def regression_cases() -> list[ThresholdCase]:
    suite = build_suite(seed=42)
    spec = next(f.spec for f in suite.families if f.family_id == "hard-above_threshold-01")
    return pair_cases(spec, "regression")


def boundary_cases(seed: int) -> list[ThresholdCase]:
    rng = random.Random(seed)
    cases = []
    for name, difference in (("below", -0.1), ("equal", 0.0), ("above", 0.1)):
        cutoff = round(rng.uniform(950.0, 1050.0), 1)
        target = Category(id="target", label="Group J", value=round(cutoff + difference, 1))
        bars = [
            target,
            Category(id="p", label="Group P", value=round(cutoff - rng.uniform(4, 40), 1)),
            Category(id="q", label="Group Q", value=round(cutoff + rng.uniform(4, 40), 1)),
        ]
        rng.shuffle(bars)
        question = Question(type="above_threshold", target_id=target.id, threshold=cutoff)
        cases.append(ThresholdCase(name, Chart(categories=bars), question))
    return cases


def challenge_cases(seed: int) -> list[ThresholdCase]:
    """Generate three boundary relations at each of several scales and precisions."""
    rng = random.Random(seed)
    cases = []
    profiles = (
        ("whole", 1, 25, 2, 3),
        ("decimal", 10, 10_000, 1, 6),
        ("fine", 100, 2_500_000, 1, 10),
    )
    for profile, divisor, center, gap, count in profiles:
        for relation, direction in (("below", -1), ("equal", 0), ("above", 1)):
            ticks = center + rng.randint(0, max(3, center // 10))
            target = Category(
                id="target", label="Target", value=(ticks + direction * gap) / divisor
            )
            spread = max(3, center // 8)
            distractors = [
                Category(
                    id=f"bar-{index}",
                    label=f"Group {chr(ord('A') + index)}",
                    value=(ticks + rng.randint(-spread, spread)) / divisor,
                )
                for index in range(count - 1)
            ]
            bars = [target, *distractors]
            rng.shuffle(bars)
            question = Question(
                type="above_threshold", target_id=target.id, threshold=ticks / divisor
            )
            cases.append(ThresholdCase(f"{profile}-{relation}", Chart(categories=bars), question))
    return cases


def study_cases(selection: str, seed: int) -> list[ThresholdCase]:
    if selection == "boundary":
        return boundary_cases(seed)
    if selection == "challenge":
        return challenge_cases(seed)
    if selection == "regression":
        return regression_cases()
    raise ValueError("Unknown threshold case set")


def read_numeric_value(raw_text: str) -> int | float | None:
    """Accept a finite numeric chart value and abstain on incompatible replies."""
    try:
        value = parse_answer(raw_text)
    except (ValueError, TypeError, OverflowError, RecursionError):
        return None
    if type(value) not in (int, float) or not 0 <= value <= 1_000_000:
        return None
    return value


def evaluate_threshold(
    case: ThresholdCase,
    variant: Variant,
    adapter: OpenAICompatibleAdapter,
    store: Store,
    budget: Budget,
    *,
    fresh: bool = False,
    acquisition_id: str | None = None,
) -> dict:
    if case.question.type != "above_threshold" or case.question.threshold is None:
        raise ValueError("A threshold question with a cutoff is required")
    if variant not in VARIANTS:
        raise ValueError("Unknown threshold variant")

    extract = variant == "extract_compare"
    cutoff = case.question.threshold
    threshold_answer = answer(case.chart, case.question)
    lookup = Question(type="value_lookup", target_id=case.question.target_id)
    exact_answer = answer(case.chart, lookup)
    model_question = lookup if extract else case.question
    prompt = question_text(case.chart, model_question)
    png = BarRenderer().render(
        case.chart,
        show_value_labels=variant in {"labeled_direct", "extract_compare"},
        threshold_line=cutoff if variant == "threshold_line" else None,
    )
    acquisition = run_check(
        png,
        prompt,
        exact_answer if extract else threshold_answer,
        model_question.type,
        adapter,
        store,
        budget,
        fresh=fresh,
        acquisition_id=acquisition_id,
    )
    outputs = []
    for observation in acquisition["observations"]:
        if observation is None:
            continue
        raw = observation["raw_text"]
        if extract:
            value = read_numeric_value(raw)
            prediction = value > cutoff if value is not None else None
        else:
            parsed = score_response(raw, model_question.type, threshold_answer)["parsed_answer"]
            value = None
            prediction = parsed if type(parsed) is bool else None
        status = (
            "invalid_output"
            if prediction is None
            else ("correct" if prediction == threshold_answer else "incorrect")
        )
        outputs.append(
            {
                "id": observation["id"],
                "slot": observation["slot"],
                "cached": observation["cached"],
                "prediction": prediction,
                "extracted_value": value,
                "exact_value_correct": (value is not None and value == exact_answer)
                if extract
                else None,
                "status": status,
            }
        )
    counts = Counter(output["status"] for output in outputs)
    return {
        "case": case.id,
        "variant": variant,
        "image_sha256": image_hash(png),
        "model_question": prompt,
        "threshold_question": question_text(case.chart, case.question),
        "cutoff": cutoff,
        "expected_value": exact_answer,
        "expected_answer": threshold_answer,
        "observations": outputs,
        "verdict": observation_verdict(counts),
        "attempts_used": acquisition["attempts_used"],
        "errors": acquisition["errors"],
        "http_status_counts": acquisition["http_status_counts"],
        "terminal_error": acquisition["terminal_error"],
    }


def run_study(
    cases: Sequence[ThresholdCase],
    variants: Sequence[Variant],
    adapter: OpenAICompatibleAdapter,
    store: Store,
    budget: Budget,
    *,
    fresh: bool = False,
    study_id: str | None = None,
    on_check: Callable[[dict], None] | None = None,
) -> dict:
    store.initialize()
    checks = []
    blocked = None
    if fresh and study_id is None:
        study_id = uuid.uuid4().hex
    for case in cases:
        for variant in variants:
            acquisition_id = (
                hashlib.sha256(json.dumps([study_id, case.id, variant]).encode()).hexdigest()
                if study_id is not None
                else None
            )
            check = evaluate_threshold(
                case,
                variant,
                adapter,
                store,
                budget,
                fresh=fresh,
                acquisition_id=acquisition_id,
            )
            checks.append(check)
            if on_check is not None:
                on_check(check)
            if check["terminal_error"] in {"auth", "bad_request", "rate_limit", "cancelled"}:
                blocked = check["terminal_error"]
                break
        if blocked:
            break
    summaries = {}
    for variant in variants:
        selected = [check for check in checks if check["variant"] == variant]
        observations = [row for check in selected for row in check["observations"]]
        counts = Counter(row["status"] for row in observations)
        summaries[variant] = {
            "planned_checks": len(cases),
            "completed_checks": sum(c["verdict"] != "inconclusive" for c in selected),
            "planned_observations": 3 * len(cases),
            "acquired": len(observations),
            "cached": sum(row["cached"] for row in observations),
            "correct": counts["correct"],
            "incorrect": counts["incorrect"],
            "invalid_output": counts["invalid_output"],
            "exact_values_correct": (
                sum(row["exact_value_correct"] for row in observations)
                if variant == "extract_compare"
                else None
            ),
        }
    completed = Counter(c["case"] for c in checks if c["verdict"] != "inconclusive")
    matched = [case.id for case in cases if completed[case.id] == len(variants)]
    return {
        "model": adapter.config.model_id,
        "provider": adapter.provider,
        "generation_config": generation_params(adapter),
        "scorer_version": SCORER_VERSION,
        "fresh": fresh,
        "study_id": study_id,
        "blocked": blocked,
        "budget": budget.report(),
        "variants": summaries,
        "matched_cases": matched,
        "matched_correct": {
            variant: sum(
                row["status"] == "correct"
                for check in checks
                if check["variant"] == variant and check["case"] in matched
                for row in check["observations"]
            )
            for variant in variants
        },
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "--cases", choices=("regression", "boundary", "challenge"), default="regression"
    )
    inputs.add_argument("--spec", type=Path, help="Evaluate a validated threshold pair from JSON")
    parser.add_argument("--seed", type=int, default=73, help="Seed for the boundary examples")
    parser.add_argument("--case-id", help="Select a single case from the chosen set")
    parser.add_argument("--study-id", help="Resume only observations from this study ID")
    parser.add_argument("--variant", choices=VARIANTS, action="append")
    parser.add_argument(
        "--cap", type=int, default=24, help="Total outbound attempts including retries"
    )
    parser.add_argument("--fresh", action="store_true", help="Acquire new responses")
    parser.add_argument("--out", type=Path, help="Save the JSON report to this file")
    args = parser.parse_args()
    try:
        budget = Budget(args.cap)
        adapter = OpenAICompatibleAdapter(InferenceConfig.from_env())
    except ValueError:
        print("Check the inference settings, API key, and attempt cap.", file=sys.stderr)
        return 2
    try:
        if args.spec:
            spec = PairSpec.model_validate_json(args.spec.read_bytes())
            cases = pair_cases(spec, spec.id)
        else:
            cases = study_cases(args.cases, args.seed)
        if args.case_id:
            cases = [case for case in cases if case.id == args.case_id]
            if not cases:
                raise ValueError("Unknown case in the selected set")
    except (ValueError, OSError):
        print("Provide a valid, readable threshold chart-pair specification.", file=sys.stderr)
        return 2
    variants = tuple(dict.fromkeys(args.variant or VARIANTS))
    token = args.study_id or (uuid.uuid4().hex if args.fresh else None)
    if token is not None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", token):
            parser.error(
                "--study-id must contain up to 64 letters, digits, hyphens, or underscores"
            )
        print(f"Study ID: {token}", file=sys.stderr, flush=True)
    store = Store(Settings.from_env().data_dir)
    report = run_study(
        cases,
        variants,
        adapter,
        store,
        budget,
        fresh=args.fresh,
        study_id=token,
        on_check=lambda row: print(
            f"{row['case']} / {row['variant']}: {row['verdict']} "
            f"({len(row['observations'])}/3 acquired)",
            file=sys.stderr,
            flush=True,
        ),
    )
    report["cases"] = "pair_spec" if args.spec else args.cases
    if args.cases in {"boundary", "challenge"}:
        report["seed"] = args.seed
    payload = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return (
        0
        if all(
            row["completed_checks"] == row["planned_checks"] for row in report["variants"].values()
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
