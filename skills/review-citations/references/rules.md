# 规则目录与判定口径

本文件逐条说明 `review-citations` v1.1.0 的 62 条规则 ID。所有规则都是离线、确定性的：只使用输入稿件、`sources`、`references`、`claims` 与 `task.md` 中的信息，不调用网络或模型。`facet` 取值固定为 `factual`（事实核验）、`citation_support`（引用支持）、`method_design`（方法设计）、`statistical_report`（统计报告）、`argument_chain`（论证链）、`academic_norm`（学术规范）。`problem_type` 取值为 `fact_error`、`insufficient_evidence`、`normative_issue`、`suggestion`；`severity` 取值为 `critical`、`major`、`minor`、`info`；finding `status` 取值为 `issue`、`needs_review`、`pass`、`not_checked`。

## 1. 全局阈值与信号（`rc_text.py` / `rc_numbers.py`）

| 名称 | 默认值 | 含义 |
|---|---|---|
| `topical_overlap_min_shared_tokens` | 2 | 主张与来源最佳句至少共享 2 个内容词（英文按词干/词形归一，停用词与纯数字剔除）才认为存在主题重叠 |
| `topical_overlap_min_coverage` | 0.25 | 主张内容词被来源句覆盖的最低比例 |
| `partial_coverage` | 0.65 | 覆盖率达到该值且无矛盾/过度推断时倾向 `supported`；低于该值且有部分覆盖时给 `S02`/`partially_supported` |
| `polarity_min_coverage` | 0.35 | 检测到方向相反（如 increase vs decrease、improve vs worsen、有效 vs 无效）且覆盖率达到该值时给 `S03` |
| `numeric_tolerance_abs_base` | 0.01 | 数字比较的绝对容差基数；同时考虑报告精度（半数末位，half-ULP） |
| `default_alpha` | 0.05 | 未从文本或 rubric 读到 alpha 时使用；可从“显著性水平为 0.05”“alpha = 0.01”等表达读取 |
| `title_match_jaccard_source` | 0.6 | 来源与参考文献标题词集合 Jaccard 阈值（强标识符冲突时强制不匹配） |
| `title_match_jaccard_version` | 0.7 | 预印本/正式版本分组时的标题相似阈值（同 DOI/arXiv/PMID 可直接分组） |
| `title_jaccard_reference_source_match` | 0.6 | 参考文献与匹配来源记录标题词集合 Jaccard ≥ 该值判 `match`（`reference_checks` 的 `title` 行） |
| `title_jaccard_reference_source_conflict` | 0.25 | 来源按强标识符（DOI/arXiv/PMID）命中但标题 Jaccard < 该值时判 `D08` 标识符指向不同作品 |
| `near_duplicate_title_jaccard` | 0.75 | 两条参考文献标题词集合 Jaccard ≥ 该值且非精确重复、非同一作品版本对时判 `D11` 疑似近重复条目 |
| `full_manuscript_min_chars` | 1200 | 判断“完整稿件”而非短摘录的字符下限之一 |
| `efficacy_small_sample_n` | 200 | 判定“小样本单臂疗效推断”时使用的样本量阈值 |

强度/范围线索：强断言词（prove、confirm、demonstrate、eliminate、cure、all patients 等）、因果词（cause、lead to、reduce、improve、导致、改善 等）、缓和词（may、suggest、associated with、possibly、可能、相关 等）、普遍化词（all、every、always、所有、均 等）、比较词（better than、superior、优于 等）、人群线索（patients、adults、children、human、患者、例 等）、临床前线索（mice、rats、cells、in vitro、小鼠、细胞 等）、研究设计线索（randomized、trial、retrospective、observational、cohort、随机、回顾性 等）、疗效词（efficacy、effective、response rate、efficacy、疗效、有效率 等）、限定范围词（in this cohort、in mice、仅、limited to 等）、归因短语（“has been reported”“it is known”“已被报道” 等）、共识词（“well known”“widely accepted”“公认” 等）以及否定计数。它们只作为启发式证据，不确定时 findings 会标 `requires_review` / `needs_review`，并写入 `uncertainties`。

