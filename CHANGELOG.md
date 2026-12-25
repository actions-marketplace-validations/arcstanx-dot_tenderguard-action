# Changelog

## Unreleased

- Examples: `examples/self-hosted.yml` (contributed by @dantebo3010 in
  PR #2, merged upstream; local copy mirrors it) — self-hosted runner
  with `upload-artifact: "false"` so the report stays on the runner,
  plus where the report lands and how to read the exit code. Example
  workflows are now covered by tests (documented inputs only;
  self-hosted example must not trigger on pull requests). README gains
  a contributors wall. No action behaviour change; still the `v1` line.

- Hardening (audit): stale reports from a previous run are cleared before
  checking so a failed run cannot present an old report in the summary or
  artifact; single-line inputs containing CR/LF are rejected and raw input
  is no longer echoed in `::error::` lines (workflow-command / step-output
  injection); document paths are passed after `--` with `--flag=value`
  options so dash-named files are not read as CLI flags; a CLI exit code
  outside 0/1/2 is normalised to 2; `extras` is allowlisted (pip only
  warns on an unknown extra), and `upload-artifact` / `artifact-name` are
  validated before install; inputs for the other mode, empty
  `mode`/`strict`/`report-dir`, and `report-dir: .` are usage errors
  instead of being silently ignored. Docs: clarified that the report
  (with evidence excerpts) is uploaded as an artifact by default.

## v1 — 2026-12-17

- Initial composite action: `check` (single document, `--role`) and
  `compare` (tender vs bid, amendments, extra bid files, section) modes.
- Installs `tenderguard-cn` from PyPI (version/extras pinnable), produces
  Markdown/JSON/HTML reports, writes the report to the job summary,
  uploads it as an artifact even on failure, and propagates the CLI exit
  code (0/1/2) unchanged.
- Examples, fictional sample documents, unit tests for `action.yml`
  structure and `scripts/run.sh` command assembly, and a self-test CI
  workflow.
