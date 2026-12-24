# 规则表：号码、同族、法律状态、主题检索与授权分级

本文件是 `scripts/patents.py` 的规则依据。脚本离线、确定性，只依赖 Python 3.10+ 标准库；同一输入重复运行字节一致。示例和数字均为自造，不代表官方评分。

## 1. 号码规范化（NUM）

输入可以是字符串、`{type, value}` 或类型到号码的映射。先做 NFKC 与大小写归一，`U.S.`/`U.S.A.`→`US`，在拆分国家/组织代码前先剥离前置标签（`Publication No.:`、`Patent No.:`、`Application No.`、`Appl. No.:`、`Pub. No.:`、`公开号：`、`申请号：`、`专利号：`、`授权号：` 等，最多 8 层），再剥离国家代码后的去标签前缀（`Pat.`/`Patent`/`Publication`/`Application`/`Grant`/`No.`/`Number` 等，最多 3 层），统一连字符/空格，再解析：

| 步骤 | 规则 | 说明 |
| --- | --- | --- |
| 国家/组织 | 前缀 2 位字母（`PCT/` 前缀记 `pct_application`） | 未知代码保留，标 `country_known: false`；无前缀标 `SP-NUM-NO-COUNTRY` |
| kind code | 末尾字母+可选数字（`A1`、`B2`、`A`、`U` 等） | 与 KNOWN_KINDS 比对；未知 kind 保留并标 `kind_known: false` |
| 校验位 | 末尾 `.X`（X 为数字或 X） | 单独记录，不进入匹配键 |
| 数字核心 | 去掉逗号、空格、`/`、`-` | 少于 4 位标 `SP-NUM-TOO-SHORT`；出现其他字符标 `SP-NUM-JUNK` |
| 类型 | 有 kind 时：`A→publication`、`B/C→grant`、`U→utility_model`、`S→design`；无 kind 时按国别模式推断 | 显式 `type` 优先于推断，并记 `type_source` |
| 规范形式 | `CC-核心[-校验位][-KIND]`，如 `EP-4099001-B1`；缺国家前缀或数字核心不足 4 位时 `canonical` 为 null | 供展示与核对 |
| 匹配键 | `CC:核心`（不含 kind、类型、校验位；缺国家前缀时 CC 记 `??`） | 号码匹配用 base_key；kind/类型/校验位差异单独提示 |

无 kind 时的国别模式推断（`rest` 为去掉国家前缀与 kind 后的部分）：

| 国别 | 模式 | 推断类型 |
| --- | --- | --- |
| US | `2位/6位`（如 `20/990,001`、`62/990,001`） | application（含临时申请） |
| US | `4位/6-7位` 或纯 7 位数字 | publication（预公开）/ grant |
| US | 11 位且以 `20` 开头（如 `US 20990000001`） | publication（授权前公开） |
| US | 纯 8 位数字 | application |
| WO | `4位/6位` | publication |
| EP | 7 位 | publication；8 位为 application |
| CN | 9 位 | publication；12 位为 application |
| JP | `4位-6位` | publication；7 位为 grant；10–12 位为 application |
| KR | `4位-7位` | publication；7 位为 grant；10 位为 application |

诊断码：`SP-NUM-EMPTY`、`SP-NUM-NO-DIGITS`、`SP-NUM-TOO-SHORT`、`SP-NUM-JUNK`、`SP-NUM-NO-COUNTRY`、`SP-NUM-UNKNOWN-COUNTRY`、`SP-NUM-KIND-UNKNOWN`、`SP-NUM-TYPE-UNKNOWN`。带诊断的号码仍保留解析结果，但 `needs_review: true`，不得悄悄丢弃或改写。

号码查询匹配等级：查询与记录 base_key 相同且 kind 相同（或查询未给 kind）为 `direct_base`；同 base 但 kind 不同记 `direct_base_kind_diff` 并列出该号已有的 kind；查询号码为优先权号或记录以优先权号命中记 `direct_priority`；同族其他成员记 `family_member`（分数低、依据写明观察到的链接）。不同国家但数字核心相同记 `near_miss`（`same_digits_other_jurisdiction`），不当作命中。无国家前缀的查询按数字核心跨国家匹配，命中时标 `U-JURISDICTION-INFERRED`；多个国家同时命中时全部列出并标歧义。校验位不一致标 `U-CHECK-DIGIT-MISMATCH`。

## 2. 同族归并（FAM）

