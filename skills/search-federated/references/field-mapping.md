# 字段映射与归一规则（field-mapping.md）

本文件说明 16 个规范字段的别名来源、`missing`/`unknown`/`invalid` 状态语义、文本/标识符归一以及去重合并规则。实现位于 `scripts/fs_core.py` 的归一化层（`normalize_record`、`parse_authors`、`clean_text`、`norm_*`）与合并层（`pair_score`、`_G`）。

## 规范字段与常见别名

输出 `records[].fields` 固定包含 16 个键（缺失为 `missing` 状态，值可为 `null`/空）：

| 规范字段 | 常见输入别名（含嵌套/扩展） | 归一与说明 |
| --- | --- | --- |
| `title` | `title`、`article-title`、`article_title`、`articletitle`、`primary_title`、`dc:title`、`prism:title`、Crossref `title` 列表、PubMed `title` | 去 JATS/HTML 标签、反转义 HTML 实体、清理 NBSP/ZWSP；列表取首个非空；限长 300 字符 |
| `authors` | `author`、`authors`、`authorString`、`authorList`、`authors_list`、`author_list`、`authorships[].author.display_name`、`creator`、`dc:creator`、`dc:contributor`、`collectiveName` | 输出为展示名列表（≤30 个，每项≤80 字符）；内部另用 `parse_authors` 解析 `family`/`given` 计算作者匹配；支持 `"Family G"`、`"G Family"`、`"Family, G."`、分号/逗号分隔及 `"Van Der Berg J"` 等写法 |
| `year` | `year`、`pubYear`、`publication_year`、`pubdate`、`issued.date-parts`、`date`、`published`、`prism:coverDate`、`prism:publicationDate`、`dc:date` | 取前 4 位合法年份；无法解析时状态为 `unknown`/`invalid`（见下） |
| `journal` | `journal`、`journaltitle`、`journalTitle`、`container-title`、`container_title`、`publication_title`、`publicationname`、`publication_name`、`series_title`、`venue`、`journal_title`、`source_title`、`primary_location.source.display_name`、`host_venue`、`prism:publicationName`、`dc:source` | 列表/嵌套字典取名称字符串；限长 200 字符 |
| `doi` | `doi`、`DOI`、`doi_url`、`dc:doi`、`prism:doi`、`prism_doi` | `norm_doi`：从文本/URL/`doi:` 前缀或 `10.xxxx/...` 子串提取 DOI 并小写化；格式非法标记 `invalid`，不以非法值去重 |
| `pmid` | `pmid`、`pubmed_id`、`medline_id`、`pubmedid`、`pmid_url`、`prism:pmid`、PubMed ESummary `uid`、`articleids` 中 `idtype=pubmed`、`externalIds.PubMed` | `norm_pmid`：去 `PMID:`，从 PubMed URL/`PMID:`/`medline:`/`?term=` 提取数字串 |
| `pmcid` | `pmcid`、`pmc_id`、`pmc`、`pmc_url`、EuropePMC `id=PMCxxxx`、`articleids` 中 `idtype=pmc`、`externalIds.PMC` | `norm_pmcid` 统一为 `PMC`+数字（大写）；EuropePMC `id` 为 `PMCxxxx` 时补充 |
| `arxiv_id` | `arxiv_id`、`arxiv`、`arxivId`、`id`（arXiv 来源） | `norm_arxiv` 去 `arXiv:` 与版本号；DOI `10.48550/arxiv.*` 回退提取 |
| `abstract` | `abstract`、`abstractText`、`abstract_content`、`dc:description`、`prism:description`、OpenAlex `abstract_inverted_index` | 去 JATS/HTML 标签并反转义；OpenAlex 倒排索引按词位置重建；限长 600 字符 |
| `type` | `type`、`pubtype`、`pubTypeList.pubType`、`publication_type`、`genre`、`article_type`、`dc:type`、`prism:type` | 列表取首个；常见值保留原语义（如 `journal-article`、`article`、`Journal Article`） |
| `volume` | `volume`、`vol`、`journal_volume`、`prism:volume` | 字符串清理；缺失为 `missing` |
| `issue` | `issue`、`number`、`journal_issue`、`no`、`prism:issue` | 同上 |
| `pages` | `pages`、`page`、`page_range`、`pagination`、`pageinfo`、`first_page`、`fpage`、`start_page`、`end_page`、`prism:pageRange`（`prism_pagerange`）、`prism:startingPage`、`prism:endingPage`、`article_number`、`article-number` | 保留页码或文章号字符串 |
| `language` | `language`、`lang`、`dc:language`、`prism:language` | 字符串清理 |
| `url` | `url`、`URL`、`href`、`link`、`links`、`landing_page`、`html_url`、`fulltext_url`、`doi_link`、`urls`、`fullTextUrlList.fullTextUrl`、`fulltexturl`、`prism:url` | 取首个非空 URL（≤300 字符） |
| `keywords` | `keywords`、`keyword`、`keywordList.keyword`、`meshHeadingList.meshHeading.descriptorName`、`subject`、`subjects`、`dc:subject` | 拆分为列表、去重保序（≤20 个，每项≤80 字符） |

