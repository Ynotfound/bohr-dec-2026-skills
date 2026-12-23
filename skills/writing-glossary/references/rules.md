# writing-glossary 判定规则（references/rules.md）

本文件说明 `scripts/` 中可执行规则，便于人工复核与二次开发。所有判定只依赖输入材料，不联网、不调用模型。

## 1. 输入归一化与模式

- 模式取值 `audit` / `build` / `maintain`（别名 `c01` / `c02` / `c03`）。声明值无法识别时推断：有维护请求 → maintain；有旧术语表行 → audit；否则 build。`mode_source` 记录 `declared` 或 `inferred`。
- `brief` 可内联、指向相对 case 文件的路径，或回退到同目录 `brief.json`；`domain` 缺失记为 `未声明领域` 并写入诊断。
- 来源字段 `access` 归一化为 `full_text`、`abstract_only`、`metadata_only`、`unread`、`access_failed`、`missing`；有 `text` 但未声明访问级别时按 `full_text` 处理，仅有 `abstract` 时按 `abstract_only` 处理。
- 来源类型 `kind` 分为学术（`journal`、`review`、`article`、`research_article`、`preprint`、`book`、`chapter`、`conference` 等）与非学术（`note`、`reading_note`、`webpage`、`blog`、`news`、`slides`、`forum`、`wiki` 等）。非学术来源可作线索，但不能支撑 collected 术语。

## 2. 来源卡去重

- `work_key`：优先小写 DOI；无 DOI 时用归一化标题与年份。
- 同一 `work_key` 的多个原始入口合并为一条来源卡：主入口按访问级别优先级（`full_text` < `abstract_only` < `metadata_only` < `unread` < `missing` < `access_failed`）选取，其余入口进入 `routes`，全部原始 ID 记入 `raw_ids`。
- 去重后独立论文数计入 `sources_counted`；证据与术语只允许引用主入口 ID，不得引用已合并入口（V12 检查）。

## 3. 释义对抽取与概念聚类

- 中英对照模式：`中文（English[, ACR]）` 与 `English（中文）`，支持中英文括号及全角/半角逗号；括号内额外缩写写入 `acronyms` 并进入 `aliases`。
- 英文候选过滤：去除首尾标点、停用词与单位样词（如 `mAh`、`eV`），拒绝含数字、超过 6 个词或首尾为停用词的串；允许单个带连字符的复合词（如 `self-discharge`）；拒绝单个全大写词。
- 种子概念来自：简报 `concepts`、旧术语表 `zh`/`en`、维护请求文本中的对照写法。
- 以归一化中文 / 归一化英文（小写、空白折叠）做并查集聚类；同一概念的不同英文表面形式取出现次数最多者，次数相同优先小写开头，再按长度与字典序，保证确定性。其余表面形式及旧表别名进入 `aliases`。

## 4. 证据与线索

- 定义线索 `DEF_CUES`：`是指`、`定义为`、`指的是`、`称为`、`简称`、`意指`、`是一种`、`是一类`、`是常用`、`为一种`、`refers to`、`is defined as`、`defined as`、`denotes`、`is a`、`is an`、`is the`、`are the`、`is termed`、`known as`、`stands for`、`is used to`、`are used to`、`is one of`。
- 边界线索 `BOUNDARY_CUES`：`仅指`、`特指`、`仅限于`、`仅限`、`区别于`、`不同于`、`不包括`、`不适用于`、`只在`、`仅当`、`only when`、`only if`、`restricted to`、`distinct from`、`as opposed to`、`not to be confused`、`does not include`、`limited to`、`in contrast to`。
- 证据记录字段：`id`、`source_id`、`locator`（如 `para3#s1`）、`quote`（原句）、`read_scope`（`full_text`/`abstract`）、`quote_status`（`verified`/`not_found`/`source_missing`/`unverified_no_text`）、`match_type`（`gloss`/`definition`/`usage`/`existing_record`）、`academic`、`kind`、`language`、`is_gloss`、`definition_cue`、`boundary_cue`、`origin`（`existing`/`extracted`）、`term_ids`、`pending_ids`。
- 引文核验：对空白做归一化后必须逐字出现在所声明读取范围的原文中；旧表引文找不到即标 `not_found` 并作为审计问题 `quote_not_found`。
- collected 术语的定义证据与边界证据（若有）必须 `quote_status=verified`、`read_scope=full_text`、`academic=true`；`definition` 为原文定义子句抽取（`definition_basis=explicit_definition`）或旧表继承（`definition_basis=inherited`），不改写。

