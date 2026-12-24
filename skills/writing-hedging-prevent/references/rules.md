# 规则手册：状态判定、对冲许可与检查编码（whp-rules-v1）

本手册对应 `scripts/` 的实现，评分权重与题面一致：优先防止“把待核实/未报告写成研究缺陷、堆砌万能防御句”（R1），同时保留研究事实、阴性结果、设计边界与必要限定（R2/R3），并保证成品可直接使用（R4）。

## 1. 提纲条目的七种状态

| 状态 | 含义 | 默认计划角色 | 默认必需 |
| --- | --- | --- | --- |
| fact | 已核实的研究事实 | finding | 是 |
| negative | 已核实的阴性/无显著结果 | negative | 是 |
| boundary | 设计边界或真实局限 | boundary | 是 |
| unverified | 待核实的问题/疑问 | open_question | 否 |
| unreported | 记录未报告的信息 | omit | 否 |
| future | 未来研究建议 | future | 否 |
| ambiguous | 状态不明或超出授权范围 | omit | 否（触发人工复核） |

判定优先级（`hp_lexicon.classify_status`）：
1. 条目元数据里的状态字段（如 `source_status` / `status` / `evidence_status` / `verification` / `来源状态` / `状态`），支持中英文别名（已核实/verified、阴性/negative、设计边界/局限/boundary、待核实/unverified、未报告/unreported、未来/建议/future 等）；别名先精确匹配，再做子串匹配：逐一检查每个命中位置，若其前紧邻否定前缀（un-/non-/not-/no-/dis- 或 未/无/非/不/没）则跳过该命中并继续扫描，非 fact 组先于 fact 组检查，因此 `unverified`/`unconfirmed`/`not_verified`/`not reported`/`未核实` 等判 unverified，`unverified_fact`/`unconfirmed finding` 判 unverified，而 `已核实（无改动）`/`已核实事实（非局限）` 仍判 fact；
2. 文本行内的状态标签（如“（待核实）”）；
3. 元数据里的类型字段（`type` / `kind` / `tag` / `label` / `category` / `role` / `source_type`，支持 F/N/B/Q/R 及中英文别名）；
4. 文本模式：先判“未报告/未测量”，再判“待核实/是否疑问句”，再判阴性、设计边界、未来建议，最后才是事实；
5. 以上都不命中时，若条目元数据的 `section` / `section_title` / `group` / `part`（如字典提纲的分组名、列表分组展开的 section）本身能按上述别名规则解析出状态（如“已核实事实”“待核实问题”“研究局限”），按该状态兜底分类（明示的 `source_status` 等仍优先）；仍无法解析才记为 ambiguous，不会被当成必须写入的条目。

## 2. 设计判断（因果许可）

`hp_analyze.detect_design` 从研究记录中识别设计类型：
- 观察性信号（横断面、观察性、回顾性、问卷调查、cross-sectional、observational、survey 等）-> `causal_allowed=False`；
- 实验性信号（随机对照、随机分组、干预试验、randomized、controlled trial 等，且前面没有“未/无/非/不”等否定词）-> `causal_allowed=True`；
- 同时命中时，观察性优先。

`causal_allowed=False` 时，finding/negative 角色句子中若出现因果动词（导致、改善、证明、causes、improves、proves 等）且没有相关/关联/associated 等关联措辞，报 `CAUSAL_OVERCLAIM`。

## 3. 对冲许可（licensed hedging）

- 每个防御性表达命中归入一个 topic：`caution_generic`（空泛谨慎，如“存在一定局限性”“应谨慎解读”“仅供参考”）、`future_generic`（泛泛呼吁“尚需更多研究”）、`confounding`、`generalizability`、`sample_size`、`design_causal`、`measurement`、`duration`、`scope`，或 `epistemic`（可能/或许/might/may/could 等弱化语气）。
- `licensed_topics` 只来自 boundary 条目与记录中被识别为设计边界/局限的句子（`record_limits`：RL01...）；待核实与未报告条目绝不提供许可。
- 角色规则：
  - finding / negative：不允许任何 topic 防御表达（`HEDGE_ON_FINDING`）；
  - boundary：只允许 licensed_topics 内的 topic，其余报 `UNLICENSED_TOPIC`；
  - open_question / future / context：topic 仍须 licensed，且空泛套话仍须显式放开；
  - caution_generic 默认一律禁止（`UNLICENSED_BOILERPLATE`），除非计划中 `allow_caution_generic=True`；
  - future_generic 仅在角色为 future 且计划/台账中存在未省略的 future 条目时许可（`future_licensed`，默认计划含未来条目时通常成立）；
  - epistemic 只允许出现在 boundary / open_question / future 角色，出现在 finding/negative 报 `HEDGE_ON_FINDING`，其他角色报 `UNLICENSED_BOILERPLATE`。