## 2. 引文与参考文献对齐（`rc_citations.py` + `rc_rules.py`）

| ID | Facet / 类型 / 严重度 | 触发条件 | 建议处置 |
|---|---|---|---|
| `C01` | citation_support / fact_error / major | 正文数字引用标记 `[n]`（支持 `[1]`、`[1,2]`、`[1-3]`、`^1`、`1)` 等）在参考文献编号中找不到对应条目 | 补充缺失文献条目或修正正文编号 |
| `D04` | factual / fact_error / minor | 作者-年份引用解析到同姓氏文献时，引用年份与参考文献年份不一致（选择同姓氏中最接近年份并记录 L001 类 link） | 核对并统一正文年份与文献年份 |
| `D01` | academic_norm / normative_issue / minor | 两条及以上参考文献指向同一作品：DOI 相同、arXiv 相同、PMID 相同、`work_id` 相同或标题归一后相同（合并组写入 finding 的 notes）；同一作品的预印本/正式版本对（已归入版本组）不计入 D01，由 R04 处理 | 合并重复条目并统一编号 |
| `D02` | academic_norm / normative_issue / minor | 参考文献条目从未被正文引用（若正文完全无法识别引文标记而文献表为编号制，跳过 D02，改在 `not_checked` 记 `citation_style_not_detected` 并在 `uncertainties` 说明） | 删除未用条目或补充引用 |
| `D03` | academic_norm / normative_issue / minor | 参考文献条目关键字段缺失（作者、标题、年份、出处均无法识别或明显残缺） | 补全文献元数据 |
| `D05` | academic_norm / normative_issue / minor | 参考文献列表中出现重复编号 | 重新编号，保持唯一 |
| `D06` | citation_support / insufficient_evidence / major | 作者-年份引用无法解析到任何参考文献条目（解析前过滤 “In 2020”“March and June 2021” 等纯年份/日期短语，不作为引用） | 增加对应文献条目或修正作者/年份 |
| `D07` | factual / fact_error / minor | 参考文献与其匹配来源记录的元数据不一致：年份、DOI（规范化后）、卷（volume）、期（issue）或页码（pages，规范化连字符后）任一不同；每处比较写入 `reference_checks`（`status: mismatch`），finding 附来源元数据证据 | 以出版社/来源记录为准核对并更正参考文献或改链正确版本 |
| `D08` | factual / fact_error / major | 强标识符指向不同作品：来源按 DOI/arXiv/PMID 命中但标题词集合 Jaccard < 0.25；或来源按 `ref_hint` 关联而 DOI/arXiv/PMID 与参考文献冲突 | 核对标识符指向的文献与来源记录，更正标识符或重新关联来源 |
| `D09` | academic_norm / normative_issue / minor | 参考文献标识符为占位符或明显非法（如 `10.xxxx/...`、`TBD`/`pending` 值、坏 DOI/URL 格式） | 换成可解析的真实标识符，无法确认时删除或人工核对 |
| `D10` | citation_support / insufficient_evidence / minor | 作者-年份标记同时匹配多条不同作品（例如同姓氏同年份且未用 2019a/2019b 后缀区分）；脚本按确定性顺序选一条，但标出候选条目 `ref_ids` 供人工确认 | 改用数字编号，或在正文与文献表统一补年份后缀并核对真正支持句子的条目 |
| `D11` | academic_norm / normative_issue / minor | 两条及以上参考文献标题高度相似（规范化词集合 Jaccard ≥ 0.75）但非精确重复，且不属于同一作品的预印本/正式版本对（版本对由 R04 处理） | 确认是否重复条目；同一作品则合并并更新正文编号，不同作品则修正标题/标识符/作者以免混淆 |