## 5. 待补证原因（PENDING_REASONS）

`no_academic_source`（仅非学术来源）、`abstract_only`（仅摘要可用）、`keyword_only_no_definition`（仅出现关键词、无定义句）、`gloss_without_definition`（有对照无定义）、`mapping_unverified`（旧表中英配对未被全文支持）、`concept_mismatch`（概念与证据不匹配）、`access_failed`（全文获取失败）、`missing_source`（来源缺失）、`unread_source`（来源未读）、`metadata_only`（仅有元数据）、`unpaired_concept`（只有单语词形）、`not_in_materials`（材料中未出现）、`disputed`（存在冲突）、`evidence_not_found`（引文未在原文找到）。

待补证项字段：`id`、`zh`、`en`、`subfield`、`aliases`、`reason`、`reason_detail`、`suggested_action`、`evidence_ids`、`source_refs`（`[{id, access}]`）、`status=pending`、`review_status`、`original_id`、`audit_issues`、`source_note`。`access_failed`/`missing_source`/`unread_source`/`metadata_only` 类必须给出非空 `source_refs`（V08 检查）。术语表与待补证表按归一化中英文互斥（V09 检查）。

## 6. 旧表清洗与变更记录

审计问题写入 `audit_issues`（含 `row_id`、`code`、`detail`、`before`/`after` 等）：如 `concept_mismatch`（中英错配）、`duplicate_word_form`（重复词形）、`quote_not_found`（旧引文无法核验）。

每个实质性改动都生成一条变更记录：`id`（`CH-001` 起）、`request_id`（旧表清洗为空）、`action`、`target_type`（`term`/`pending`/`sources`）、`target_id`、`merged_ids`、`before`、`after`、`reason`、`result`、`issue_code`、`evidence_ids`。

| action | 含义 | result 取值 |
| --- | --- | --- |
| `correct_mapping` | 按全文对照修正旧表中英错配 | `corrected` |
| `merge_duplicate` | 合并重复词形，保留旧 ID | `merged` / `already_merged` / `no_duplicate` |
| `replace_evidence` | 用可核验全文引文替换失效旧引文 | `replaced` |
| `move_to_pending` | 旧行证据不足，转入待补证 | `pending` |
| `verify_mapping` | 请求：核对中英对应 | `confirmed` / `needs_review` / `still_pending` |
| `dedupe_sources` | 请求：按论文去重来源 | `merged` / `no_duplicate_routes` |
| `check_boundary` | 请求：核对使用边界 | `confirmed` / `unspecified` |
| `add_term` | 请求：补充术语 | `added` / `pending_only` / `already_exists` |
| `access_impact` | 请求：说明获取受限的影响 | `reported` |
| `unrecorded_request` | 无法识别的请求（同时写入诊断） | `unresolved` |

请求类型识别：显式 `type` 优先；否则按关键词顺序 合并 → 同论文/入口去重 → 边界 → 新增/补充 → 全文/获取/影响 → 核对/对应 → 未识别。

## 7. ID 稳定与确定性

- 旧表 ID 保留在术语或待补证项上（`original_id`）；被合并行的 ID 仅出现在 `merged_ids`。新术语用 `TERM-0001` 起，待补证用 `PEND-001` 起，证据用 `EXEV-01` 起，变更用 `CH-001` 起。
- 所有列表按 ID 自然顺序排序；`run_log` 不含任何时间戳；相同输入重复运行产物逐字节一致。

## 8. 朴素基线（baseline）

`baseline.naive` 模拟“直接检索对照与旧表种子、不做访问级别/定义/引文核验、去重覆盖旧 ID、无待补证表”的做法；`baseline.skill` 用同一评价口径重算本技能输出。指标：`collected`（收录数）、`grounded`（有可核验全文证据的定义数）、`old_ids_retained`（保留的旧 ID 数）、`sources_counted`（计入来源数）、`pending`（待补证数）、`pending_items_wrongly_collected`（本应待补证却被收录数）、`verifiable_quotes_with_locator`（可逐字核验且带定位的证据数）、`changes_recorded`（技能变更记录数）；另有 `old_rows_total`、`pending_total` 与说明 `note`。基线仅用于自测对照，不代表官方评分。
