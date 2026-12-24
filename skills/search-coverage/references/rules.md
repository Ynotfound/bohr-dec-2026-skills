# 规则与字段映射（search-coverage）

本文件说明 `scripts/coverage.py` 读取什么、如何判定命中、覆盖率口径、漏检分类优先级与补检评估规则。所有规则离线、确定性、只依赖 Python 3.10+ 标准库。

## 1. 输入结构

工具接受一个 JSON 对象（例如 `/input/case.json`）。必需的是参考集列表，查询列表可缺省（缺省表示零命中）。字段名支持别名，且允许嵌套在 `input`、`case`、`materials` 等对象中（最多向下找 4 层）。参考集与查询列表也可以是“键→记录”映射对象，或包在含 `nodes`/`records`/`items` 等键的容器对象中；单个参考条目、查询或命中记录还可包在 `metadata`/`bib`/`bibliographic`/`record`/`work`/`paper`/`csl`/`article`/`source_record`/`raw_record`/`fields`/`document` 等包装对象里（字段读取时向下穿透至多两层）。参考条目的 `title`/`titles`、摘要、关键词可以是字符串或列表，作者支持 Crossref `{family, given}` 对象列表与 EuropePMC `authorString`（`Voss L, Keller T`），`author` 为 `{"author": [...]}` 包装字典时递归解包，年份可从 `year`/`pubYear`/`pubdate`/`issued`（含 `date-parts`）提取；另兼容 Elsevier 风格 `dc:creator`、`ce:surname`、`ce:indexed-name` 与 `prism:coverDate`/`coverDate`。明确给出空列表（如 `reference_set: []`、`queries: []`、`hits: []`）按“存在且为空”处理，不当作缺失。

### 1.1 同目录与子目录材料扫描

主输入是 JSON 对象时，`inspect`/`run`/`result`/`verify`/`baseline` 默认扫描同目录与 `materials/`、`attachments/`、`inputs/`、`data/`、`materials/data/`、`inputs/materials/` 子目录（深度 ≤5）中的 `.json`/`.jsonl`/`.csv`/`.tsv` 材料文件，单个 ≤500KB、最多 24 个，跳过主文件及 `task.md`、`result.json`、`report.json`、`summary.md`、`normalized_case.json`。`--no-scan` 关闭全部扫描。

- 显式指针原位解析：结构键（`queries`/`reference_set`/`import_states`/`quality_review`/`reference_graph`/`concepts` 等）或命中/响应类字段（`response`、`response_file`、`hits_file`、`result_file`、`results_file`、`records_file`、`items_file`、`output_file`、`raw_file`、`retrieval_file`、`api_file`、`api_response`、`api_response_file`、`raw_response`、`raw_response_file`、`hits_path`、`response_path`、`hits` 等）的值为路径字符串时，若路径不含 `://`、`..`、前导 `/` 或盘符，以主输入所在目录解析后仍在输入目录内、不是主输入本身、文件存在且 ≤500KB、扩展名受支持、内容非空，就把该节点原位替换为文件内容（`hits_file`/`response` 等写在查询对象里即补全该查询的命中/响应，写在顶层 `queries`/`reference_set` 等结构键上则整段由文件提供；嵌套迭代对象内层以 `*_file` 结尾且键名含 `hit`/`query`/`ref`/`import`/`quality`/`review`/`graph`/`result`/`record`/`item`/`output`/`retrieval`/`api` 的也按指针处理）。成功解析的记入 `input_scan.scanned[]`：`in_place=true`、`explicit=true`、`attached_as` 为原字段名、`role` 为 `hits`/`classify_material`/`pointer`，最多解析 50 个指针文件；失败时保留原字符串并记入 `skipped[]`（带 `pointer` 字段，原因 `outside_input_dir`、`main_input_reference`、`explicit_material_not_found`、`unsupported_extension`、`too_large`、`unreadable`、`empty`、`stat_failed`）。`note`/`title`/`abstract`/`expression`/`query`/`text`/`url`/`status`/`source`/`role`/`name`/`label` 等普通文本键（以及 `case_id`/`ids` 等标识键）不按指针解析。
- 其余路径字符串与隐式发现：未被原位解析的显式路径字符串（如未知结构键或解析失败的指针）与扫描到的其余文件，按字段名/文件名/顶层键名判定角色后附加为独立顶层段（`explicit=true/false`；重名键加 `_2` 等后缀；参考集类合并入 `reference_set` 并重命名冲突的 `ref_id`；查询类合并入 `queries`；无法识别角色的非显式文件记 `unrecognized_role` 跳过）。
- 每次扫描结果记录在 `input_scan`：`scanned[]`（`name`、`role`、`bytes`、`attached_as`、`explicit`，原位解析的指针另有 `in_place=true`）、`skipped[]`（`name`、`reason`，指针失败另有 `pointer`）、`note`，并体现在报告 `input_scan`、`inspect.input_scan_scanned` 与 `summary.md` 中。

