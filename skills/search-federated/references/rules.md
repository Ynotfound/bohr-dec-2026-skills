# 规则（rules.md）

## 输入与来源
- 案例 JSON/JSONL（缺 case_id 用文件名 stem）；识别 sources/exports/results/records/items/payload，跳过答案类键；扫描同目录 JSON/JSONL/CSV/TSV（`--no-scan` 关闭）。
- 来源状态 ok/partial/empty 或失败（rate_limited/timeout/denied 等），错误入 sources[].error；声明但缺失的期望库记 source_not_provided；查询取 queries/query_log/query_plan，缺失记 derived_template_not_executed。

## 归一与去重
- 规范 16 字段：title/authors/year/journal/doi/pmid/pmcid/arxiv_id/abstract/type/volume/issue/pages/language/url/keywords；别名提取，NFKC 清理，修复 mojibake（encoding_anomalies_repaired）；field_states=ok/missing/unknown/invalid；无标题且无标识符入 skipped；DOI/PMID/PMCID/arXiv 标准化，年份取整或未知。
- DOI/PMID/arXiv 相等自动合并 exact，两边 DOI 不同判 distinct；模糊分 `0.62*title+0.20*authors+0.13*year+0.05*venue`，标题<0.5 或年差>2 封顶 0.35、作者无交集 0.55、ID 冲突 0.50；>=0.86 自动合并，0.62–0.86 仅入 evidence.arbitration_queue。
- 字段按 source_priority（crossref>pubmed>europepmc>openalex>semanticscholar>arxiv>scopus>其他）取值并记 provenance；冲突入 conflicts；任一来源撤稿即真（safety_any_true），默认 exclude_retracted（可配置覆盖）。

## 排序与配置
- 相关性=title(3)/keywords(2)/abstract(1) 命中率/(3*词数)；有查询词 `rank_score=0.55*relevance+0.25*agreement+0.20*completeness`，否则 0.45*agreement+0.35*completeness+0.20*has_doi；agreement=来源数/最大来源数，completeness=7 核心字段非空比。
- 决策：撤稿→exclude_retracted（×0.4，排最后）；relevance<0.08→exclude_low_relevance；否则 include；分数降序稳定排序，ID=M001..。
- status：empty/partial/completed/failed；gaps/uncertainty 列出源异常、缺口、待仲裁、可能重复、冲突裁决、模糊合并、撤稿、编码修复、启发式等类型。
- `--config` 或 case 内 config 覆盖 source_priority、dedupe/ranking 阈值权重、扫描上限；无效回退默认值。