编号解析优先级：`number`（数字标记精确匹配）→ `author_year` → `author_year_mismatch`（同姓氏年份不一致，并入 `D04`）→ `numeric_not_found`（`C01`）→ `unresolved`（`D06`）。每条正文引用产生一个 `Oxxx` occurrence，一个 occurrence 对一条参考文献产生一个 `Lxxx` link。引用标记识别支持中英文括号、`et al.`、`等`、连接词 `and`/`&`、年份后缀 `a/b` 等常见写法，并支持叙述式 `Smith et al. 2024`、中文 `王伟等（2021）` 与括号内多引用 `(A & B, 2019; C, 2020)`；解析前对拉丁字母做重音折叠（如 Müller→Muller、Öberg→Oberg）。参考文献条目解析卷（volume）、期（issue）、页码（pages）、年份后缀（year_suffix）与标识符问题（identifier_issues），也支持 `case.json` 中的结构化参考文献记录（authors/year/title/venue/volume/issue/pages/doi 等）。Vancouver 风格条目开头的编号前缀（`1. `、`1) `、`[1] `）在解析前会被剥离；文末年份的 Nature 风格条目（如 `Smith, J. A. & Doe, B. C. Effects of drug X. Nature 555, 123–456 (2020).`）在常规模式未取到标题时按“作者块 / 标题 / 出处”句段解析（作者块须含缩写名或姓名列表，标题须为完整短语），APA 的 `12(3), 345–356` 与 Nature 的 `555, 123–456` 卷期页仅在常规冒号/标签模式未命中、且匹配紧邻条目结尾（其后仅允许年份括号或 DOI/URL 等标识符）时补解析，避免把标题中的数字误当页码；正文为纯上标等无法识别标记而文献表为编号制时，会在 `not_checked` 说明并跳过未引检查。

参考文献元数据核对：对每条能匹配到来源记录的参考文献，逐字段比较双方都提供的标题、年份、DOI（规范化后）、卷、期、页码，结果全部写入 `reference_checks`（`match`/`mismatch`/`uncertain`/`not_comparable`）；不一致触发 `D07`，强标识符指向不同作品触发 `D08`。此外识别占位符/非法标识符（`D09`）、作者-年份引用歧义（`D10`）与近重复标题条目（`D11`）。所有比较只使用输入材料中给出的值，不联网查询。

## 3. 数值与统计一致性（`rc_numbers.py` 的 `run_checks`）

数值规则比较同一稿件内摘要/结果/方法/结论及表格中的数值与显著性表述；`alpha` 优先取文本中的显著性或检验水准声明（如 `p < 0.05` 的阈值、`alpha = 0.01`、`显著性水平为 0.05`），否则用 0.05。每个检查都写入 `numeric_checks`（`Kxxx`，含 `pass` / `fail` / `review` 状态、定位与原文摘录），失败时同时产生 finding。数字解析支持 `n = 120`、`120 例/名/participants/patients`、百分比（含 `%`、`百分比`、`率为`）、`x/y (z%)`、p 值（`p = 0.03`、`p < 0.001`、`P=0.5`）、置信区间（`95% CI 1.2 to 1.8`、`CI [..]`、中文“95%置信区间”）、比值类效应（OR/HR/RR/IRR）与差值/均数类效应。

