"""Deterministic scoring for the versioned JSON answer contract."""

import json
import math
import re
from collections.abc import Mapping
from typing import Any

SCORER_VERSION = "3"
SUPPORTED_SCORER_VERSIONS = frozenset({"2", SCORER_VERSION})

_FENCE = re.compile(r"\A```(?:json)?[ \t]*\r?\n?(.*?)\r?\n?```\Z", re.DOTALL | re.IGNORECASE)


def observation_verdict(counts: Mapping[str, int]) -> str:
    """Apply the three-observation vote to counts of scored responses."""
    if sum(counts.values()) != 3:
        return "inconclusive"
    if counts.get("incorrect", 0) >= 2:
        return "fails"
    if counts.get("correct", 0) >= 2:
        return "passes"
    return "mixed"


def parse_answer(raw_text: str, *, scorer_version: str = SCORER_VERSION) -> Any:
    """Parse the JSON answer contract using a supported scorer version."""
    text = raw_text.strip()
    match = _FENCE.fullmatch(text)
    if match:
        text = match.group(1).strip()

    def reject_constant(value):
        raise ValueError("Nonfinite constants are not JSON")

    def parse_number(token: str) -> int | float:
        number = float(token) if "." in token or "e" in token.lower() else int(token)
        if not math.isfinite(number):
            raise ValueError("Number exceeds the finite float range")
        return number

    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("Duplicate JSON keys are ambiguous")
            obj[key] = value
        return obj

    value = json.loads(
        text,
        parse_int=parse_number,
        parse_float=parse_number,
        parse_constant=reject_constant,
        object_pairs_hook=unique_object,
    )
    if not isinstance(value, dict) or set(value) != {"answer"}:
        raise ValueError("response must be an object with only an answer key")
    parsed = value["answer"]
    if scorer_version != "2" and isinstance(parsed, (dict, list)):
        raise ValueError("Answer must be a scalar")
    return parsed


def score_response(
    raw_text: str,
    question_type: str,
    expected_answer: Any,
    *,
    scorer_version: str = SCORER_VERSION,
) -> dict[str, Any]:
    """Parse without repairs and score against reference logic."""
    if scorer_version not in SUPPORTED_SCORER_VERSIONS:
        raise ValueError("Unsupported scorer version")
    try:
        parsed = parse_answer(raw_text, scorer_version=scorer_version)
    except (ValueError, TypeError, OverflowError, RecursionError):
        return {"status": "invalid_output", "parsed_answer": None}

    correct = False
    if question_type == "largest_category":
        correct = (
            isinstance(parsed, str)
            and isinstance(expected_answer, str)
            and parsed.strip().casefold() == expected_answer.strip().casefold()
        )
    elif question_type == "value_lookup":
        correct = (
            isinstance(parsed, (int, float))
            and not isinstance(parsed, bool)
            and isinstance(expected_answer, (int, float))
            and not isinstance(expected_answer, bool)
            and math.isclose(float(parsed), float(expected_answer), rel_tol=1e-6, abs_tol=1e-9)
        )
    elif question_type == "above_threshold":
        normalized = parsed.casefold() if isinstance(parsed, str) else parsed
        if normalized is True or normalized == "yes":
            parsed = True
        elif normalized is False or normalized == "no":
            parsed = False
        correct = (
            isinstance(parsed, bool)
            and isinstance(expected_answer, bool)
            and parsed is expected_answer
        )
    else:
        return {"status": "invalid_output", "parsed_answer": parsed}
    return {"status": "correct" if correct else "incorrect", "parsed_answer": parsed}