记录归一前先扁平化外层包装字典（`metadata`/`bib`/`bibliographic`/`record`/`work`/`paper`/`item`/`document`/`attributes` 等，内层已知字段优先补充）；键名归一会把 `:`/`.`/`-` 等分隔符转下划线并小写（如 `prism:pageRange`→`prism_pagerange`、`dc:creator`→`dc_creator`），并支持出版商 `prism:*`/`dc:*` 别名；字典映射记录在自身无 id 类字段时注入 `doc_id`；非来源嵌套状态区段不参与记录归一。字段提取统一走别名查找（`fv`）与未映射记录（`raw_field_names`）：输出 `provenance[field].raw_field` 记录实际命中的原始字段名；嵌套来源记为 `nested`，并在 `sources[].fields_seen` / `fields_missing_core` 给出该来源实际提供/缺少的核心字段。

## 状态语义（`field_states`）

`records[].field_states` 只列**非 `ok`** 字段分组，未列出的字段即 `ok`（存在且通过校验）：

- `ok`：字段存在且有效（合并后任一来源提供有效值）。
- `missing`：所有成员来源都未提供该字段（合并后为空）。
- `unknown`：字段存在但无法可靠解析/识别（例如年份是 `"in press"`、`"unknown"`、非数字文本；`field_states` 中保留 `unknown` 分组）。`unknown` 仍保留原始语义在冲突/溯源中，不编造值；若同一字段另有来源给出 `ok` 值，按来源优先级取值，原未知候选进入冲突记录。
- `invalid`：字段存在但格式校验失败（例如 DOI 不符合 `10.xxxx/...`、标识符格式非法）；无效值不参与精确去重，并保留在字段状态/冲突证据中。

`coverage.field_fill` 对每个规范字段统计 `present`/`missing`/`unknown`/`invalid`/`total`（`total = merged_records`，`present + missing = total`）。同一合并在后的字段状态由各来源状态按优先级归并：有 `ok` 取 `ok`；否则存在 `unknown`/`invalid` 时保留对应状态为 `unknown`/`invalid`；全部缺失为 `missing`。

## 文本与编码归一

- 所有文本：Unicode NFKC 归一、空白压缩、去 NBSP（`\u00a0`）与零宽空格（`\u200b`），去 JATS/HTML 标签（如 `<jats:p>`、`<italic>`、`<h3>`）并反转义 HTML 实体（`&amp;`、`&#160;` 等）。
- 标记清理检测：原始标题/摘要含标签特征时记录 `merge.anomalies += ["markup_stripped"]`，并在 `uncertainty` 输出 `markup_cleaned`（附合并记录 ID），不隐去清理事实。
- mojibake 修复：标题/摘要疑为编码错乱（如 `SchrÃ¶dinger`）时修复并记录 `merge.anomalies += ["mojibake_repaired"]`，`uncertainty.encoding_anomalies_repaired` 列出受影响记录。
- 作者：`parse_authors` 支持字典（`family`/`last_name`/`surname`、`given`/`first_name`、`display_name`/`name`/`full_name`/`literal`/`collectiveName`、`author` 递归）、字符串（`;` 或逗号分隔）与列表；对 `"Van Der Berg J"` 等“姓氏多词+首字母”形式保留 family 供相似度使用。输出 `fields.authors` 为展示名列表；`merge.anomalies` 不含解析细节。

## 标识符与去重

