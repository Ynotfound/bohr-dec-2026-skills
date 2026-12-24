# 方法与算法说明

本文档描述 scripts/ 下可执行算法核心的全部判定规则与参数。默认参数见通用配置 assets/config.json（不含任何样例专用别名/词表/空白主题）；合成 demo 使用 assets/demo-config.json，仅由 `demo` 命令或显式 `--config` 加载，case 内 `config` 键会合并覆盖所选配置。所有阈值都写入结果与报告，便于复核。

## 1. 输入与语料发现
- `load_case` 读取 case JSON；若顶层是列表则视为记录列表，`case_id` 记为 unknown-case。坏 JSON/不可读文件返回可读错误并以退出码 2 结束。
- `collect_corpus` 在 case 顶层及深度不超过 2 的容器键（records/corpus/items/papers/works/entries/...）中收集记录；记录列表元素可以是 dict 或字符串（字符串视为标题）；dict 映射（id→记录）也会展开成记录列表。
- 若 case 出现文件引用键（files/material_files/inputs/paths/materials），按 case 文件所在目录解析：`.json`（列表/对象/映射）、`.jsonl`、`.csv`、文本类 `.md/.markdown/.txt/.rst/.tex/.text`、`.pdf`、`.html`/`.htm` 与 `.docx`；`--materials DIR` 追加扫描目录（同样支持上述后缀）。
- 资源清单：`environment/resources.yaml`（及 resources.yml、environment.yaml/yml、environment/environment.yaml）按 case 目录、cwd/environment、/input、/environment、/app、/app/input、/app/work 与 --materials 查找；`parse_resources_yaml` 用 YAML-lite 解析 path/file/filename/location/local_path/source/src/target/mount/dir/directory/folder/resource/url/href 等键及列表（含 [a, b] 内联与注释），相对路径依次按清单目录、父目录、祖父目录、cwd 查找，支持 file:// 与材料后缀 URL；存在的文件或目录（目录 rglob 最多 120 个文件）入语料，缺失引用写 skipped_materials（resources_yaml_missing），摘要（name/n_resolved/resolved/missing）写入 scope.resources 与 change_log。
- 文本材料分篇（`split_documents`）：优先按 `#`–`###` 标题（≥2 个）切分，其次按 `---/===/***` 等分隔线，再按 `Source N:`/`文献 N:` 标签，都不满足时整份作为一篇；每篇由 `parse_text_document` 抽取 id/title/authors/year/venue/doi/citations/keywords 以及 Abstract/Limitations/Keywords 小节文本。`read_document_text` 统一读取：文本类直读 UTF-8；PDF 依次 `pdftotext` → `pypdf`/`PyPDF2`/`fitz` → `pdfminer` → 标准库 `zlib` + 文本算子（`pdf_text`）；HTML 用 `html_to_text` 删除 script/style、把 `<title>` 转成 `#` 标题、块级标签换行并解码实体；DOCX 用 `docx_text` 经 zipfile 读取 `word/document.xml`，按 `</w:p>` 换行、保留 tab/br 并剥离标签；失败或为空时该材料写入 skipped_materials 并给出原因（pdf_no_text/document_no_text）。
- 记录 dict 含本地文件 path 字段（path/file/file_path/document_path/source_path/pdf/document）时，按所在目录读取该文件并合并解析字段，locator 记为 `文件名#序号`、source_file 记文件名（`_expand_record_files`）。
- 没有任何内联记录、无文件引用且资源清单未产出记录时，`_auto_discover` 扫描 case 同目录的 json/jsonl/csv/md/txt/rst/tex/pdf/html/docx 材料（跳过 task.md、SKILL.md、README.md、SUBMISSION.md、GITHUB_URL.txt、config.json、resources.yaml/yml、environment.yaml/yml 等说明/配置文件与隐藏文件；候选上限 600、深度 5、单文件 5MB）；同一显式 id 的多条记录由 `merge_same_id` 合并（保留首条字段并补空缺、合并 keywords/limitations、citations 取最大、issues 加 merged_same_id），合并组写入 `screening.duplicates_merged`。
- 每个来源的条数、跳过的非记录、缺失文件与警告写入 `scope.corpus_sources` 与 `scope.corpus_warnings`。

