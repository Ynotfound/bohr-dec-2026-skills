# 规则与字段映射（search-federated）

本文件是 `scripts/fs_core.py` 的规则说明。所有默认值都可在 `assets/config.json` 或 `--config` 覆盖；行为完全确定性，不依赖网络。

## 1. 来源发现

脚本不要求固定 schema，按以下规则从 `case.json`（及同目录附件）中找记录：

- 递归遍历 dict/list；跳过键名含 `expected / answer / ground_truth / gold / rubric / whiteboard / example / contract / scoring` 的子树（这些通常是对照或评分材料，不是检索结果）。
- 一个 list 若至少 40% 的元素（且至少 1 个）具有 ≥2 个书目字段（标题、作者、DOI、PMID、年份、期刊、摘要等），即视为记录列表。
- 来源名取最近一层的 `database / source / db / provider / index / source_name / database_name / platform` 字符串，或外层 key，或附件文件名；统一映射到规范名：
  `crossref`、`pubmed`、`europepmc`、`openalex`、`semanticscholar`、`arxiv`、`scopus`、`wos`、`ieee`、`springer`、`elsevier`、`doaj`；未知名字保留原样（小写下划线）。
- 若记录本身带 `database/db/provider/source_name`（或值为已知库名的 `source`），按记录分组；PubMed summary 的 `source` 是期刊名，不会被当作库名（除非与已知库名匹配）。
- 同一规范名的多个块合并；块内 `status/state/http_status`、`error/errors/error_message/...`、`query/query_string/q/...`、`url`、`reported_total` 会被记录。
- 块内记录列表为空且块有来源名/状态/错误/查询时，也保留该来源（状态 `empty` 或 `failed`），在 `gaps` 中说明。
- 附件扫描：`run` 默认扫描 `case.json` 所在目录（最多 3 层、40 个文件、单文件 ≤2MB）中的 `.json/.jsonl/.csv/.tsv`，跳过 `case.json`、`task.md`、`result.json`、隐藏路径和含 `output` 的目录。CSV/TSV 需表头至少 2 列命中字段别名才按记录读取。每个附件在 `input_scan.attached_files` 中列出解析状态与识别到的记录数。
- 非记录材料（参考文献图边、叙事说明、增量导入说明文本）不会被转成文献记录，只在 `input_scan` 中列出。

## 2. 字段别名与归一

| 规范字段 | 识别的别名（大小写/连字符/空格归一后） | 说明 |
|-|-|-|
| title | title, article_title, paper_title, document_title, display_name, primary_title, headline | 列表取首个非空；缺失但有任何标识符仍保留 |
| authors | authors, author, author_list, authorships, creators, byline, contributors, authorString, author_string | 支持字符串、`姓 名`、`姓, 名`、Crossref `{family,given}`、OpenAlex `authorships[].author.display_name` |
| year | year, pub_year, publication_year, published_year, issued, publication_date, pubdate, pub_date, published_print, published_online, date | Crossref `date-parts`、字符串中提取 4 位年份；范围 1500–2100 |
| journal | journal, venue, container_title, journal_title, source_title, publication_title, publication, periodical, journal_name, journaltitle, fulljournalname | 支持 `primary_location.source`、`journalInfo.journal`、PubMed `source`（非库名时） |
| doi | doi, digital_object_identifier, doi_url, ids/externalIds/articleids 中 idtype=doi | 去 `https://doi.org/`、`doi:` 前缀，转小写；须匹配 `^10\.\d{4,9}/\S+$` |
| pmid | pmid, pubmed_id, medline_id, pubmedid, articleids 中 idtype=pubmed | 1–9 位数字 |
| pmcid | pmcid, pmc_id, pmc | `PMC` + 数字 |
| arxiv_id | arxiv_id, arxiv, arxivid, externalIds.ArXiv；`10.48550/arXiv.*` 的 DOI 自动派生 | 去 `arXiv:` 前缀和 `vN` 版本后缀 |
| abstract | abstract, abstract_text, abstractText, summary, description | 空白折叠 |
| type | type, publication_type, doc_type, work_type, genre, document_type, article_type | |
| volume/issue/pages | volume/vol/journal_volume, issue/number/journal_issue/no, pages/page/page_range/pagination/pageInfo/first_page/fpage | |
| language/url/keywords | language/lang, url/link/landing_page/html_url/fulltext_url, keywords/keyword/subjects/concepts/mesh_terms/topics | keywords 支持列表或 `;`/`,` 分隔字符串 |
| retracted | is_retracted, retracted, retraction, is_retraction | 布尔/文本显式标记，或 type 含 retract、标题以 `Retracted` 开头（推断，标记信号） |

文本处理：NFKC 归一；非断行空格/零宽空格清除；疑似 mojibake（含 `Ã Â â€ Ð Ñ` 且可按 latin-1/cp1252→utf-8 还原）自动修复并记 `anomalies: [mojibake_repaired]`，原始字面量保留在 `raw_members.raw_snapshot`。

作者归一：显示名 `Given Family`；`Smith J` 视为姓 Smith、名 J；`Smith, John` 视为一位作者；`;` 分隔多作者；`,` 分隔仅在每段形如 `姓 首字母` 时按多作者处理。匹配时只用姓（fold 后）集合。

