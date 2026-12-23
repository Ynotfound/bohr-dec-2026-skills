---
name: library-qa
description: "科研知识库问答技能：先盘点资料库（文件、元数据、目录、重复文件、版本关系、权限与缺口），再以可逐字复核的原文引用回答问题；每条结论绑定到可核验的来源定位与逐字引句，证据不足时明确拒答并说明缺失关键词与仍需核查的文档，来源受限或权威资料互相矛盾时给出诚实状态与不确定项，并用 verify 对结果自查。适用于科研资料管理、版本核对与带出处的知识库问答任务。"
keywords: [research library, source-linked question answering, citation verification, provenance, metadata, duplicate detection, version control, uncertainty, offline, deterministic]
---

# library-qa

## 用途与适用条件

当输入是一个科研资料库（可混合 Markdown、TXT、CSV/TSV、JSON/JSONL、HTML、XML、DOCX/XLSX/PPTX、PDF 等）并附带问题与输出契约时，本技能产出可独立复核的 `result.json`：

1. **资料盘点**：目录层级、文件类型、元数据字段、重复文件（SHA-256 相同）、别名、版本族与版本差异、权限与来源、缺口（缺失/受限/扫描件无文字层/加密/空文件等）。
2. **带出处的问答**：每个结论都引用原文片段，并给出文件路径、版本、段落序号、行号/页码/JSON 指针与字符偏移，可被第三方重新抽取核对。
3. **诚实的不确定性**：证据不足时 `insufficient` 并列出缺失关键词；权威资料互相矛盾时 `conflict` 并同时列出双方原文，不强行裁决；受限文件永不读取内容。
4. **自查**：`verify` 独立重扫资料库与重抽取文本，逐条核对清单、哈希、引用偏移与状态一致性。
5. **结构化输入**：支持 case 中的版本/行政备注、检索请求、操作请求与输出契约；请求变更资料库的操作一律只读拒绝并记录。
6. **可复核的派生章节**：`summary`、`metadata`、`permissions`、`index`、`search_results`、`recovery`、`operation_requests` 均由本次输入推导，可被 `verify` 逐项重算核对。

所有脚本仅用 Python 3.10+ 标准库，离线、确定性、排序稳定、UTF-8 无 BOM。不读取账号凭据或无关文件，不臆造缺失数据。

## 输入与环境

- 官方运行环境：原始输入为 `/input/case.json` 与 `/input/task.md`，技能安装在 `/skills/weekly-skill`，工作目录 `/app/work`，最终产物写入 `/app/output`（含 `result.json`，保留输出契约全部字段并带 `case_id`）。
- `case.json` 的字段名会自动识别（`library`/`library_root`/`docs_dir` 等、`files`/`documents`/`entries`、`metadata`、`aliases`、`permissions`、`questions`/`queries`、`output_contract`/`contract`），并额外支持：版本/行政备注 `version_notes`/`admin_notes`/`version_history`（字符串、路径→备注映射、`[newer, older]` 或 `{newer, older, file, note}` 结构）、检索请求 `searches`/`search_requests`、操作请求 `operations`/`operation_requests`（`{id, action, target}`）。
- 清单/元数据/别名/权限中给出的路径若与磁盘实际文件名仅大小写、子目录前缀或基名不同，会唯一重映射到实际文件并在 `library.warnings` 记录；无法唯一对应则保留原路径并记为缺失缺口。
- 单个文件超过 64MB 不读取内容：`text_status=too_large`、`hash_status=skipped_too_large`，记为 `too_large` 缺口（输出映射为 `oversized_file`），不会因超大文件耗尽内存。
- 资料库根目录下的 `metadata.json`/`manifest.json`/`index.json` 等清单会被当成角色清单读取，不计入文档清单。
- 若输入结构无法识别，命令会以非零退出码结束并打印可读诊断（`library-qa error: ...`），不会静默伪造结果。

## 工作流程

在 `/app/work` 下执行（脚本路径以实际安装目录为准，官方环境为 `/skills/weekly-skill/scripts/lq.py`）：

