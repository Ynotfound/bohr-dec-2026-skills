---
name: search-federated
description: "多数据库联合检索：把多个学术数据库导出的记录归一化、跨库去重、按来源优先级合并并逐字段保留来源与冲突，输出带覆盖缺口与不确定性的结果 JSON；用于科研文献多源检索、字段冲突处理与溯源复核。"
---

# Search Federated · 多数据库联合检索

合并多个学术数据库的离线导出，输出不重复、逐字段溯源、带缺口与不确定性的结果集。纯 Python 3 标准库，离线、确定性；不联网、不编造文献。

## 快速开始
```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/fedsearch.py" inspect /input/case.json
python3 -B "$S/scripts/fedsearch.py" run /input/case.json --out /app/output
python3 -B "$S/scripts/fedsearch.py" verify /input/case.json /app/output/result.json
```
输入为 JSON/JSONL 案例（可附同目录 JSON/JSONL/CSV/TSV）；`--no-scan` 关扫描，`--config` 覆盖配置。`run` 写 `result.json`（坏输入写 `status=failed`，返回 2）；`verify` 默认重算（失败返回 1），`--skip-recompute` 只查内部；`compare`/`demo` 输出对照与虚构演示。

## 处理流程
1. 来源发现：识别结果块与状态，保留失败/空结果；缺失期望库记 `source_not_provided`；扫描附件。
2. 字段归一：归一到 16 个规范字段（title/authors/year/journal/doi/pmid/pmcid/arxiv_id/abstract/type/volume/issue/pages/language/url/keywords）；区分 `missing`/`unknown`/`invalid`；修复 mojibake；无标题且无标识符进 `skipped`。
3. 去重：DOI/PMID/arXiv 相等自动合并（`exact`），DOI 冲突判 distinct；模糊分 `0.62*title+0.20*authors+0.13*year+0.05*venue`，`>=0.86` 自动合并，`0.62–0.86` 只进 `evidence.arbitration_queue`。
4. 合并：按 `source_priority` 逐字段取值并记 `provenance`；冲突留候选值；任一来源撤稿即置真。
5. 排序：相关性=查询词在 title(3)/keywords(2)/abstract(1) 的命中率；`rank_score=0.55*relevance+0.25*agreement+0.20*completeness`；低相关标 `exclude_low_relevance`，撤稿默认 `exclude_retracted`（记录保留）。

## 输出与限制
顶层含 case_id/status/status_detail/summary/research_question/queries/sources/coverage/records/candidates/evidence/gaps/uncertainty/limitations/retracted_records/input_scan/method/contract_check/change_records 及契约映射字段（未知标 `not_directly_mapped`）。`verify` 核对对账/ID/名次/成员/溯源，全量模式重算摘要/指纹/状态/契约。详见 `references/rules.md`、`references/contract.md`。限制：仅处理已有记录；相关性与模糊匹配为启发式；冲突按优先级裁决。