- 重叠命中：按起点排序，长匹配优先、套话优先于语气词，被覆盖的命中丢弃（`hp_lexicon.find_hedges`）。
- 待核实问句豁免（`open_ok`）：句子角色为 `open_question`（显式 `[ID:Q]` 或由待核实条目推断）、含疑问/未知框架词（是否、会不会、尚不清楚、尚无法回答、待核实、问号等）且不含缺陷断言（“存在/属于/是…局限/缺陷/偏倚/混杂”等）时，缺陷词不触发 `UNVERIFIED_AS_DEFECT`，topic 防御词按已许可处理（`caution_generic`/`future_generic` 仍受禁）。检查缺陷断言前先去掉“是否存在/是否会/有没有/能否/可否/是不是（+可能/会/属于/构成…）”等疑问短语，所以“是否存在混杂因素尚不清楚”不会误报；若句子直接断言“本研究存在…局限/偏倚”，仍报 `UNVERIFIED_AS_DEFECT`（high）。

- 否定防护：谨慎类套话（`谨慎解读`、`需谨慎`）带否定前瞻保护，紧邻“无/不/非/需/必”等否定或承接词时不命中，如“无需谨慎解读”“不必谨慎解读”不计为防御表达。
- 主题词表补充：`scope` 额外含医院、学校、门诊、住院、抽样、样本来源、招募、机构、场所；`measurement` 额外含自评、自测。

## 4. 带标记草稿语法

- `[O01:F]`：引用提纲条目 ID + 角色；角色字母 F=finding、N=negative、B=boundary、Q=open_question、R=future、C=context（背景/衔接，不承担事实主张）。
- `[C]`：无 ID 的背景句。
- 标记建议写在句末标点之前（如 `……[O01:F]。`）；若误写在句号之后（`……。[O01:F]。`），`split_sentences` 会把仅含标记的片段并入前一句，`strip_markers` 会去掉标记夹在两句号之间产生的重复标点，但仍应按建议写法以免角色错位。
- `compile_clean` 编译时删除全部标记并规整空格（含标点前空格、左括号后空格），不改变正文标点与字符宽度。
- 未知标记报 `TAG_UNKNOWN`；若编译后正文仍残留 `[X:F]` 形态文本报 `RESIDUAL_MARKER`（high）。
- 未标记句子：若与某条目 token 重合度 ≥ 0.5（`match_item`）则按该条目状态推断角色；否则视为 untagged；在混合标记草稿中对其报 `UNTAGGED_SENTENCE`（low）。
- 未标记句中的缺陷措辞（局限/不足/偏倚/limitation 等，`DEFECT_RE`，但不含“不足以”）：若匹配到 unverified/unreported 条目报 `UNVERIFIED_AS_DEFECT`（high）；若匹配到 finding/negative，或句中 topic 超出 licensed_topics 报 `UNLICENSED_DEFECT`（high）。标记句同理：`[O03:F]` 配待核实条目会先报 `ROLE_STATUS_MISMATCH`。

## 5. 检查编码与严重度

严重度规则：`HEDGE_ON_FINDING`、`UNLICENSED_TOPIC`、`UNLICENSED_BOILERPLATE`、`CAUSAL_OVERCLAIM` 在角色由标记显式给出（finding/negative/boundary/open_question/future）时为 high，在角色由匹配推断或为 untagged/context 时为 medium；`UNLICENSED_DEFECT` 在显式 finding/negative/boundary 上为 high、推断或 untagged 时为 medium；其余编码严重度见下表。