## 2. 记录规范化（rt_io.normalize_record）
- 字段别名表 FIELD_ALIASES 兼容 id/doc_id/paper_id/record_id、title/name/tldr、abstract/summary、citations/cited_by/citation_count/times_cited、keywords/keywords_list/tags、limitations/caveats/limitation 等；列表字段接受字符串并按 `[;；|]|,\s*` 拆分。
- 年份按口径提取：stated（year/publication_year/pub_year/published_year/年份/发表年份）、print（print_date/issue_date/cover_date/published_print/journal_date）、online（online_date/online/published_online/date/publication_date/published/issued）、preprint（preprint_date/posted_date/first_posted/preprint）。支持整数、4 位数字串、{date-parts:[[y,...]]}、列表、带年份的日期串、{year:...}。
- 主年份按 basis_priority（默认 stated → print → online → preprint）取第一个可用口径，并记录 `year_basis` 与 `year_notes`；各口径都缺失时，自由文本年份仅在显式发表线索（published/publication/issued/posted/year/date 后接 1950–2039，允许 online/print/in/on/date/year 等修饰，不再匹配裸 in）或版权年份（©/(c)/copyright + 年份）下恢复；否则仅当文本恰有唯一合法年份时采用。回退记为 `year_basis=text`，issues 加 `year_from_text`、flags 标注，并将该记录 id 写入 `uncertainty.text_year_ids` 且增加 `year_from_text` 不确定性项；仍无年份则 year 为空并记录 records_missing_year。
- DOI 可由 doi 字段提供，也可用 `10\.\d{4,9}/...` 正则从标题/摘要/正文回退提取；关键词用 norm_key；标题、摘要、正文保留原文；limitations 接受列表/字符串/带分号文本。

## 3. 去重（rt_io.dedupe）
- 并查集：归一化 DOI（doi: 前缀）或归一化标题（≥12 字符，去掉标点后按小写比较）相同即合并。
- 每组保留输入顺序最早的记录 id，其余 id 写入 `aliases`（出现在 evidence_matrix）；合并 keywords、limitations，citations 取最大值，年份缺失时用重复记录补齐。
- 去重结果写入 `screening.duplicates_merged` 与每个重复组的 `duplicate_of`；同一显式 id 的记录在去重前由 `merge_same_id` 合并（见第 1 节），不产生 alias。

