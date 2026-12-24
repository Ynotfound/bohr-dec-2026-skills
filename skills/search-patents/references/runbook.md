# 运行手册与异常处置

## 1. 正式运行步骤

工作目录 `/app/work`，输出目录 `/app/output`，Skill 装在 `/skills/weekly-skill`（普通环境把 `S` 指向本目录）。只在输出目录写运行产物。

1. **读材料**：通读 `task.md` 与 `/input/case.json`，记录 `case_id`、`output_contract`、查询、材料清单、来源版本/查询日期/许可、官方登记是否可访问。打开实际 PDF/文本核对内容，不按文件名或领域标签猜测。
2. **探测结构化输入**：
   ```sh
   python3 -B "$S/scripts/patents.py" inspect /input/case.json
   ```
   输出 case_id、契约键、疑似记录/查询/来源数量与文件引用；不含凭据，不修改输入。1.1 起另输出 `contract_alias_preview` 与 `records_preview`（record_id/kind/source_id/是否含定位/号码数/OCR 标记/法律观察数），便于核对识别结果。1.2 起 `file_reference_details` 逐个列出被引用本地材料是否存在、类型、字节数与可读性，PDF 附 `pdf_summary`（页数、是否有文本层、是否需 OCR、是否加密、字符数）；仅只读探测，不把材料内容写入结果。