| ID | Facet / 类型 / 严重度 | 触发条件 |
|---|---|---|
| `T01` | statistical_report / fact_error / major | 同一稿件的样本量总数在不同章节不一致（摘要 vs 方法、结果 vs 方法、或不同章节的 `N =`/`n = x 例` 总数）；同一节内分组合计不单独算 T01 |
| `T02` | statistical_report / fact_error / major | 显著性措辞与同句/邻近 p 值矛盾：例如称“显著”但 `p ≥ alpha`，或写“无显著差异/差异无统计学意义/not significantly different”但 `p < alpha` |
| `T03` | statistical_report / insufficient_evidence / minor | 同一主题的 p 值在摘要/结果/结论之间数值不一致（两侧均有数字且不相等）；若同一章节其他句子已报告相同 p 值则视为可追溯，不报 T03 |
| `T04` | statistical_report / fact_error / major | 置信区间与显著性措辞矛盾：CI 跨过无效值（1 或 0）却称显著，或 CI 完全不含无效值却称无显著差异 |
| `T05` | statistical_report / fact_error / major | 效应估计值落在其自身 95% CI 之外（同句或独立成句的效应+CI 配对） |
| `T06` | statistical_report / fact_error / minor | 不可能的 p 值：`p <= 0` 或格式不合法（如 `p = -0.01`） |
| `T07` | statistical_report / fact_error / major | 置信区间上下界颠倒（下限 > 上限） |
| `T08` | statistical_report / fact_error / major | 分数的分子大于分母（如“64 of 62 participants”） |
| `T09` | statistical_report / fact_error / major | 计数/分数与报告的百分比不一致（如 `38 of 100 (42%)`，允许按百分比精度取整的容差） |
| `T10` | statistical_report / fact_error / major | 百分比超过 100% 且不是“变化百分比/增幅/下降幅度”语境 |
| `T11` | statistical_report / fact_error / major | 表格 N 列各行之和与表格报告的总数不一致（需要表格中含 N/例数/人数 类列与合计/总 N 行或语境） |
| `T12` | statistical_report / fact_error / major | 结果/方法表格中的百分比单元格与正文同一主题百分比矛盾；跳过变化百分比（change/difference/增幅 等）语境 |
| `T13` | statistical_report / fact_error / major | 摘要（或结论）的百分比与正文匹配句（结果/方法）的同一主题百分比不一致；主题匹配用内容词相似度，要求共享主题词 |
| `T14` | statistical_report / insufficient_evidence / minor | 摘要中报告的数值/效应在正文与表格中完全找不到（全文无正文小节时跳过，避免短摘录误报） |
| `T15` | statistical_report / insufficient_evidence / minor | p 值恰在 alpha 边界或处于边界模糊区间（如 `p = 0.05`、`p = 0.049` 邻近），或使用“边缘显著/ borderline”措辞 |
| `T16` | statistical_report / fact_error / major | 比值类效应（OR/HR/RR/IRR）取值不合法（≤ 0），或报告格式明显不合法 |
| `T17` | statistical_report / fact_error / major | 亚组计数超过总数或与总数/亚组合计矛盾 |
| `T18` | statistical_report / fact_error / major | 摘要/结论与正文对同一主题的显著性结论相反（摘要称显著结果，正文对应处为阴性结果，或反之） |
| `T19` | statistical_report / insufficient_evidence / minor | 摘要声称显著的结果在匹配的结果句里既没有 p 值也没有置信区间/显著性表述支撑（仅在以下情形视为可追溯而不报 T19：同一稿件 Results 其他句报告了与摘要相同的 p 值；或摘要未给数字 p 时，Results 中与摘要/匹配句共享 ≥ 2 个主题词且显著的句子。无关结局的显著句不视为可追溯） |
| `T20` | statistical_report / fact_error / major | 同一类效应估计值（OR/HR/RR/均值差等）在摘要与正文对应句之间数值不一致 |
| `A02` | argument_chain / insufficient_evidence / major | 结论声称的数值/效应在结果、讨论与表格中均找不到依据 |

补充说明：
- `T01` 使用“样本量/例数”类表达；`T10`/`T12`/`T13` 对“变化百分比、增幅、下降百分率”语境有豁免，避免把合理的变化率当作占比错误。
- `T14` 仅在稿件确实有方法/结果/讨论等正文小节时启用。
- 数值比较允许末位半个单位（half-ULP）的取整容差，且对百分比保留合理取整误差；`Kxxx.status = pass/fail/review` 使每条检查可逐项回查。
- 模式无法覆盖的统计报告（贝叶斯区间、非标准效应名、跨句拼接数字等）不会被猜测：它们要么被跳过，要么在 `not_checked` 中以 `statistical_report` 说明原因。

## 4. 引文支持、来源可靠性与版本（`rc_support.py`）

来源与参考文献的匹配（`source_links`）：`ref_hint` 直接命中编号；或 DOI / arXiv（忽略版本后缀 vN）/ PMID / `work_id` 相同；或标题词集合 Jaccard ≥ 0.6；或标题规范化完全相同（需至少 3 个标题词）。**强标识符冲突时强制不匹配**（DOI、arXiv、PMID 任一不同即跳过），避免把预印本与正式版或不同论文按相似标题混在一起。每条 link 会选择“权威来源版本”作为判定文本：优先正式发表版（有 DOI/期刊/非预印本、未撤稿），预印本仅在明确引用预印本版本时作为判定依据；仅当主张明确限定版本或含“preprint/预印本/medRxiv/bioRxiv/arXiv”等词且引用预印本时按预印本判定。当来源按 `ref_hint` 绑定到参考文献而强标识符（DOI/arXiv/PMID）互相冲突，或按强标识符命中但标题 Jaccard < 0.25（`title_jaccard_reference_source_conflict`）时，记录为身份冲突并触发 `D08`。同一作品配对（共享强标识符或标题 Jaccard ≥ `title_match_jaccard_version`）归入版本组，不触发 `D01`/`D11`。