### 1.2 逻辑对象与别名

| 逻辑对象 | 首选键名 | 允许别名 |
| --- | --- | --- |
| 参考集 | `reference_set` | `references`、`reference`、`known_set`、`gold_set`、`seed_papers`、`corpus` |
| 参考关系图 | `reference_graph` | `retained_reference_graph`、`citation_graph`、`reference_network`、`ref_graph`、`reference_nodes`、`reference_records`、`known_references` |
| 导入状态 | `import_states` | `import_state`、`import`、`imports`、`incremental_import`、`incremental_imports`、`import_meta`、`import_status`、`import_info`、`local_import_states`、`organizer_import_states`、`import_batches`、`ingest_states` |
| 查询组 | `iterations` | `queries`、`search_queries`、`search_log` |
| 概念词表 | `concepts` | `synonym_groups`、`concept_lexicon`；条目词项支持 `terms`/`synonyms`/`variants`/`forms`/`aliases`/`expressions`/`surface_forms`/`term` |
| 质量复核/工作流 | `quality_review` 等 | 顶层键名匹配 `workflow`/`quality`/`review`/`adjudicat`/`audit`/`spot.?check`/`manual.?check`/`rubric`/`protocol`/`复核`/`抽检`/`质控`（不含元信息、参考集、查询、概念、导入状态、关系图键）；普通 `query_workflow`/`reference_workflow`/`iteration_workflow` 只进入 `workflows` 回显，不产出人工裁决行；若内部嵌有 `quality_review` 等同名子段则按子段解析 |
| 案例标识 | `case_id` | `caseId`（可在嵌套层） |

参考关系图键同时可作为参考集来源：当主输入没有其它参考集键时，`reference_graph.nodes` 被当作参考集（`reference_graph.used_as_reference_list=true`），但仍只做节点/边统计展示，`applied=false`，不执行图算法、不推断未给出的引用或全文状态。

参考条目字段别名：

| 字段 | 别名 | 说明 |
| --- | --- | --- |
| `ref_id` | `id`、`key`、`label`、`record_id`、`ref` | 缺省自动编号 `R01` 起；重复 `ref_id` 报错 |
| `title` | `titles`、`name`、`original-title`、`original_title`、`article-title`、`article_title`、`dc:title`、`dc.title` | 缺失给警告，不做标题匹配 |
| `doi` | `DOI`、`prism:doi`、`prism_doi` | 归一化后须匹配 `^10\.\d{4,9}/\S+$`，否则记 `malformed_doi` 并告警 |
| `pmid` / `arxiv` | `PMID`、`uid`、`pubmed_id` / `arxiv_id`、`arXiv` | 数值化 / 去版本后缀（`uid` 仅用于 PMID） |
| `authors` | `author`、`author_list`、`authors_list`、`authorList`、`creators`、`creator`、`dc:creator`、`ce:creator` | 字符串按 `;` 分隔，或对象含 `family`/`last`/`ce:surname`/`ce:indexed-name`；值为 `{"author": [...]}` 等包装字典时递归解包 |
| `year` | `pub_year`、`publication_year`、`published`、`date`、`pubYear`、`pubdate`、`pub_date`、`dc:date`、`issued`、`prism:coverDate`、`prism:coverDisplayDate`、`coverDate`、`cover_date` | 提取四位年份 |
| `status` | `record_status`、`availability`、`usability` | 未知值按 `included` 处理并告警 |
| `duplicate_of` | `dup_of` | 强制标为重复并排除 |
| `indexed_in` | `sources`、`databases`、`available_in`、`indexed_sources`、`indexed` | 归一化为小写；用于来源库归因 |
| `abstract` / `keywords` | `summary`、`abstractText` / `keyword_terms`、`keyword_list`、`keywordList` | 用于查询回放与同义词证据 |
| `id_conflict` | `identifier_conflict` | 材料标注标识符冲突，直接归为标识异常 |

