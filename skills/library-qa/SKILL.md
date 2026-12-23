---
name: library-qa
description: "科研知识库问答技能：先盘点资料库（文件、元数据、目录、重复文件、版本关系、权限与缺口），再以可逐字复核的原文引用回答问题；每条结论绑定到可核验的来源定位与逐字引句，证据不足时明确拒答并说明缺失关键词与仍需核查的文档，来源受限或权威资料互相矛盾时给出诚实状态与不确定项，并用 verify 对结果自查。适用于科研资料管理、版本核对与带出处的知识库问答任务。"
keywords: [research library, source-linked question answering, citation verification, provenance, metadata, duplicate detection, version control, uncertainty, offline, deterministic]
---

# library-qa

## 何时使用

输入是一份研究资料库（Markdown/TXT/CSV/JSON/HTML/XML/DOCX/XLSX/PPTX/PDF 及清单、元数据）并附有提问与输出契约时，本技能产出可逐条复核的 `result.json`：资料盘点、带原文引用的问答、证据不足时诚实拒答、权威矛盾时报告冲突、契约字段回填与自查。

## 运行约定（Harness 优先，先读这 8 行）

1. 输入 `/input/case.json` 与 `/input/task.md`；若 `/input/environment/resources.yaml` 等资源清单存在，先读它确认随附文件（资料库目录、清单、模板）的真实位置，再用 `--library` 传入；契约以 case 内 `output_contract` 与 task.md 的文字要求为准。
2. 技能目录 `SKILL_DIR=/skills/weekly-skill`（以实际加载目录为准，脚本在 `$SKILL_DIR/scripts/lq.py`）。
3. 工作目录 `/app/work`；最终产物 `/app/output/result.json`（同目录另写可读版 `report.md` 与 `inventory.json`、`catalog.json`、`index.json`、`answers.json`、`recovery_plan.json`；变更类操作只在 `recovered_library/` 暂存副本上演练，输入资料库不改动）。
4. 只需 `python3`（或 `python`）+ 标准库：离线、任意 cwd 可运行、不写输入目录、不读受限文件。
5. 零参数默认命令（读 `/input/case.json`，写 `/app/output/result.json`）：

```bash
mkdir -p /app/work /app/output && cd /app/work
python3 /skills/weekly-skill/scripts/lq.py
```

   无参数时按序取首个存在的 `/input/case.json`、`input/case.json`、`/app/input/case.json`、`case.json`、`work/case.json`；`--out` 缺省为 `/app/output`（无 `/app` 时为 `./output`）。
6. 需要显式参数时：`python3 $SKILL_DIR/scripts/lq.py run /input/case.json --library <资料库目录> --out /app/output`。
7. 先落盘再完善：`run` 启动即写诚实占位 `result.json`（`status=partial`、不确定项 `run_in_progress`、契约字段 null 占位），结束时用完整结果覆盖；任何异常都被顶层捕获并写出诚实结果（`input_error` → `partial`/`blocked`，`skill_internal_error` → `partial`），不会崩溃、不留空文件、不伪造答案。
8. 退出码：写出 `result.json` 即 0（含内部错误降级）；输入无法解析时写诚实兜底但返回 2；参数错误 2。

## 工作流程

```bash
python3 $SKILL_DIR/scripts/lq.py inspect /input/case.json          # 可选：查看 case 解析与库清单
python3 $SKILL_DIR/scripts/lq.py run /input/case.json --library <资料库目录> --out /app/output   # 主命令：写 result.json + report.md 并自查
python3 $SKILL_DIR/scripts/lq.py verify /input/case.json --result /app/output/result.json --library <资料库目录>   # 独立重扫重抽取复核
python3 $SKILL_DIR/scripts/lq.py overlay /input/case.json --result /app/output/result.json --answers /app/work/answers.json --out /app/output   # 仅人工补充时
python3 $SKILL_DIR/scripts/lq.py demo --out /app/work/demo         # 自造样例演示与基线对比
```

主命令已写出完整初稿。`--answers FILE` 可让 `run` 一步叠加；`--library DIR` 覆盖 case 中的资料库路径；`run` 的 `case` 与 `--out` 均可省略。

## 核对与交付（主命令之后必做）

1. 读 `/app/output/report.md`：看 Answers 表（状态、简答、引用编号、不确定码）与 Requested operations 表，再翻 `result.json` 的 `questions`/`citations`；
2. 抽查 `answered`/`partial` 题的关键引用：打开源文件对应段落，确认 `quote` 逐字出现在该定位，且文件是当前权威版本（非旧版、副本或受限文件）；
3. 抽取式答案不完整、需跨文档综合或表述不清时，用 `overlay` 提交人工答案（`quote` 必须是原文逐字子串，校验失败退出 2 且不写回），改后再 `verify`；
4. 交付回复给出逐题 `状态｜简答｜引用（文件:段落 [cNNN]）` 表，并说明缺口、冲突、未执行请求与 `partial`/`blocked` 原因；未复核前不要声称完成。

