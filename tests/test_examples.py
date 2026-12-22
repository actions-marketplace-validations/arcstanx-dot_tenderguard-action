"""Guard the confidentiality settings in the self-hosted example."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_self_hosted_example_keeps_report_off_artifacts():
    workflow = yaml.safe_load(
        (ROOT / "examples" / "self-hosted.yml").read_text(encoding="utf-8")
    )
    job = workflow["jobs"]["check"]
    steps = job["steps"]
    checkout = next(
        s for s in steps if s["uses"].startswith("actions/checkout@")
    )
    tenderguard = next(s for s in steps if "tenderguard-action@" in s["uses"])

    assert job["runs-on"] == ["self-hosted", "linux"]
    assert workflow["permissions"] == {"contents": "read"}
    assert checkout["with"]["persist-credentials"] is False
    assert tenderguard["with"]["upload-artifact"] is False
    assert not any("upload-artifact@" in s.get("uses", "") for s in steps)