| ID | Facet / 类型 / 严重度 | 触发条件与判定 |
|---|---|---|
| `R01` | factual / fact_error / critical | 主张引用的参考文献或来源记录标为撤稿（`retracted: true`/`is_retracted` 布尔字段，或状态/类型/备注含 retracted/withdrawn/撤稿）；link 判 `unsupported`，状态 `issue` |
| `R02` | factual / insufficient_evidence / major | 引用来源或参考文献记录存在更正/勘误（`corrected: true`/`is_corrected`/`has_correction` 布尔字段，或 `correction`/`erratum`/`corrigendum`/`expression_of_concern` 元数据；`correction: false` 不算）；提示核对更正内容 |
| `R03` | factual / insufficient_evidence / major（非实质性主张为 minor） | 仅依赖预印本且未提供同行评议版本（引用条目和/或来源标为预印本：`preprint: true`/`is_preprint`/`peer_reviewed: false` 布尔字段，或类型/出处/备注含 preprint/bioRxiv/medRxiv/arXiv/Research Square/SSRN 等，且无正式发表版）；提示标注预印本身份。状态为 `issue`；非实质性主张另标 `requires_review` |
| `R04` | factual / fact_error（版本数值有实质差异）或 insufficient_evidence / major | 主张引用了属于同一作品分组（共享强标识符或标题高度相似）的预印本，而输入提供了该作品的正式发表版；比较两版本数字，不一致时 `fact_error`，并给出正式版证据与引用建议 |
| `E01` | citation_support / insufficient_evidence / major | 引用对应来源记录存在，但没有可用全文文本（仅元数据/标题/摘要过短）→ 每条 citation link 各出一条 `E01` finding（状态 `needs_review`、`requires_review`，带 `ref_id`、`claim_id` 及文献标题/期刊/DOI），link 判 `undetermined`，备注 `metadata_only` |
| `E02` | citation_support / insufficient_evidence / major | 引用没有任何对应来源记录 → 每条 citation link 各出一条 `E02` finding（状态 `needs_review`、`requires_review`，带 `ref_id`、`claim_id` 及文献标题/期刊/DOI），link 判 `undetermined`，备注 `no_source_record` |
| `E03` | citation_support / insufficient_evidence / minor | 来源只提供摘要文本（`text_kind == "abstract"`，即来源只有 `abstract` 字段或没有可用全文文本而仅摘要可用）；仍根据摘要给出判断，但 link 注明 `abstract_only`，状态为 `needs_review`，提醒不能用摘要代表全文 |
| `S01` | citation_support / insufficient_evidence / major | 主张与引用来源的最佳句没有足够主题重叠（共享词 ≤ 1 且覆盖率 < 0.25，且主张至少 2 个内容词）→ `unsupported` |
| `S02` | citation_support / insufficient_evidence / minor | 来源只覆盖主张的一部分内容（没有触发任何其他支持类规则且覆盖率低于 0.65）→ `partially_supported` |
| `S03` | citation_support / fact_error / major | 来源与主张方向/极性相反（共享词 ≥ 2 且覆盖率 ≥ 0.35 时，检查否定极性差异或反义方向词命中）→ `unsupported` |
| `S04` | citation_support / fact_error / major | 主张中的数字在所引来源中找不到同类型数字或被来源的同类数字直接否定（同句/邻句配对后仍不一致）→ `unsupported` |
| `S05` | citation_support / insufficient_evidence / major | 主张在强度或因果性上超出所引来源（来源使用 hedge/相关/限定范围/观察性措辞，主张使用 prove/eliminate/cure/cause/显著优于 等强或因果断言）→ `partially_supported` |
| `S06` | citation_support / insufficient_evidence / major | 主张把来源的范围/人群过度推广（来源仅临床前/限定范围，主张写 human/patients 或 all patients/universal）→ `partially_supported` |
| `S07` | citation_support / insufficient_evidence / major | 主张声称了具体数值，但所引来源文本中完全没有这个数值（也无其他数字冲突）→ 状态 `needs_review`，link 判 `partially_supported` |
| `S08` | citation_support / fact_error / major | 主张的显著性措辞与所引来源的显著性表述矛盾（如来源报告无显著差异，主张称显著）→ `unsupported` |
| `U01` | citation_support / insufficient_evidence / minor | 具体的外部事实/数字/既往研究陈述没有任何引用标记（且不是本研究结果或常识性背景）→ `needs_review` |
| `U02` | citation_support / insufficient_evidence / minor | 使用归因短语（“has been reported”“studies have shown”“已有报道”等）但未给出引用 → `needs_review` |

