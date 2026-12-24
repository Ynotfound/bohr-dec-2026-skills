# 规则（rules.md）

## 输入、来源发现与离线边界
- 仅处理离线输入：案例 JSON/JSONL（缺 case_id 用文件名 stem）与同目录 JSON/JSONL/CSV/TSV 附件（`--no-scan` 关闭；默认上限 24 文件、单文件 500000 字节）；文件名带 reference_graph/import_state/query/iteration/workflow/quality/audit 等状态语义的附件标为 state_file=true/role=state_or_index_file，不解析为记录来源，仅用于引用图、导入状态与工作流/迭代/查询回显。不发起任何网络请求，不声称实时/全局覆盖。
- 结构发现：识别 sources/exports/results/records/items/payload 等包装；支持列表记录、以 ID 为键的字典记录（如 PubMed ESummary `result`）、叶子记录、嵌套 `{request,response}` 包装与包装文档列表递归拆分；记录外层包装字典（metadata/bib/bibliographic/record/work/paper/item/document/attributes 等）先扁平化再归一；跳过答案/评分类键（expected/answer/ground_truth/rubric/contract/scoring 等）。
- 引用类键（reference/citation/cited/bibliograph）：若值为列表，默认跳过（Crossref `reference` 等不当作记录）；仅当键名属于引用追踪语义（candidate/chasing/snowball/forward/backward 等）且非记录内引用时作为 `reference_chasing` 来源解析；若值为字典（如 `reference_graph`、`reference_chasing` 数据库包装）则继续递归发现。
- 来源状态 ok/partial/empty/failed：失败由状态/错误字段识别（rate_limited/timeout/denied/unauthorized/forbidden/quota/429/500/503 等关键词及 4xx/5xx 数字状态码），错误入 `sources[].error`（≤160 字符）；无记录但有错误/失败状态的来源保留为 failed；无记录无错误为 empty。声明但缺失的期望库记 `source_not_provided`（进入 coverage.missing_databases）。
- 来源追溯：`sources[]` 含 input_paths（≤3，≤90 字符）、meta（query/request/reported_total/import）、fields_seen、fields_missing_core；请求/导入/总数元数据从来源块及上层路径（request URL 查询参数、分页/过滤/导入键）沿路径收集，先取块自身再取祖先。
- 分页与覆盖：`reported_total > raw_count` 时记 `gaps.source_response_truncated`（source/reported_total/provided）与 `uncertainty.partial_source_coverage`，不声称完整命中；请求分页字段（page/page_size/rows/limit/offset/cursor/has_more/complete 等）写入 meta.request。
- 增量导入：`import_state`/`import_status`/`incremental_import`/`import_meta`/`import_info`/`import` 可在来源块或案例顶层；传播到 `sources[].meta.import`；任一来源或顶层带导入状态时 `coverage.import_scope=organizer_local_incremental`（顶层状态同时记 `coverage.global_import`），并产生 uncertainty `organizer_local_import_scope` 与 limitations 说明；附件 import_state 类状态文件同样补齐 `coverage.global_import`（≤8 键标量字典）并置 `coverage.import_scope=organizer_local_incremental`、`import_state.attached_state_files`；否则 `provided_exports_only`。
- 查询：取 queries/query_log/queries_executed/executed_queries/search_queries/query_plan（case_query_log）、iterations/iteration_log/rounds/query_runs（iteration_log）、query_history、search_log、steps/query_workflow（workflow_log）及来源块查询（source_block_query）；附件状态文件中的 queries/iterations/query_runs/steps/query_workflow 同样抽取（origin attached_iteration_log/attached_workflow_log/attached_query_log，带 source_file）；先抽取实际查询再补模板，数据库已被实际查询覆盖的派生模板会被移除，剩余模板标 executed=false/not_executed_offline，不冒充真实检索；queries 最多输出 60 条，超出记 uncertainty `queries_truncated`；查询失败（非模板且状态含失败语义）记 `gaps.query_failed`。