状态映射：`retracted`/`withdrawn`/`撤稿` → `retracted`；`no_fulltext`/`unavailable`/`无法获取全文` → `no_fulltext`；`unusable`/`excluded` → `unusable`；`duplicate` → `duplicate`。

**标记字段推导状态**：布尔/文本标记按真值表解析（`true`/`yes`/`1`/`y`/`available`/`retained`/`fulltext`/`full_text`/`included` 为真；`false`/`no`/`0`/`n`/`none`/`unavailable`/`not_retained`/`missing`/`absent`/`excluded`/`no_fulltext`/`unusable` 为假）。`retracted` 明显为真且未显式给状态 → `retracted`；全文可得类标记（`fulltext_available`、`has_fulltext`、`fulltext`、`full_text`、`retained`、`available`、`accessible`、`in_corpus`）显式为假且状态仍为 `included` → `no_fulltext`。推导来源写入条目 `status_flag`，并在 `reference_summary.excluded[]` 的 `derived_from_flag` 字段中保留原始标记名，不覆盖显式 `status`。标记字段既可写在条目顶层，也可写在 `metadata`/`record` 等包装对象内。

查询条目字段别名：`query_id`（`id`、`qid`、`label`）、`source`（`database`、`db`、`provider`、`platform`、`source_name`）、`query`（`expression`、`query_string`、`terms`、`query_text`、`search_query`、`criteria`；列表会以 `AND` 连接）、`fields`（`search_fields`、`field_scope`、`field_list`；默认 `title,abstract`，`all` 展开为三者）、`date_from`/`date_to`（`from_year`、`start_year`、`start_date`、`from_date` 等）、`hits`（`results`、`records`、`returned`、`items`、`retrieved`、`retrieved_records`、`results_list`、`response`、`response_file`、`api_response`、`api_response_file`、`raw_response`、`raw_response_file`、`response_path`、`returned_records`、`records_returned`、`output`、`result_file`、`results_file`、`records_file`、`items_file`、`output_file`、`raw_file`、`retrieval_file`、`api_file`）、`hits_file`/`hits_path`（命中文件指针）。查询本身也可包在 `request`/`params`/`spec`/`definition`/`input` 对象内（如 `{"query_id": "Q1", "request": {"database": ..., "query_string": ...}, "response": {...}}`）。`hits` 可以是原始接口响应（Crossref `{"message": {"items": [...]}}`、EuropePMC `{"resultList": {"result": [...]}}`、按批次/导入状态嵌套的对象），脚本用 `_is_record_object` 按记录特征（`title`/`titles`/`DOI`/`doi`/`pmid`/`PMID`/`arxiv`/`arxiv_id`/`authorString`、`article-title`、`dc:title`、`prism:doi`、`uid` 等）递归收集全部记录并展平；若对象带这些标记但同时含有 `records`/`items`/`results`/`hits`/`queries`/`documents`/`entries`/`works`/`messages`/`data` 等子容器键，则只有同时含强标识（DOI/PMID/arXiv 类键）时才当作记录，避免把容器对象误收；`metadata`/`bib`/`record`/`csl`/`article` 等包装对象内的记录整条收取。`hits: []` 是明确的零返回，不产生告警。

