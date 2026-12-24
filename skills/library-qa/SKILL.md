---
name: library-qa
description: 科研知识库问答技能：先盘点资料库（文件、元数据、目录、重复文件、版本关系、权限与缺口），再以可逐字复核的原文引用回答问题；证据不足、来源受限或权威资料互相矛盾时给出诚实状态与不确定项，并用 verify 对结果自查。适用于科研资料管理、版本核对与带出处的知识库问答任务。
keywords: [research library, source-linked question answering, citation verification, provenance, metadata, duplicate detection, version control, uncertainty, offline, deterministic]
---

# library-qa

## 用途与适用条件

当输入是一个科研资料库（可混合 Markdown、TXT、CSV/TSV、JSON/JSONL、HTML、XML、DOCX/XLSX/PPTX、PDF 等）并附带问题与输出契约时，本技能产出可独立复核的 `result.json`：

1. **资料盘点**：目录层级、文件类型、元数据字段、重复文件（SHA-256 相同）、别名、版本族与版本差异、权限与来源、缺口（缺失/受限/扫描件无文字层/加密/空文件等）。
2. **带出处的问答**：每个结论都引用原文片段，并给出文件路径、版本、段落序号、行号/页码/JSON 指针与字符偏移，可被第三方重新抽取核对。
3. **诚实的不确定性**：证据不足时 `insufficient` 并列出缺失关键词；权威资料互相矛盾时 `conflict` 并同时列出双方原文，不强行裁决；受限文件永不读取内容。
4. **自查**：`verify` 独立重扫资料库与重抽取文本，逐条核对清单、哈希、引用偏移与状态一致性。

所有脚本仅用 Python 3.10+ 标准库，离线、确定性、排序稳定、UTF-8 无 BOM。不读取账号凭据或无关文件，不臆造缺失数据。

## 输入与环境

- 官方运行环境：原始输入为 `/input/case.json` 与 `/input/task.md`，技能安装在 `/skills/weekly-skill`，工作目录 `/app/work`，最终产物写入 `/app/output`（含 `result.json`，保留输出契约全部字段并带 `case_id`）。
- `case.json` 的字段名会自动识别（`library`/`library_root`/`docs_dir` 等、`files`/`documents`/`entries`、`metadata`、`aliases`、`permissions`、`questions`/`queries`、`output_contract`/`contract`）。资料库根目录下的 `metadata.json`/`manifest.json`/`index.json` 等清单会被当成角色清单读取，不计入文档清单。
- 额外识别：`searches`（既作为检索请求生成 `search_results` 回填，也按问题作答）、`version_notes`/`admin_version_notes`/`version_relations`（管理员版本说明，参与版本权威判定并写入 `library.admin_version_notes`）、`operations`/`operation_requests`（要求的索引/整理/恢复操作）。
- 若输入结构无法识别，命令会以非零退出码结束并打印可读诊断（`library-qa error: ...`），不会静默伪造结果。
- 零参数运行 `python -B /skills/weekly-skill/scripts/lq.py` 等价于 `run`，默认使用沙箱路径 `/input/case.json` → `/app/output`（POSIX；不可用时回退相对路径 `case.json`/`output`）。无论输入报错还是内部异常，`run` 都会先/再落盘一份结构完整、诚实标注 `partial`/`blocked` 的 `result.json`（输入错误返回 2，内部错误写出诚实结果后返回 0）。

## 工作流程

在 `/app/work` 下执行（脚本路径以实际安装目录为准，官方环境为 `/skills/weekly-skill/scripts/lq.py`）：

```bash
# 1) 先看 case 解析结果与资料库清单
python -B /skills/weekly-skill/scripts/lq.py inspect /input/case.json
python -B /skills/weekly-skill/scripts/lq.py scan /input/case.json --out /app/work/scan.json

# 2) 自动生成 /app/output/result.json 与 report.md，并内置自查
python -B /skills/weekly-skill/scripts/lq.py run /input/case.json --out /app/output
# 零参数（官方环境默认 /input/case.json → /app/output）
python -B /skills/weekly-skill/scripts/lq.py

# 3) 如需补充由你亲自核对过的答案，写 answers.json 后叠加（会先校验再写回并重新自查）
python -B /skills/weekly-skill/scripts/lq.py overlay /input/case.json --result /app/output/result.json --answers /app/work/answers.json --out /app/output

# 4) 交付前自查
python -B /skills/weekly-skill/scripts/lq.py verify /input/case.json --result /app/output/result.json

# 5) 自造样例演示与朴素基线对照
python -B /skills/weekly-skill/scripts/lq.py demo --out /app/work/demo
python -B /skills/weekly-skill/scripts/lq.py bench /input/case.json --out /app/work/bench.json
```

- `run` 启动时先写一份诚实占位（`run_in_progress`），结束后写入完整 `result.json`（含原始契约全部字段与 `case_id`）与 `report.md`，并在同一输出目录写出辅助清单 `inventory.json`、`catalog.json`、`index.json`、`answers.json`、`recovery_plan.json`；输入资料库始终只读；随后运行自查并把核对摘要写入 `run_log.verify`，自查失败时状态降为 `partial` 并附带 `self_verify_failed` 不确定项。
- 若任务要求尽快产生半成品，可在 `/app/output/result.json` 先写入诚实状态（如 `status: partial` 并说明未完成部分），再迭代补全；不要把未完成写成完成。
- `--library DIR` 可显式指定资料库根目录（覆盖 case 中的路径）；`--answers FILE` 可在 `run` 时直接叠加人工答案。

