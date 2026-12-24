# 数据库与离线响应解析（databases.md）

本 Skill 只处理**已导出的离线响应**（`case.json`、同目录附件或 `--no-scan` 关闭扫描），不发起任何网络请求，也不声称已做实时检索、全库覆盖或最新发表核验。版本 1.3.0 的解析层对真实 API 响应结构做了容错适配（含出版商 `prism:*`/`dc:*` 别名、`norm_doi`/`norm_pmid` URL/前缀提取、`ok:false`/`success:false` 失败包装、输入内嵌套状态区段隔离），但所有结论仍只针对输入中实际提供的记录。

## 来源名归一

`_a()` 将输入中的来源键归一为规范名（小写、非字母数字转下划线）：

- 含 `crossref` → `crossref`；`europepmc`/`europe_pmc` → `europepmc`；`pubmed`/`pubmed_id` → `pubmed`；`openalex` → `openalex`；`semanticscholar`/`semantic_scholar` → `semanticscholar`；`arxiv` → `arxiv`；`scopus`/`wos`/`ieee`/`springer`/`elsevier`/`doaj` 等保持或按别名表归一。
- 来源名或字段名含 `esummary`/`eutils`/`entrez`/`ncbi` → `pubmed`；含 `publisher` → `publisher`；含 `reference`/`citation`/`snowball`/`backward`/`forward` → `reference_chasing`；`identity`/`aggregate` 或通用文档键 → `case_documents`；其余保留归一后的名字（如 `other`）。
- `method.source_priority` 与 `sources[].name` 使用同一套归一结果；未知来源不会丢失，按其名字出现在 `sources[]`。

## 常见来源与响应形状

| 来源 | 常见输入结构 | 关键 ID / 字段 | 解析要点 |
| --- | --- | --- | --- |
| `crossref` | `response.message.items`、`message.items`、`items` 或列表 | `DOI`、`title`（列表）、`author`（`family`/`given`）、`issued.date-parts`、`container-title`、`abstract`、`type`、`URL`、`volume`/`issue`/`page` | 标题/期刊列表取首个非空字符串；JATS 标签摘要清理；`reference` 列表默认跳过，不当作检索记录 |
| `pubmed` | `response.result`（以 UID 为键的字典）、`result`、`records`、ESummary/EFetch 风格列表 | `uid`（无 `pmid` 时作为 PMID）、`authors[].name`、`source`（期刊回退）、`pubdate`、`articleids[]`（`idtype=pubmed/doi/pmc`）、`abstract`、`pubtype` | 字典记录以值作为记录；`articleids` 同时抽取 DOI/PMCID/PMID；`pubdate` 取前 4 位年份 |
| `europepmc` | `response.resultList.result`、`resultList.result`、`records` | `id`、`pmid`、`doi`、`title`、`authorString`、`journalTitle`、`pubYear`、`abstractText`、`keywordList.keyword`、`pubTypeList.pubType`、`fullTextUrlList.fullTextUrl` | `id` 为 `PMCxxxx` 时补充 PMCID；`authorString` 按逗号/分号拆分；关键词/类型列表扁平化 |
| `openalex` | `response.results`、`results`、`meta` + `results` | `id`、`doi`、`title`、`publication_year`、`authorships[].author.display_name`、`primary_location.source.display_name`、`abstract_inverted_index`、`type` | `abstract_inverted_index` 按词位置重建摘要；`meta.count` 作为报告总数；`id` 仅作内部文档 ID |
| `semanticscholar` | `response.data`、`data`、`total`、`records` | `paperId`、`externalIds`（`DOI`/`PubMed`）、`title`、`year`、`venue`、`abstract`、`authors[].name` | 外部 ID 字典归一；`total` 作为报告总数 |
| `arxiv` | `records`/`results`/`entries` | `arxiv_id`、`id`、`title`、`authors`、`published`、`summary`/`abstract` | arXiv ID 去前缀/版本号；DOI 为 `10.48550/arXiv.*` 时回退提取 arXiv ID |
| 出版商/通用库（`publisher`、`scopus`、`wos`、`ieee`、`springer`、`elsevier` 等） | `items`、`records`、`candidates`、`data` 或列表；外层可带 `request`/`response` | 常规别名（title/doi/author/year/journal/abstract 等）、出版商 `prism:*`/`dc:*`（如 `prism:doi`/`prism:pmid`/`prism:coverDate`/`prism:publicationName`/`prism:pageRange`/`prism:title`/`prism:type`、`dc:title`/`dc:creator`/`dc:date`/`dc:description`/`dc:type`/`dc:language`/`dc:subject`）、`article_number`、`publication_title`、`full_name` | 使用统一别名表（`:`/`.`/`-` 等分隔归一为下划线，如 `prism:pageRange`→`prism_pagerange`）；`norm_doi` 从 URL/`doi:` 前缀文本提取 DOI，`norm_pmid` 从 PubMed URL/`PMID:`/`medline:`/`?term=` 提取 PMID；无法识别的字段记入未映射统计而不编造 |
| `reference_chasing` | 引用追踪候选列表（键包含 `candidate`/`chasing`/`snowball`/`forward`/`backward` 的列表） | 候选文献的 DOI/title/year 等 | 作为独立来源解析并保留原始 `raw_id`；只代表输入中给出的候选，不代表实时引文核验 |
| `case_documents` | 顶层或附件中的 `records`/`documents`/`papers`/`items`/`results`，或扫描发现的独立记录文件 | 同常规别名；`doc_id`/`document_id`/`record_id`/`entry_id`/`work_id`/`case_doc_id` 等 | 默认文档来源；用于把案例文档与数据库响应合并处理 |