查询列表支持三种布局：
- 扁平列表：用 `phase: "supplement"` 或 `iteration`/`round` 分组，第 0 组为初始轮，其余按编号为补检轮。
- 迭代对象列表：每项含 `queries` 列表（也支持 `search_queries`、`query_list`、`queries_run`、`round_queries`、`search_log`），第一组为初始轮，其余为补检轮。扁平布局的 `iteration`/`round` 含任意数字（如 `"I2"`、`"Round 2"`）都按数字分组。
- 导入状态重放：没有显式查询列表，或显式查询列表为空/不含查询条目时，按 `import_states`（及别名）中各状态的顺序收集其中的查询作为迭代，状态标识作为 `iteration_id`；首个状态为 `initial`，其余为 `supplement`。
- 列表选择：`locate_lists` 枚举候选列表并按“查询条目得分”择优——条目含查询式（+3）、来源（+1）、命中类键（非空 +3 / 空 +1）或字段/时间键（+1）时计分；嵌套迭代列表取 12 加内层条目中位正分，扁平列表取 4 加中位正分（无正分则 0）；排序键为（非导入状态优先，得分更高，层数更浅，首选别名序 `queries` 先于 `iterations`/`search_queries`/`search_log`，路径字典序）。因此只含 `newly_matched`/`coverage` 等汇总字段的 `iterations` 摘要不会被误当作查询列表；混合迭代列表中缺少 `queries` 列表的摘要行会跳过并告警，其余迭代正常重放；若没有任何查询条目，空列表候选（如 `queries: []`）仍按“存在且为空”处理；若全部候选为空，再尝试导入状态重放或容器内的查询式字典对象。
- 导入状态补全命中：显式查询与 `import_states` 并存时，对缺少 `hits`（或其值为 `null`）的显式查询，用导入状态里同一 `query_id` 的首个非空命中列表补全（不改写显式给出的 `hits`，包括显式 `hits: []`），不新增查询、不改变查询与迭代结构；补全数写入归一化结果的 `state_hits_merged`，并显示在 `inspect.state_hits_merged`。导入状态既可为含 `queries` 列表的状态对象，也可为带 `query_id` 与 `records`/`hits` 的扁平条目或 `query_id -> {records: ...}` 映射。

## 2. 查询式语法

支持 `AND`/`OR`/`NOT`（大小写不敏感，亦支持 `&&`、`||`、`!`）、括号、双引号短语、词尾 `*` 前缀通配、相邻词隐式 `AND`。优先级 `NOT` > `AND` > `OR`。文本归一化：NFKD 去重音、小写、标点转空格、合并空白。短语与单词按空白分词边界匹配；通配符按 token 前缀匹配。空表达式、未闭合引号或括号、悬空 `NOT`、意外操作符都会产生可读的 `QueryError`；在 `run` 中该查询被标记为 `skipped_invalid_query` 写入 `diagnostics.errors`，其余查询继续执行，不整体崩溃。

来源报错（不做网络探测，只看输入显式标注）：查询对象或其 `hits` 对象含非空的 `error`/`errors`/`error_message`/`err`/`failure`/`failed`/`exception`/`fault`，或 `ok`/`success` 为假，或 `status`/`source_status`/`response_status`/`outcome`/`state` 为 `error`/`failed`/`failure`/`timeout`/`timed_out`/`rate_limited`/`throttled`/`unauthorized`/`forbidden`/`unavailable`/`denied` 等失败词，或状态文本含 `timeout`/`rate limit`/`too many requests`/`unauthorized`/`forbidden`/`permission denied`/`not authorized`/`connection refused`/`service unavailable`/`gateway` 等错误线索，或 `http_status`/`status_code` 为 400–599，即判为来源报错。报错标签取 `status: message` 形式（如 `error: request timed out`、`HTTP 429`、`timeout`，≤160 字符）；报错查询的 `source_error` 写入归一化结果，且不产生“无命中列表 / `hits` 不是列表”告警；在 `run` 中记入 `diagnostics.errors`（`type=source_error`、`query_id`、`iteration_id`、`source`、`error`），`query_stats`/`queries` 状态为 `source_error`，不计入 `queries_ok`，也不作为空转依据；若仍返回了记录，照常参与匹配、遗漏归因与去重。

## 3. 命中判定

