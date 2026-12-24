# 检索与核验清单（Checklists）

本清单配合 `SKILL.md` 与 `references/contract.md`、`references/rules.md`、`references/runbook.md` 使用；机器可读的检索式模板与复核码见 `assets/query_templates.json`。清单中的号码、机构、日期与状态均为虚构自造示例，不代表官方评分。

## 1. 输入清点清单

- [ ] 通读 `task.md` 与 `/input/case.json`，抄下全部 `output_contract` 键（含嵌套键）与 `case_id`、`as_of`。
- [ ] 列出查询列表：每条查询的 `query_id`、类型（number/topic/family）、字段与日期范围。
- [ ] 列出语料记录：号码、标题/摘要/权利要求/正文、分类号、申请人、引证、日期、来源 `source_id`、`source_locator`。
- [ ] 列出每个来源：`name`、`version`、`query_date`、`license_level`（或等价许可字段）、许可说明与许可边界（字段可展示范围、留存期限、企业保密要求）；未声明项标 `not_declared` 并进入 `R-LICENSE-BOUNDARY-MISSING`。
- [ ] 列出原始材料（PDF/facsimile/论文文本）及其位置；OCR 合并列或边界不清处记录 `ocr_boundary` 与 `ocr_note`。
- [ ] 没有提供的字段不猜测、不补造；缺失项写入 `_todo`（auto）或 `run_status.not_completed`。

## 2. 字段映射表（摘要）

| 输入字段 | bundle 字段 | 结果字段 | 规则 |
| --- | --- | --- | --- |
| `case_id`、`input_id`、`id` | `case_id` | `case_id`、`case_brief.case_id` | CASE-ID |
| `as_of`、`stale_days` | 同名 | `as_of`、`legal_status.*.stale` | DATE-ASOF |
| `records[].numbers` 或 `publication_number`/`grant_number`/`application_number`/`priority_number` | `records[].numbers[]` | `hits[].numbers_normalized` | NUM-PARSE |
| `records[].fields.*`（标量自动转数组） | `fields` | `hits[].title/abstract/claims_excerpt/ipc_cpc/applicants` | FIELD-COERCE |
| `claim_versions[]` | `claim_versions[]` | `hits[].claim_versions[]` | CLAIMS-VER |
| `legal_status_observations[]` 或 `legal_status`/`status_text` | `legal_status_observations[]` | `legal_status[record_id].tracking` | LEGAL |
| `family_links`、`family_id_observed`、共享号码/优先权 | 同名 | `families.items`、`case_brief.five_questions.family_relations` | FAM |
| `sources[]`（或对象映射；`license`/`access_level` 别名） | `sources` | `sources[]`、`hits[].source`、`restricted_items` | LIC |
| `sources[].license_boundary` 或 `permitted_fields`/`display_fields`/`retention`/`confidentiality` | `sources[].license_boundary` | `sources[].license_boundary`、`case_brief.five_questions.access_and_display_rights.sources[]`、`brief.md` | LICENSE-BOUNDARY |
| `source_locator`、`locators`、子项 locator | `locators[]` | `hits[].locators`、`evidence[].hit_evidence[].locators` | LOCATOR |
| `ocr_boundary`、`ocr_note`、`ocr` 标记 | 同名 | `hits[].ocr_boundary`、flags `U-OCR-BOUNDARY` | OCR-BOUNDARY |
| `queries[]`（type 支持中英文别名） | `queries[]` | `query_results[]` | QUERY-TYPE |
| 记录引用材料 `file`/`pdf`/`pdf_path`/`attachment`/`materials`/`document`/`path` 或 `.pdf`/`.txt`/`.md` 定位 | `auto` 抽取（`fields.text`/`locators`/`material_extraction`） | `fields.text`、`hits[].locators`、`material_extraction` | PDF-TEXT |
| 来源 `access_status`/`login_required`/`http_status`/`available` 等；查询 `http_status`/`error`/`error_message`/`executed`/`status`/`skipped` 等 | 同名透传 | `query_results[].status=error`+`access_error`、`sources[].access_error`、`R-ACCESS-BLOCKED` | ACCESS-ERROR |
| `output_contract` 任意键 | 同名 | 顶层同名键 + `contract_mapping` | CONTRACT |