## 容错结构发现

- 支持多种外层包装：`sources`/`exports`/`results`/`records_by_source`/`by_source` 下的每库 `{request, response}`；嵌套 `response.message.items`、`response.resultList.result`、`response.result` 等；有 `records` 与 `status`/`error` 的块。
- 记录外层包装字典（`metadata`/`bib`/`bibliographic`/`record`/`work`/`paper`/`item`/`document`/`attributes` 等）会先扁平化再归一，包装在其中的记录可直接解析。
- 列表中被判定为记录的字典（`_looks_record`：可提取标题文本或字符串/字典型标识符）作为一批记录；若列表中多数成员本身还包含来源块（包装文档列表），则递归拆分，不会把整批包装文档误当记录。
- 字典值中若多数是可识别记录（如 PubMed ESummary 以 UID 为键的 `result`），按字典记录展开；映射键在记录自身无 id 类字段时注入为 `doc_id`；叶子字典若自身像记录且没有嵌套块，也可作为单条记录。
- 输入内嵌套状态区段（v1.3）：任意非来源容器（如 `state_bundle`/`documents` 等）中的 `workflow(s)`/`quality_*`/`import_state`/`reference_graph`/`retained_reference_graph`/`ref_graph`/`iteration_log`/`query_log`/`tracking` 等键不当作记录，仅用于状态回显与引用图；嵌套容器中的记录按深度上限稳健发现。
- 跳过答案/评分/参考类键（`expected`/`answer`/`ground_truth`/`rubric`/`contract`/`scoring` 等），避免把评测答案当作检索结果。
- 参考文献列表：常规键 `reference`/`citation`/`cited`/`bibliograph` 下的列表默认不当作记录（Crossref `reference` 等）；只有键名同时属于引用追踪语义（`candidate`/`chasing`/`snowball`/`forward`/`backward` 等）且不是普通记录内引用时，才作为 `reference_chasing` 来源解析。
- 参考图：若输入显式提供 `reference_graph`/`retained_reference_graph`/`reference_records`/`ref_graph`/`references_graph`/`citation_graph`/`citation_network`/`reference_map`/`citation_map`/`reference_edges`/`reference_links`/`cited_by_map` 等结构（节点表/边表/邻接映射/单侧引用列表），或每条记录带引用/被引列表，则抽取为 `reference_graph` 片段并在输出中如实保留（输出 `links` 上限 60）；不会联网验证引文。
- 附件扫描（`run_case(..., scan=True)`）：读取案例同目录 JSON/JSONL/CSV/TSV（默认最多 24 个文件、单文件 500000 字节），作为补充来源块；`--no-scan` 关闭。文件名带状态语义（`reference_graph`/`citation`/`import_state`/`query`/`iteration`/`workflow`/`quality`/`audit` 等词根）的 JSON/JSONL 附件标为 `state_file=true`/`role=state_or_index_file`，不解析为记录来源（`records_detected=0`），而用于：外部引用图边 → `reference_graph`（`attached_graph_files`）；导入状态 → `coverage.global_import`/`import_scope` 与 `import_state.attached_state_files`（≤8 键标量字典）；工作流/质量流程/迭代/查询日志 → `workflows`/`iterations`/`queries`（来源 `attached_state_file`，`executed=false`；`quality_workflow`/`quality_review` 等键同样识别为工作流回声）。

