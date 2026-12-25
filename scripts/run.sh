#!/usr/bin/env bash
# TenderGuard-CN GitHub Action runner.
#
# Reads TG_* environment variables (set from action inputs in action.yml),
# assembles the `tenderguard` CLI command, runs it once, and produces:
#   <report-dir>/report.md    Markdown report
#   <report-dir>/report.json  JSON report (CLI stdout, pure JSON)
#   <report-dir>/report.html  single-file HTML report
# It appends the Markdown report to $GITHUB_STEP_SUMMARY (truncated),
# writes step outputs to $GITHUB_OUTPUT, and exits with the CLI exit code:
# 0 pass, 1 findings at/above --fail-on (or partial coverage with
# --strict), 2 usage error / document could not be fully parsed. A CLI
# exit code outside 0/1/2 (crash, killed, binary missing) is normalised
# to 2 so "could not check" is never misreported as findings (1).
#
# Inputs arrive via the environment, never interpolated into shell code,
# so file paths with spaces or shell metacharacters are passed as single
# argv entries. Option values use --flag=value form and positional paths
# go after `--`, so a document literally named e.g. `--strict` is still
# treated as a path, not as a CLI flag. Single-line inputs containing
# CR/LF are rejected: a newline in a value echoed to the log or written
# to $GITHUB_OUTPUT could otherwise inject workflow commands or forge
# step outputs (e.g. a fake exit-code=0 after the real one).

set -uo pipefail

# Defaults apply only when the variable is unset; an explicitly empty
# input (mode: "", report-dir: "", ...) is a usage error below, not a
# silent fallback that would disagree with the upload-artifact path.
mode="${TG_MODE-check}"
file="${TG_FILE:-}"
role="${TG_ROLE-auto}"
tender_file="${TG_TENDER_FILE:-}"
bid_file="${TG_BID_FILE:-}"
amendment_files="${TG_AMENDMENT_FILES:-}"
bid_extra_files="${TG_BID_EXTRA_FILES:-}"
section="${TG_SECTION:-}"
fail_on="${TG_FAIL_ON-high}"
strict="${TG_STRICT-false}"
report_dir="${TG_REPORT_DIR-tenderguard-report}"
bin="${TG_BIN:-tenderguard}"

report_md="${report_dir}/report.md"
report_json="${report_dir}/report.json"
report_html="${report_dir}/report.html"

write_output() {
  local key="$1" value="$2"
  # Defence in depth: never let a value break out of its key=value line.
  value="${value//$'\r'/}"
  value="${value//$'\n'/}"
  if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf '%s=%s\n' "$key" "$value" >>"$GITHUB_OUTPUT"
  else
    printf '%s=%s\n' "$key" "$value"
  fi
}

fail_usage() {
  local msg="$1"
  # One physical line only, so user input in the message cannot inject
  # further workflow commands (::add-mask::, ::stop-commands::, ...).
  msg="${msg//$'\r'/ }"
  msg="${msg//$'\n'/ }"
  echo "::error::${msg}" >&2
  # Once the report directory exists, leave a diagnostic report so the
  # uploaded artifact explains why no check ran instead of being absent.
  if [[ -d "$report_dir" ]]; then
    { printf '# TenderGuard-CN\n\nCheck did not run: %s\n' "$msg" >"$report_md"; } 2>/dev/null || true
  fi
  write_output "exit-code" "2"
  write_output "report-md" "$report_md"
  write_output "report-json" "$report_json"
  write_output "report-html" "$report_html"
  exit 2
}

reject_newlines() {
  # $1 = input name, $2 = value
  case "$2" in
    *$'\n'* | *$'\r'*)
      fail_usage "input '$1' must be a single line (CR/LF not allowed)" ;;
  esac
}

reject_newlines "mode" "$mode"
reject_newlines "file" "$file"
reject_newlines "role" "$role"
reject_newlines "tender-file" "$tender_file"
reject_newlines "bid-file" "$bid_file"
reject_newlines "section" "$section"
reject_newlines "fail-on" "$fail_on"
reject_newlines "strict" "$strict"
reject_newlines "report-dir" "$report_dir"

# Validate and prepare the report directory first, and delete any stale
# reports from a previous run: if this run then fails (usage error or
# unparseable document), the job summary and the uploaded artifact must
# not present an old report as this run's result.
case "$report_dir" in
  "")
    fail_usage "input 'report-dir' must not be empty" ;;
  "." | "./" | "/")
    fail_usage "input 'report-dir' must be a dedicated directory, not '${report_dir}' (the whole workspace would be uploaded as the report artifact)" ;;
