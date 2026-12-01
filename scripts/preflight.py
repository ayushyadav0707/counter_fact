"""Make the single, bounded real-model call used to verify local configuration."""

import json
import sys

from pydantic import ValidationError

from counterfact.adapter import InferenceConfig, OpenAICompatibleAdapter
from counterfact.config import Settings
from counterfact.reference import answer, question_text
from counterfact.score import score_response
from counterfact.suites import HardSuite


def main() -> int:
    try:
        config = InferenceConfig.from_env()
    except ValueError:
        print("Invalid inference configuration. Check the timeout and retry settings.")
        return 2
    if not config.api_key.strip():
        print(
            "Gemma API key is missing. Add GEMMA_API_KEY=your_key to the local .env file, "
            "then rerun scripts/preflight.py."
        )
        return 2
    settings = Settings.from_env()
    suite_path = settings.data_dir / "suites" / "hard_v1.json"
    try:
        suite = HardSuite.model_validate_json(suite_path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, UnicodeError):
        print("Hard suite is missing or invalid. Run: python scripts/generate_suite.py")
        return 2
    family = next(f for f in suite.families if f.spec.question.type == "largest_category")
    if not family.pair_id:
        print("Hard suite has no rendered pair IDs. Regenerate it with scripts/generate_suite.py.")
        return 2
    image_path = settings.data_dir / "pairs" / family.pair_id / "original.png"
    try:
        image = image_path.read_bytes()
    except OSError:
        print("Suite chart image is unavailable. Run: python scripts/generate_suite.py")
        return 2
    try:
        adapter = OpenAICompatibleAdapter(config)
    except ValueError:
        print("Invalid inference configuration. Check the provider, model, timeout, and retries.")
        return 2
    pair_spec = family.spec
    question = question_text(pair_spec.chart, pair_spec.question)
    result = adapter.complete(image, question)
    if result["ok"]:
        raw = result["raw_text"]
        score = score_response(
            raw, pair_spec.question.type, answer(pair_spec.chart, pair_spec.question)
        )
        print(f"Raw response: {raw}".replace(config.api_key, "[REDACTED]"))
        safe_score = json.dumps(score, sort_keys=True).replace(config.api_key, "[REDACTED]")
        print(f"Parsed score: {safe_score}")
    print(f"Latency: {result['latency_ms']} ms")
    print(f"Attempts: {result['attempts_used']}")
    print(f"HTTP status counts: {json.dumps(result.get('http_status_counts', {}), sort_keys=True)}")
    print(f"Provider/model: {result['provider']} / {result['model']}")
    print(f"Request params: {json.dumps(result['request_params'], sort_keys=True)}")
    print(f"Response metadata: {json.dumps(result['response_metadata'], sort_keys=True)}")
    if not result["ok"]:
        print(f"Preflight error: {result['error_type']}")
        print(f"Provider error message: {result['error_message'] or '<none>'}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
