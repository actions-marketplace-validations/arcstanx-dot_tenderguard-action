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
    for name in ("high", "warning", "rejection-clauses"):
        assert outputs[name]["value"] == f"${{{{ steps.run.outputs.{name} }}}}"
    # exit-code/report paths fall back when the run step never ran
    # (setup-python / pip install failure): downstream steps reading the
    # outputs with if: always() must see 2, not an empty string.
    assert outputs["exit-code"]["value"] == \
        "${{ steps.run.outputs.exit-code || '2' }}"
    for name, filename in (("report-md", "report.md"),
                           ("report-json", "report.json"),
                           ("report-html", "report.html")):
        assert outputs[name]["value"] == (
            "${{ steps.run.outputs." + name +
            " || format('{0}/" + filename + "', inputs.report-dir) }}")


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
    --out=*) out="${1#--out=}"; shift ;;
    --html=*) html="${1#--html=}"; shift ;;
    *) shift ;;
  esac
done
if [[ "${STUB_EXIT:-0}" != "2" ]]; then
  [[ -n "$out" ]] && printf '# stub report\\n\\nhigh findings here\\n' > "$out"
  [[ -n "$html" ]] && printf '<html>stub</html>\\n' > "$html"
  if [[ -n "${STUB_JSON:-}" ]]; then
    printf '%s\\n' "$STUB_JSON"
  else
    printf '{"summary": {"high": 2, "warning": 3, "rejection_clauses": 5}}\\n'
  fi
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
        ["bash", str(RUN_SH)], env=full_env, cwd=tmp_path,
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
        "check", "--role=bid",
        "--fail-on=warning", "--strict",
        "--json", f"--out={report / 'report.md'}",
        f"--html={report / 'report.html'}",
        "--", "docs/投标 文件.docx",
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
    assert argv[0] == "compare"
    assert argv[1:5] == [
        "--amendment=答疑1.pdf", "--amendment=答疑2.pdf",
        "--bid-extra=商务标.pdf", "--bid-extra=技术标.pdf",
    ]
    assert argv[5:7] == ["--section=第一标段", "--fail-on=high"]
    assert argv[-3:] == ["--", "tender.pdf", "bid.pdf"]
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
    {"TG_MODE": "", "TG_FILE": "a.md"},                     # empty mode
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_STRICT": ""},
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_REPORT_DIR": ""},
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_REPORT_DIR": "."},
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_SECTION": "第一标段"},
    {"TG_MODE": "check", "TG_FILE": "a.md", "TG_TENDER_FILE": "t.pdf"},
    {"TG_MODE": "compare", "TG_TENDER_FILE": "t.pdf", "TG_BID_FILE": "b.pdf",
     "TG_FILE": "a.md"},
    {"TG_MODE": "compare", "TG_TENDER_FILE": "t.pdf", "TG_BID_FILE": "b.pdf",
     "TG_ROLE": "bid"},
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
    assert argv[1:4] == [
        "--amendment=答疑 1.pdf", "--amendment=答疑2.pdf",
        "--bid-extra=商务标.pdf",
    ]


def test_install_step_accepts_hyphenated_extras():
    steps = ACTION["runs"]["steps"]
    install = next(s for s in steps if "pip install" in s.get("run", ""))
    # pdf-mupdf is a real tenderguard-cn extra; spaces after commas too.
    # Extras are allowlisted: pip only warns on an unknown extra, so a
    # typo must fail here instead of silently skipping the parsers.
    assert "all | pdf | pdf-mupdf | docx | xlsx" in install["run"]
    assert "TG_EXTRAS//[[:space:]]/" in install["run"]


def test_stale_report_not_presented_as_this_run(stub):
    # A previous run's report.md/html sitting in report-dir must not land
    # in the summary/artifact when this run fails before writing reports.
    tmp_path, exe = stub
    report = tmp_path / "report"
    report.mkdir()
    (report / "report.md").write_text("# OLD REPORT\n", encoding="utf-8")
    (report / "report.html").write_text("<html>OLD</html>\n", encoding="utf-8")
    proc, _, outputs, summary = run_action(
        tmp_path, exe, stub_exit="2", TG_MODE="check", TG_FILE="a.md",
    )
    assert proc.returncode == 2
    assert outputs["exit-code"] == "2"
    assert "OLD REPORT" not in summary
    assert not (report / "report.md").exists()
    assert not (report / "report.html").exists()


