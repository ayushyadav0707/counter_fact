"""Verify and rescore a portable recording without a provider or local database."""

import argparse
import base64
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from counterfact.reference import answer, question_text
from counterfact.schemas import PairSpec, StrictModel
from counterfact.score import SUPPORTED_SCORER_VERSIONS, observation_verdict, score_response

Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
RecordId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class Observation(StrictModel):
    id: RecordId
    slot: Literal[0, 1, 2]
    acquired_at: str
    raw_text: str


class RecordedChart(StrictModel):
    spec: PairSpec
    image: str
    sha256: Digest
    observations: Annotated[list[Observation], Field(min_length=3, max_length=3)]


class Recording(StrictModel):
    schema_version: Literal[1]
    provider: str
    model: str
    scorer_version: str
    benchmark_run_id: RecordId
    minimization_id: RecordId
    original: RecordedChart
    reduced: RecordedChart


def replay(path: Path, *, include_images: bool = False) -> dict:
    recording = Recording.model_validate_json(path.read_bytes())
    if recording.scorer_version not in SUPPORTED_SCORER_VERSIONS:
        raise ValueError("Recording uses an unsupported scorer version")
    directory = path.resolve().parent
    original, reduced = recording.original, recording.reduced
    if len(reduced.spec.chart.categories) >= len(original.spec.chart.categories):
        raise ValueError("Reduced chart must have fewer categories")

    question = question_text(original.spec.chart, original.spec.question)
    expected = answer(original.spec.chart, original.spec.question)
    if (
        question_text(reduced.spec.chart, reduced.spec.question) != question
        or answer(reduced.spec.chart, reduced.spec.question) != expected
    ):
        raise ValueError("Reduction must preserve the question and expected answer")
    if len({o.id for chart in (original, reduced) for o in chart.observations}) != 6:
        raise ValueError("Recording must contain six distinct observations")

    charts = {}
    for label, chart in (("original", original), ("reduced", reduced)):
        if {o.slot for o in chart.observations} != {0, 1, 2}:
            raise ValueError("Each chart must contain all three observation slots")
        image = (directory / chart.image).resolve()
        if not image.is_relative_to(directory) or image.suffix.lower() != ".png":
            raise ValueError("Chart images must be PNG files inside the recording directory")
        pixels = image.read_bytes()
        if hashlib.sha256(pixels).hexdigest() != chart.sha256:
            raise ValueError(f"{label.capitalize()} chart hash mismatch")
        counts = Counter(
            score_response(
                o.raw_text,
                chart.spec.question.type,
                expected,
                scorer_version=recording.scorer_version,
            )["status"]
            for o in chart.observations
        )
        charts[label] = {
            "categories": len(chart.spec.chart.categories),
            "verdict": observation_verdict(counts),
            "correct": counts["correct"],
            "incorrect": counts["incorrect"],
            "invalid_output": counts["invalid_output"],
        }
        if include_images:
            charts[label]["image_url"] = (
                "data:image/png;base64," + base64.b64encode(pixels).decode()
            )
    return {
        "mode": "recorded_evidence",
        "network_calls": 0,
        "model": recording.model,
        "provider": recording.provider,
        "scorer_version": recording.scorer_version,
        "question": question,
        "expected_answer": expected,
        "failure_preserved": all(chart["verdict"] == "fails" for chart in charts.values()),
        **charts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="JSON recording with its companion PNGs")
    args = parser.parse_args()
    try:
        result = replay(args.recording)
    except (OSError, ValueError):
        print(
            "Unable to replay the recording. Check its schema, scorer version, and image hashes.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["failure_preserved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
