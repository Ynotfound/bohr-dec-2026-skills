# 方法与算法说明

本文档描述 scripts/ 下可执行算法核心的全部判定规则与参数。默认参数见 assets/config.json，可在运行时用 `--config` 覆盖；所有阈值都写入结果与报告，便于复核。

## 1. 输入与语料发现
- `load_case` 读取 case JSON；若顶层是列表则视为记录列表，`case_id` 记为 unknown-case。坏 JSON/不可读文件返回可读错误并以退出码 2 结束。
- `collect_corpus` 在 case 顶层及深度不超过 2 的容器键（records/corpus/items/papers/works/entries/...）中收集记录；记录列表元素可以是 dict 或字符串（字符串视为标题）。
- 若 case 出现文件引用键（files/material_files/inputs/paths/materials），按 case 文件所在目录解析 .json/.jsonl/.csv；`--materials DIR` 追加扫描目录。每个来源的条数、跳过的非记录与警告写入 `scope.corpus_sources` 和 `scope.corpus_warnings`。

## 2. 记录规范化（rt_io.normalize_record）
- 字段别名表 FIELD_ALIASES 兼容 id/paper_id、title/name、citations/cited_by/citation_count、keywords/keywords_list 等；列表字段接受字符串并按 `[;；|]|,\s*` 拆分。
- 年份按口径提取：stated（year/publication_year/pub_year）、print（print_date/issue_date/cover_date/published_print/journal_date）、online（online_date/online/published_online/date/publication_date/published/issued）、preprint（preprint_date/posted_date/first_posted/preprint）。支持整数、4 位数字串、{date-parts:[[y,...]]}、列表、带年份的日期串、{year:...}。
- 主年份按 basis_priority（默认 stated → print → online → preprint）取第一个可用口径，并记录 `year_basis` 与 `year_notes`；全部缺失则 year 为空并在 issues 中记录 records_missing_year。
- 关键词用 norm_key；标题、摘要、正文保留原文；limitations 接受列表/字符串/带分号文本。

## 3. 去重（rt_io.dedupe）
- 并查集：归一化 DOI（doi: 前缀）或归一化标题（≥12 字符，去掉标点后按小写比较）相同即合并。
- 每组保留输入顺序最早的记录 id，其余 id 写入 `aliases`（出现在 evidence_matrix）；合并 keywords、limitations，citations 取最大值，年份缺失时用重复记录补齐。
- 去重结果写入 `screening.duplicates_merged` 与每个重复组的 `duplicate_of`。

## 4. 主题规范化（rt_topics）
- canon_surface：NFKC → 小写 → 连字符改空格 → 压缩空白 → 简单单数化；别名表 cfg.aliases 把变体（如 SAC、CO2RR、z-scheme）映射到规范主题。
- 词表匹配：对 cfg.lexicon 中声明的主题，在标题与摘要上做词边界匹配，命中即写入主题证据（来源 text）。未声明主题的关键词按 canon_surface 保留为独立主题。
- cfg.ambiguous_terms 中的词（默认 interface）被单独标注为 ambiguous_topic，不静默并入其它主题。
- 每个主题记录 surface 计数（按窗口与整体）；某主题在各窗口的支配 surface 不一致时 `terminology_drift=true`，并列出 variants_observed。

## 5. 时间窗与主题状态（rt_trend.build_windows, rt_topics.classify_topic）
- 窗口长度 window_size（默认 3），从最小年份起连续切分，末端截断到最大年份；`complete=false` 表示最后窗口不足 window_size 年。
- 主题状态：
  - sparse_evidence：总篇数 < topic_min_records（默认 2）。
  - undetermined_short_span：窗口数 < 2。
  - emerging：早段窗口计数和为 0 且晚段合计 ≥ topic_min_records。
  - declining：早段 ≥ topic_min_records，且（末窗口为 0，或末窗口占比低于首次出现窗口）且晚段合计 ×2 ≤ 早段合计。
  - growing：晚段占比均值 − 早段占比均值 ≥ 0.05 且晚段合计 > 早段合计。
  - stable：其余情况。