Verdict 聚合（每个 claim 一个 `support.verdict`，每个 link 一个 `verdict`）：
- 硬矛盾（`S01`、`S03`、`S04`、`S08`）→ `unsupported`；引用撤稿来源（`R01`）或数字引用缺号（`C01`）在各自分支直接判 `unsupported`。
- 没有硬矛盾但出现部分支持或可靠性问题（`S02`、`S05`、`S06`、`S07`、`E03`；以及 `R02` 更正、`R03` 预印本、`R04` 版本被正式版取代且有实质差异）→ `partially_supported`（当 link 原本为 `supported` 时降级；若已因其他规则失败则保持 `unsupported`）。
- 来源文本可用且证据充分、数字一致、强度与范围匹配 → `supported`。
- 无法判定（来源仅元数据 `E01`、无来源记录 `E02`、作者-年份引用无法解析 `D06`、引用解析无目标）→ `undetermined`。
- 未引用主张的 `support.verdict` 为 `null`（不适用）；verdict 中文标签由 `VERDICT_ZH` 统一生成，`verify` 会检查 `verdict_label` 与 `verdict` 一致。

## 5. 论证链与其他（`rc_rules.py`）

| ID | Facet / 类型 / 严重度 | 触发条件 |
|---|---|---|
| `A01` | argument_chain / insufficient_evidence / major | 观察性/非随机设计（retrospective、cohort、cross-sectional、observational 等）的摘要/结论/讨论中，未引用外部文献的句子使用强因果措辞（cause、lead to、reduce、improve、导致、改善 等）；同一 claim 已被 `A05`/`S01`/`S03`/`S04`/`S05`/`S06`/`S08` 覆盖时不重复 |
| `A03` | argument_chain / insufficient_evidence / major | 摘要/结论/讨论中未引用外部文献的普遍化断言（all、every、always、所有、均 等），且研究为观察性设计或最小样本量 < 200；已被 `A05`/`A01`/`S05`/`S06` 覆盖时不重复 |
| `A05` | argument_chain / insufficient_evidence / minor | 使用共识/众所周知类表达（well known、widely accepted、it is well established、众所周知、公认 等）但未给出引用 → 状态 `needs_review` |
| `A07` | argument_chain / suggestion / info | 完整稿件（有讨论/结论结构）缺少局限性讨论段落/小节；这是建议性 finding（`advisory: true`），不参与实质问题计数 |
| `M01` | method_design / insufficient_evidence / major | 稿件声称疗效/有效性结论或报告结果，但方法明确写无对照组/单臂/无对照且没有稳健设计依据（如小样本、非随机、单中心、回顾性）→ `issue`；若为观察性设计、有 Methods 但从未提及对照/比较组，而稿件又作疗效/比较性声明 → `needs_review`；重复描述只发一条 |
| `M02` | method_design / insufficient_evidence / major | 方法部分定义了主要结局/终点，但在结果部分覆盖不足（关键词覆盖达不到所需数量，默认约 60% 且至少 2 个）→ `needs_review`；重复只发一条 |

## 6. 学术规范（`_collect_norms`）