## 4. 主题规范化（rt_topics）
- canon_surface：NFKC → 小写 → 连字符改空格 → 压缩空白 → 简单单数化；别名表 cfg.aliases 把变体（如 SAC、CO2RR、z-scheme）映射到规范主题。默认通用 config.json 的 aliases/lexicon/ambiguous_terms/gap_themes 为空，合成 demo 的映射放在 demo-config.json，不会在默认 run 中生效。
- 词表匹配：对 cfg.lexicon 中声明的主题，在标题与摘要上做词边界匹配，命中即写入主题证据（来源 text）。未声明主题的关键词按 canon_surface 保留为独立主题。
- cfg.ambiguous_terms 中的词（默认 interface）被单独标注为 ambiguous_topic，不静默并入其它主题。
- 每个主题记录 surface 计数（按窗口与整体）；某主题在各窗口的支配 surface 不一致时 `terminology_drift=true`，并列出 variants_observed。
- 自动短语主题（`derive_auto_topics`，用于未命中关键词/词表的记录）：从标题与摘要抽取英文/中文候选短语（停用词过滤、长度限制），按记录去重统计文档频次 df；df ≥ `auto_topic_min_df`（默认 2）的短语按 (−标题加权分, −df, 短语) 取前 `auto_topic_max`（默认 12）个组成词表（score = 3×标题出现记录数 + 摘要出现记录数）；每条无主题记录最多取 `auto_topic_title_limit`（默认 3）个标题命中短语，不足时用摘要命中短语补足，仍无命中则用标题/摘要中最长候选或占位主题 `topic:untitled`。写入 topics 并加 flag `topics_auto_derived`。结果写入 `topic_evolution.auto_topics`（method=auto_keyphrase_df、min_df、max_topics、vocabulary[{topic,surface,score,df}]、n_auto_records、auto_ids、placeholder_ids），并在 uncertainty.auto_derived_topics 单列。自动主题只是确定性表面词组归并，不等同于权威分类法。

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
- 候选句只来自两类：记录的 limitations 字段原句；摘要/正文中命中显式空白线索的句子：`GAP_CUES` 覆盖 open question、remains unclear/unknown/unresolved/open/elusive/debated/controversial/uncertain/untested/unexplored/disputed、remains to be seen/tested/determined/established/verified、unresolved、unanswered、not yet、has/have not been、has/have yet to、lack of/lacking、insufficient、no consensus、controvers、conflicting、limitation、future work/studies/research、further study/research/work、warrants/requires further、underexplored/understudied、尚无/尚未/仍不清楚/仍未知/仍待/仍需/尚需/未解决/缺乏/不足/存在争议/有待/空白/局限等。方法首创线索 `METHOD_CUES` 同时覆盖 first、we propose/introduce/present、novel method、for the first time、we design/construct/build/synthesize/establish/devise/formulate/demonstrate、首次、提出、开创等。
- 先按 cfg.gap_themes 的词表归类（stability / operando / selectivity_conflict 等），未命中主题的候选按类型规则（unresolved_conflict → data_scarcity → method_failure_boundary → open_question）分类，并在同类型自动簇内按关键词 Jaccard ≥ gap_cluster_jaccard（默认 0.25）聚类。
- 只有 ≥ gap_min_records（默认 2）条独立记录明确陈述的簇才是 `gap`；不足的写为 `single_source_lead`。同一记录内多次提及只计一次。置信度：gap 且独立记录 ≥ max(3, 阈值+1) 且至少 2 条来自 limitations 字段为 high，其余 gap 为 medium，lead 为 low。
- 规则写入结果：语料中没有出现某说法绝不等于存在空白（absence from corpus is never a gap）。
- 每条 gap/lead 支持证据记录 id、field、quote、locator 与 source_file；由 type=unresolved_conflict 且 status=gap 的空白簇继续派生冲突证据（第 11 节）。

## 10. 研究前沿（rt_result.compute_frontier）
- 第一层（确认信号）：候选取状态机判定的 emerging 与 growing 主题；weight：emerging=1.0，growing=0.8；score = weight × (0.5 + max(0, share_delta)) + 0.05 × min(total, 10)，按 (−score, −total, topic) 排序编 rank；share_delta、window_counts、support_ids 等来自主题演化与状态证据；signal=emerging_growing_state，status=identified。
- 第二层（近期活跃代理）：第一层没有候选时，对 total ≥ 2 且末窗计数 ≥ 1 的主题给出低置信度代理：state=recent_activity_proxy、confidence=low、score = 0.3 + 0.1×min(last_count,5) + 0.05×min(total,10) + 0.5×last_share，输出 last_window 与 last_window_count；signal=recent_activity_proxy，status=no_emerging_signal，rule 明确说明只是代理信号而非确认前沿。无任何候选时 signal=none。
- 同时给出 leading_non_frontier（stable/declining 主题按 total 前 5 作对照）与 confidence（第一层 total ≥ 3 为 medium，否则 low）；scope_note 明确：frontier 仅表示语料内近期相对增长或近期活跃，不宣称全球新颖性。