缺失/未知/非法：
- `missing`：来源中不存在或为空；
- `unknown`：存在但无法解析（如年份 `n.d.`、越界年份）；
- `invalid`：DOI 存在但不符合格式（不参与 DOI 精确匹配，保留原值在 raw_snapshot）。

## 3. 去重（见 `fs_core.pair_score`）

1. 先查精确标识符：doi / pmid / arxiv_id 任一相等 → `score=1.0, class=exact` 合并。
2. 双方 DOI 都存在且不同 → `score=0, class=distinct`，**不合并**（视为不同作品）；PMID 或 arXiv 冲突只封顶 0.5（低于 `review` 阈值），不自动合并。
3. 模糊比对（两侧都要有标题）：
   - 标题相似度 `title_sim = 0.6*SequenceMatcher + 0.4*词集合 Jaccard`（fold 后，去掉开头的 retracted/erratum/corrigendum/withdrawn 等词）；
   - 作者相似度 = 姓氏集合 Jaccard；年份相似度：同 1.0、差 1 年 0.5、否则 0；期刊相似度 = fold 后 SequenceMatcher；
   - 可用分量按权重 `0.62 / 0.20 / 0.13 / 0.05` 归一加权；
   - 硬门限：标题相似度 <0.5 或年份差 >2 → 封顶 0.35；双方都有作者且姓氏 Jaccard <0.2 → 封顶 0.55；
   - `score >= auto_merge(0.86)` → 自动合并（`confidence` 为 `exact`/`high`/`fuzzy`）；`review(0.62) <= score < auto_merge` → **不合并**，进入 `evidence.arbitration_queue` 留给人工仲裁。
4. 聚类用并查集（传递闭包）。≤140 条记录时全对比较；更大规模按 DOI/PMID/arXiv/首作者姓+年/标题前 3 词分块。
5. 每条原始记录只属于一个合并组；`total_parsed = total_merged + duplicate_records_removed`。

## 4. 合并与冲突消解

- `source_priority` 默认：crossref > pubmed > europepmc > openalex > semanticscholar > arxiv > scopus > wos > ieee > springer > elsevier > 其他（按字母序）。
- 每个字段取优先级最高的来源中非空的值；同优先级多来源时取 `len(str(value))` 更长者，再按 `raw_id` 排序，保证稳定。
- 所有非空字段都写 `provenance[field] = {source, raw_id, raw_field, method, also_sources}`。
- 同一字段在组内出现多个（fold 后）不同值 → 写入 `conflicts`（含全部候选值与来源），`resolution=priority_order`；不按多数或平均值裁决。
- `retracted`：任一来源为真即真（`resolution=safety_any_true`）；真假并存时记冲突。
- `field_states`：合并后字段为空时区分 `missing` / `unknown` / `invalid`。

## 5. 相关性、筛选与排序

- 查询文本来自 `case.research_question / question / query / topic / objective / task_description / task / title / goal`（或 `research.*`），缺失时回退到 `queries/query_log/...` 或来源块内记录到的 query。
- 分词：fold 后英文词 ≥2 字符去停用词；CJK 连续文本生成二元组；去重保序。
- 相关性 = 每个查询词命中 title(3) / keywords(2) / abstract(1) 的最大权重之和 ÷ `3*查询词数`，截断到 1.0；无查询词时为 null。
- 完整度 = `title, authors, year, journal, doi, abstract, type` 中非空字段比例。
- 一致性 = 组内来源数 ÷ 所有合并记录的最大来源数。
- 综合分：有查询词 `0.55*相关性 + 0.25*一致性 + 0.20*完整度`；无查询词 `0.45*一致性 + 0.35*完整度 + 0.20*(有DOI)`。
- 决定：撤回 → `exclude_retracted`（综合分 ×0.4，排最后，仍保留在 `records`）；相关性 < `min_relevance(0.08)` → `exclude_low_relevance`；否则 `include`。
- 排序键：`(是否撤回, -综合分, folded_title, doi, member_raw_ids)`，确定性；`merged_id = M001..`，`rank = 1..N`。

## 6. 覆盖与缺口

- 每来源：`raw_count / parsed_count / skipped_count / merged_contribution / field_presence / fields_never_present / queries_in_block / status / error`。
- 全局：`field_fill`（每个规范字段的 present/missing/ratio）、`systematic_missing_fields`（所有合并记录都没有的质量字段）、`single_source_records`（只在单库出现的合并记录 id）。
- `gaps` 类型：`source_failed`、`source_partial`、`source_empty`、`source_not_available`、`source_not_provided`（case 声明了 expected databases 但没有对应块）、`records_skipped`、`systematic_missing_fields`、`low_field_coverage`、`single_source_records`、`arbitration_pending`、`query_failed`。
- 状态：`completed`（所有提供来源解析正常、无跳过、无待仲裁）；`partial`（有 failed/partial 来源、跳过记录或待仲裁，但结果可用）；`empty`（无可用记录）；`failed`（case 无法读取）。

## 7. 失败降级与特殊标记

- 来源状态/错误含 `error, fail, rate, limit, timeout, denied, unauthorized, forbidden, 429, 500, 503, permission, quota, expired, unavailable` 等词：有记录则该来源 `partial`，无记录则 `failed`。
- 无标题且无任何标识符的记录不合并，记入 `skipped`（含原因与 raw_id）。
- 记录级 `flags`：`retracted`、`mojibake_repaired`、`has_conflicts`、`single_source`、`fuzzy_merge`、`fuzzy_merge_high`。
