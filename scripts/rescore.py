"""Derive current scores from stored raw evidence without network calls or row changes."""

import json
from collections import Counter

from counterfact.config import Settings
from counterfact.evidence import case_observations
from counterfact.reference import answer
from counterfact.score import SCORER_VERSION, observation_verdict, score_response
from counterfact.store import Store
from counterfact.suites import HardSuite


def rescore_stored(store: Store, suite: HardSuite) -> dict:
    families = {family.family_id: family for family in suite.families}
    derived = {}
    checks = {}
    with store.connect() as connection:
        cases = connection.execute(
            "SELECT cr.*,r.created_at,r.finished_at,r.budget_json "
            "FROM case_result cr JOIN run r ON cr.run_id=r.id ORDER BY r.created_at"
        ).fetchall()
        for case in cases:
            family = families.get(case["case_id"])
            if family is None:
                continue
            spec = family.spec
            chart = spec.chart if case["side"] == "original" else spec.transformed()
            expected = answer(chart, spec.question)
            observations = sorted(case_observations(connection, case), key=lambda row: row["slot"])
            counts = Counter()
            for row in observations:
                score = score_response(row["raw_text"], spec.question.type, expected)
                counts[score["status"]] += 1
                derived.setdefault(
                    row["id"],
                    {
                        "id": row["id"],
                        "case_id": case["case_id"],
                        "side": case["side"],
                        "slot": row["slot"],
                        "scorer_version": SCORER_VERSION,
                        **score,
                    },
                )
            # Cache resumption can fill one saved check using multiple acquisition groups.
            snapshot = (case["case_id"], case["side"], tuple(row["id"] for row in observations))
            checks[snapshot] = observation_verdict(counts)
    verdicts = Counter(checks.values())
    return {
        "scorer_version": SCORER_VERSION,
        "network_calls": 0,
        "observation_counts": dict(Counter(o["status"] for o in derived.values())),
        "verdict_counts": dict(verdicts),
        "observations": list(derived.values()),
    }


def main() -> int:
    settings = Settings.from_env()
    suite = HardSuite.model_validate_json(
        (settings.data_dir / "suites" / "hard_v1.json").read_text(encoding="utf-8")
    )
    result = rescore_stored(Store(settings.data_dir), suite)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