## 11. 冲突证据（rt_evid.find_conflicts）
- 仅从 research_gaps 中 type=unresolved_conflict 且 status=gap（≥ gap_min_records 条独立记录）的簇派生 CF01、CF02…；每条含 statements（记录 id、field、原文 quote、命中的 CONFLICT_CUES 线索词 cues、explicit_conflict_cue、locator、source_file）与 n_cue_statements。
- CONFLICT_CUES：conflict、controvers、disagree、contradict、inconsisten、no consensus、debated、dispute、争议、冲突、矛盾、不一致；含显式线索的陈述排在前面。
- status=reported_conflict；无冲突簇时 status=none_found；note 与 scope_note 说明只转述语料中的不一致陈述，不裁决哪一方正确，也不表示领域内一致（absence 不等于 agreement）。

## 12. 限定研究方案（rt_result.build_proposal）
- 输入约束：`extract_constraints(case)` 读取 constraints/constraint/proposal_constraints/scope_constraints/limits/boundaries/boundary_conditions/限制条件/约束/约束条件/边界条件 等键（字符串、列表或 dict）；有则 constraints_supplied=true 且条目写入 constraints 与 screening criteria；否则 constraints_supplied=false 并使用 5 条 default_bounds：不声明全球完整性、不声明全球新颖性、不声明已执行实验、仅基于所给语料不联网、冲突证据不裁决。
- 方案 P01 固定 bounded=true、executed=false、spec_type=bounded_research_proposal：basis_frontier_topics 取前沿前 3、basis_gap_ids 取 gap 前 3、basis_conflict_ids 取冲突前 2；basis_ids 为相关前沿与空白 support_ids 的并集（去重排序）；objective/questions/steps（5 步，均标 status=proposed）只表达待验证建议；not_claimed 列出不声明项；limits 记录方案未执行与约束来源。若前沿仅为 recent_activity_proxy，limits 追加“代理信号、需进一步验证”提示，confidence 仅在存在确认前沿且证据充分时为 medium，否则为 low。
- 若既无前沿也无 gap 证据，返回 status=not_proposed、confidence=low 的空方案（仍保持 bounded=true、executed=false、basis_ids=[]）。
- 报告包含该方案章节，并把约束与默认边界原样列出。

## 13. 结论回链、自检与朴素基线（rt_result）
- claims 覆盖：拐点、波动、年份口径敏感性、主题状态、术语漂移、各阶段代表作、研究空白、研究前沿、冲突证据、限定研究方案（demo 共 17 条、10 类 kind）；每条 claim 带 supports（记录 id 或 gap/conflict id）、可核对数字与 evidence_quotes（最多 12 条，每条含 id/field/quote/locator/source_file，quote 能在对应记录标题/摘要/局限/正文文本中追溯；研究前沿为代理信号时 numbers 带 proxy_only=true），且全部 supports 必须回链证据矩阵。
- verify：从输入重新独立计算一次并与 result.json 的投影逐项比较（rebuild_from_case、case_id、schema_version、计数守恒、证据唯一性与行数、窗口合计、状态/年度/窗口/拐点/波动/口径拐点/主题状态/阶段/代表作/空白/研究前沿/冲突证据/限定方案/claims 一致性、all_references_in_evidence 引用闭包、gaps_meet_min_support、proposal_bounded_unexecuted、contract_fields_present、output_contract_preserved、evidence_quotes_traceable，共 27 项检查）。
- 契约字段解析顺序：先由 contract_candidates 生成候选键（原始 field_key、去括号内容、ASCII 片段），然后 native（含候选命中）→ 英文别名 CONTRACT_ALIASES（resolution=alias:目标键）→ 中文别名 ZH_ALIASES（resolution=alias_zh:目标键）→ 从 case 同名/候选键复制（copied_from_case）→ 未计算（not_computed，绝不伪造）。原始 output_contract 对象原样写入结果并记录 contract_preserved；意外异常由 error_result 生成诚实降级结果（status=insufficient_input、issues 含 internal_error、保留 case_id 与契约字段）。
- naive 基线：仅识别显式 year 字段、不做去重与别名归并、代表作取全局被引前 k、空白按逐句计数；compare 在同一语料上输出 12 项对照指标。
- 数值一律四舍五入到 4 位小数（报告展示用 2–4 位），JSON 用 sort_keys 与固定换行，保证同一输入字节级可复现。

