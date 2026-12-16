"""Local tests for the TenderGuard-CN composite action.

Two layers:
1. action.yml structure (parsed as YAML): composite runner, inputs,
   outputs, and the exit-code gate step.
2. scripts/run.sh behaviour with a stub `tenderguard` binary that records
   argv and exits with a chosen code: command assembly for check/compare,
   exit-code passthrough (0/1/2), step outputs, job summary, validation.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
ACTION = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
RUN_SH = ROOT / "scripts" / "run.sh"


# ---------------------------------------------------------------- action.yml

def test_action_is_composite_with_branding():
    assert ACTION["runs"]["using"] == "composite"
    assert ACTION["name"]
    assert ACTION["description"]
    assert ACTION["branding"]["icon"]
    assert ACTION["branding"]["color"]


def test_inputs_cover_file_role_and_compare():
    inputs = ACTION["inputs"]
    for name in (
        "mode", "file", "role", "tender-file", "bid-file",
        "amendment-files", "bid-extra-files", "section",
        "fail-on", "strict", "version", "extras",
        "report-dir", "upload-artifact", "artifact-name",
    ):
        assert name in inputs, f"missing input {name}"
    assert inputs["mode"]["default"] == "check"
    assert inputs["role"]["default"] == "auto"
    assert inputs["fail-on"]["default"] == "high"
    assert inputs["extras"]["default"] == "all"


def test_outputs_map_to_run_step():
    outputs = ACTION["outputs"]
    for name in ("exit-code", "report-md", "report-json", "report-html",
                 "high", "warning", "rejection-clauses"):
        assert outputs[name]["value"] == f"${{{{ steps.run.outputs.{name} }}}}"


def test_steps_install_run_upload_and_gate():
    steps = ACTION["runs"]["steps"]
    uses = [s.get("uses", "") for s in steps]
    assert any(u.startswith("actions/setup-python@") for u in uses)
    assert any(u.startswith("actions/upload-artifact@") for u in uses)

    install = next(s for s in steps if "pip install" in s.get("run", ""))
    assert "tenderguard-cn" in install["run"]
    # user input must reach the shell via env, not string interpolation
    assert "${{ inputs." not in install["run"]

    run = next(s for s in steps if s.get("id") == "run")
    assert run["continue-on-error"] is True
    assert "scripts/run.sh" in run["run"]
    assert "${{ inputs." not in run["run"]
    assert run["env"]["TG_FILE"] == "${{ inputs.file }}"
    assert run["env"]["TG_ROLE"] == "${{ inputs.role }}"

    upload = next(s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert "always()" in upload["if"]

    gate = steps[-1]
    assert "always()" in gate["if"]
    assert 'exit "$code"' in gate["run"]


# ------------------------------------------------------------------- run.sh

STUB = """#!/usr/bin/env bash
# Stub tenderguard: record argv one-per-line, emit JSON like the real CLI
# (--json stdout, --out markdown, --html html), exit with $STUB_EXIT.
printf '%s\\n' "$@" > "$STUB_ARGV"
out="" html=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out) out="$2"; shift 2 ;;
    --html) html="$2"; shift 2 ;;
    *) shift ;;
  esac
done
if [[ "${STUB_EXIT:-0}" != "2" ]]; then
  [[ -n "$out" ]] && printf '# stub report\\n\\nhigh findings here\\n' > "$out"
  [[ -n "$html" ]] && printf '<html>stub</html>\\n' > "$html"
  printf '{"summary": {"high": 2, "warning": 3, "rejection_clauses": 5}}\\n'