只按记录中**可观察的链接**合并，使用并查集，成员排序与编号（`FAM-01`、`FAM-02`…）按原始记录顺序确定：

1. 任意两个专利记录共享同一号码 base_key（如 `EP 4 099 001 A1` 与 `EP 4 099 001 B1`，或同号不同译文/版本），依据 `shared_number:<base>`。
2. 共享同一优先权号码 base_key（声明类型为 `priority`），依据 `shared_priority:<base>`。
3. 显式 `family_links`：目标可为 `record_id` 或任一号码；目标不在语料中时记入 `unresolved_links`，不补造成员。
4. 相同的 `family_id_observed`（来自案件明确给出的观察族标识），依据 `observed_family_id`。

禁止：按标题、摘要、关键词、申请人、分类号或同一主题查询命中并族；按“看起来像同族”推断；把 PCT/EP/US 同主题文献默认并族。每条记录的族信息必须含 `scope: "observed_links_only"`、`exhaustive: false`、`claim_scope_equal: "unknown"` 与未观察到链接时的说明。多成员族内若共享优先权，标 `shared_priority_observed`，否则标 `explicit_or_number_link_only`。

## 3. 法律状态核验（LEGAL）

把观察文本归一为规范状态（保留原文，NFKC + casefold），按顺序匹配，先否定/具体后泛化：`invalidated`（invalidated/invalid/annulled/revoked/canceled/cancelled/not valid/no longer valid/not enforceable/宣告无效/无效/撤销）→ `abandoned`（abandoned/abandonment/abandon/放弃）→ `withdrawn`（deemed withdrawn/withdrawn/withdraw/撤回/视为撤回）→ `rejected`（rejected/refused/rejection/驳回）→ `expired`（expired/expire/expiry/期限届满/届满/保护期届满）→ `lapsed`（lapsed/lapse/not renewed/not in force/no longer in force/ceased/discontinued/未缴年费/终止/失效）→ `pending`（未授权/not granted/pending/under examination/substantive examination/awaiting examination/审查中/审中/实审/申请中/published application/application published/公开/未决）→ `active`（in force/active/valid/有效/维持有效/有效期内）→ `granted`（granted/patented/issued/registered/授权/已授权/授权公告/核准）。未匹配为 `unknown`。

每条观察记录：`raw_text`、归一状态、`as_of`、`source_type`（`official_register`/`official_publication`/`facsimile`/`aggregator`/`corpus_record`/`other`）、`is_official_register`、`source_locator`。判定规则：

- **官方登记观察**必须同时满足 `source_type == "official_register"`、`is_official_register == true`，且 `as_of` 有效、距案件 `as_of` 不超过 `stale_days`（默认 180 天）。只有此时 `official_register_checked: true`、`official_status_as_of` 为该日期，标题句写“官方登记状态（截至 <date>）”，并注明其后变化未知。
- 其他观察一律 `observed_only_unverified`，`current_official_status: "unknown"`，`official_register_checked: false`，并在 `headline` 中写明来源类型、观察日期与非官方性质。转载、聚合站、二手页面不得称为官方著录项。
- 无观察 → `unknown_no_observation`；观察全部来自红级被隐去来源 → `unknown_restricted_observation_only`。
- 两个及以上不同的非 unknown 归一状态并存 → `conflict_unresolved`（有官方新鲜观察时为 `official_observed_but_conflict`），`conflicts` 列出全部状态与日期，**不按多数、时间先后或平均裁决**，`needs_human_review: true`。
- 超过 `stale_days` 或日期缺失/非法 → `stale: true` 并标 `U-LEGAL-STALE`；审查中状态可能已变化，不作有效/无效结论。
- 黄级来源的 `raw_text` 截断到 160 字符并标 `truncated: true`；红级来源不输出状态文本，只计入 `restricted_observations`。
- **观察时间线（1.1）**：每件专利的 `legal_status[].tracking` 按 `as_of`（空日期排前）与 `source_id` 排序生成 `timeline`（每条含 `changed_from_previous`），并派生 `status_changes`（`{from, to, as_of}`）、`change_count`、`latest_observed_status` 与 `change_detected`；`unknown` 状态不参与变化序列，且 `observations_total = observations_shown + observations_restricted`。时间线只表示语料观察的变化，不代表官方登记历史；`verify` 的 C4 会独立复算核对。
- **日期解析（1.1）**：`parse_date` 支持 `YYYY-MM-DD`、`YYYY/MM/DD`、`YYYY.MM.DD`、`YYYYMMDD`、`YYYY年M月D日`（可缺月/日）、`Mar 5, 2024`、`5 March 2024`、`March 2024`；缺月/日时返回 `partial: true` 并按该月/年首日保守处理，非法日期返回 null（按日期缺失处理）。