## 3. 来源授权核验清单

| 许可级别 | 可展示内容 | 引用上限 | 结果中的表现 |
| --- | --- | --- | --- |
| green | 标题、摘要、权利要求、正文摘录 | 标题 ≤ 400、摘要 ≤ 600、权利要求 ≤ 1200、权项版本 ≤ 1000 字符，超长标注截断 | 可正常引用；`truncated`/`text_truncated` |
| yellow | 仅元数据 + 短引 | 标题 ≤ 200 字符；摘要/权利要求/权项版本/法律状态 ≤ 160 字符 | `U-LICENSE-YELLOW`、`truncated`、`fields_withheld` |
| red | 不展示标题、摘要、原文 | 0 | 仅 `restricted_items` 登记，字段隐去 |

- [ ] 每个来源都有 `license_level`；写成 `license`/`access_level`/`绿`/`黄`/`红`/`amber`/`restricted` 时 auto 会归一，但需人工确认。
- [ ] 未登记许可或来源未在 `sources` 登记时按 yellow 降级并记录 `SP-LICENSE-UNREGISTERED`。
- [ ] 每个来源逐项记录 `license_boundary`：`field_scope_declared`（`permitted_fields`/`display_fields` 等，空数组表示明确禁止展示）、`retention`（留存期限）、`confidentiality`（企业保密要求）、`display_scope_effective` 与 `declared_missing`/`status`；未声明项保持 `null` 并进入 `SP-LICENSE-BOUNDARY-MISSING`/`R-LICENSE-BOUNDARY-MISSING`，不推断默认许可。
- [ ] 记录级 `license_level`/`restrictions.license_level` 只可更严格，不可放宽来源等级。
- [ ] 红级来源的法律状态观察也不展示原文（`restricted_observations` 计数）。
- [ ] 不绕过登录、付费墙或授权控制；不把受限库原文粘贴进结果。
- [ ] 来源/查询若含访问或接口异常（需登录授权、限流 429、5xx 不可用、未执行/跳过、执行报错），照实保留并由工具记为 `status: "error"` 与 `access_error`；不要绕过限制、不要补造结果，也不要把未取得结果写成无命中。
- [ ] PDF 附件先抽取文本层并保留 `文件名#pN-Ln` 定位；扫描件标 `ocr_required: true`、加密件标 `encrypted: true`，改用环境 OCR/授权流程，不伪造文本。

## 4. 号码与同族核对清单

- [ ] 号码先经 `normalize` 规范化：`CC-核心[-校验位][-KIND]` 与 `base_key`（`CC:核心`）。
- [ ] 区分公开号、授权号、申请号、优先权号与 PCT 申请；kind 不同只作同号不同版本提示（`U-KIND-NOT-MATCHED`）。
- [ ] 校验位不一致标 `U-CHECK-DIGIT-MISMATCH`；无国家代码查询推断国家并标 `U-JURISDICTION-INFERRED`，多国命中标歧义。
- [ ] 同族只按可观察链接（共享号码核心、共享优先权、显式 `family_links`、`family_id_observed`）；始终 `scope=observed_links_only`、`exhaustive=false`、`claim_scope_equal=unknown`。
- [ ] 未解析的同族链接列入 `families.unresolved_links` 与复核队列，不补造成员。
- [ ] 同族成员的权利要求版本逐条保留 `source_locator`、`as_of`、`verbatim`；OCR 边界继承到每个版本。

## 5. 法律状态核验清单

