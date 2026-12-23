---
name: search-federated
description: "多数据库联合检索：把多个学术数据库导出的记录归一化、跨库去重、按来源优先级合并并逐字段保留来源与冲突，输出带覆盖缺口与不确定性的结果 JSON；用于科研文献多源检索、字段冲突处理与溯源复核。"
---

# Search Federated · 多数据库联合检索

合并多个学术数据库的离线导出，输出不重复、逐字段溯源、带缺口与不确定性的结果集。纯 Python 3 标准库，离线、确定性；不联网、不编造文献。输出自带确定性体积预算（默认上限 120000 字节，超限按固定顺序裁剪并记入 `output_budget`）。

## 唯一主命令（推荐）
```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/fedsearch.py" run /input/case.json --out /app/output
python3 -B "$S/scripts/fedsearch.py" verify /input/case.json /app/output/result.json
```
省略参数自动使用 `/input/case.json` 与 `/app/output`（无 `/app/output` 时用 `out/`）：
```sh
python3 -B "$S/scripts/fedsearch.py" run
python3 -B "$S/scripts/fedsearch.py" verify
```
`inspect` 可选，最多运行一次看摘要；`--no-scan` 关扫描，`--config` 覆盖配置。`run` 写紧凑 `result.json`（坏输入写 `status=failed`，返回 2）；`verify` 默认重算（失败返回 1），`--skip-recompute` 只查内部；`compare`/`demo` 只输出小摘要。

## 节省评测预算（重要）
- 不要用 cat/head/Read 整读 `/input/case.json` 或 `/app/output/result.json`：输入可能是真实多库大响应，输出是压缩 JSON，整读会浪费上下文与评测预算；需要细节时用 Python 只取单个键并截断。
- 主流程只需一次 `run` + 一次 `verify`；`inspect` 最多一次；不要重复运行同一命令。
- 所有命令 stdout 均为 1–2KB 紧凑摘要：`run` 打印 status/summary/unmapped/truncated；`verify` 只报 ok/mode/errors。
- `run` 返回 summary 数字齐全即可直接 `verify`；失败来源、缺口与不确定性如实转述。
- 最终答复只汇报：case_id、status、summary 关键计数、gaps/uncertainty 类型、verify 是否 ok、result.json 路径、是否 truncated；不要粘贴整个 JSON，控制在 20 行以内。

## 处理流程
1. 来源发现：识别结果块与状态，保留失败/空结果；缺失期望库记 `source_not_provided`；扫描同目录 JSON/JSONL/CSV/TSV 附件（上限 24 文件、单文件 500KB）；跳过参考答案类键与嵌套引用/参考文献列表（reference/citation），避免把引用条目误当检索记录。
2. 字段归一：归一到 16 个规范字段（title/authors/year/journal/doi/pmid/pmcid/arxiv_id/abstract/type/volume/issue/pages/language/url/keywords）；区分 `missing`/`unknown`/`invalid`；修复 mojibake；无标题且无标识符进 `skipped`。
3. 去重：DOI/PMID/arXiv 相等自动合并（`exact`），两边 DOI 不同判 `distinct`；模糊分 `0.62*title+0.20*authors+0.13*year+0.05*venue`，`>=0.86` 自动合并，`0.62–0.86` 只进 `evidence.arbitration_queue`。
4. 合并：按 `source_priority` 逐字段取值并记 `provenance`（source/raw_id/raw_field，其余来源放 also_sources）；冲突留精简候选值；任一来源撤稿即置真。
5. 排序：相关性=查询词在 title(3)/keywords(2)/abstract(1) 的命中率；`rank_score=0.55*relevance+0.25*agreement+0.20*completeness`；低相关标 `exclude_low_relevance`，撤稿默认 `exclude_retracted`（记录保留）。

## 输出与限制
`result.json` 为确定性紧凑 JSON（顶层键各占一行，列表元素每项一行，嵌套值单行）。顶层含 case_id/status/status_detail/summary/research_question/queries/sources/coverage/records/candidates/evidence/gaps/uncertainty/limitations/retracted_records/input_scan/method/contract_check/change_records/output_budget 及契约映射字段（未知标 `not_directly_mapped`）。体积控制：abstract≤600 字符、title≤300、冲突值≤160（超出附 ` [truncated]` 与 `content_truncated` 标记）；queries≤60、仲裁队列≤24、跳过明细≤5；超 120000 字节时按固定顺序收缩（长文本→细节→尾部低名次记录），summary 总量保持真实，裁剪记入 `output_budget.steps` 与 uncertainty。`verify` 核对对账/ID/名次/成员/溯源，全量模式重算摘要/记录/状态/契约。详见 `references/rules.md`、`references/contract.md`。限制：仅处理已有记录；相关性与模糊匹配为启发式；冲突按优先级裁决。