```bash
# 1) 先看 case 解析结果与资料库清单
python -B /skills/weekly-skill/scripts/lq.py inspect /input/case.json
python -B /skills/weekly-skill/scripts/lq.py scan /input/case.json --out /app/work/scan.json

# 2) 自动生成 /app/output/result.json 与 report.md，并内置自查
python -B /skills/weekly-skill/scripts/lq.py run /input/case.json --out /app/output

# 3) 如需补充由你亲自核对过的答案，写 answers.json 后叠加（会先校验再写回并重新自查）
python -B /skills/weekly-skill/scripts/lq.py overlay /input/case.json --result /app/output/result.json --answers /app/work/answers.json --out /app/output

# 4) 交付前自查
python -B /skills/weekly-skill/scripts/lq.py verify /input/case.json --result /app/output/result.json

# 5) 自造样例演示与朴素基线对照
python -B /skills/weekly-skill/scripts/lq.py demo --out /app/work/demo
python -B /skills/weekly-skill/scripts/lq.py bench /input/case.json --out /app/work/bench.json
```

- `run` 先落盘完整的 `result.json`（含原始契约全部字段与 `case_id`），再运行自查并把核对摘要写入 `run_log.verify`；自查失败时状态降为 `partial` 并附带 `self_verify_failed` 不确定项。
- 若任务要求尽快产生半成品，可在 `/app/output/result.json` 先写入诚实状态（如 `status: partial` 并说明未完成部分），再迭代补全；不要把未完成写成完成。
- `--library DIR` 可显式指定资料库根目录（覆盖 case 中的路径）；`--answers FILE` 可在 `run` 时直接叠加人工答案。

## 输出契约与状态

`result.json` 顶层字段：`schema_version`、`skill`、`case_id`、`status`、`library`、`questions`、`citations`、`operations`、`operation_requests`、`summary`、`metadata`、`permissions`、`index`、`search_results`、`recovery`、`failures_and_recovery`、`uncertainty`、`contract_coverage`、`contract_fields`、`run_log`、`limitations`。

- 输出契约字段解析顺序固定：同名顶层字段为 `present`；常见别名（`answers`→`questions`、`sources`→`citations`、`inventory`→`library`、`uncertainties`→`uncertainty`、`errors`/`recovery`→`failures_and_recovery`、`changes`/`logs`→`operations`）复制后记 `aliased_from:<字段>`；其余按关键词模式确定性映射（如 `version_notes`→`library.admin_version_notes`、`search_results`→`search_results`、`permissions`→`permissions`、`recovery_plan`→`recovery`、`summary_stats`→`summary`、`metadata`→`metadata`、`index`→`index`、`duplicates`→`library.duplicates`、`provenance`→`library.provenance`、`gaps`→`library.gaps`、`file_types`→`library.file_types`）记 `derived_from:<路径>`；仍无法满足的字段写 `null` 占位，状态置 `partial` 并记录 `contract_field_unfilled`，绝不伪造。
- `status` 规则：存在 `unfilled_placeholder`、被拒绝/不支持的操作请求或 `question_processing_error` → `partial`；资料库文件数为 0 时最终为 `blocked`（并附 `empty_library`）。
- 每题 `questions[]` 增加 `evidence_summary[]`（按文件汇总的版本、版本状态、文档组、历史标记、段落与引用编号）与 `missing_evidence`（仅 `insufficient` 时为对象：`coverage`、`threshold`、`query_terms`、`missing_terms`、`related_gaps`、`suggested_documents`（仍需核查但不可检索的已登记文档）、`candidate_documents_below_threshold`（低于阈值的弱候选段落）、`searched_documents`）；`answer` 中每个证据句后以内联 `[cNNN]` 标注引用编号，`short_answer` 仍为简洁结论。
- 空问题（空字符串或纯空白）：确定性返回 `insufficient`，附 `empty_query`/`empty_question` 不确定项，`search_log.mode=empty_question`，不检索、不引用，并在 `missing_evidence` 列出可核查的缺口文档。
- 题目状态：`answered`（权威证据充分）、`partial`（部分覆盖，附 `partial_coverage`）、`conflict`（跨文档数值/极性矛盾，附 `evidence_conflict` 与双方引用）、`insufficient`（证据不足/受限/无文字层，附原因与缺失词）。
- 版本权威：同 `doc_id` 或同基名的版本族中，显式 active 状态或最高干净版本为当前版；旧版/草稿默认不参与检索，仅在问题含历史意图（如 first version、旧版）或显式指定版本时使用，并标记 `historical` 与不确定项。
- 重复与别名：SHA-256 相同的文件归并到一个代表文件，副本不参与检索；别名（清单/元数据 `alias_of`）重定向到目标。
- 权限：受限文件只报告路径、大小、哈希状态 `skipped_permission` 与元数据，绝不读取内容；相关提问会得到 `permission_restricted` 缺口与 `insufficient`。
- 缺口：`permission_restricted`、`scanned_no_text`、`encrypted_pdf`、`missing_file`、`empty_file`、`unreadable_file` 等，记录在 `library.gaps` 与 `failures_and_recovery`。

