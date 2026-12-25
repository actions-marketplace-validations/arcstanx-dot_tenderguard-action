# TenderGuard-CN GitHub Action

在 CI 里自动检查中文招投标文件：废标风险、全文一致性冲突、占位符残留，
每条发现带原文证据。基于 [TenderGuard-CN](https://github.com/arcstanx-dot/tenderguard-cn)
（PyPI: `tenderguard-cn`），离线确定性规则：引擎不把文档发给任何外部服务、不调外部 API、无需 API Key（安装引擎需从 PyPI 下载；报告默认上传为 artifact，见隐私提醒）。

> ⚠️ 隐私提醒：GitHub-hosted runner 会检出你的仓库文件；报告（含原文证据摘录）
> 默认写入 job summary 并上传为 workflow artifact，能看到该 workflow run 的人
> 就能看到报告。真实标书请放在**私有仓库**，或使用 self-hosted runner 并设
> `upload-artifact: "false"`；不要把含敏感信息的标书提交到公开仓库。

![TenderGuard Action 引擎真实输出：对照覆盖表与高危发现](assets/demo.png)

*真实运行输出（虚构样例）：CI 里同一份报告写入 job summary 并上传 artifact，`fail-on: high` 可拦截 PR。*

## 项目事实 / At a glance

| | |
| --- | --- |
| 版本 Version | v1，已上 GitHub Marketplace（TenderGuard-CN Check） |
| 引擎 Engine | [TenderGuard-CN](https://github.com/arcstanx-dot/tenderguard-cn)（PyPI，207 测试） |
| 测试 Tests | 55 个自动化测试 + CI 自测样例 |
| 隐私 Privacy | 离线确定性规则，不调外部 API、无需 API Key |
| 机器可读摘要 | [`llms.txt`](llms.txt) · [`CITATION.cff`](CITATION.cff) |

## 快速开始

单文件检查（投标文件形式要件、占位符、金额大小写等）：

```yaml
name: TenderGuard check
on: [push, pull_request]

jobs:
  check-bid:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: arcstanx-dot/tenderguard-action@v1
        with:
          mode: check
          file: docs/bid.docx
          role: bid
          fail-on: high
```

招投标对照（限价 vs 总价、工期、保证金、关键人员逐项核对，可带答疑文件）：

```yaml
      - uses: arcstanx-dot/tenderguard-action@v1
        with:
          mode: compare
          tender-file: docs/tender.pdf
          bid-file: docs/bid.pdf
          amendment-files: |
            docs/amendment-1.pdf
          section: 第一标段
          fail-on: high
          strict: "true"
```

完整示例见 [`examples/check.yml`](examples/check.yml)、
[`examples/compare.yml`](examples/compare.yml) 与
[`examples/self-hosted.yml`](examples/self-hosted.yml)（self-hosted
runner + `upload-artifact: "false"`，报告不离开内网 runner，由
[@dantebo3010](https://github.com/dantebo3010) 在 PR #2 贡献并已合并）；虚构样例文档在
[`examples/sample-tender.md`](examples/sample-tender.md) /
[`examples/sample-bid.md`](examples/sample-bid.md)（故意埋了超限价、
大小写不一致、工期超期与占位符）。

## 它做了什么

1. `actions/setup-python` 装 Python（默认 3.12，可调）。
2. `pip install tenderguard-cn[all]`（PDF/DOCX/XLSX 解析；可 pin 版本）。
3. 运行一次检查，同时产出 `report.md` / `report.json` / `report.html`。
4. Markdown 报告写入 job summary；报告目录上传为 artifact
   （**有报告时检查失败也会上传**，方便下载复盘；用法错误会生成一份
   说明原因的诊断报告。artifact 上传本身失败也会使 job 失败）。
5. 退出码原样透传，job 的成败与 CLI 一致：

| 退出码 | 含义 |
| --- | --- |
| `0` | 通过：无达到 `fail-on` 等级的发现 |
| `1` | 有达到 `fail-on` 等级的发现；或 `strict` 下覆盖不完整 |
| `2` | 用法错误，或文档解析不完整（如扫描件 PDF）无法给出结论 |

`fail-on: never` 时只报告不拦截发现，但解析不完整仍以 `2` 失败——
“没查成”永远不会被当成“查过了没问题”。CLI 若以 0/1/2 以外的码退出
（崩溃、被杀、二进制缺失），action 归一化为 `2`，不会误报成有发现。

## 输入

| 输入 | 默认 | 说明 |
| --- | --- | --- |
| `mode` | `check` | `check` 单文件 / `compare` 招投标对照 |
| `file` | — | `check` 的文件路径（PDF/DOCX/XLSX/TXT/MD/CSV） |
| `role` | `auto` | `auto` / `tender` / `bid` / `amendment` / `report` / `template`；投标专属规则仅对 `bid` 执行 |
| `tender-file` | — | `compare` 的招标文件 |
| `bid-file` | — | `compare` 的投标文件 |
| `amendment-files` | — | 答疑/变更文件，一行一个路径 |
| `bid-extra-files` | — | 附加投标文件（商务标/技术标等），一行一个路径 |
| `section` | — | 标段，如 `第一标段` |
| `fail-on` | `high` | `high` / `warning` / `never` |
| `strict` | `false` | 覆盖不完整（字段未抽到/未检查）时也失败 |
| `version` | 最新 | pin 的 `tenderguard-cn` 版本，如 `0.4.0` |
| `extras` | `all` | PyPI extras：`all` / `pdf` / `pdf-mupdf` / `docx` / `xlsx`，逗号分隔；空 = 仅 TXT/MD/CSV |
| `python-version` | `3.12` | 传给 `actions/setup-python` |
| `report-dir` | `tenderguard-report` | 报告输出目录 |
| `upload-artifact` | `true` | 是否上传报告 artifact |
| `artifact-name` | `tenderguard-report` | artifact 名称 |

## 输出

| 输出 | 说明 |
| --- | --- |
| `exit-code` | CLI 退出码（0/1/2，见上表） |
| `report-md` / `report-json` / `report-html` | 三份报告的路径 |
| `high` / `warning` / `rejection-clauses` | 高危 / 提醒 / 废标条款数量（无报告时为空） |

```yaml
      - id: tg
        uses: arcstanx-dot/tenderguard-action@v1
        with:
          file: docs/bid.docx
          role: bid
          fail-on: never
      - run: echo "high=${{ steps.tg.outputs.high }} exit=${{ steps.tg.outputs.exit-code }}"
```

## 本地开发

```bash
python -m pip install pytest pyyaml
python -m pytest tests -q
```

测试覆盖 `action.yml` 结构与 `scripts/run.sh` 的命令拼装、退出码透传、
输出与 summary（用 stub 二进制，不联网）。仓库 CI 还会用虚构样例
自测 action 本身（`fail-on: never`）。

## 说明与边界

- 检查是确定性规则 + 原文证据，结论供人工复核，不替代人工审标。
- 扫描件 PDF 若无文本层会解析不完整并以退出码 `2` 失败，不会误报通过。
- 引擎能力与规则细节见 [TenderGuard-CN](https://github.com/arcstanx-dot/tenderguard-cn)。

## 贡献者 / Contributors

感谢每一位真实贡献者（按合并顺序）：

- [@dantebo3010](https://github.com/dantebo3010) — PR #2：
  [`examples/self-hosted.yml`](examples/self-hosted.yml)，
  self-hosted runner + 关闭 artifact 上传的完整示例，
  让含证据摘录的报告留在内网 runner 上。

想贡献？先看 open issues（带 `good first issue` 标签的适合上手），
一个 PR 只做一件事，附测试或可复现的虚构样例；真实标书内容不要
贴进 issue/PR。

## License

[MIT](LICENSE)

---

# TenderGuard-CN GitHub Action (English)

Run offline compliance checks for Chinese tender/bid documents in CI:
rejection （废标） risks, cross-document inconsistencies, and leftover
placeholders — every finding with source evidence. Powered by
[TenderGuard-CN](https://github.com/arcstanx-dot/tenderguard-cn)
(PyPI: `tenderguard-cn`). Deterministic rules only: the engine sends
documents to no external service, calls no external APIs, and needs no
API key (installing the engine downloads from PyPI; the report is
uploaded as a workflow artifact by default — see the privacy note).

> ⚠️ Privacy: GitHub-hosted runners check out your repository, and the
> report (with source-evidence excerpts) is written to the job summary
> and uploaded as a workflow artifact by default — anyone who can see
> the workflow run can see the report. Keep real bid documents in a
> **private repository**, or use a self-hosted runner with
> `upload-artifact: "false"`; never commit sensitive documents to a
> public repo.

## Quick start

Single-document check:

```yaml
name: TenderGuard check
on: [push, pull_request]

jobs:
  check-bid:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: arcstanx-dot/tenderguard-action@v1
        with:
          mode: check
          file: docs/bid.docx
          role: bid
          fail-on: high
```

Tender-vs-bid comparison (price cap vs total, duration, deposit, key
personnel; amendments supported): see `mode: compare` in the Chinese
section above and [`examples/compare.yml`](examples/compare.yml).

## What it does

1. Sets up Python (`actions/setup-python`, default 3.12).
2. Installs `tenderguard-cn[all]` from PyPI (version pinnable).
3. Runs one check producing `report.md`, `report.json`, and `report.html`.
4. Writes the Markdown report to the job summary and uploads the report
   directory as an artifact — **even when the check fails**, as long as
   a report exists (usage errors produce a diagnostic report; an
   artifact-upload failure itself also fails the job).
5. Propagates the CLI exit code unchanged:

| Exit code | Meaning |
| --- | --- |
| `0` | Pass: no findings at/above `fail-on` |
| `1` | Findings at/above `fail-on`, or partial coverage with `strict` |
| `2` | Usage error, or the document could not be fully parsed |

With `fail-on: never` findings never fail the job, but an unparseable
document still fails with `2` — "could not check" is never reported as
"checked and clean". A CLI exit code outside 0/1/2 (crash, killed,
missing binary) is normalised to `2`.

Inputs and outputs are documented in the tables above (input names are
language-neutral). Local development: `pip install pytest pyyaml &&
python -m pytest tests -q`.

## Contributors

- [@dantebo3010](https://github.com/dantebo3010) — PR #2:
  [`examples/self-hosted.yml`](examples/self-hosted.yml), the
  self-hosted runner example with artifact upload disabled so reports
  (with evidence excerpts) stay on your own runner.

Contributions welcome: start from the open issues (`good first issue`
is a good entry point), one change per PR, with tests or a fictional
reproduction sample — never paste real bid documents.

## License

[MIT](LICENSE)
