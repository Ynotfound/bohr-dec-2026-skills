# 输出契约与交付映射（search-coverage）

运行环境：skill 安装在 `/skills/weekly-skill`，输入 `/input/case.json` 与 `task.md`，在 `/app/work` 工作，最终结果写入 `/app/output/result.json`。`result.json` 必须保留本次输入 `output_contract` 要求的全部字段并带上原始 `case_id`。`scripts/coverage.py` 生成的 `report.json` 与 `summary.md` 是可复核的中间产物，不自动等于 `result.json`，需要按下表映射后再落盘。

## 1. 固定流程

1. 先读 `/input/case.json` 和 `task.md`，找到 `output_contract`、字段清单、案例编号与材料路径；不要假设键名，先运行 `inspect` 看实际结构：
   ```sh
   S=/skills/weekly-skill
   python3 -B "$S/scripts/coverage.py" inspect /input/case.json
   ```
2. 若 `inspect` 报告的 `ready_to_run` 为 `false`，按 `problems` 给出的候选键名把材料整理成规范结构（参考集列表、查询/补检列表、可选概念词表），写到 `/app/work/normalized_case.json`，再运行：
   ```sh
   python3 -B "$S/scripts/coverage.py" run /app/work/normalized_case.json /app/work/out
   python3 -B "$S/scripts/coverage.py" result /app/work/normalized_case.json /app/work/out /app/output/result.json
   python3 -B "$S/scripts/coverage.py" verify /app/work/normalized_case.json /app/work/out
   ```
3. `result` 子命令把 `report.json` 映射为契约化 `result.json`（含 `case_id`、`status`/`status_reasons`、`coverage`、`references`、`hits`、`misses`、`queries`、`iterations`、`supplement`、`baseline`、`evidence`、`sources`、`uncertainties`、`diagnostics`、`change_log`）；输入含 `output_contract` 时原样保留并给出 `contract_fields_status`（required/present/missing/mapped），缺失字段如实列在 `missing` 不编造；未消费输入段进 `preserved_input_sections`。首次可先写诚实的部分结果，再用完整计算更新。不要把 `report.json` 原样当成最终结果，除非任务明确允许。

## 2. 字段映射建议

| 任务/契约常见内容 | 来源（`report.json` 路径） |
| --- | --- |
| 输入标识 `case_id` | 输入原值；与 `report.case_id` 核对一致 |
| 参考集与冻结版本 | `reference_summary`（`total`、`eligible`、`excluded` 及原因、`duplicate_of`） |
| 命中判定规则 | `rules`、`coverage`（分子分母、标识/近似/待复核构成） |
| 覆盖率与遗漏率 | `coverage.coverage`、`coverage.coverage_upper_with_review`、`coverage.miss_rate` |
| 逐条命中状态 | `references[]`（`ref_id`、`hit_status`、`first_match`、`matched_by`、`needs_review_candidate`、`identifier_conflicts`） |
| 逐条遗漏与归因证据 | `misses[]`（`ref_id`、`status`、`category`、`category_label`、`evidence`）与 `miss_category_counts` |
| 补检记录与边际收益 | `iterations[]`、`supplement.rounds`、`supplement.effective_queries`、`supplement.idle_queries`、`supplement.duplicate_signatures` |
| 停止补检依据 | `supplement.recommended_stop`（`decision`、`iteration_id`、`reason`、`residual_misses`） |
| 排序/筛选依据 | `query_stats[]`（查询式、字段、时间窗、来源、命中数、新解决条目） |
| 候选文献与来源定位 | `diagnostics.extra_candidates`、各 `mapped_refs`、`excluded_record_hits` |
| 置信度/不确定性 | `coverage.needs_review`、`needs_review_candidate`、`compound_or_unclear` 证据、`diagnostics.warnings/errors` |
| 对照基线 | `baseline.naive_result_defined` 与 `baseline.verified_reference_denominator` |

若契约要求额外字段（如 `candidates`、`queries`、`uncertainties`、`status`、`change_log`），在 `result.json` 中按原字段名补齐，值从上述路径摘取；不要删除或重命名契约原有键。使用 `result` 子命令时，上表内容已自动落入 `result.json` 对应字段；`contract_fields_status.missing` 列出未覆盖的契约字段名。常见别名映射：`change_records`/`changelog` → `change_log`，`uncertainty` → `uncertainties`，`evidence_records` → `evidence`，`query_log` → `queries`，`reference_records` → `references`，`candidate_records` → `extra_candidates`。

