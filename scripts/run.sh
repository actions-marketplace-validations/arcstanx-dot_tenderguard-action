#!/usr/bin/env bash
# TenderGuard-CN GitHub Action runner.
#
# Reads TG_* environment variables (set from action inputs in action.yml),
# assembles the `tenderguard` CLI command, runs it once, and produces:
#   <report-dir>/report.md    Markdown report
#   <report-dir>/report.json  JSON report (CLI stdout, pure JSON)
#   <report-dir>/report.html  single-file HTML report
# It appends the Markdown report to $GITHUB_STEP_SUMMARY (truncated),
# writes step outputs to $GITHUB_OUTPUT, and exits with the CLI exit code
# unchanged: 0 pass, 1 findings at/above --fail-on (or partial coverage
# with --strict), 2 usage error / document could not be fully parsed.
#
# Inputs arrive via the environment, never interpolated into shell code,
# so file paths with spaces or shell metacharacters are passed as single
# argv entries.

set -uo pipefail

mode="${TG_MODE:-check}"
file="${TG_FILE:-}"
role="${TG_ROLE:-auto}"
tender_file="${TG_TENDER_FILE:-}"
bid_file="${TG_BID_FILE:-}"
amendment_files="${TG_AMENDMENT_FILES:-}"
bid_extra_files="${TG_BID_EXTRA_FILES:-}"
section="${TG_SECTION:-}"
fail_on="${TG_FAIL_ON:-high}"
strict="${TG_STRICT:-false}"
report_dir="${TG_REPORT_DIR:-tenderguard-report}"
bin="${TG_BIN:-tenderguard}"

report_md="${report_dir}/report.md"
report_json="${report_dir}/report.json"
report_html="${report_dir}/report.html"

write_output() {
  local key="$1" value="$2"
  if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf '%s=%s\n' "$key" "$value" >>"$GITHUB_OUTPUT"
  else
    printf '%s=%s\n' "$key" "$value"
  fi
}

fail_usage() {
  echo "::error::$1" >&2
  write_output "exit-code" "2"
  write_output "report-md" "$report_md"
  write_output "report-json" "$report_json"
  write_output "report-html" "$report_html"
  exit 2
}

case "$mode" in
  check | compare) ;;
  *) fail_usage "invalid mode '${mode}' (expected: check, compare)" ;;
esac

case "$fail_on" in
  high | warning | never) ;;
  *) fail_usage "invalid fail-on '${fail_on}' (expected: high, warning, never)" ;;
esac

case "$strict" in
  true | false) ;;
  *) fail_usage "invalid strict '${strict}' (expected: true, false)" ;;
esac

cmd=("$bin")

if [[ "$mode" == "check" ]]; then
  case "$role" in
    auto | tender | bid | amendment | report | template) ;;
    *) fail_usage "invalid role '${role}' (expected: auto, tender, bid, amendment, report, template)" ;;
  esac
  [[ -n "$file" ]] || fail_usage "mode=check requires the 'file' input"
  cmd+=(check "$file" --role "$role")
else
  [[ -n "$tender_file" ]] || fail_usage "mode=compare requires the 'tender-file' input"
  [[ -n "$bid_file" ]] || fail_usage "mode=compare requires the 'bid-file' input"
  cmd+=(compare "$tender_file" "$bid_file")
  while IFS= read -r line; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -n "$line" ]] || continue
    cmd+=(--amendment "$line")
  done <<<"$amendment_files"
  while IFS= read -r line; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -n "$line" ]] || continue
    cmd+=(--bid-extra "$line")
  done <<<"$bid_extra_files"
  if [[ -n "$section" ]]; then
    cmd+=(--section "$section")
  fi
fi

cmd+=(--fail-on "$fail_on")
if [[ "$strict" == "true" ]]; then
  cmd+=(--strict)
fi
cmd+=(--json --out "$report_md" --html "$report_html")

mkdir -p "$report_dir" || fail_usage "cannot create report directory '${report_dir}'"

echo "Running: ${cmd[*]}"
# With --json the CLI keeps stdout pure JSON; human notices go to stderr.
"${cmd[@]}" >"$report_json"
code=$?

# If the CLI died before writing JSON (e.g. unreadable document), stdout may
# be empty or partial; keep whatever exists for debugging but do not invent
# a report.
high="" warning="" rejection=""
if [[ -s "$report_json" ]]; then
  read -r high warning rejection <<<"$(
    python3 - "$report_json" <<'PY' 2>/dev/null || true
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as fh:
        summary = json.load(fh).get("summary", {})
    print(summary.get("high", ""), summary.get("warning", ""),
          summary.get("rejection_clauses", ""))
except Exception:
    pass
PY
  )"
fi

if [[ -n "${GITHUB_STEP_SUMMARY:-}" && -s "$report_md" ]]; then
  {
    echo "## TenderGuard-CN report (exit code ${code})"
    echo
    # Job summaries are capped at 1 MiB; keep well under it.
    head -c 100000 "$report_md"
    echo
    if [[ $(wc -c <"$report_md") -gt 100000 ]]; then
      echo "_Report truncated in the summary; download the artifact for the full report._"
    fi
  } >>"$GITHUB_STEP_SUMMARY"
fi

write_output "exit-code" "$code"
write_output "report-md" "$report_md"
write_output "report-json" "$report_json"
write_output "report-html" "$report_html"
write_output "high" "$high"
write_output "warning" "$warning"
write_output "rejection-clauses" "$rejection"

echo "TenderGuard finished with exit code ${code} (high=${high:-?}, warning=${warning:-?}, rejection-clauses=${rejection:-?})"
exit "$code"