esac
mkdir -p -- "$report_dir" || fail_usage "cannot create report directory '${report_dir}'"
rm -f -- "$report_md" "$report_json" "$report_html" \
  || fail_usage "cannot clear stale reports in '${report_dir}'"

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
extra_opts=()

if [[ "$mode" == "check" ]]; then
  case "$role" in
    auto | tender | bid | amendment | report | template) ;;
    *) fail_usage "invalid role '${role}' (expected: auto, tender, bid, amendment, report, template)" ;;
  esac
  [[ -n "$file" ]] || fail_usage "mode=check requires the 'file' input"
  # Inputs for the other mode are not silently ignored: a section or
  # tender file set in check mode would otherwise check the wrong scope
  # and could pass.
  [[ -z "$tender_file" && -z "$bid_file" && -z "$amendment_files" \
     && -z "$bid_extra_files" && -z "$section" ]] \
    || fail_usage "mode=check does not use tender-file/bid-file/amendment-files/bid-extra-files/section; remove them or use mode=compare"
  cmd+=(check "--role=${role}")
  positionals=("$file")
else
  [[ -z "$file" ]] \
    || fail_usage "mode=compare does not use the 'file' input; remove it or use mode=check"
  [[ "$role" == "auto" ]] \
    || fail_usage "mode=compare does not use the 'role' input; remove it or use mode=check"
  [[ -n "$tender_file" ]] || fail_usage "mode=compare requires the 'tender-file' input"
  [[ -n "$bid_file" ]] || fail_usage "mode=compare requires the 'bid-file' input"
  cmd+=(compare)
  while IFS= read -r line; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -n "$line" ]] || continue
    extra_opts+=("--amendment=${line}")
  done <<<"$amendment_files"
  while IFS= read -r line; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -n "$line" ]] || continue
    extra_opts+=("--bid-extra=${line}")
  done <<<"$bid_extra_files"
  if [[ -n "$section" ]]; then
    extra_opts+=("--section=${section}")
  fi
  positionals=("$tender_file" "$bid_file")
fi

# ${extra_opts[@]+...} keeps empty-array expansion safe on bash 3.2 (macOS) under set -u.
cmd+=(${extra_opts[@]+"${extra_opts[@]}"} "--fail-on=${fail_on}")
if [[ "$strict" == "true" ]]; then
  cmd+=(--strict)
fi
cmd+=(--json "--out=${report_md}" "--html=${report_html}" -- "${positionals[@]}")

# Pre-create the JSON file so a redirection failure (read-only directory,
# full disk) is reported as usage error 2 here instead of surfacing as
# exit code 1 ("findings") from the failed redirection below.
{ : >"$report_json"; } 2>/dev/null || fail_usage "cannot write '${report_json}'"

printf 'Running:'
printf ' %q' "${cmd[@]}"
printf '\n'
# With --json the CLI keeps stdout pure JSON; human notices go to stderr.
"${cmd[@]}" >"$report_json"
code=$?

case "$code" in
  0 | 1 | 2) ;;
  *)
    echo "::error::tenderguard exited with unexpected code ${code} (crash, killed, or binary not found); reporting exit code 2 (could not check)" >&2
    code=2
    ;;
esac

# If the CLI died before writing JSON (e.g. unreadable document), stdout may
# be empty or partial; keep whatever exists for debugging but do not invent
# a report. Only genuine integers become outputs; a missing/null/string
# count stays empty instead of shifting into the wrong output.
high="" warning="" rejection=""
if [[ -s "$report_json" ]]; then
  IFS='|' read -r high warning rejection <<<"$(
    python3 - "$report_json" <<'PY' 2>/dev/null || true
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as fh:
        summary = json.load(fh).get("summary", {})
    def count(key):
        value = summary.get(key)
        return str(value) if isinstance(value, int) and not isinstance(value, bool) else ""
    print("|".join(count(k) for k in ("high", "warning", "rejection_clauses")))
except Exception:
    pass
PY
  )"
fi

if [[ -n "${GITHUB_STEP_SUMMARY:-}" && -s "$report_md" ]]; then
  {
    echo "## TenderGuard-CN report (exit code ${code})"
    echo
    # Job summaries are capped at 1 MiB; keep well under it. Decode with
    # errors="ignore" so the byte cut never splits a multi-byte character.
    python3 - "$report_md" <<'PY' 2>/dev/null || head -c 100000 -- "$report_md"
import sys
with open(sys.argv[1], "rb") as fh:
    sys.stdout.write(fh.read(100000).decode("utf-8", "ignore"))
PY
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