3. **整理 bundle**：优先手工把实际案例材料填入 [bundle 格式](contract.md#1-案件包-bundlejson)；若 `case.json` 已是结构化语料，可先 `auto` 生成草稿再按 `_todo` 核对：
   ```sh
   python3 -B "$S/scripts/patents.py" auto /input/case.json /app/work/bundle.json
   ```
   `auto` 支持扁平号码别名（`publication/grant/application/priority` 等）、字符串型列表字段、字符串查询、`sources` 以 `source_id` 为键的 dict、许可/日期别名，并在缺省时推断 `kind`；1.2 起会只读抽取记录引用的本地 PDF/文本附件（写入 `fields.text`、`locators`、`material_extraction`，无文本层/加密/缺失文件写入 `_todo`），并透传来源访问字段、许可边界字段（`license_boundary` 等）与查询异常字段（`http_status`/`error_message`/`executed: false`/`status`/`login_required` 等；号码查询兼容 `number_value`/`value` 别名），同时从顶层或 `meta` 等容器读取 `stale_days`/`min_score`/`synthetic`；未声明许可边界的来源会在 `_todo` 提示补充；生成结果仍带 `_auto_generated: true` 与 `_todo`，须核对后再 `run`。
   若需单独读取 PDF 文本层（不经过 `auto`），可先运行 `python3 -B "$S/scripts/patents.py" pdf <file.pdf> [<out.txt>] [--page N]`：输出页级摘要、`text_layer`/`ocr_required`/`encrypted` 与 `[pN Ln]` 文本（或 `--page` 指定页）；扫描件 `ocr_required: true` 需改用环境 OCR/视觉工具，加密件只标 `encrypted: true`，均不伪造文本。
   逐项确认：每条记录有 `source_id`、`source_locator`、原始号码与日期；每个来源有 `name/version/query_date/license_level` 与许可边界（字段可展示范围、留存期限、企业保密要求，未声明项标 `null` 不推断）；法律状态观察写明 `source_type` 与是否官方登记；OCR 文本标 `ocr_boundary` 且不冒充逐字原文；同族链接只写材料中确实观察到的关系；来源/查询若记录了访问或接口异常（需授权、限流、不可用、未执行），保留原字段，工具会记为 `status: "error"` 与 `access_error`，不要绕过权限或把缺失结果当成无命中。
4. **先落盘诚实版本**：可先写一份含 `case_id`、契约键、`status: "partial"` 的最小 `/app/output/result.json`，随后用完整运行覆盖。
5. **运行与自查**：
   ```sh
   python3 -B "$S/scripts/patents.py" run /app/work/bundle.json /app/output
   python3 -B "$S/scripts/patents.py" verify /app/output/result.json /app/work/bundle.json
   python3 -B "$S/scripts/patents.py" brief /app/output/result.json
   ```
   整理 `run` 打印的摘要与 `verify` 退出码；`run` 同时写出 `brief.md`（`result.json` 的紧凑确定性摘要，demo 实测约 10KB，覆盖一句话结论、未完成项、查询与前三命中、同族、法律状态、复核队列与来源许可），`brief <result.json> [<输出文件>]` 可随时重建。失败时按 `failures` 修正 bundle（改的是输入事实与登记，不是结果文件）。`run` 内部异常时仍写出兜底 `result.json`（`status: "partial"`、`SP-RUNTIME-ERROR`、空查询结果、`change_log` 记 `run_failed`、契约键置 `null`）、`verify.json`/`ledger.json` 与摘要，退出码 1；重跑覆盖即可。若环境没有 `python3` 命令，改用 `python` 或等价解释器。
6. **读回核对**：先读 `/app/output/brief.md`（或 `brief /app/output/result.json`），再定向查看 `result.json` 的 `query_results`/`evidence`/`case_brief`/`review_queue`/`verification`（整份 `result.json` 常达数百 KB，避免无必要地整份通读）。确认 `result.json` 保留全部原契约字段与 `case_id`；每条命中含来源、定位、匹配依据、不确定性；`run_status.not_completed` 如实写出未完成部分；在最终回复中区分已完成、部分完成、材料不足与人工复核位置。

## 2. 材料类型处置

| 材料 | 做法 |
| --- | --- |
| 结构化记录数组 | `auto` 抽取后核对字段；保留原始字段到 `fields.raw`，冲突以原文为准 |
| USPTO/其他官方 facsimile（PDF/文本） | 先用 `patents.py pdf <file.pdf>` 或 `auto` 离线抽取文本层（`[pN Ln]` / `文件名#pN-Ln` 定位）；无文本层（`ocr_required: true`）或加密（`encrypted: true`）时改用环境已有 OCR/视觉工具逐页读取并保留页码；`source_type: "facsimile"` 或按材料声明；页码写入定位；facsimile 是公开文献不等于当前官方登记状态 |
| 合并列 OCR / 边界不清 | `fields.ocr_boundary: true`、`ocr_note` 说明；权利要求 `verbatim: false`；命中保留 `ocr_boundary` 标记并降低确定性 |
| 科学对比论文 | `kind: "literature"`，存标题/摘要/正文/年份/关键词；无专利号不写号码；按技术文献逻辑评分 |
| 登录/订阅商业库 | `license_level: "red"`，不抓取、不展示原文，只在 `restricted_items` 说明需授权查阅 |
| 二手聚合站 | `license_level: "yellow"`，`source_type: "aggregator"`，法律状态只作观察值并标日期与滞后 |
| 当前官方登记 | 只有实际查询到官方登记并带日期时才设 `source_type: "official_register"`、`is_official_register: true`；否则保持未知 |

无网络或无法访问官方库时：如实写“官方登记未核验”，不模拟查询结果，不引用旧转载页冒充官方状态。

## 3. 常见问题定位

| 现象 | 诊断/处理 |
| --- | --- |
| `run` 报 `SP-BUNDLE-*` / `SP-IO-*` | bundle 缺 `queries`/`records` 或 JSON/编码错误；按消息定位行号修正 |
| 号码查询 `status: invalid` | 看 `diagnostics`：空、无数字、过短、未知国家；修正查询或保留无效状态并说明 |
| 查询 `no_match` | 正常结果；查看 `near_misses`（同数字异国等）并在回复中说明检索范围与未命中原因 |
| 来源未登记告警 | 补 `sources` 登记；未补时按黄级降级、整体 `partial` |
| `SP-LICENSE-BOUNDARY-MISSING` 告警 / `review_queue` 出现 `R-LICENSE-BOUNDARY-MISSING` | 来源未声明 `permitted_fields`/`retention`/`confidentiality` 等边界项；按许可条款在来源顶层或 `license_boundary` 容器补齐（`permitted_fields: []` 表示明确禁止展示），未声明项保持 `null`，不推断默认留存或保密要求 |
| `verify` 报 `LICENSE-GATING` | 检查是否有红级内容被写入结果或黄级引用超长；不要绕过检查 |
| `verify` 报 `DETERMINISM` | 结果文件被手改或 bundle 已变；重新 `run` 覆盖，不手工编辑 `verification` |
| 中文/英文混合查询 | 中文按二元组、英文按词干匹配；可在 bundle `keywords` 中显式给出双语词项并保留检索式说明 |
| `verify` 报 `LEGAL-STATUS-HONESTY` 追踪不一致 | `tracking`/`status_changes` 被手改或与观察不符；重新 `run`，不手改结果 |
| 结果中 `review_queue` 有 `high` 项 | 按 `suggested_action` 核对（如冲突观察、红级受限观察、无效查询），在最终回复中如实说明 |
| `run` 返回 1 且 `status: partial`、含 `SP-RUNTIME-ERROR` | 查看打印的截断错误信息定位内部异常；不要伪造结果，修复后重跑覆盖 |
| 查询 `status: "error"` / `review_queue` 出现 `R-ACCESS-BLOCKED` | 查看 `access_error.category`（`auth_required`/`rate_limited`/`source_unavailable`/`not_executed`/`execution_error`）与 `http_status`；按 `not_completed` 如实说明未取得结果，核对授权/限流/接口后重试，不绕过限制、不补造，也不要把 0 命中当无命中 |
| `SP-SOURCE-ACCESS-ERROR` 告警 | 某来源登记了访问受限/不可用（如 `login_required: true`、`available: false`、`http_status: 401/403/429/503`），其查询转为 `error` 并计入 `summary.sources_blocked`；修复来源访问后重跑 |
| `pdf` 或 `auto` 报告 `SP-PDF-*` | `SP-PDF-HEADER`（非 PDF）、`SP-PDF-EMPTY`（空文件）、`SP-PDF-READ`（不可读/缺失）、`SP-PDF-PARSE`（结构异常）；确认文件与格式，或改用手工/OCR 读取 |
| `auto` 的 `_todo` 提示 PDF 无文本层/加密/材料缺失 | 不伪造文本：无文本层用环境 OCR/视觉工具，加密件需授权解密，缺失材料核对路径后补录 |
| `verify` 报 `C5-LICENSE-GATING`（绿级截断标记缺失） | 绿级标题/摘要/权利要求/权项版本超长（>400/600/1200/1000）必须带 `truncated` 或 `text_truncated`；重新 `run`，不手改结果 |
| 命令返回 2 | 未知命令、参数错误或输入文件不可读（`SP-IO-READ`）；按 usage 修正 |
| `verify` 报 `C2-NO-FABRICATION-EVIDENCE` | 命中/受限项的 `locators` 必须真实出现在记录 `source_locator`/`locators`/`status_locator`、`claim_versions[].source_locator`、`legal_status_observations[].source_locator` 或 `family_links[].locator` 中（字符串定位按单元素数组处理）；修正 bundle 后重跑 |

## 4. 自测与对照（仅自造样例）

```sh
python3 -B "$S/scripts/patents.py" demo /tmp/sp-demo
python3 -B "$S/scripts/patents.py" compare "$S/assets/sample_case.json" /tmp/sp-compare
```

`demo` 依次执行 `run`、`verify` 与 `compare` 并打印摘要；`compare` 在同一自造样例上比较朴素基线（原文子串匹配、按主题命中并族、把观察状态当现行状态、忽略许可）与本 Skill 的命中、同族、法律状态口径、许可降级与证据覆盖。样例标注 `synthetic: true`，所有号码、机构、标题与状态均为虚构，数字不代表官方评分。

## 5. 已知限制

- 仅检索 bundle 中登记的有限语料，不联网、不覆盖未收录文献；未收录不等于不存在。
- 同族仅按可观察链接归并，不代表完整简单族/扩展族，不比较权利要求范围是否等同。
- 未接入官方登记库时，当前官方法律状态为未知；观察值可能滞后、冲突或来自转载。
- 主题评分为可解释的词项/分类/申请人/引证加权，不做语义嵌入；同义词与跨语言检索依赖查询关键词与分类号。
- 许可分级依赖来源登记的真实性；工具只执行分级与降级，不替代授权判断。
- 不提供侵权判定、自由实施分析、专利价值评估或法律意见。
- PDF 抽取仅读取可解析的文本层（不执行 OCR、不解密、不渲染版面/表格）；扫描件、加密件或异常结构只标记 `ocr_required`/`encrypted`/`SP-PDF-*`，需人工或用环境工具处理。
- 访问/接口异常仅按输入字段与消息归类记录并阻断该查询/来源的检索，不自动重试、不绕过登录/限流/付费墙；未取得结果不代表语料中不存在相关记录。

## 6. 结果解读与新增产物（1.1）

- `result.json` 新增顶层字段：`case_brief`（对五个问题的结构化答复：保护对象、同族关系、当前法律状态与观察变化、同主题图景、授权与展示权限）、`review_queue`（待人工复核清单）、`field_mapping`（输入→bundle→结果字段对应表）与 `reproduce`（`bundle_sha256` 与复现命令）。正式回复可直接引用 `case_brief.one_line` 与 `five_questions`，并按 `review_queue` 列出人工复核位置。
- 法律状态含 `tracking` 时间线（`latest_observed_status`/`status_changes`/`change_detected`）；它只反映语料观察变化，不代表官方登记历史。
- 配套材料：`references/checklists.md`（逐步核对清单与复核码表）；`assets/query_templates.json`（机器可读检索式模板 `QT-1`、字段别名、许可关键词、复核码与 11 项自查清单 C1–C10 + `RESULT-DIGEST`）。
- 紧凑摘要：`run`/`demo` 额外写出 `brief.md`，`brief <result.json> [<输出文件>]` 可对任意结果重建；摘要与 `result.json` 同次确定性生成，仅是阅读辅助，字段口径与证据仍以 `result.json` 为准。`run` 的标准输出另给出 `brief` 路径。
- 输入鲁棒性：记录顶层平铺字段（`title`/`patent_title`、`abstract`/`summary`、`claims_text`/`claims`、`text`/`description`、`keywords`、`applicants`、`inventors`、`ipc_cpc`、`citations`、`authors`、`venue`、`language`、四个日期、`year`、`ocr_note`）在 `fields` 缺键时自动并入 `fields`；`numbers: []` 视为未提供，允许由平铺号码字段抽取；`locators` 可为字符串（按单元素数组处理）；列表型 `title`/`abstract`/`claims_text`/`text`/`ocr_note` 自动按空格连接为标量，`claim_versions[]`/`family_links[]` 支持常用别名，`numbers[]` 字典缺 `value`/`number` 时按字段名取号码；`auto` 会保留输入中的 `synthetic` 标记（含 `meta` 等容器中的 `stale_days`/`min_score`/`synthetic`）。

## 7. 复现与审计

```sh
python3 -B "$S/scripts/patents.py" run bundle.json /app/output
python3 -B "$S/scripts/patents.py" verify /app/output/result.json bundle.json
```

- `result.json` 的 `reproduce.bundle_sha256` 是规范化 bundle JSON 的 SHA-256，可用于确认重跑输入一致；`verification.core_sha256` 是去 `verification` 后核心结果的摘要，重跑应一致。
- `verify` 的 11 项检查（C1–C10 与 `RESULT-DIGEST`）全部通过才视为自检通过；清单与说明见 `assets/query_templates.json`。
- 同一输入重复运行结果字节一致；请勿手工编辑 `result.json` 或 `verification`，应修改 bundle 后重跑。

## 8. 1.2 版新增：PDF 抽取、访问异常与简报摘要

- **PDF 抽取**：`patents.py pdf <file.pdf> [<out.txt>] [--page N]` 输出页数/页级摘要、`text_layer`、`ocr_required`、`likely_scanned`、`encrypted`、`image_xobjects`、`total_chars` 与 `[pN Ln]` 文本；给出第二参数时把文本写入该文件并返回 `text_out`/`text_bytes`。退出码：0 成功（含扫描件如实标注）；1 解析失败（`ok: false` + `SP-PDF-*`）；2 参数错误。定位由 `sp_pdf.locate(name, page, line)` 生成 `name#pN-Ln`。
- **`auto` 附件抽取**：记录 `file`/`pdf`/`pdf_path`/`attachment`/`materials`/`document`/`document_file`/`source_file`/`local_file`/`content_file`/`facsimile`/`facsimile_path`/`facsimile_file`/`original_pdf`/`original_file`/`patent_pdf`/`path` 等键或 `.pdf`/`.txt`/`.md` 定位指向的本地文件会被只读抽取，写入 `fields.text`（已有文本则 `fields.extracted_text`）、`locators` 与 `material_extraction`；无文本层/加密/缺失分别记入 `_todo`，不补造内容。
- **访问异常**：来源或查询带 `http_status`/`status_code`/`error_message`/`error`/`executed: false`/`skipped`/`login_required`/`available: false` 等字段时，分类为 `auth_required`/`rate_limited`/`source_unavailable`/`not_executed`/`execution_error`（代码 `U-AUTH-REQUIRED`/`U-RATE-LIMITED`/`U-SOURCE-UNAVAILABLE`/`U-QUERY-NOT-EXECUTED`）；查询 `status: "error"`，来源记 `sources[].access_error`，并进入 `R-ACCESS-BLOCKED`、`run_status.not_completed`、`case_brief.completeness.error_queries`/`blocked_sources` 与 `summary.queries_error`/`sources_blocked`。
- **简报五问答复**：`brief.md` 在“一句话结论”后含 `## 五问答复（case_brief.five_questions 摘要）` 五条要点，异常查询/来源行标注 `access_error`；`brief <result.json>` 可对任意 1.2 结果重建。
- **许可边界**：`sources[]` 逐来源输出 `license_boundary`（`field_scope_declared`/`display_scope_effective`/`retention`/`confidentiality`/`attribution`/`redistribution`/`declared_missing`/`status`），同步进入 `case_brief.five_questions.access_and_display_rights.sources[]`、`brief.md` 来源行与 `field_mapping` 的 `LICENSE-BOUNDARY` 行；未声明项产生 `SP-LICENSE-BOUNDARY-MISSING` 与 `R-LICENSE-BOUNDARY-MISSING`，不推断默认许可。
- **版本与回归**：`pipeline` 升为 `search-patents/1.2`；不含 PDF 附件与访问异常的既有样例（已声明许可边界）结果口径（9 查询/26 命中/15 复核项/64 不确定性）保持不变；未声明许可边界的 bundle 会新增对应告警与复核项。