fi
exit "${STUB_EXIT:-0}"
"""


@pytest.fixture()
def stub(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    exe = bindir / "tenderguard"
    exe.write_text(STUB, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return tmp_path, exe


def run_action(tmp_path, exe, stub_exit="0", **env):
    argv_file = tmp_path / "argv.txt"
    output_file = tmp_path / "github_output.txt"
    summary_file = tmp_path / "github_summary.md"
    full_env = {
        **os.environ,
        "TG_BIN": str(exe),
        "TG_REPORT_DIR": str(tmp_path / "report"),
        "STUB_ARGV": str(argv_file),
        "STUB_EXIT": stub_exit,
        "GITHUB_OUTPUT": str(output_file),
        "GITHUB_STEP_SUMMARY": str(summary_file),
        **env,
    }
    proc = subprocess.run(
        ["bash", str(RUN_SH)], env=full_env,
        capture_output=True, text=True, timeout=60,
    )
    argv = argv_file.read_text(encoding="utf-8").splitlines() if argv_file.exists() else []
    outputs = {}
    if output_file.exists():
        for line in output_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            outputs[key] = value
    summary = summary_file.read_text(encoding="utf-8") if summary_file.exists() else ""
    return proc, argv, outputs, summary


def test_check_command_assembly_and_outputs(stub):
    tmp_path, exe = stub
    proc, argv, outputs, summary = run_action(
        tmp_path, exe, TG_MODE="check", TG_FILE="docs/投标 文件.docx",
        TG_ROLE="bid", TG_FAIL_ON="warning", TG_STRICT="true",
    )
    assert proc.returncode == 0
    report = tmp_path / "report"
    assert argv == [
        "check", "docs/投标 文件.docx", "--role", "bid",
        "--fail-on", "warning", "--strict",
        "--json", "--out", str(report / "report.md"),
        "--html", str(report / "report.html"),
    ]
    assert outputs["exit-code"] == "0"
    assert outputs["high"] == "2"
    assert outputs["warning"] == "3"
    assert outputs["rejection-clauses"] == "5"
    assert json.loads((report / "report.json").read_text(encoding="utf-8"))["summary"]["high"] == 2
    assert (report / "report.md").exists()
    assert (report / "report.html").exists()
    assert "TenderGuard-CN report (exit code 0)" in summary
    assert "stub report" in summary


def test_compare_command_assembly(stub):
    tmp_path, exe = stub
    proc, argv, outputs, _ = run_action(
        tmp_path, exe, TG_MODE="compare",
        TG_TENDER_FILE="tender.pdf", TG_BID_FILE="bid.pdf",
        TG_AMENDMENT_FILES="答疑1.pdf\n\n答疑2.pdf\n",
        TG_BID_EXTRA_FILES="商务标.pdf\r\n技术标.pdf",
        TG_SECTION="第一标段", TG_FAIL_ON="high", TG_STRICT="false",
    )
    assert proc.returncode == 0
    assert argv[:3] == ["compare", "tender.pdf", "bid.pdf"]
    assert argv[3:11] == [
        "--amendment", "答疑1.pdf", "--amendment", "答疑2.pdf",
        "--bid-extra", "商务标.pdf", "--bid-extra", "技术标.pdf",
    ]
    assert argv[11:15] == ["--section", "第一标段", "--fail-on", "high"]
    assert "--strict" not in argv
    assert outputs["exit-code"] == "0"


@pytest.mark.parametrize("code", ["0", "1", "2"])
def test_exit_code_passthrough(stub, code):
    tmp_path, exe = stub
    proc, _, outputs, _ = run_action(
        tmp_path, exe, stub_exit=code, TG_MODE="check", TG_FILE="a.md",
    )
    assert proc.returncode == int(code)
    assert outputs["exit-code"] == code


@pytest.mark.parametrize("env", [
    {"TG_MODE": "bogus", "TG_FILE": "a.md"},
    {"TG_MODE": "check"},                                   # missing file
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_ROLE": "boss"},
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_FAIL_ON": "everything"},
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_STRICT": "yes"},
    {"TG_MODE": "compare", "TG_TENDER_FILE": "t.pdf"},      # missing bid
    {"TG_MODE": "compare", "TG_BID_FILE": "b.pdf"},         # missing tender
])
def test_invalid_inputs_fail_with_code_2(stub, env):
    tmp_path, exe = stub
    proc, argv, outputs, _ = run_action(tmp_path, exe, **env)
    assert proc.returncode == 2
    assert outputs["exit-code"] == "2"
    assert argv == []  # CLI never invoked


def test_compare_trims_indented_file_list_lines(stub):
    tmp_path, exe = stub
    proc, argv, _, _ = run_action(
        tmp_path, exe, TG_MODE="compare",
        TG_TENDER_FILE="tender.pdf", TG_BID_FILE="bid.pdf",
        TG_AMENDMENT_FILES="  答疑 1.pdf  \n\t答疑2.pdf\t\n",
        TG_BID_EXTRA_FILES="   商务标.pdf   ",
    )
    assert proc.returncode == 0
    assert argv[3:9] == [
        "--amendment", "答疑 1.pdf", "--amendment", "答疑2.pdf",
        "--bid-extra", "商务标.pdf",
    ]


def test_install_step_accepts_hyphenated_extras():
    steps = ACTION["runs"]["steps"]
    install = next(s for s in steps if "pip install" in s.get("run", ""))
    # pdf-mupdf is a real tenderguard-cn extra; spaces after commas too
    assert "(-[a-z]+)*" in install["run"]
    assert "TG_EXTRAS//[[:space:]]/" in install["run"]
