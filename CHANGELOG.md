# Changelog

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