1. 标识符：归一化后 DOI、PMID、arXiv 任一完全相等 → `matched_identifier`（置信度 1.0）。DOI 会去掉 `https://doi.org/`、`doi:` 前缀、尾部标点并转小写。
2. 近似匹配（仅当没有标识符命中时）：
   - 标题归一化后用 `difflib.SequenceMatcher` 求比值；缺失标题不参与。
   - 年份差 ≤ 1（任一缺失视为兼容）；作者姓氏集合有交集（任一缺失视为兼容，防止漏配）。
   - 比值 ≥ 0.86 → `matched_fuzzy`（`title_author_year`）。
   - 比值在 [0.75, 0.86) → `needs_review`：保留候选证据，不计入覆盖率分子，单列为待复核遗漏。
   - 双方都有 DOI 但不同且标题比值 ≥ 0.86 → 记为 `conflict`（不判命中），作为标识冲突证据。
3. 排除条目：`status != included` 的参考条目不计入分母；若检索记录按标识符/近似匹配指向排除条目，写入 `diagnostics.excluded_record_hits`（含按标记字段推导出的 `no_fulltext`/`retracted`）。
4. 参考集外命中：无法对应任何参考条目的返回记录计入 `diagnostics.extra_candidates`，不进入分母。

参考集内部去重：`status=included` 且 DOI 重复（`duplicate_reason=same_doi`）或标题+年份重复（`same_title_year`）时，后出现者标为 `duplicate` 并记录 `duplicate_of`。

## 4. 覆盖率口径

- 分母 = 参考集中 `status=included` 且未被判重的条目数（`coverage.eligible`）。
- 分子 = `matched_identifier + matched_fuzzy`。
- `coverage = round(matched / eligible, 4)`；`eligible = 0` 时为 `null`，不编造 0%。
- `coverage_upper_with_review = round((matched + needs_review) / eligible, 4)` 给出待复核全部成立时的上界。
- `miss_rate = round((eligible - matched) / eligible, 4)`。
- 每轮迭代记录 `newly_matched`、`cumulative_matched`、`coverage`、`marginal_gain` 与补检 `idle` 标记。
- 人工裁决口径另见 §9：`quality_review.coverage_adjudicated` 不替代 `coverage`。

## 5. 漏检分类（残余遗漏）

只对最终仍未命中的合格条目分类，按以下优先级取第一个成立者，并把每步回放证据写入 `evidence`：

1. `identifier_anomaly`（记录标识异常）：DOI 非法、材料标注冲突、标题缺失、年份缺失，或存在标题高度相似但 DOI 冲突的检索记录。
2. `date_window`（时间窗截断）：所有定义了时间窗的初始查询都因年份越界排除该记录（年份缺失时不会误判）。
3. `source_gap`（来源库未收录或未检索）：参考记录标注了 `indexed_in`，而所有初始查询的来源都不在其中。比较前双方都做来源规范化：小写并去空格/标点；已知来源族归一到同一标识（`europepmc`/`epmc`；`pubmedcentral`/`pmc`/`pmcopenaccess`；`pubmed`/`medline`/`nlm`；`crossref`；`openalex`；`semanticscholar`/`s2`；`scopus`；`wos`/`webofscience`/`webofknowledge`/`clarivate`；`arxiv`；`publisher`）。前缀包含只在剩余部分属于修饰词（`api`、`rest`、`web`、`site`、`online`、`service`、`interface`、`org`、`com`、`db`、`database`）时接受，因此 `Europe PMC` 与 `europepmc rest` 视为同一来源，而 `PubMed` 与 `PubMed Central`（PMC）视为不同来源。
4. `field_restriction`（检索字段限制过窄）：某查询在全部字段（title+abstract+keywords）上成立，但在其限定字段上不成立，且时间与来源约束通过。
5. `synonym_gap`（查询词未覆盖同义表达）：概念词表中某概念已被查询的某个词覆盖，但该词不在记录已检字段中，且记录正文出现同一概念下查询未使用的其他词。
6. `retrieval_gap`（查询应命中但结果未返回）：某查询按原字段回放记录成立，时间与来源约束也通过，但返回记录中没有它（执行/索引或来源实际覆盖异常）。
7. `match_review`：处于近似匹配复核区间的条目（只在 `needs_review` 时使用）。
8. `compound_or_unclear`：以上都不成立（例如多条查询各自卡在不同约束，或没有可回放的初始查询：表达式全部非法，或来源报错且未返回任何记录），证据给出最接近的查询与缺失词；空分析的说明会区分“表达式非法”与“来源报错未返回记录”。