## 4. 主题检索式与评分（SCORE）

查询字段：`keywords`（缺省时从 `text` 推导，英文去停用词、中文取二元组，最多 16 项）、`ipc_cpc`、`applicants`、`seed_numbers`、`date_from`/`date_to`/`date_field`。主题评分只用于未超授权限制的记录，输出分项与逐项依据：

| 分项 | 规则 | 上限 |
| --- | --- | --- |
| 关键词 | 每个词在 `title(3.0)、keywords(2.5)、abstract(2.0)、claims(1.2)、text(1.0)` 中取最佳字段：`权重×覆盖率 + 0.5×整词串出现`；除以词数 | 3.5 |
| 分类号 | 查询每个 IPC/CPC 与记录分类号逐一比较：完全相同 2.0；同大组子组前缀 0.8；同大组 0.5；子类前缀 0.4；同小类 0.25；取最佳后求和 | 3.0 |
| 申请人 | 归一名称（去法律后缀、标点）完全相等 1.5；词集合包含 0.75 | 2.0 |
| 引证 | 记录 `citations` 规范化后命中任一 `seed_numbers` 的 base_key，每个 +1.0 | 2.0 |

文本匹配：NFKC + 小写，连字符与标点转空格；英文 token 做轻量词干（复数、`-ed`、`-ing`），中文按连续汉字切二元组。覆盖率 = 词项 token 命中比例，整词串出现 = 归一短语为字段文本子串。日期过滤：专利默认用 `priority_date`（可被查询 `date_field` 覆盖），缺失时依次回退 `filing_date`、`publication_date`、`grant_date`；文献用 `year`。超出范围进 `screened_out`（`date_out_of_range`）；日期缺失保留并标 `U-DATE-MISSING`。得分低于 `min_score`（默认 1.0，可按案件配置）进 `screened_out`（`below_min_score`），得分 ≤ 0 只计入 `records_considered`。排序按 `(-score, record_id)`，同一查询内记录不重复。专利与技术文献使用相同公式，但文献只按标题/关键词/摘要/正文计分并可选带分类号；字段缺失不补造，标 `U-METADATA-MISSING`。

## 5. 许可分级与降级（LIC）

| 级别 | 展示 | 降级与标记 |
| --- | --- | --- |
| green | 标题（≤400 字符）、摘要（≤600 字符）、权利要求摘录（≤1200 字符）、权项版本摘录（≤1000 字符）、定位、完整证据 | 超长标 `truncated`（标题/摘要/摘要摘录/权利要求摘录）或 `text_truncated`（claim_versions[].text_excerpt）；`verify` C5 校验超长必带截断标记 |
| yellow | 仅元数据（标题 ≤200 字符）+ 摘要/权利要求/权项版本/法律状态观察短引（≤160 字符） | 标 `U-LICENSE-YELLOW`、`truncated`、`fields_withheld`；注明仅短引 |
| red | 不展示标题/摘要/权利要求/原文 | 只在 `restricted_items` 登记记录号、来源与原因，标 `U-RESTRICTED-WITHHELD`；能力降级为“需在授权环境查阅” |

来源未登记或缺少 `license_level`：按 yellow 降级并生成隐式来源，标 `SP-LICENSE-UNREGISTERED`，整体状态降为 `partial`。记录级许可比来源级更严格时取更严格者。红色记录不参与命中展示与依据引用；仅在内部判断是否存在可能相关条目并列入 `restricted_items`（不暴露文本或匹配词）。绿级超长字段一律按上限截断并分别在 `truncated`（`title`/`abstract`/`claims_excerpt`）与 `claim_versions[].text_truncated` 标注；截断标记缺失会被 `verify` 的 C5 判为失败。