## 14. v4 增补：综述综合、偏倚、事实/推断/未知、协议、时间线与语义契约（rt_review）
- top_terms / span_in：确定性词频（基于 rt_topics.extract_term_candidates，生成建议检索词时过滤停用词，含 synthetic/fictional）与规范化子串字符定位 span_in(text, quote) → [pos, pos+len] 或 null。
- comparison_fields(rec, ref_year)：每条证据行的可比较字段 citations / has_abstract / n_limitations / topics；有年份时加 year 与 citations_per_year（citations / (ref_year - year + 1)，4 位小数）；有 venue/type 时加之；记录额外标量/短列表字段（rt_io normalize_record 保留的 extra：未知键，str≤300、数值、bool、1..8 元素标量/短字符串列表）并入同一字典。
- inclusion_reason(rec)：逐条生成“题名/摘要情况 + 年份口径 + 主题 + 被引 + 显式局限数”的纳入理由，写入证据行与 screening.rationale。
- build_literature_review：仅据所给语料做跨来源综合，按 scope → evidence_base → theme（每个主题一段，含年份分布/状态/代表 id）→ time_trends → agreements（共享主题与共享局限）→ disagreements（冲突证据，仅转述）→ representative_works → research_gaps → frontier_proposal → boundaries 组织小节；每节 supports 为该节引用的记录 id；agreements 为 shared_limitation 列表（gap_id/statement/supports/confidence），disagreements 为冲突行；references 列出每条纳入记录（id/aliases/title/year/venue/doi/citations/topics/locator/source_file）。
- build_bias_assessment：逐项评估 small_sample、missing_year_metadata、year_basis_shift、citation_bias、venue_concentration、selection_scope、single_source_statements、unresolved_conflict、language_region_bias（undetermined）与 publication_bias（undetermined），每项带 level（low/medium/high/undetermined）、detail 与 mitigation；总体 level 取各项最高等级。
- build_fact_inference_unknown：facts（可直接回到记录字段：被引最高、主题首现年份、显式局限引文等，带 supports 与 field）、inferences（规则聚合判断：拐点、主题状态、前沿、空白、冲突、方案，带 basis 与 confidence）、unknowns（缺年份、文本恢复年份、未检出拐点、单源线索、未裁决冲突、被排除记录，带 reason）；三者分离，未知不作结论。
- build_prospective_protocol：输出 status=proposed_not_executed、executed=false；若 case 提供检索协议则 source=case_supplied 并保留 supplied_protocol，否则 derived_default；由语料高频词（去停用词）生成不超过 3 条建议检索式，列出 databases、time_window、declared_criteria、inclusion/exclusion criteria 与 screening_steps；不新增外部检索。
- build_boundaries：in_scope/out_of_scope/assumptions 来自 case 显式边界键（in_scope/out_of_scope/assumptions 等），并附加默认范围外项（不外部检索、不运行实验、不裁决冲突、不把单源当空白）；evidence_limits 汇总缺失年份、跨度、小样本、无拐点、无空白、无冲突、口径偏移、跳过材料、无协议；not_claimed 与 boundary_statements 明示不声明项；applicable/not_applicable 说明适用条件。
- build_timeline：逐年列出篇数、记录 id、首次出现主题、阶段代表作与被判定拐点（direction/confidence）。
- build_recommendations：来自 proposal 步骤、已证空白与前沿，全部 id=R01…，status=proposed、executed=false。
- build_methods_block：pipeline 列表、parameters（window_size、basis_priority、topic_min_records、gap_min_records、gap_cluster_jaccard、reps_per_stage、turning）、rules 与 reproduce 命令。
- extract_case_requirements / contract_specs / semantic_target / build_requirements_trace：从 case 的 requirements/deliverables/must_include 等键抽取 ≤15 条要求；契约字段带 name/description；语义路由表 SEMANTIC_ROUTES 依次匹配检索协议、文献综述、偏倚、边界、事实/推断/未知、比较字段、时间线、参考文献、建议、需求核对、完成度、方法、自查、证据矩阵、空白、前沿、冲突、时间趋势、主题演化、代表作、不确定性、方案、范围、筛选、claims、摘要、case_id、状态、约束；requirements_trace 逐条给出 covered / covered_by_mapping / manual_check_needed / unresolved / missing。
- 状态语义：insufficient_input（n_included=0）；partial（n_included>0 且有硬问题 unresolved_contract_fields 或 no_parseable_years）；complete（其余）；数据限制保留在 issues 与 completion.data_limitations。
- 记录规范化增补：未知键保留到 extra（str≤300 空白折叠、数值、bool、元素 1..8 的标量/短字符串列表）；same-id 合并与去重时 extra 合并；纯字符串列表（全部为字符串，且 ≥2 条有效文本或单条 ≥40 字符；短于 10 字符的字符串忽略）包装为文本记录；normalize_corpus 仅把 ≥40 字符的字符串行包装为 {'title': 首行, 'text': 原文}，短字符串仍作为非对象拒绝（rejected_non_objects）。