- 身份字段（`method.identity_fields`）：`doi`、`pmid`、`pmcid`、`arxiv_id`，按 doi→pmid→pmcid→arxiv_id 顺序匹配。任一身份字段两侧相等且通过格式校验即判 `exact`（得分 1.0，`reasons` 例如 `doi_exact`、`pmid_exact`、`pmcid_exact`、`arxiv_id_exact`）；同时把其他身份字段冲突追加到该链接的 `reasons` 列表（多原因时链接附 `reasons`，如 `pmid_exact` + `doi_conflict`；`via` 取首个原因，pair_score 内部 `components` 记录 `doi_a`/`doi_b`），合并后的字段冲突仍保留各来源候选值。
- DOI 冲突：仅当无任何身份字段精确匹配、且两侧都有合法 DOI 且不同 → `class = distinct`（绝不合并）；若同时存在其他身份字段精确匹配（如共享 PMID），按精确匹配合并并标注 `doi_conflict`。
- 其他身份字段冲突（如 PMID 不同且无其他精确匹配）会作为模糊匹配的门控，得分封顶 0.50。
- 模糊分：`score = 0.62*title + 0.20*authors + 0.13*year + 0.05*venue`（标题相似度用规范化 token 比例；作者用姓氏/姓名集合 Jaccard；年份按差值衰减；期刊/来源按 token 重合）。
- 门控：标题相似度 `<0.5` → 封顶 0.35；年份差 `>2` → 封顶 0.35；作者 Jaccard `<0.2` → 封顶 0.55；非 DOI 身份冲突 → 封顶 0.50。
- 阈值：`>=0.86` 自动合并；`0.62–0.86` 为 `review` 带，不合并，进入 `evidence.arbitration_queue`（保留左右证据、分数、组件、原因与建议动作，输出最多 24 条及 `arbitration_queue_total`）。
- 合并链：`merge.links` 记录组成合并簇的原始记录链接（`from`/`to` 为 `raw_id`，锚定较早成员并优先精确链接，附 `via` 原因与 `score`）；`evidence.dedupe_links_total` 为链接总数。合并置信度 `confidence` 为 `exact`/`high`/`fuzzy` 等。

## 合并、来源优先级与冲突

- `source_priority` 默认：`crossref > pubmed > europepmc > openalex > semanticscholar > arxiv > scopus > wos > ieee > springer > elsevier > other`（可在 `assets/config.json` 或案例 `config` 覆盖）。
- 逐字段取最高优先级来源的非空值，`provenance[field] = {source, raw_id, raw_field, also_sources?}`；`also_sources` 列出其他提供同字段的来源。
- 来源间取值不同：保留在 `conflicts[]`（`field`、`chosen_source`、`values[{source,value}]`、`resolution`）；`chosen` 仅在决策值与 `records[].fields[field]` 不同（如撤稿安全覆盖）时保留；证据摘要进入 `evidence.conflicts[]`。
- 撤稿（any-true safety）：显式撤稿标记、撤稿更新/评论列表等 → `merge.retracted=true`；`merge.retraction_signal` 记录来源信号；任一来源撤稿即置真，记录保留并按配置决定 `exclude_retracted`。
- 缺失语义：某字段在所有来源缺失为 `missing`；部分来源 `unknown`/`invalid` 在冲突和状态中可追溯；合并不会凭空补全缺失字段。

## 排序（摘要）

- 相关性：查询词在 `title`（权重 3）、`keywords`（2）、`abstract`（1）的命中率，分母 `3 * 查询词数`。
- 有查询词时 `rank_score = 0.55*relevance + 0.25*agreement + 0.20*completeness`；无查询词时为 `0.45*agreement + 0.35*completeness + 0.20*has_doi`。
- `agreement = 合并来源数 / 最大来源数`；`completeness = 7 个核心字段（title/authors/year/journal/doi/abstract/type）非空比例`。
- 决策：撤稿默认 `exclude_retracted`（保留记录、分数 ×0.4、排最后）；有查询词且 `relevance < 0.08` → `exclude_low_relevance`；否则 `include`。`flags` 标注 `retracted`、`markup_stripped`、`mojibake_repaired`、`has_conflicts`、`single_source`、`fuzzy_merge`/`fuzzy_merge_high`、`reference_graph_linked` 等。

## 元数据完整度 appraisal（v1.3）

`quality_appraisals` 是独立于 `quality_checks` 的顶层对象：按固定权重 identifier 0.25、title 0.15、abstract 0.15、year 0.10、venue 0.10、multi_source 0.10、no_conflict 0.10、not_retracted 0.05，对前 60 条合并记录（按输出顺序）离线计算 0–1 分：identifier 需有 doi/pmid/pmcid/arxiv_id 任一；title 非空且≥4 字符；abstract ≥20 字符；year 为 1800–2100 整数；venue 为 journal 非空；multi_source 为合并来源数≥2；no_conflict 为除 retracted 外无冲突；not_retracted 为未撤稿。标签阈值 high≥0.75、medium≥0.50、low<0.50；`records[]` 记 `{merged_id, rank, score, label, missing}`。`note` 明确这是元数据完整度评分而非同行评审；输入质量键仅列入 `input_quality_keys` 提示。它不改变去重、合并、排序或决策结果。

## 限制

字段别名与结构识别是确定性启发式；遇到未列出的自定义字段会记入未映射/缺失而不猜测；年份、作者、期刊等归一仅用于比较与展示，不保证等同官方元数据；冲突裁决遵循来源优先级且保留全部候选证据；`quality_appraisals` 仅是离线元数据完整度启发式，不是同行评审或领域质量评价，输入中的质量评审键只作提示、不冒充评审结论。