| 编码 | 严重度 | 触发条件 | 典型修正 |
| --- | --- | --- | --- |
| EMPTY_BODY | high | 编译后正文为空 | 按计划补写正文 |
| RESIDUAL_MARKER | high | 编译后正文仍残留标记形态文本 | 删除多余标记或改用合法标记 |
| ROLE_STATUS_MISMATCH | high | 正文标记或计划给出的角色与条目状态不匹配（规则表 `hp_analyze.ROLE_OK`；例如待核实/未报告条目配 finding 或 negative） | 使用条目默认角色；待核实只做 open_question |
| UNVERIFIED_AS_DEFECT | high | 待核实/未报告内容被写成研究缺陷（缺陷措辞命中 `DEFECT_RE`） | 从缺陷描述中移出，改为明确的待核实问题或不写 |
| UNLICENSED_DEFECT | high（显式标记）/ medium（推断或 untagged） | 缺陷措辞出现在 finding/negative 角色，或缺陷主题超出 `licensed_topics` | 只在 boundary 角色写已授权边界 |
| HEDGE_ON_FINDING | high（显式标记）/ medium（推断或 untagged/context） | finding/negative 角色句中出现防御表达（套话、topic 限定或 epistemic 语气词） | 删去防御表达，直接陈述已核实结果 |
| UNLICENSED_TOPIC | high（显式标记）/ medium（推断或 untagged/context） | boundary/open_question/future/context 使用了未在 `licensed_topics` 中的 topic 防御表达 | 换成已授权主题或删除 |
| UNLICENSED_BOILERPLATE | high（显式标记）/ medium（推断或 untagged/context） | 空泛谨慎套话、泛泛未来呼吁或未许可语气词（caution_generic 默认禁止，除非 `allow_caution_generic=True`） | 删除空泛套话，只保留有来源的具体边界 |
| CAUSAL_OVERCLAIM | high（显式标记）/ medium（推断） | `causal_allowed=False` 时 finding/negative 使用因果动词且不含关联措辞 | 改为“相关/关联/伴随”等关联表述 |
| FABRICATED_NUMBER | high | 正文中的阿拉伯数字未出现在提供的材料里 | 删除或改回材料中的数字 |
| REQUIRED_ITEM_MISSING | high | 必需条目（fact/negative/boundary 且非 optional，或 `plan.must_include` 且未 omit）未在正文覆盖 | 按计划补入对应句子并打标记 |
| TAG_UNKNOWN | high | 标记中的条目 ID 或角色字母不在台账/角色表内 | 修正 ID 或角色字母 |
| WORD_COUNT_OUT_OF_RANGE | medium | 编译后字数不在要求范围 | 调整篇幅 |
| LANGUAGE_MISMATCH | medium | 正文语言与要求语言不符 | 改用要求语言重写 |
| STYLE_HEADING_NOT_ALLOWED | medium | `no_headings=True` 但正文含 Markdown 标题行 | 去掉小标题，改为连贯段落 |
| BODY_CONTAINS_SOURCE_TABLE | medium | `no_appendix_tables=True` 但正文含表格行或来源表/自评表字样 | 删除表格与自评说明 |
| UNTAGGED_SENTENCE | low | 带标记（tagged）草稿中出现既无标记又未匹配到条目的句子 | 补 `[C]`（背景句）或对应条目标记 |
| PLAN_DUPLICATE_ITEM | medium | 计划中同一条目重复出现 | 去重 |
| PLAN_UNKNOWN_ITEM | high | 计划引用了台账中不存在的条目 | 修正 ID |
| PLAN_OMIT_REQUIRED | medium | 计划把同一条目既标 omit 又标 must_include | 二选一 |
| PLAN_ITEM_MISSING | medium | 台账中必需条目未出现在计划里（build 阶段补充检查） | 补入计划或显式标记 optional |

## 6. 计划字段（plan.json）

- 顶层：`case_id`、`language`、`causal_allowed`、`licensed_topics`、`word_range`、`word_range_raw`、`markup`（默认 True）、`no_headings`、`no_appendix_tables`、`contract_values`（字段名 -> 显式取值，覆盖自动映射）、`status`（空串表示由 lint 推导，可显式设为 complete/partial/needs_review）、`uncertainty`（初始不确定说明列表）、`needs_human_review`（初始复核标志）、`items`。
- `items[]` 键：`id`（Oxx，或记录来源的 RLxx/RNxx）、`source`（outline / record_limit / record_negative）、`status`、`role`、`omit`、`must_include`、`text`、`topics`、`numbers`、`allowed_modality`、`note`。
- 默认计划：提纲中的 fact/negative/boundary 条目 `must_include=True`；unverified -> open_question（不省略但不强制），unreported 与 ambiguous -> omit；记录中识别出的边界句（RLxx）与阴性句（RNxx）作为可选补充条目（`omit=False`、`must_include=False`），避免与提纲条目重复时强制重复。
- 开关：空泛谨慎默认全部禁止，如需放开在计划中设置 `allow_caution_generic: true`；泛泛未来呼吁句式仅在角色为 future 且计划放行 `future_licensed` 时允许。
- `validate_plan(plan, ledger)` 检查重复条目、未知角色、未知条目、省略与必需冲突以及角色/状态不匹配。