分类优先级顺序同时保存在报告 `rules.miss_priority` 中，可被 `verify` 复核。

## 6. 补检评估与停止规则

- 每条查询记录：`hits_total`、去重后新增记录数 `new_record_count`、新解决的参考条目 `new_refs_resolved`、映射明细 `mapped_refs`、与更早查询命中集合完全相同的 `redundant_signature_of`；`status` 取值 `ok`（合法且来源未报错）、`skipped_invalid_query`（表达式非法）、`source_error`（输入显式标注来源超时/限流/无权限等），来源报错查询另给 `source_error` 文本。
- 有效补检查询：`new_refs_resolved` 非空。空转补检：补检查询 `new_refs_resolved` 为空，原因分为 `no_new_records`（连新记录都没有，含重复命中集合）与 `new_records_no_reference_gain`（有新记录但不属于参考集）。
- 补检轮次 `idle=true`：该轮至少有一条成功执行的查询（合法且来源未报错，即 `queries_ok > 0`）且未新增任何参考命中；`marginal_gain` 只按新增参考命中比例计算，不会因返回记录变多而虚增。
- 停止建议 `supplement.recommended_stop`：
  - 无补检轮 → `no_supplement_rounds`；
  - 第一个空转补检轮 → `stop`，`iteration_id` 指向该轮；
  - 全部命中 → `stop_complete`；
  - 最后一轮补检 `queries_ok == 0`（全部查询非法或来源报错）→ `continue`，说明该轮没有成功执行的查询、不能判定为空转，提示修正后重试或改用其他来源；
  - 最后一轮有新增且仍有残余遗漏 → `continue`，并给出残余数量。

## 7. 朴素基线对照

`baseline` 字段同时给出两种口径（同一初始轮次与同一补检记录）：
- `naive_result_defined`：以初始轮返回的去重记录数为分母、把未返回的已知文献当作不相关，覆盖率恒为 100%（无记录时为 `null`），漏报漏检数为 0；补检只要返回过记录就记为收益。
- `verified_reference_denominator`：以合格参考集为分母，给出初始/最终覆盖率、真实漏检数与有效补检查询数。`summary.md` 与 `baseline` 子命令都输出这组对照。

## 8. 输入材料清点、工作流与导入状态

- `input_sections`：顶层段清点（已排序），每项给出 `key`、`type`、`chars`（序列化字符数）与 `role`（`reference_list`、`query_list`、`concept_list`、`reference_graph`、`import_state`、`workflow_or_quality`、`api_response`、`meta`、`scan_meta`、`other`），最多 60 项。
- `reference_graph`：`found`、`sections`、节点数与边数、`node_sample`（≤5）、`edge_sample`（≤8）、`used_as_reference_list`、`applied=false`；仅统计节点/边并展示样例，不执行图遍历，不把引用边转成命中。
- `workflows`：识别工作流/质控类段落（`found`、`executed=false`、`sections[]` 含 `section`、`type`、`chars`、`executed=false`、`keys`、`step_count` 或 `length`、`declared_executed`）。即使输入声明某工作流已执行，报告与本工具也不声称执行过任何工作流。
- `import_state`：`present`、`scope`（有导入状态键时为 `organizer_local_incremental`，否则 `provided_exports_only`）、`sections`（键名列表）、`states[]`（≤20，含 `section`、`state_id`、`order`、`keys`、`query_count`、`record_count` 与 `stage`/`batch`/`source` 等）。导入状态只按输入提供的本地增量范围重放，不外推到远程库实时或全局覆盖。

## 9. 质量复核对照