## 归一、状态与去重
- 规范 16 字段：title/authors/year/journal/doi/pmid/pmcid/arxiv_id/abstract/type/volume/issue/pages/language/url/keywords；别名提取，NFKC 清理，修复 mojibake（`mojibake_repaired` / uncertainty `encoding_anomalies_repaired`）；JATS/HTML 标记清理（`markup_stripped` / uncertainty `markup_cleaned`）；OpenAlex 倒排摘要重建；无标题且无标识符入 skipped。
- 状态：field_states=ok/missing/unknown/invalid（未知/非法值保留证据，不编造）；无标题且无标识符进 skipped；DOI/PMID/PMCID/arXiv 标准化（EuropePMC `id=PMCxxxx` 补 PMCID），年份取整或未知。
- 去重身份字段：doi|pmid|pmcid|arxiv_id；按 doi→pmid→pmcid→arxiv_id 优先匹配，任一精确相等即自动合并 exact（得分 1.0，via 如 doi_exact/pmid_exact/pmcid_exact/arxiv_id_exact），同时把其他身份字段冲突写入该链接的 reasons 列表（多原因时链接附 reasons，如 pmid_exact+doi_conflict；via 取首因）并在字段冲突中保留候选；仅当无任何精确匹配且两边 DOI 不同时判 distinct（绝不合并）；其他身份字段冲突用于模糊门控。
- 模糊分 `0.62*title+0.20*authors+0.13*year+0.05*venue`；术语门控：标题<0.5 或年差>2 封顶 0.35、作者无交集 0.55、非 DOI 身份冲突 0.50；>=0.86 自动合并，0.62–0.86 仅入 evidence.arbitration_queue（最多输出 24 条，另记 arbitration_queue_total；gaps 中 pairs 最多 24）；`merge.confidence` 标 exact/high/fuzzy。
- 合并链接：merge.links 记录簇内链接（from/to=raw_id、via、score；多原因时附 reasons[]），`evidence.dedupe_links_total` 汇总；候选对评估上限 200000，阻断键分桶上限 400。
- 参考图：显式 `reference_graph`/`citation_graph`/`reference_map`/`reference_links`/`reference_edges`/`cited_by_map` 等（边列表/邻接表）或每记录引用/被引列表被抽取为顶层 `reference_graph`（上限 5000 边、节点上限 20000），端点按 DOI/PMID/PMCID/arXiv/title/doc_id 解析到合并 ID；仅保留输入提供的边，不联网核验；被链接记录加 flag `reference_graph_linked`，uncertainty `reference_graph_retained`。

- 状态回显与自检：workflows 回显输入工作流/流程描述（executed=false，离线不执行）；iterations 汇总迭代日志（case_iteration_log/attached_iteration_log）；import_state 汇总导入范围（scope/organizer_local/global_import/by_source/attached_state_files）；quality_checks 输出 18 项确定性自检（all_passed/total/passed/failed/checks）。

## 合并、撤稿与排序
- 字段按 source_priority（crossref>pubmed>europepmc>openalex>semanticscholar>arxiv>scopus>wos>ieee>springer>elsevier>other）取值并记 provenance（source/raw_id/raw_field/also_sources）；冲突入 conflicts（保留候选值）；任一来源撤稿即真（safety_any_true），默认 exclude_retracted（可配置覆盖）。
- 相关性=title(3)/keywords(2)/abstract(1) 命中率/(3*词数)；有查询词 `rank_score=0.55*relevance+0.25*agreement+0.20*completeness`，否则 0.45*agreement+0.35*completeness+0.20*has_doi；agreement=来源数/最大来源数，completeness=7 核心字段非空比。
- 决策：撤稿→exclude_retracted（×0.4，排最后）；relevance<0.08→exclude_low_relevance；否则 include；分数降序稳定排序，ID=M001..。
- status：empty/partial/completed/failed；partial 当存在失败/部分来源、跳过记录或待仲裁对。gaps/uncertainty 列出源异常、截断、导入范围、缺口、待仲裁、可能重复、冲突裁决、模糊合并、撤稿、编码/标记清理、启发式等类型；records_skipped 明细最多 5 条。
- `--config` 或 case 内 config 覆盖 source_priority、dedupe/ranking 阈值权重、扫描上限（max_scan_bytes/max_scan_files）与输出预算（output_budget，默认 120000 字节，<20000 回退默认）；无效回退默认值。

## 输出体积控制（确定性）
- result.json 用紧凑确定性格式（顶层键分行，列表元素每项一行，嵌套值单行）。记录字段限长：abstract≤600、title≤300、journal≤200、url≤300、其他≤240 字符，authors≤30、keywords≤20（每项≤80）；冲突候选值≤160；超出附 ` [truncated]` 并标 `content_truncated`。
- 体积预算：超过 output_budget.limit_bytes 时按固定顺序收缩并写入 output_budget.steps（trim_long_text→slim_details→drop_tail_records，必要时 minimal_sections）：先缩短长文本/冲突值，再去掉 also_sources/raw_members/长队列（含 reference_graph.links 截断与 links_truncated 标记、merge.links 摘要化），之后按名次从尾部裁剪记录（同步裁剪 candidates 与 evidence.conflicts，summary 总量保持真实，omitted_records/omitted_record_ids 记录缺口），并在 limitations 与 uncertainty(output_size_budget) 说明；v1.2 追加章节后再次检查预算，多轮收缩合并 omitted_records/omitted_conflicts/omitted_record_ids 并保留先前 steps，去重 limitations/uncertainty 条目，必要时压缩 workflows/iterations/queries 与自检明细。
- 所有 CLI stdout 为紧凑摘要（≤约 2KB，实测 run/demo ≤1.2KB、inspect ≤2KB、verify <0.4KB）；verify 最多输出 8 条错误（每条≤160 字符）。

## verify
- full 模式重算 run_case 并核对摘要/对账/ID/名次/成员/状态/契约；internal 模式只查账目与结构；预算裁剪记录时核对 total_merged == len(records) + omitted_records；对账公式 raw=parsed+skipped、parsed=merged+duplicate_records_removed、included+excluded=merged；保存结果 status!=failed 时另校验 quality_checks 结构与 all_passed 并与保存结果重算一致、workflows.detected/executed=false、iterations 列表、import_state.scope（共 6 项，demo 全量 39 项、internal 27 项）。