完整稿件（至少 3 个规范章节，或同时存在 Methods 与 Results 且正文 ≥ 1200 字符）才检查以下声明；摘录/短文本不会硬报缺失，而是将 6 项写入 `norm_checks` 为 `not_checked` 并在 `not_checked` 中说明。声明检测为大小写不敏感的正则匹配，覆盖英文与中文常见标题/句式；散文化声明也算已声明，例如 `Data are available from ...`、`Data can be obtained ...` 与 `Code is available at ...`。

| ID | item | 默认严重度 | 缺失时 |
|---|---|---|---|
| `N01` | data_availability | minor | 数据可用性声明缺失 |
| `N02` | code_availability | info | 代码/软件可用性声明缺失（建议性） |
| `N03` | conflict | minor | 利益冲突声明缺失 |
| `N04` | funding | minor | 资助声明缺失 |
| `N05` | author_contributions | minor | 作者贡献声明缺失 |
| `N06` | ethics | minor（含人体/动物线索时 major） | 伦理审批/知情同意声明缺失；有 `patients/adults/children/participants/患者/例` 等人体或动物线索时升为 major |

每个规范项写入 `norm_checks`（`{id, item, status: present|missing|not_checked, severity, locator, note}`），缺失时同时发出 finding。

## 7. Finding 严重度调整与去噪

- `R01` 始终 `critical`；`N06` 在人体/动物研究中 `major`；其余见上表。
- `requires_review` 表示需要人工确认；此类 finding 的 `status` 优先为 `needs_review`（若结论不确定），否则 `issue`。`advisory: true` 的 `A07`/`N02` 等建议性条目保留 `status: issue`，不计入实质问题数。
- 同一规则在同一位置键（rule/quote hash/locator）重复产生时会被合并，合并数量记录在 `change_records[].notes`。
- 数值检查与规范检查即使通过也保留在 `numeric_checks`/`norm_checks` 中（`status: pass`/`present`），以便复核覆盖率。

## 8. 已知限制

- 仅做词法/模式/数值启发式，不做语义蕴含推理或世界知识判断；转述幅度大、隐喻、跨段落推理的主张可能漏报或误报（不确定时进入 `needs_review`/`uncertainties`，但并非所有语义错误都能被捕获）。
- 不联网查询 DOI/撤稿/版本数据库；`R01`–`R04`、`E01`–`E03` 依赖输入中显式提供的元数据字段（`retracted`、`corrected`、`preprint`、`doi`、`arxiv`、`abstract`、`text` 等；来源与结构化参考文献上的布尔字段 `retracted`/`is_retracted`、`corrected`/`is_corrected`/`has_correction`、`preprint`/`is_preprint` 会被识别，`correction: false` 等否定值不误判）。输入没标撤稿或没给正式版本时，脚本不会猜测。
- `D07`/`D08` 仅把参考文献条目与输入 `sources` 中提供的元数据（年份、DOI、卷、期、页码、标题）逐字段比较，不向出版社或 DOI 注册库核验；某一方缺少某字段时不做该字段比较（不写入 mismatch）。发现不一致时 finding 标 `needs_review` 并在 `uncertainties` 说明列出的是输入记录值、正确值需查出版社记录；`D09` 只按模式识别占位符/明显非法标识符，不能证明一个格式合法的标识符真实存在。
- 不解析图表坐标/图片中的数字，只解析 Markdown/文本管道表格与正文；扫描版 PDF 无 OCR。
- 引用与来源匹配采用编号/作者-年份/标题/强标识符启发式（含重音折叠、叙述式/中文作者-年份、年份后缀）；非标准引文格式或严重歧义的作者-年份对应可能无法完全还原，作者-年份歧义会以 `D10` 与候选 `ref_ids` 暴露，供人工复核；正文纯上标等无法识别的数字引用风格会跳过 `D02` 未引检查并在 `not_checked` 记 `citation_style_not_detected`。
- 规则无法覆盖所有统计报告风格（贝叶斯区间、非标准效应名、表格跨行列合并等），这些情况会在 `not_checked` 或 `uncertainties` 中说明，而不是伪造结论。