## 7. lint 报告与状态推导

- `lint_draft` 返回键：`case_id`、`language`、`word_count`、`word_range`、`words_ok`、`mode`（tagged：至少一句带合法标记；plain：完全无标记）、`coverage{required, covered, missing}`、`metrics`、`findings[]`（每条含 code/severity/sentence/detail）、`uncertainty`、`licensed_topics`、`causal_allowed`、`counts{high, medium, low}`、`status_suggestion`。
- `metrics` 键：`sentences`、`tagged_sentences`、`untagged_sentences`、`hedge_occurrences`、`boilerplate_hedges`、`epistemic_hedges`、`licensed_hedges`、`unlicensed_hedges`、`unlicensed_defects`、`unverified_defect_promotions`、`causal_overclaims`、`fabricated_numbers`、`required_covered`、`required_total`、`word_count`、`word_range`、`words_ok`、`language`、`redundant_sentences`。
- 纯无标记草稿（plain 模式）不报 `UNTAGGED_SENTENCE`，句子按 token 重合度（阈值 0.5）推断角色；带标记草稿才检查标记完整性与 `UNTAGGED_SENTENCE`。
- 状态推导（`finalize_report`）：high>0 -> `needs_review`；仅有 medium -> `partial`；全 0 -> `complete`。`uncertainty` 汇总 case 级不确定项（ambiguous 条目、缺少提纲/记录、未映射的契约字段等）。

## 8. 构建产物与自查

- `out/result.json`：字段顺序为 `case_id` 在最前，随后按 `output_contract` 声明顺序填入全部字段，再补齐 `status`、`uncertainty`、`needs_human_review`（契约已含 `uncertainties` 时不重复补 `uncertainty`）。契约可来自 case 的 `output_contract`，也可由 `common/output-requirements.md` 的字段表/JSON 示例/字段清单推断（`loaded['contract_source']` 为 `case`/`requirements_doc`/`none`）；带子字段的 `object` 字段（如 `result` 内含 `discussion`、`word_count`）按子字段自动填充；`evidence` 填充 lint/字数/覆盖/限定自检摘要。若公共说明给出中文状态词（成功/部分完成/无法判断/失败，`loaded['status_vocab']=='zh'`），`status` 输出对应中文词（complete->成功，partial/needs_review->部分完成），lint 报告内部仍保留英文。字段表或字段清单中的点号字段（如 `result.discussion`）仅在父字段为 `object` 时归并到父对象的子字段（父字段为 string 等类型时忽略该子字段）；`discussion.md`、`result.json`、`notes.txt` 等文件名 token 的扩展名（md/txt/jsonl/py/yaml/csv 等）在过滤表内，不会被解析为点号字段。
- `out/discussion.md`：`compile_clean` 编译后的干净正文（UTF-8 无 BOM）。
- `report-dir`（默认 `work/`）：`lint_report.json`、`plan_used.json`、`ledger_used.json`、`run_summary.json`（规则版本、case_id、status、计数、字数与区间、覆盖、contract_source、`result.json` 与 `discussion.md` 的 sha256；确定性、无时间戳与绝对路径）。
- `verify_build`：在临时目录以相同输入重建并逐字节比较 `result.json` 与 `discussion.md`，返回是否一致及两文件的 sha256 前 16 位摘要。
- `load_case` 额外支持：目录入口（自动定位 `case.json`/`input.json`；也识别 `cases/*/input.json`、`environment/cases/*/input.json` 与深度限定的唯一 JSON，多案例目录报错并列出候选）、case 字符串字段指向同目录或 `materials/` 的相对文件引用、向上 4 层查找 `common/output-requirements.md`（含 `environment/common/`）并并入需求文本、默认依次扫描案例目录与其上两级的 `materials/` 子目录。