## 15. v5 增补：工作目录输入（rt_agent）与契约覆写

- rt_agent.load_work_inputs(work_dir=/app/work)：只读可选文件 config.json、corpus_digest.json、contract_overrides.json、answer.md。文件缺失不算错误；显式传入 --digest/--overrides/--answer-file 而缺失记 digest_missing / overrides_missing / answer_missing。坏 JSON 记 `<label>_invalid_json`（digest_invalid_json、overrides_invalid_json、work_config_invalid_json）并忽略该文件；不可读记 *_unreadable；非对象 config/overrides 记 work_config_not_object / overrides_not_object；digest 根既非数组也非对象记 digest_not_object_or_list，非对象记录计入 digest_non_object_records_skipped。
- corpus_digest.json：根为记录数组，或对象 {records 或 source_records, config, contract_fields, notes}。records 为补充/整理的记录（可只写 agent 通读来源后新增或补全的字段），经 apply_digest_to_case 并入 case：case 为列表时直接追加；case 为对象时把 digest 文件路径追加进 materials（由语料摄取读取该文件，不重复追加记录）。digest 记录与 case 记录走同一套规范化、去重（DOI/标题并查集）与 same-id 合并；
- 配置合并优先级（低→高）：默认 assets/config.json → work/config.json → digest.config → case 内 config。合并为浅合并，嵌套字典按子键合并。显式 --config 完全替代上述合并，config_source=explicit；否则来源串为 work_config、work_config+digest_config 等。
- 契约字段覆写：digest.contract_fields 先、contract_overrides.json 后（文件优先），空值（None/空串/空列表/空对象）忽略；键按 field_key 规范化；解析时排在原生键之前，命中即写入值并记 contract_resolutions 的 resolution=override:agent。仅用于契约字段，不建议覆写脚本计算的结构块（时间趋势、主题、空白、前沿等）。
- answer.md：去首尾空白后写入 result.answer_synthesis（status=agent_authored、source_file、n_chars、sha256_16、note、text），report.md 增加“## 研究者综述（agent_synthesis）”小节，并在 result.json 同目录写出 answer.md 副本；文本为 agent 手写，不参与 verify 重算一致性（verify 只比对工作输入与 override/answer 元数据）。
- agent_inputs：仅当实际使用工作配置、存在 warnings 或指定了工作文件时输出，包含 config_source、work_config_loaded、digest_loaded、n_digest_records、override_fields_supplied、override_fields_applied、answer_loaded、warnings、note；显式 --config 且无其他工作输入时不输出。
- 确定性不变：工作输入只是确定性的 JSON/Markdown 读取与合并，无时间戳与随机数；同一输入两次运行 result.json 与 report.md 字节级一致。inspect 输出新增 work_inputs 摘要；verify 与 run 读取同一组工作输入（CLI 选项 --workdir/--digest/--overrides/--answer-file），缺少时重算不一致会如实失败。