## 状态、错误与缺口

- 状态由块元数据计算：`ok` / `partial` / `empty` / `failed`（以及输入不可读时顶层 `failed`）。
- 失败识别：`status`/`state`/`http_status`/`httpstatus`/`status_code` 或 `error`/`errors`/`error_message`/`failure_reason` 等字段中出现失败语义；包含 `error`/`fail`/`rate`/`limit`/`timeout`/`denied`/`unauthor`/`forbidden`/`permission`/`quota`/`expired`/`unavailable`/`throttl`/`429`/`500`/`503`，以及 4xx/5xx 数字状态码。错误文本截断至 160 字符入 `sources[].error`；响应包装 `ok:false`/`success:false` 也按 failed 识别并提取 error。
- 失败/空来源不丢弃：状态为 `failed`/`empty` 的来源保留在 `sources[]`，并产生 `gaps` 的 `source_failed`/`source_empty`/`source_partial`（若有可用记录与错误并存）；`status_detail.reasons` 与顶层 `status=partial` 反映这些缺口。
- 声明了期望数据库但没有数据块 → `gaps.source_not_provided`，同时进入 `coverage.missing_databases`。
- 状态 `404`/`403` 等 4xx 数字状态码按失败识别（`_A` 规则），不会误记为 `ok`。

## 分页、配额、认证与增量导入

- 本 Skill 不访问远端 API，因此分页/限流/鉴权只根据导出响应中的**证据**处理：
  - 分页字段：`page`、`page_size`、`pagesize`、`size`、`rows`、`limit`、`offset`、`cursor`、`next_cursor`、`next_page`、`total_pages`、`has_more`、`complete`、`truncated`、`incremental`、`mode` 及请求 URL 查询参数中的 `page`/`pageSize`/`rows`/`limit`/`offset`/`cursor` 等，摘要写入 `sources[].meta.request`（≤240 字符 JSON 字符串，含 `endpoint` 主机名）；查询文本写入 `sources[].meta.query`（≤200 字符）。
  - 报告总数：`total`/`total_count`/`count`/`hit_count`/`hitcount`/`total_results`/`totalresults`/`total_hits`/`num_found`/`numfound`/`hits`/`found`（整数）→ `sources[].meta.reported_total`。当 `reported_total > raw_count` 时：`gaps.source_response_truncated`（含 `source`/`reported_total`/`provided`/`detail`），`uncertainty.partial_source_coverage`，并在 `limitations` 说明，不把不完整响应宣称为完整命中。
  - 限流/配额/鉴权：`429`/`rate_limited`/`timeout`/`denied`/`unauthorized`/`forbidden`/`quota` 等按失败状态保留（如 `sources[].status=failed`、`error` 文本）；不自动重试、不伪装成功、不联网补检。