**许可边界逐项记录**：`sp_legal.build_license_boundary` 为每个来源生成 `license_boundary`：`field_scope_declared`（输入的字段可展示范围 `permitted_fields`/`display_fields`/`field_scope`/`display_scope`，空数组表示明确禁止展示任何字段）、`display_scope_effective`（按 `license_level` 强制计算的可展示性、引用能力与展示上限）、`retention`（留存期限）、`confidentiality`（企业保密要求）、`attribution`/`redistribution`（署名与再分发要求）、`declared_missing` 与 `status`（`complete`/`partial_not_declared`）。边界声明可写在来源顶层或 `license_boundary`/`rights`/`compliance`/`license_terms` 容器；未声明的留存期限或企业保密要求保持 `null` 并列入 `declared_missing`，不推断默认许可，同时产生 `SP-LICENSE-BOUNDARY-MISSING` 警告与 `R-LICENSE-BOUNDARY-MISSING` 复核项。`auto` 透传上述边界字段，`brief.md` 的来源行展示展示上限、`retention` 与 `confidentiality`（未声明显示“未声明”）。

## 6. 边界与异常

| 情形 | 处置 | 标记/状态 |
| --- | --- | --- |
| 号码查询无效（空、无数字、过短） | 不检索，输出诊断 | `status: invalid`，`U-NUMBER-INVALID`，整体 `partial` |
| 查无结果（且无受限可能条目） | `status: no_match`，列 `near_misses` 或“无接近项”，不补造 | `U-NO-MATCH` |
| 仅红级来源可能相关 | `status: restricted_only`，`hits: []` | `U-RESTRICTED-WITHHELD` |
| OCR 合并边界 | 命中展示 `ocr_boundary: true`，权利要求 `verbatim: false` | `U-OCR-BOUNDARY` |
| 查询/来源访问或接口异常（需授权、限流、不可用、未执行、执行报错） | 不检索、不补造；`status: "error"`、`hits: []`、`access_error{category,code,label,http_status,matched,field,source_id,message}`；来源受限记 `sources[].access_error` 与 `summary.sources_blocked`；`run_status.not_completed` 写明未取得结果 | `U-AUTH-REQUIRED`/`U-RATE-LIMITED`/`U-SOURCE-UNAVAILABLE`/`U-QUERY-NOT-EXECUTED`、`SP-SOURCE-ACCESS-ERROR`、`R-ACCESS-BLOCKED` |
| PDF 无文本层（扫描件）或加密 | 不伪造文本；`ocr_required: true`/`encrypted: true`，`auto` 写入 `_todo` 提示 OCR/人工处理 | `sp_pdf.py` 结果字段 `text_layer: false`、`likely_scanned`、`note` |
| 权利要求多版本文本不同 | 逐版本列出来源与日期，不假定范围相同 | `U-CLAIM-VERSIONS-DIFFER` |
| 同族范围未知 | 每条同族信息附说明 | `U-FAMILY-NONEXHAUSTIVE` |
| 官方状态未核验 | 标题句标明，不写现行结论 | `U-LEGAL-UNVERIFIED` |
| 缺失元数据（日期/分类/申请人等） | 按可用字段计分并记录缺失 | `U-METADATA-MISSING` |

## 7. 输入归一与复核清单（1.1）

- **bundle 归一**：`sp_pipeline.validate_bundle` 先做字段别名归一再校验：扁平号码键（`publication_number`/`pub_number`/`grant_number`/`patent_number`/`application_number`/`priority_number`/`pct_number`/`number` 等）与 `priority_claims`/`priorities`/`priority_numbers` 合并到 `numbers`；字符串型 `keywords`/`ipc_cpc`/`applicants`/`inventors`/`authors`/`citations`/`locators`/`references`/`cited_by` 转为单元素数组；来源可用 `source_id` 映射的 dict 传入（按 `source_id` 顺序），支持 `license/access_level/level/tier` 与 `accessed/as_of/retrieved/last_checked` 等别名；缺 `kind` 时按号码/文献字段推断，观察缺 `source_id` 时继承记录 `source_id`；OCR 别名（`ocr/ocr_boundary/ocr_note/ocr_merged` 等）触发 `ocr_boundary` 并进入复核队列；`title`/`abstract`/`claims_text`/`text`/`ocr_note` 为列表时用空格连接为标量（`verify` C5 用同一规则核对原文），`numbers[]` 中缺 `value`/`number` 的字典按字段名取号码；`claim_versions[]` 支持 `id/version/date/type/claim_text/excerpt/locator/source_locator` 等别名，`family_links[]` 支持 `to/target/target_record_id/record_id`、`type/basis` 与 `locator/source_locator` 别名（C2 定位白名单同步接受）。`records`/`queries` 非数组仍报 `SP-BUNDLE-RECORDS`/`SP-BUNDLE-QUERIES`。
- **查询归一**：`type` 支持 `number/号码/专利号`、`topic/主题/关键词/keyword`、`family/同族` 等别名；号码查询兼容 `number/patent_number/query_number/number_value/value/text/query`；主题查询兼容 `text/query/query_text/question/topic_text/subject`、`keywords/terms`、`ipc/ipc_cpc/cpc/classifications/classification`、`applicants/applicant/assignees/assignee`、`seed_numbers/seeds/seed/citation_seeds/seed_number`，列表字段可为字符串或数组；`auto` 另支持字符串查询并自动归类（含号码→number，其余→topic）。
- **复核队列**：`result.json` 的 `review_queue` 汇总确定性复核项（`R-LEGAL-CONFLICT`、`R-LEGAL-STALE`、`R-LEGAL-RESTRICTED`、`R-LEGAL-UNVERIFIED`、`R-LEGAL-CHANGE`、`R-OCR-BOUNDARY`、`R-CLAIM-VERSIONS-DIFFER`、`R-METADATA-MISSING`、`R-QUERY-INVALID`、`R-NO-MATCH`、`R-RESTRICTED-ONLY`、`R-ACCESS-BLOCKED`、`R-LICENSE-BOUNDARY-MISSING` 等），`high` 优先、同优先级按加入顺序，`summary.review_items_total` 与 `case_brief.review_queue_size` 同步计数；完整代码表见 `references/checklists.md` 与 `assets/query_templates.json`。
- **确定性**：所有排序、哈希与编号只依赖输入内容与 `as_of`，不使用系统时钟或随机数；同一输入重复运行 `result.json` 字节一致。