## 输入容错（元数据与目录形态未知）

- 资料库根目录键按优先级识别（大小写不敏感）：`library_root`、`library_dir`、`library_path`、`library`、`materials_dir`/`materials_root`/`materials`/`materials_path`、`corpus_dir`/`corpus`、`files_dir`/`files_root`、`documents_dir`/`docs_dir`、`data_dir`、`input_dir`、`root_dir`/`root`/`workspace`；值可为字符串、路径列表或 `{path|root|dir, ...}` 容器。指向文件系统根或 case 目录严格祖先的目录会被跳过并记 `library_key_skipped_not_library_root`；根目录即 case 目录时自动跳过 `case.json`、`task.md`、`expected.json`、`answers.json`、`schema.json`。
- 清单、元数据、别名、权限、版本备注中的路径若与磁盘文件仅大小写、子目录前缀或基名不同，唯一匹配时重映射到实际文件（记 `library.warnings`），不唯一则保留并记 `missing_file` 缺口。根目录的 `metadata.json`/`manifest.json`/`index.json` 按清单读取，不计入文档；单文件超过 64MB 不读内容（`too_large` 缺口，输出为 `oversized_file`）。
- `case.json` 键名自动识别：问题 `questions`/`queries`/`items`/`tasks`；其余同上；另有 `metadata`、`aliases`、`permissions`、`version_notes`/`admin_notes`/`version_history`、`searches`/`search_requests`、`operations`/`operation_requests`、`output_contract`/`contract`/`output`/`output_schema`/`required_outputs`/`deliverables`。

## 输出契约与状态

`result.json` 顶层字段按「先答案后清单」顺序写出：`schema_version`、`skill`、`case_id`、`status`、`summary`、`contract_coverage`、`contract_fields`、`questions`、`citations`、`uncertainty`、`operations`、`operation_requests`、`failures_and_recovery`、`recovery`、`search_results`、`index`、`metadata`、`permissions`、`library`、`run_log`、`limitations`，以及与契约字段对应的别名/占位键。

- `case_id` 保留原始 case 的值（缺失时用 case 文件名）；契约要求的全部字段都出现在结果顶层并保持类型。
- 契约字段（`required_fields` 或契约对象键）解析：同名顶层字段 `present`；别名（`answers`→`questions`、`sources`→`citations`、`inventory`/`files`→`library`、`uncertainties`→`uncertainty`、`errors`/`recovery`→`failures_and_recovery`、`changes`/`logs`→`operations`）复制后记 `aliased_from:<字段>`；其余按关键词映射（`version_notes`、`permissions`、`recovery_plan`、`summary_stats`、`metadata`、`index`、`duplicates`、`provenance`、`gaps`、`file_types`、`search_results` 等）记 `derived_from:<路径>`，并按契约模板容器类型改形；仍无法满足的字段写 `null` 占位，状态置 `partial` 并记 `contract_field_unfilled`，绝不伪造。
- `status`：`complete` = 回答与契约齐全且自查通过；`partial` = 有未填契约字段、未执行的（`unsupported`/`planned_staged`）操作请求、题目处理错误或自查发现结构错误；`blocked` = 资料库 0 个文件（`empty_library`）或输入无法读取时的诚实兜底。变更类请求在输出目录暂存副本上演练成功（`performed_staged`）不降级。
- 题目状态：`answered`；`partial`（`partial_coverage`）；`conflict`（跨文档数值/极性矛盾，`evidence_conflict`，同时列出双方引文不裁决）；`insufficient`（附 `missing_evidence`：缺失词、仍需核查的 `suggested_documents`、相关缺口）。空问题直接 `insufficient`（`empty_question`），不检索不引用。
- 引用可核验：带 `file`、`sha256`、版本元数据（`version_label`/`version_state`/`doc_group`/`historical`）、`locator`（`paragraph` 及按格式而定的 `line`/`page`/`json_pointer`）、逐字 `quote`、`char_start`/`char_end`、`match=exact_substring`；`answer` 每个证据句后带内联 `[cNNN]`，`claims[]` 与引用编号绑定。
- 版本/重复/别名/权限：同 `doc_id` 或同基名版本族以 active 或最高干净版本为当前版，旧版/草稿默认不检索（历史意图或显式指定版本时使用并标 `historical`）；SHA-256 相同副本归并到一个代表文件，别名重定向到目标；受限文件只报路径、大小、`hash_status=skipped_permission` 与元数据，绝不读内容，相关提问得 `permission_restricted` 缺口与 `insufficient`。其他缺口：`scanned_no_text`、`encrypted_pdf`、`missing_file`、`empty_file`、`unreadable_file`、`too_large`。
- 结构化输入与只读约束：`version_notes`（中英文“取代/替代/supersedes/replaces”句式或 `{newer, older, file, note}` 等结构）写入 `library.admin_version_notes` 并参与同族权威判定；`searches` 每个请求独立路由（显式 `top_k` 上限 5；未给时按问题派生 `s-<qid>`，上限 3），命中带 `file`/`paragraph`/`locator`/`quote`/字符偏移/`matched_terms`，无命中记 `no_match`。
- 操作请求（`operations`/`operation_requests`）：只读/输出类（scan、index/reindex、search/answer、relate/versions、recover/plan、verify、write_report、update_metadata、resolve_aliases 等）映射到已执行步骤，记 `performed` 并给出产物名（如 `index.json`）；变更类（delete/remove、rename、move、merge/dedupe、archive、copy/backup、repair、modify/annotate）**不改输入**，在 `/app/output/recovered_library/` 暂存副本上真实演练：`status=performed_staged`、`input_untouched=true`、`staged_root`、`staged_copy{files,total_bytes,skipped}`、`changes[]`（`staged_delete`/`staged_rename`/`staged_move`/`staged_copy`/`staged_merge`/`staged_remove_duplicate`/`staged_repair_alias`/`staged_write_mapping`/`staged_queue_edit`，均带 SHA-256），受限文件永不复制进暂存区。目标可用相对路径、唯一后缀或语义名（`duplicates`、`aliases`、`old_versions`），改名/移动/复制从 `new_name`/`to`/`destination`/`dir` 等参数取目标；无法从请求推断具体改动时只准备暂存副本或写待人工确认队列，不虚构改动。无法识别记 `unsupported` 并使状态 `partial`；运行前后输入资料库字节不变。
- 变更与恢复记录：`operations[]` 记录每步动作与结果；`failures_and_recovery` 与 `recovery` 记录失败、缺口、去重/别名重定向、`abstain`、`report_conflict`、`stage_requested_change`（状态 `staged`）与未决项；`run_log` 记录计数、告警、未填契约字段、操作请求与自查结果。同目录另写 `inventory.json`（清单全量）、`catalog.json`（元数据+权限）、`index.json`（索引摘要）、`answers.json`（问题+引用+不确定项+检索结果）、`recovery_plan.json`（恢复计划+操作请求+`staged_copy` 暂存变更清单），全部确定性、无绝对路径。