- 组织者本地增量导入（organizer-local incremental import）：
  - 识别 `import_state`/`import_state_local`/`import_status`/`importstatus`/`incremental_import`/`import_meta`/`import_info`/`import`（字符串或字典，字典最多 6 个标量键）；来源块级、案例顶层（含 `meta`/`input`/`context`/`case`）或输入内任意非来源嵌套容器中的导入状态会传播到 `sources[].meta.import`（嵌套区段按路径摘录到 `import_state.by_section`）。
  - 若任一来源或案例顶层带导入状态：`coverage.import_scope = organizer_local_incremental`；案例顶层或输入内嵌套导入状态另记 `coverage.global_import`（嵌套区段命中 `organizer-local` 标记或存在导入状态时同样提升为 `organizer_local_incremental`）；`uncertainty` 增加 `organizer_local_import_scope`，`limitations` 增加“覆盖仅为组织者本地增量快照，不代表实时或全局数据库覆盖”。
  - 附件 import_state 类状态文件（如 `import_state.json`）也会被读取：标量字段摘要写入 `coverage.global_import`，置 `organizer_local_incremental`，并在 `import_state.attached_state_files` 记录来源文件；仅代表所提供快照，不代表实时或全局覆盖。
  - 否则 `coverage.import_scope = provided_exports_only`。
- 输入中的查询记录：`queries`/`query_log`/`queries_executed`/`executed_queries`/`search_queries`/`query_plan`（origin `case_query_log`），`iterations`/`iteration_log`/`rounds`/`query_runs`（`iteration_log`），`query_history`（`query_history`），`search_log`（`search_log`），`steps`/`query_workflow`（`workflow_log`）；以及来源块元数据中的查询文本（`source_block_query`）。每条可带 `filters`/`page`/`offset`/`cursor`/`iteration`/`round`/`step`/`returned_count`/`reported_total`。附件状态文件中的 `queries`/`iterations`/`query_runs`/`steps`/`query_workflow` 也会抽取（origin=`attached_query_log`/`attached_iteration_log`/`attached_workflow_log`，带 `source_file`）；v1.3 会递归扫描 case 内任意非来源嵌套容器中的迭代/工作流/查询日志（保持既有 origin 语义），仅作输入回声、不表示离线执行；被实际查询覆盖的数据库不再生成派生模板，剩余模板标 `executed=false`/`not_executed_offline`，不冒充真实检索；`queries` 最多保留 60 条，超出记 `uncertainty.queries_truncated`。

## 新增数据库/来源

1. 若新来源的响应是常见列表/字典包装，无需写代码即可被结构发现；来源名可通过输入键名归一，或在 `fs_core._a()` 增加别名映射。
2. 字段别名在 `fs_core.py` 的 `TK`/`AU`/`YK`/`JK`/`DK`/`PK`/`CK`/`AK` 及其扩展中声明；详见 `references/field-mapping.md`。
3. 合并优先级在 `assets/config.json` 的 `source_priority`（或案例 `config`）中配置；未列出的来源排在其他来源之后。
4. 仍需保持“离线、确定性、不编造”的约束；不新增网络访问或非标准库依赖。

## 版本与限制

- 版本：`method.version = 1.3.0`。
- 已知限制：来源结构为启发式发现（极深的混合包装或自定义键名可能需要回退到通用 `case_documents`）；状态文件按文件名词根识别、输入内状态区段按键名词根/别名识别（未命中时按普通内容处理）；不做实时引文/撤稿/全库覆盖核验；引用图只保留输入提供的边；quality_appraisals 仅为离线元数据完整度启发式，不是同行评审；报告 `reported_total` 与分页信息仅作证据提示；所有判断仅基于输入中的离线导出。