- 早段为前 n−max(1,n//2) 个窗口，晚段为其余窗口；占比 = 窗口内该主题篇数 / 窗口总篇数。

## 6. 拐点、波动与年份口径敏感性（rt_trend）
- 波动（fluctuation）：单年 n ≥ spike_min_abs（默认 2），n ≥ spike_factor × max(左右邻年,1)（默认 2.0），且高于两侧。
- 拐点：先把波动年的值替换为左右邻年均值，再做 2 年窗口（左两年 vs 右两年）比较；满足 ratio ≥ turn_ratio（默认 1.5）且 |均值差| ≥ turn_min_delta（默认 1.5）为候选。sustained 要求拐点后两年均高于（rise）/低于（fall）前段均值。按 strength=|Δ|/(前+后) 从大到小贪心选取、相邻年份互斥；sustained 且 strength ≥ 0.4 记 high，否则 medium。
- 年份口径敏感性：对 stated/print/online/preprint 各口径分别统计（仅用带该口径日期的记录），计算各自拐点；同时列出 print/online/preprint 之间年份不一致的 shifted_records 与 max_year_delta，并给出 turning_point_differs_across_bases。

## 7. 阶段划分（rt_topics.build_stages）
- 相邻窗口在以下任一条件成立处断开：主题集合 Jaccard < stage_jaccard（默认 0.5），或输出拐点年份落在后一窗口内（output_turn）。
- 阶段标签：首段且首窗 ≤2 篇且总篇数 ≤10 为 emergence；首末窗增幅 ≥25% 为 growth；≤−25% 为 decline；否则 plateau。每段记录 triggers、window_counts、top_topics、new_topics、dropped_topics。

## 8. 代表作选择（rt_evid.select_representatives）
- 每阶段 k = reps_per_stage（默认 3），逐阶段独立选择，不是全局总被引排序。
- 评分 = 0.40 × 阶段内篇均被引百分位 + 0.20 × 方法首创线索 + 0.20 × 主题首篇 + 0.20 × 阶段新主题。
  - 篇均被引 = citations / (参考年 − 发表年 + 1)，参考年取语料最大年份。
  - 方法首创线索：摘要/标题/正文命中 METHOD_CUES（first、we propose/introduce/present、novel method、首次、提出、开创等）。
  - 主题首篇：该记录是该主题全语料最早年份的记录之一。
  - 阶段新主题：记录的主题在阶段起始年之前从未出现。
- 选择顺序：先按阶段主题篇数从多到少做主题覆盖贪心，再按分数补足到 k；若入选者无方法首创线索且存在候选，则保留 min_method_first（默认 1）个名额，用最高分方法首创候选替换当前最弱入选者。
- 输出 selected（含 components、method_cues、rank_by_citations、topic_first、reasons、long_tail）、median_citations 与 coverage；long_tail 表示被引排名 > k 或低于阶段中位数。

## 9. 研究空白与单源线索（rt_evid.find_gaps）
- 候选句只来自两类：记录的 limitations 字段原句；摘要/正文中命中显式空白线索（remains unclear、unresolved、has not been、lack of、insufficient、no consensus、conflict、limitation、future work、尚无、缺乏、不足等）的句子。
- 先按 cfg.gap_themes 的词表归类（stability / operando / selectivity_conflict 等），未命中主题的候选按类型规则（unresolved_conflict → data_scarcity → method_failure_boundary → open_question）分类，并在同类型自动簇内按关键词 Jaccard ≥ gap_cluster_jaccard（默认 0.25）聚类。
- 只有 ≥ gap_min_records（默认 2）条独立记录明确陈述的簇才是 `gap`；不足的写为 `single_source_lead`。同一记录内多次提及只计一次。置信度：gap 且独立记录 ≥ max(3, 阈值+1) 且至少 2 条来自 limitations 字段为 high，其余 gap 为 medium，lead 为 low。
- 规则写入结果：语料中没有出现某说法绝不等于存在空白（absence from corpus is never a gap）。

## 10. 结论回链、自检与朴素基线（rt_result）
- claims 覆盖：拐点、波动、年份口径敏感性、主题状态、术语漂移、各阶段代表作、研究空白；每条 claim 带 supports（记录 id 或 gap id）与可核对数字。
- verify：从输入重新独立计算一次并与 result.json 的投影逐项比较（状态/计数守恒/证据矩阵/年度、窗口、拐点、主题状态、阶段、代表作、空白、claims/引用闭包/契约字段等，共 21 项检查）。
- naive 基线：仅识别显式 year 字段、不做去重与别名归并、代表作取全局被引前 k、空白按逐句计数；compare 在同一语料上输出 12 项对照指标。
- 数值一律四舍五入到 4 位小数（报告展示用 2–4 位），JSON 用 sort_keys 与固定换行，保证同一输入字节级可复现。