## 叠加人工答案（overlay）

`answers.json` 为 `{"answers":[...]}` 或列表，每条含 `id`、`status`、`answer`、`short_answer`、`claims`、`uncertainties`。claim 的 `citations` 可为 `{"citation_id":"c003"}`（复用同题已有引用）或 `{"file":"active/report.md","quote":"逐字原文","locator":{"paragraph":5}}`（`quote` 必须是该段落文本的逐字子串，否则退出码 2 不写回；受限或不可检索文件同样拒绝）。`overlay` 重算字符偏移、引用编号、顶层 `citations`、`operations`、`uncertainty` 与派生章节，重新 verify 通过后才写盘。

## 自查（verify）

`verify` 独立重扫资料库并重抽取文本（含 case 版本备注），核对 `case_id`、契约字段与 `contract_coverage` 一致性、逐文件清单（大小/SHA-256/权限/权威/版本状态/重复/别名）、受限文件哈希从未出现、重复与版本族引用、每条引用的哈希/版本元数据/定位符/逐字子串与字符偏移、claim 文本与定位、claim↔citation 关联、各题状态与不确定项，以及全部派生章节（`summary`、`permissions`、`index`、`metadata`、`recovery`、`search_results` 命中）。缺少 `[cNNN]` 给 `answer_missing_citation_marker` 警告；有错退出码 1。`verify` 内部出错返回结构化 `verify_internal_error` 不崩溃；`run` 遇此情况保留原状态并记 `verify_unavailable`，遇真实自查错误降为 `partial` 并记 `self_verify_failed`。

## 参考文件

- `references/rules.md`：判定规则、缺口与不确定项代码表、冲突检测、引文定位、派生章节规则。
- `references/contract.md`：输入键识别、`result.json` 结构、CLI 与退出码、overlay 校验。
- `assets/sample/`：自造虚构样例（Aldergrove 苔藓微气候研究，内容均为虚构），用于 demo 与自测，不代表官方评分。

## 已知限制

- 仅离线标准库抽取：无文字层扫描 PDF 记为 `scanned_no_text` 缺口（有同名 `.txt`/`.ocr.txt`/`.pdf.txt` 或系统有 `pdftotext` 时除外）；检索为词法匹配（BM25 风格 + 轻量词干 + 中文二元组），同义改写或纯跨语言提问诚实判 `insufficient` 而非猜测；冲突检测基于数值断言与短句极性，细微定性矛盾可能漏检。
- 单文件读取上限 64MB；变更类操作请求只在输出目录的 `recovered_library/` 暂存副本上演练并记录哈希变化，输入资料库始终不改；未给出目标名、目标目录或替换内容的变更只准备暂存副本/排队待人工确认，不能自动推断意图。