## 输出契约与状态

`result.json` 顶层字段（顺序固定）：`schema_version`、`skill`、`case_id`、`status`、`library`、`questions`、`citations`、`operations`、`operation_requests`、`failures_and_recovery`、`uncertainty`、`contract_coverage`、`contract_fields`、`run_log`、`limitations`，以及契约要求的别名/回填字段。

- 输出契约要求的字段若与上述字段同名则直接满足；常见别名（`answers`→`questions`、`sources`→`citations`、`inventory`→`library`、`uncertainties`→`uncertainty`、`errors`/`recovery`→`failures_and_recovery`、`changes`/`logs`→`operations`）会复制对应内容；其余字段按字段名关键词回填（`version_notes`→`library.admin_version_notes`、`version_groups`/`duplicates`/`aliases`/`provenance`/`directories`/`gaps`/`file_types` 等取 `library` 子字段；`metadata`、`permissions`、`index`、`search_results`、`recovery`、`summary` 按需派生），`contract_coverage` 记 `derived_from:<区块>` 并可用契约 `template` 适配列表/对象形态；仍无法满足的字段才写 `null` 占位，状态置 `partial` 并记录 `contract_field_unfilled`，绝不伪造。
- 题目状态：`answered`（权威证据充分）、`partial`（部分覆盖，附 `partial_coverage`）、`conflict`（跨文档数值/极性矛盾，附 `evidence_conflict` 与双方引用）、`insufficient`（证据不足/受限/无文字层，附原因与缺失词）。
- 版本权威：同 `doc_id` 或同基名的版本族中，显式 active 状态或最高干净版本为当前版；旧版/草稿默认不参与检索，仅在问题含历史意图（如 first version、旧版）或显式指定版本时使用，并标记 `historical` 与不确定项。
- 重复与别名：SHA-256 相同的文件归并到一个代表文件，副本不参与检索；别名（清单/元数据 `alias_of`）重定向到目标。
- 权限：受限文件只报告路径、大小、哈希状态 `skipped_permission` 与元数据，绝不读取内容；相关提问会得到 `permission_restricted` 缺口与 `insufficient`。
- 缺口：`permission_restricted`、`scanned_no_text`、`encrypted_pdf`、`missing_file`、`empty_file`、`unreadable_file` 等，记录在 `library.gaps` 与 `failures_and_recovery`。

## 要求的操作（operation_requests）

- `case.json` 中的 `operations`/`operation_requests` 逐条分类：只读或索引类请求映射为管线步骤（`performed`）；删除、重命名、移动、合并、去重、修复、归档等修改类请求**不改动输入资料库**，只在 `<out>/recovered_library/` 下对可读且非受限文件的暂存副本演练（`performed_staged`，记录每次变更的路径与 SHA-256、`staged_root`、`input_untouched: true`，受限文件不复制）；无法分类或超出限制的请求记为 `unsupported`/`planned_staged`，状态降为 `partial` 并记 `operation_request_limited`。
- 每条请求结果写入顶层 `operation_requests`、`operations`（`requested_operation` 步骤）、`failures_and_recovery.recoveries` 与 `run_log.requested_operations`，并在 `report.md` 的 Requested operations 表展示。

## 叠加人工答案（overlay）

`answers.json` 为 `{"answers": [...]}` 或列表，每条含 `id`、`status`、`answer`、`short_answer`、`claims`、`uncertainties`。每个 claim 的 `citations` 可以是：

- `{"citation_id": "c003"}`：复用同一问题已有引用；
- `{"file": "active/report.md", "quote": "Soil pH averaged 5.4.", "locator": {"paragraph": 5}}`：新引用，`quote` 必须是该文件对应段落文本中的**逐字子串**，否则拒绝（退出码 2，不写回）；受限文件或非可检索文件同样拒绝。

`overlay` 会重算段落内字符偏移、引用编号、顶层 `citations` 列表、`operations` 与 `uncertainty`，并重新 `verify` 通过后才写盘。

## 自查与基线

- `verify`：独立重扫与重抽取，核对 `case_id`、契约字段、逐文件记录（大小/哈希/权限/权威/版本状态）、重复与版本引用完整性、每条引用的哈希/段落/定位符/逐字子串/字符偏移、claim 与 citation 关联、各状态与不确定项一致性。发现问题以退出码 1 报告。
- `bench`：同一标签集上对比朴素基线（不分版本/重复、按行词重叠取首行、永远 answered、无哈希与偏移）与本技能，输出 Markdown 指标表。

## 参考文件

- `references/rules.md`：判定规则、缺口与不确定项代码表、冲突检测与引用定位细节。
- `references/contract.md`：输入自动识别键、`result.json` 结构与字段说明、退出码。
- `assets/sample/`：自造虚构样例（Aldergrove 苔藓微气候研究，所有内容均为虚构），用于演示与自测，不代表官方评分。

## 已知限制

- 仅离线标准库抽取：无文字层的扫描 PDF 报告为 `scanned_no_text` 缺口（除非存在同名 `.txt`/`.ocr.txt`/`.pdf.txt` 或系统有 `pdftotext`）。
- 检索为词法匹配（BM25 风格加权 + 轻量词干 + 中文二元组）；同义改写或纯跨语言提问会诚实地判为 `insufficient` 而不是猜测。
- 冲突检测基于跨文档数值断言与短句极性；细微的定性矛盾可能漏检。