- [ ] 每条观察含 `raw_text`、`as_of`、`source_type`、`is_official_register`、`source_locator`。
- [ ] 只有 `source_type=official_register` 且 `is_official_register=true` 且未过期（`age_days ≤ stale_days` 且不晚于 `as_of`）的观察才算官方登记；否则 `current_official_status=unknown`、`official_register_checked=false`。
- [ ] 观察冲突并列保留（`conflict=true`、`conflicting_statuses`），不按多数或日期裁决，标 `needs_human_review`。
- [ ] 过期或日期缺失/晚于案件日期标 `stale`；红级观察只计数不展示。
- [ ] `tracking.timeline` 按观察日期排序，`status_changes` 仅表示观察值变化，不代表官方登记历史。
- [ ] 状态关键词含否定表达（`not valid`、`no longer in force`、`撤销`、`视为撤回` 等）需人工复核归类。

## 6. 检索式模板

- 号码查询：`{"query_id": "NQ-01", "type": "number", "number": "US 2099/000001 A1"}`
- 主题查询：`{"query_id": "TQ-01", "type": "topic", "text": "solid electrolyte separator", "keywords": ["solid electrolyte", "separator"], "ipc_cpc": ["H01M 10/0562"], "applicants": ["Example Battery Co"], "date_from": "2090-01-01", "date_to": "2099-12-31", "date_field": "publication_date", "min_score": 1.0}`
- 引证种子查询：`{"query_id": "TQ-02", "type": "topic", "keywords": ["cathode coating"], "seed_numbers": ["US 2099/000101 A1"]}`
- 同族查询：`{"query_id": "FQ-01", "type": "family", "family_id": "FAM-OBSERVED-01"}`
- 字段别名：`patent_number`/`query`/`query_text`/`subject`/`ipc`/`cpc`/`applicant`/`seeds`/`from_date`/`to_date`/`threshold` 均会归一为规范字段；类型别名含 `号码`/`主题`/`同族` 等。
- 日期过滤依据 `date_field`（`publication_date`/`filing_date`/`priority_date`/`year` 等）；缺日期记录标 `U-DATE-MISSING` 且不被范围误删。

## 7. 人工复核清单（review_queue 码）

| 代码 | 触发条件 | 建议动作 |
| --- | --- | --- |
| `R-LEGAL-CONFLICT` | 观察状态互相冲突 | 核对来源、日期与官方登记 |
| `R-LEGAL-STALE` | 最新观察超过 `stale_days` | 更新观察或官方查询 |
| `R-LEGAL-RESTRICTED` | 存在红级受限法律观察 | 授权环境查阅，不据未展示内容推断 |
| `R-LEGAL-UNVERIFIED` | 命中专利未核验官方登记 | 如需现行有效性结论，补官方登记 |
| `R-LEGAL-CHANGE` | 观察时间线显示状态变化 | 以最新观察为准并说明时间线 |
| `R-OCR-BOUNDARY` | 记录含 OCR 合并边界 | 引用前回看原件 |
| `R-CLAIM-VERSIONS-DIFFER` | 多个不同文本的权利要求版本 | 确认适用版本与权项范围 |
| `R-METADATA-MISSING` | 缺标题或专利缺可解析号码 | 补录元数据与定位 |
| `R-FAMILY-LINK-UNRESOLVED` | 显式同族链接目标不在语料 | 核对链接标识，不补造成员 |
| `R-QUERY-INVALID` | 查询无效或未执行 | 修正查询后重跑 |
| `R-NO-MATCH` | 查询在语料内无命中 | 确认范围/关键词或补录来源 |
| `R-RESTRICTED-ONLY` | 仅红级来源可能相关 | 授权环境查阅或换来源 |
| `R-NUMBER-DIAGNOSTIC` | 号码诊断/校验位/kind/辖区歧义 | 核对号码格式与版本 |
| `R-LICENSE-RED` / `R-LICENSE-UNREGISTERED` | 红级来源 / 未登记来源 | 授权使用或补登许可信息 |
| `R-LICENSE-BOUNDARY-MISSING` | 来源未声明字段可展示范围/留存期限/企业保密要求 | 按许可条款补齐边界字段；未声明项保持 `null`，不推断默认许可 |
| `R-ACCESS-BLOCKED` | 查询/来源访问受限或接口异常（未取得结果） | 核对授权/限流/接口状态后重试；不绕过权限，不据缺失结果下无命中结论 |
| `R-DATA-*` / `R-BUNDLE-*` | 输入警告与问题码 | 修正输入数据后重跑 |