## 结构化输入与只读约束

- `version_notes`/`admin_notes` 既可是自由文本（中英文“取代/替代/supersedes/replaces”等关系句式），也可是结构项（`{newer, older, file, note}`、`[newer, older]`、路径→备注映射）；解析结果写入 `library.admin_version_notes`，在无歧义且同 `doc_group` 时参与权威版本判定，输入备注项带 `source: version_notes` 与 `input_note: true`。
- `searches` 中每个请求用与回答相同的路由（显式版本、历史意图、范围、`top_k`）独立检索，写入 `search_results.entries[]`：命中带 `file`、`paragraph`、`locator`、`quote`、`char_start`/`char_end`、`match=exact_substring`、`score`、`matched_terms`；无命中为 `status=no_match` 并附 `no_search_hits`；未给出 `searches` 时按问题自动派生 `s-<qid>` 请求。
- `operations` 是只读管线上的操作请求：扫描/盘点/版本关系/建索引/回答/检索/恢复规划/自查类请求映射到对应步骤并记 `performed` 与 `mapped_step`；含 delete/remove/purge/overwrite/move/rename/edit 等变更语义的请求记 `refused`（不触碰输入文件，运行前后资料库字节不变）；无法识别的请求记 `unsupported`。所有请求及结果写入顶层 `operation_requests[]`、`operations[]`（`action=requested_operation`）与 `run_log.requested_operations`；未执行的请求使 `status=partial` 并附 `operation_request_limited`。

## 叠加人工答案（overlay）

`answers.json` 为 `{"answers": [...]}` 或列表，每条含 `id`、`status`、`answer`、`short_answer`、`claims`、`uncertainties`。每个 claim 的 `citations` 可以是：

- `{"citation_id": "c003"}`：复用同一问题已有引用；
- `{"file": "active/report.md", "quote": "Soil pH averaged 5.4.", "locator": {"paragraph": 5}}`：新引用，`quote` 必须是该文件对应段落文本中的**逐字子串**，否则拒绝（退出码 2，不写回）；受限文件或非可检索文件同样拒绝。

`overlay` 会重算段落内字符偏移、引用编号、顶层 `citations` 列表、`operations` 与 `uncertainty`，并重新 `verify` 通过后才写盘。

## 自查与基线

- `verify`：独立重扫与重抽取（含 case 中的版本备注），核对 `case_id`、契约字段与 `contract_coverage` 一致性、逐文件记录（大小/哈希/权限/权威/版本状态）、重复与版本引用完整性、每条引用的哈希/版本元数据（`version_state`/`doc_group`/`historical`）/段落/定位符/逐字子串/字符偏移、claim 文本与定位、claim 与 citation 关联（问题引用必须绑定到 claim）、各状态与不确定项一致性；并重算派生章节：`summary` 计数、`permissions` 受限集合、`index` 索引/排除列表、`metadata` 字段名、`recovery` 计数，以及 `search_results` 每个命中的文件存在性、非受限、索引资格、哈希、版本元数据、段落定位、逐字子串与字符偏移。证据句缺少 `[cNNN]` 标记给出 `answer_missing_citation_marker` 警告。发现问题以退出码 1 报告。
- `bench`：同一标签集上对比朴素基线（不分版本/重复、按行词重叠取首行、永远 answered、无哈希与偏移）与本技能，输出 Markdown 指标表。

## 参考文件

- `references/rules.md`：判定规则、缺口与不确定项代码表、冲突检测与引用定位细节。
- `references/contract.md`：输入自动识别键、`result.json` 结构与字段说明、退出码。
- `assets/sample/`：自造虚构样例（Aldergrove 苔藓微气候研究，所有内容均为虚构），用于演示与自测，不代表官方评分。

## 已知限制

- 仅离线标准库抽取：无文字层的扫描 PDF 报告为 `scanned_no_text` 缺口（除非存在同名 `.txt`/`.ocr.txt`/`.pdf.txt` 或系统有 `pdftotext`）。
- 检索为词法匹配（BM25 风格加权 + 轻量词干 + 中文二元组）；同义改写或纯跨语言提问会诚实地判为 `insufficient` 而不是猜测。
- 冲突检测基于跨文档数值断言与短句极性；细微的定性矛盾可能漏检。
- 单文件读取上限 64MB；超过上限的文件只登记为 `too_large`/`oversized_file` 缺口，不参与检索与引用。
- 操作请求仅做只读映射：任何变更类请求一律拒绝并记录，不会真正执行删除、移动、重命名或合并。