## 3. 状态、不确定性与变更记录

- `status` 建议取值：`completed`（全部参考条目已判定且无诊断错误）、`partial`（存在 `needs_review`、`compound_or_unclear`、非法查询或缺失字段）、`failed`（输入无法解析，写出可读错误说明）。
- 不确定性至少列出：`needs_review` 条目及候选相似度、`compound_or_unclear` 条目、因材料缺失（无 `indexed_in`/年份/标题）而无法细分的归因、非法查询与告警。
- 来源定位保留原始查询编号、来源库、字段范围、时间窗与命中标识符；不要补造未在输入中出现的记录。
- 变更记录只在真实发生修订时追加（时间可用输入材料中的版本号/轮次标识，不编造系统时间）。

## 4. 最小示例（示例，非正式结果）

输入 `normalized_case.json` 含 2 条合格参考、1 条初始查询命中 1 条；运行后 `summary.md` 应显示 `命中 1 / 合格 2，覆盖率 50.00%`，`misses` 含 1 条带 `category` 与 `evidence` 的遗漏。映射到 `result.json` 的骨架（字段名以实际 `output_contract` 为准）：

```json
{
  "case_id": "EXAMPLE-001",
  "status": "partial",
  "coverage": {"eligible": 2, "matched": 1, "coverage": 0.5, "missed": 1},
  "hits": [{"ref_id": "R01", "hit_status": "matched_identifier", "query_id": "Q1"}],
  "misses": [{"ref_id": "R02", "category": "synonym_gap", "evidence": {"pairs": ["..."]}}],
  "supplement": {"recommended_stop": {"decision": "no_supplement_rounds"}},
  "uncertainties": ["R02 归因依赖输入概念词表"],
  "baseline": {"naive_coverage": 1.0, "verified_coverage": 0.5}
}
```

以上骨架数字为虚构示例，必须用实际材料重算。

## 5. 异常处置对照

| 情形 | 工具行为 | 交付时怎么写 |
| --- | --- | --- |
| 缺参考集列表 | `run`/`inspect` 退出码 2，stderr 列出候选键名 | 不写 0% 覆盖率；在 `result.json` 说明缺少参考集、列出已读到的键 |
| 查询式非法 | 记入 `diagnostics.errors` 并跳过该查询，退出码 0 | 状态标 `partial`，说明被跳过的查询与原因 |
| 参考条目缺标题/年份/DOI 非法 | 告警；缺年份/非法 DOI 在归因中记 `identifier_anomaly` | 在不确定性中列出该条目 |
| 待复核条目 | 不计入分子，单列 `needs_review` 与候选证据 | 报告时同时给 `coverage` 与 `coverage_upper_with_review` |
| 无法归类 | `compound_or_unclear` 并给最接近查询 | 如实列为需人工复核，不要硬套原因 |
| 参考集含撤稿/无全文/重复 | 排除出分母并单列原因与 `duplicate_of` | 分母只写合格条目数，并附排除清单 |
| 补检空转 | `idle` 标记、`idle_queries`、`recommended_stop=stop` | 明确写“补检未新增参考命中，残余遗漏 n 条” |
| 输入不是 UTF-8 或以 BOM 开头 | BOM 可读；非 UTF-8 报可读错误 | 状态标 `failed` 并说明编码问题 |
| 输入 `hits` 是原始 Crossref/EuropePMC 响应或分批导入对象 | 递归收集全部记录并展平，修正 `titles` 列表/`authorString`/`issued` | 在 `evidence.query_records` 保留查询式、来源、字段与返回数 |
| 输入含质量复核/人工裁决/导入状态段 | 原样保留到 `preserved_input_sections`，不静默改写自动判定 | 在 `uncertainties` 或 `change_log` 说明处理方式与依据 |

## 6. 复核

`verify` 会从输入重算整份报告并逐项断言：与落盘 `report.json` 完全一致、覆盖率算术、参考行与分母一致、遗漏集合等于未命中集合、分类在税表内、证据非空、迭代累计与最终命中一致、分类计数可对账。若输出目录存在 `result.json`，还会核对 `case_id`、覆盖率与遗漏清单同 `report.json` 一致、`status` 合法、`uncertainties` 为列表、`contract_fields_status` 覆盖全部契约字段。任何一项失败时退出码为 1，并列出失败项名称；修改输入或重新运行后再复核，不要手改报告数字。