输入中匹配工作流/质控模式的顶层段落会被收集为复核行（每段去重后最多 300 行，支持行列表或“ref_id→裁决”字典）。每行按 `ref_id`/`record_id`/`paper_id` 等键对应参考条目，按 `human_hit_status`/`adjudicated_status`/`decision`/`verdict`/`hit` 等键读取人工判定（`hit`/`miss`/`needs_review`/`excluded` 及同义中英文词），按 `agrees_with_auto`/`agrees`/`is_correct` 等键读取是否与自动判定一致；未给出时按人工判定与自动命中状态比较：人工判 `hit` 计 `agreed`，人工判 `miss` 但自动已命中计 `disagreed`，其余按 `pending_resolved`/`undecided` 处理。

`quality_review` 汇总：`found`、`sections`（仅列实际人工裁决来源；普通工作流不列入，嵌套子段以 `workflow.quality_review` 形式记录）、`adjudication_count`（= `agreed + disagreed + pending_resolved`）、`agreed`、`disagreed`、`undecided`、`pending_resolved`、`agreement_rate = round(agreed / (agreed + disagreed), 4)`（分母为 0 时为 `null`）、`adjudications`（≤60）、`disagreements`（≤30）、`unmatched_ids`（≤20）、`coverage_adjudicated`、`coverage_adjudicated_delta`。

判定规则（`human_status` 存在时）：自动 `hit` → 人工 `hit` 计 `agree`，否则 `disagree`；自动 `miss` → 人工 `miss` 计 `agree`，人工 `hit`/`excluded` 计 `disagree`，其余 `undecided`；自动 `needs_review` → 人工 `needs_review` 计 `agree`，人工给出 `hit`/`miss`/`excluded` 计 `pending_resolved`（待复核被裁决），其余 `undecided`；自动 `excluded` → 仅人工 `excluded` 计 `agree`。未给人工判定但给出 `agrees_with_auto` 类标记时按标记计 `agree`/`disagree`。`unmatched_ids` 为复核中出现但参考集不存在的 id。

裁决口径覆盖率 `coverage_adjudicated`：以自动命中集合为起点，对参考集中合格条目按人工裁决调整——人工判 `hit` 计入命中（自动为 `hit`/`miss`/`needs_review` 时），人工判 `miss`/`excluded` 移出命中；仅当存在已判定条目（`agreed + disagreed` 或 `pending_resolved` 非零）且分母非空时给出，否则为 `null`。`coverage_adjudicated_delta = round(coverage_adjudicated - coverage.coverage, 4)`。对照结果只写入报告与结果的 `quality_review`，不覆盖自动命中、`coverage` 或 `misses`；存在不一致或无法对应的 id 时在结果 `uncertainties` 中标注。

## 10. 边界与限制

- 不做在线检索、不访问网络、不读取全文 PDF；不做在线覆盖、全局新颖性、最新发表、全文可得性或撤稿实时状态声明；只分析输入中给出的参考集、查询日志、概念词表与附带材料。
- 近似匹配只基于标题字符串相似度 + 年份 + 姓氏，不做语义嵌入；跨语言标题（中英混排）仅做字符级归一化，可能落入 `needs_review`。
- 分类依赖输入中 `indexed_in`、`fields`、`date_from/date_to`、`concepts` 的真实性；缺失时宁可落到 `compound_or_unclear` 也不猜测。
- 单次分析假定参考集已冻结；重复条目按“先出现者保留”处理并单列，不会静默合并。
- 参考关系图、工作流、导入状态只做统计、回显与范围标注，不执行图算法或工作流；质量复核只做对照不改写自动判定。
- 材料扫描只读取受限扩展名与大小，不执行扫描到的内容；`--no-scan` 可完全关闭。未消费段落保留在 `result.json` 的 `preserved_input_sections`，超出预算时以占位说明替代（保留原段大小与原因）；结果总长超过 120000 字符时在候选/诊断/大段/证据/`matched_by` 之外继续精简参考、命中、查询、不确定性、遗漏明细与其余大段，并同步契约映射字段。
- 来源报错仅根据输入中的显式报错标记（错误键、`ok: false`、失败状态词、HTTP 4xx/5xx）识别，不做网络探测，也不推断未标注的限流或超时；`source_error` 查询已返回的记录仍计入匹配，但没有返回记录的报错不视为数据库“零命中”。