## 8. 交付前自查清单

- [ ] `python3 -B scripts/patents.py run <bundle.json> <outdir>` 退出码 0，`result.json` 的 `verification.verified=true` 且 `checks_passed=10`（`verify` 复核为 11 项，含 `RESULT-DIGEST`）。
- [ ] `result.json` 顶层含 `case_id`、`status`、`run_status`、`query_results`、`candidates`、`evidence`、`sources`、`families`、`legal_status`、`restricted_items`、`uncertainties`、`limitations`、`summary`、`case_brief`、`review_queue`、`field_mapping`、`reproduce`、`output_contract`、`verification`。
- [ ] 原 `output_contract` 键全部存在；未知键为 `null` 且在 `contract_mapping.unmapped` 列出，未复制示例值。
- [ ] 每个查询有状态、命中/筛选依据、规则编号与不确定性；`no_match` 查询未补造文献。
- [ ] `case_brief.five_questions` 覆盖：要求保护什么、同族关联、当前法律状态、同主题分布、可展示与引用权利。
- [ ] 红级来源未泄漏标题/摘要/原文（检查 `restricted_items` 无 `title`/`abstract`/`text_excerpt` 字段）。
- [ ] 日期仅来自输入（不使用系统时钟），无随机数；同一 bundle 两次运行字节一致；输出 UTF-8 无 BOM。
- [ ] 绿级超长字段带截断标记（`truncated`/`text_truncated`），`verify` C5 通过；`brief.md` 含五问答复小节与来源展示上限/`retention`/`confidentiality`。
- [ ] `sources[].license_boundary` 逐来源记录完整；未声明项为 `null` 且 `declared_missing` 与 `R-LICENSE-BOUNDARY-MISSING` 一致，`permitted_fields: []` 未被误判为缺失。
- [ ] 访问/接口异常查询为 `status: "error"`（非 `no_match`），`case_brief.completeness.error_queries`/`blocked_sources`、`summary.queries_error`/`sources_blocked` 与 `R-ACCESS-BLOCKED` 一致。
- [ ] PDF 附件：有文本层已抽取并带 `文件名#pN-Ln` 定位；无文本层/加密/缺失已在 `_todo` 或回复中如实说明，未伪造文本。
- [ ] 回复中说明已完成、部分完成、无法判断的部分及复核位置（`review_queue` 与 `run_status.not_completed`）。

## 9. 异常处置清单

- [ ] `BundleError`（退出码 2）：按 stderr 的 `code`/`message` 修正输入或先补齐缺失字段。
- [ ] `run` 内部异常：仍写出 `status=partial` 的降级 `result.json`（`SP-RUNTIME-ERROR`、`RUN-FAILED`），退出码 1；禁止手改 `verification`。
- [ ] 空 `records` 或全部无效 → `SP-BUNDLE-EMPTY`；空 `queries` → `SP-QUERIES-EMPTY` 且状态 `partial`。
- [ ] 字段类型异常（如 `claim_versions` 非数组）→ `SP-RECORD-FIELD-TYPE` 警告并忽略该字段，不崩溃。
- [ ] 材料为 PDF/OCR/论文文本：先用 `patents.py pdf` 或 `auto` 抽取文本层并保留 `文件名#pN-Ln` 页码/行定位；`SP-PDF-*` 或 `ocr_required`/`encrypted` 时改用环境 OCR/视觉工具或授权流程，再按 `references/contract.md` 整理 bundle。
- [ ] `verify` 报绿级截断标记缺失：重新 `run` 生成结果，不手改 `truncated`/`text_truncated`。