## 8. PDF 文本层抽取与访问异常（1.2）

- **PDF 文本层（PDF-TEXT）**：`scripts/sp_pdf.py` 纯标准库离线解析 PDF（支持经典 xref 表与 xref 流、损坏 startxref 的顺序回退、FlateDecode 流、ToUnicode CMap（bfchar/bfrange）、`/Differences` 编码、Form XObject 嵌套内容），输出每页 `lines`、`first_line`、`char_count` 与 `text_layer`/`ocr_required`/`likely_scanned`/`encrypted`/`image_xobjects`/`warnings`；定位格式为 `文件名#pN-Ln`（`sp_pdf.locate`）。无文本层（仅图像）标 `ocr_required: true` 且不输出伪文本；加密 PDF 只识别 `/Encrypt` 标 `encrypted: true`，不解密、不伪造文本；错误码 `SP-PDF-HEADER`/`SP-PDF-READ`/`SP-PDF-EMPTY`/`SP-PDF-PARSE`。
- **PDF 附件抽取（auto）**：记录中 `file`/`pdf`/`pdf_path`/`attachment`/`attachment(s)`/`material(s)`/`document`/`document_file`/`document_path`/`source_file`/`local_file`/`content_file`/`facsimile`/`facsimile_path`/`facsimile_file`/`original_pdf`/`original_file`/`patent_pdf`/`path` 或 `.pdf`/`.txt`/`.md` 定位引用的本地材料会被只读抽取（OCR 标记别名另含 `merged cell`/`合并单元格`/`ocr boundary`/`ocr边界`），结果写入 `fields.text`（缺省时）或 `fields.extracted_text`、`locators`（`文件名#pN-Ln`）、`material_extraction` 摘要；无文本层/加密/缺失材料分别写入 `_todo`，不补造内容。
- **访问异常分类（ACCESS-ERROR）**：`classify_access_error`/`detect_query_access_error`/`_source_access_error` 将值归一为 `auth_required`（HTTP 401/403/407、login/auth 关键词、`login_required` 等）、`rate_limited`（HTTP 429、rate limit/throttle/quota/限流）、`source_unavailable`（其余 4xx/5xx、timeout/unavailable/接口异常）、`not_executed`（`executed/completed=false`、`not_executed/skipped=true`、未执行）与 `execution_error`（其他显式报错），并映射到 `U-AUTH-REQUIRED`/`U-RATE-LIMITED`/`U-SOURCE-UNAVAILABLE`/`U-QUERY-NOT-EXECUTED`；HTTP 状态码优先于文字消息。查询命中该分类时 `status: "error"`、`hits: []`、`hit_count: 0`、`rules_applied: ["ACCESS-ERROR"]`，notes 写明未执行/未取得结果、未补造、不据此判断无命中；来源访问异常影响其 `source_id` 的查询并进入 `SP-SOURCE-ACCESS-ERROR` 警告、`sources[].access_error` 与 `R-ACCESS-BLOCKED`。