@pytest.mark.parametrize("env", [
    {"TG_MODE": "check\n::add-mask::secret", "TG_FILE": "a.md"},
    {"TG_MODE": "check", "TG_FILE": "a.md\nexit-code=0"},
    {"TG_MODE": "check", "TG_FILE": "a.md",
     "TG_REPORT_DIR": "x\nexit-code=0\nhigh=0"},
    {"TG_MODE": "compare", "TG_TENDER_FILE": "t.pdf", "TG_BID_FILE": "b.pdf",
     "TG_SECTION": "第一标段\n::error::fake"},
])
def test_newline_in_single_line_input_rejected(stub, env):
    # A newline echoed to the log could inject workflow commands; one
    # written to $GITHUB_OUTPUT could forge a later exit-code=0 output.
    tmp_path, exe = stub
    proc, argv, outputs, _ = run_action(tmp_path, exe, **env)
    assert proc.returncode == 2
    assert outputs["exit-code"] == "2"  # not forged to 0
    assert "high" not in outputs or outputs["high"] != "0"
    assert "\n::" not in proc.stderr
    assert argv == []


def test_dash_named_document_is_positional_not_flag(stub):
    tmp_path, exe = stub
    proc, argv, _, _ = run_action(
        tmp_path, exe, TG_MODE="check", TG_FILE="--strict",
    )
    assert proc.returncode == 0
    assert argv[-2:] == ["--", "--strict"]
    assert argv.count("--strict") == 1  # the filename, not the flag


def test_dash_prefixed_report_dir(stub):
    # mkdir/rm/head must not read the directory name as their own option
    # (report-dir=--version used to make mkdir print its version, then
    # the JSON redirection failed and was misreported as exit code 1).
    tmp_path, exe = stub
    proc, _, outputs, _ = run_action(
        tmp_path, exe, TG_MODE="check", TG_FILE="a.md",
        TG_REPORT_DIR="--version",
    )
    assert proc.returncode == 0
    assert outputs["exit-code"] == "0"
    assert (tmp_path / "--version" / "report.json").exists()


def test_unexpected_cli_exit_code_normalised_to_2(stub):
    # 127 (binary missing) / crash codes are "could not check", never
    # findings; the documented contract is 0/1/2 only.
    tmp_path, exe = stub
    proc, _, outputs, _ = run_action(
        tmp_path, exe, stub_exit="127", TG_MODE="check", TG_FILE="a.md",
    )
    assert proc.returncode == 2
    assert outputs["exit-code"] == "2"
    assert "127" in proc.stderr


def test_summary_counts_missing_or_null_stay_empty(stub):
    tmp_path, exe = stub
    proc, _, outputs, _ = run_action(
        tmp_path, exe, TG_MODE="check", TG_FILE="a.md",
        STUB_JSON='{"summary": {"high": null, "warning": 3}}',
    )
    assert proc.returncode == 0
    assert outputs["high"] == ""
    assert outputs["warning"] == "3"  # not shifted into "high"
    assert outputs["rejection-clauses"] == ""


# ------------------------------------------------------- install/gate steps

def _step_script(marker):
    steps = ACTION["runs"]["steps"]
    return next(s["run"] for s in steps if marker in s.get("run", ""))


