import json
from pathlib import Path
from shutil import copyfile

import pytest

from counterfact.replay import replay

RECORDING = Path(__file__).resolve().parents[1] / "docs" / "threshold-regression.json"


def test_recorded_threshold_failure_replays_offline():
    result = replay(RECORDING)
    assert result["network_calls"] == 0
    assert result["scorer_version"] == "2"
    assert result["expected_answer"] is False
    assert result["failure_preserved"] is True
    assert result["original"]["categories"] == 17
    assert result["reduced"]["categories"] == 3
    assert result["original"]["incorrect"] == result["reduced"]["incorrect"] == 3


def test_replay_rejects_modified_image_bytes(tmp_path):
    archive = json.loads(RECORDING.read_bytes())
    for label in ("original", "reduced"):
        image = Path(archive[label]["image"])
        target = tmp_path / image
        target.parent.mkdir(exist_ok=True)
        copyfile(RECORDING.parent / image, target)
    reduced = tmp_path / archive["reduced"]["image"]
    reduced.write_bytes(reduced.read_bytes() + b"changed")
    manifest = tmp_path / RECORDING.name
    copyfile(RECORDING, manifest)

    with pytest.raises(ValueError, match="Reduced chart hash mismatch"):
        replay(manifest)


def test_replay_rejects_reused_observation_ids(tmp_path):
    archive = json.loads(RECORDING.read_bytes())
    archive["reduced"]["observations"][1]["id"] = archive["original"]["observations"][0]["id"]
    manifest = tmp_path / RECORDING.name
    manifest.write_text(json.dumps(archive), encoding="utf-8")

    with pytest.raises(ValueError, match="six distinct observations"):
        replay(manifest)