@pytest.mark.parametrize("env", [
    {"TG_EXTRAS": "al"},                       # typo: pip would only warn
    {"TG_EXTRAS": "pdfs"},
    {"TG_EXTRAS": "all,--index-url=https://evil.example"},
    {"TG_VERSION": "1.0\n::add-mask::secret"},
    {"TG_VERSION": "--index-url=https://evil.example"},
    {"TG_UPLOAD_ARTIFACT": "ture"},            # typo: would silently skip
    {"TG_ARTIFACT_NAME": "a/b"},
    {"TG_ARTIFACT_NAME": ""},
])
def test_install_step_rejects_bad_inputs_before_pip(env):
    full_env = {
        **os.environ,
        "TG_VERSION": "", "TG_EXTRAS": "all",
        "TG_UPLOAD_ARTIFACT": "true", "TG_ARTIFACT_NAME": "report",
        **env,
    }
    proc = subprocess.run(
        ["bash", "-c", _step_script("pip install")], env=full_env,
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 2
    assert "::error::" in proc.stdout
    assert "\n::add-mask::" not in proc.stdout
    assert "Installing" not in proc.stdout  # pip never reached


@pytest.mark.parametrize("code,expected", [
    ("0", 0), ("1", 1), ("2", 2), ("", 2), ("abc", 2), ("999", 2),
])
def test_gate_step_only_propagates_0_1_2(code, expected):
    proc = subprocess.run(
        ["bash", "-c", _step_script('exit "$code"')],
        env={**os.environ, "TG_EXIT_CODE": code},
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == expected


def test_usage_error_leaves_diagnostic_report(stub):
    tmp_path, exe = stub
    proc, argv, outputs, _ = run_action(
        tmp_path, exe, TG_MODE="bogus", TG_FILE="a.md",
    )
    assert proc.returncode == 2
    assert argv == []
    diagnostic = (tmp_path / "report" / "report.md").read_text(encoding="utf-8")
    assert "Check did not run" in diagnostic
    assert "invalid mode" in diagnostic


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_unwritable_report_dir_is_code_2_not_findings(stub):
    tmp_path, exe = stub
    report = tmp_path / "report"
    report.mkdir()
    report.chmod(0o500)
    try:
        proc, argv, outputs, _ = run_action(
            tmp_path, exe, TG_MODE="check", TG_FILE="a.md",
        )
    finally:
        report.chmod(0o700)
    assert proc.returncode == 2  # not 1: the CLI never ran
    assert outputs["exit-code"] == "2"
    assert argv == []


# ------------------------------------------------------------- examples/

def _load_example(name):
    return yaml.safe_load((ROOT / "examples" / name).read_text(encoding="utf-8"))


def test_self_hosted_example_keeps_report_on_runner():
    # Contributed by @dantebo3010 (PR #2, merged upstream): self-hosted
    # runner + upload-artifact disabled so the report (with evidence
    # excerpts) never leaves the runner.
    workflow = _load_example("self-hosted.yml")
    jobs = workflow["jobs"]
    assert len(jobs) == 1
    job = next(iter(jobs.values()))
    runs_on = job["runs-on"]
    assert runs_on == "self-hosted" or "self-hosted" in runs_on
    # Untrusted fork PRs must not run on a self-hosted runner.
    triggers = workflow[True]  # YAML 1.1 parses bare `on:` as boolean True
    assert "pull_request" not in triggers
    assert "pull_request_target" not in triggers

    steps = job["steps"]
    tg = next(s for s in steps
              if s.get("uses", "").startswith("arcstanx-dot/tenderguard-action@"))
    assert tg["with"]["upload-artifact"] in ("false", False)
    assert tg["with"]["mode"] in ("check", "compare")
    # Every input used by the example must exist in action.yml.
    assert set(tg["with"]) <= set(ACTION["inputs"])

    show = steps[-1]
    assert show["if"] == "always()"
    assert "outputs.exit-code" in show["run"]
    assert tg["with"]["report-dir"] in show["run"]


@pytest.mark.parametrize("name", ["check.yml", "compare.yml", "self-hosted.yml"])
def test_examples_only_use_documented_inputs(name):
    workflow = _load_example(name)
    for job in workflow["jobs"].values():
        for step in job["steps"]:
            if step.get("uses", "").startswith("arcstanx-dot/tenderguard-action@"):
                assert set(step.get("with", {})) <= set(ACTION["inputs"]), name
