---
name: experiment-anomalies
description: 实验结果解读与异常排查技能（experiment-anomalies）。当用户给出实验读数、仪器导出表（CSV/TSV/XLSX/JSON）、重复测量、对照与处理分组、曲线或计算实验输出，并要求判断趋势、定位异常点、排查可能原因、给出复核步骤、实验方案或下一轮实验建议时触发。技能离线运行、只用 Python 标准库、确定性可复现：先做数据质量与单位口径筛查（缺测、哨兵值、饱和、单位换算），再做 Theil-Sen + Mann-Kendall 趋势、两段稳健直线拐点检验、去趋势残差 modified z 与留一局部偏离的异常判定，按批次/通道/样本/组别/时间点聚类归因，输出五段内容（结果趋势、异常点、可能原因、复核步骤、后续实验建议）以及实验方案、依据与风险、确认项，并保留 case_id、诚实状态、来源引用、不确定性与变更记录。English keywords: experimental results interpretation, anomaly investigation, root cause triage, trend test, change point, saturation, data quality, review steps, follow-up experiments, offline deterministic, stdlib only.
---

# 实验结果解读与异常排查（experiment-anomalies）

把“一堆实验读数/工作表/曲线”变成可提交、可复核的解读结论：趋势、异常点、可能原因、复核步骤、后续实验建议，外加实验方案、依据与风险、确认项。

## 何时使用（触发条件）

出现以下任一诉求时使用本技能：

- 解读实验曲线/读数表：趋势方向、变化幅度、平台期、拐点。
- 排查异常点：离群读数、重复不一致、某批次/通道/样本/组别整体偏移、疑似饱和或录入错误。
- 给出“可能原因”时必须同时给出支持证据、反对证据、混杂风险与可执行的复核步骤。
- 需要下一轮实验建议或完整实验方案（假设、变量、对照、步骤、参数、资源、判读标准）。
- 材料包含对照/处理分组、重复测量、单位混用、缺测或哨兵值（如 -999）。
- 数据是计算实验结果（如多划分、多估计器的配对比较）或仪器导出的多工作表工作簿。

## 核心原则（先读再算）

1. **不造数据**：不编造湿实验测量、不编造原因结论、不编造重复数；没有的对照就说没有。
2. **伪迹优先**：饱和段、缺测、哨兵值、未知单位、重复 x 先标记并排除出异常候选，不拿去排名原因。
3. **相关不等于因果**：`cause_candidates` 全部是 `hypothesis_ranked_by_evidence`，带 `requires_expert_confirmation: true`。
4. **诚实状态**：`status` 只取 `complete` / `partial` / `insufficient_data`，并在 `status_reasons` 写明理由。
5. **可追溯**：每条异常、原因、复核步骤都带 `文件#行` 引用；`verify` 会回到原始文件重读行核对。
6. **歧义保留**：单位不明、阈值未校准、方法/口径歧义写入 `uncertainties` 与 `confirmation_items`，不悄悄替用户决定。

## 工作流程

```bash
S=/skills/weekly-skill
```

1. **读题与材料**：先看 `/input/task.md`（要求、输出契约、评分点）与 `/input/case.json`；列出 `/input` 下所有数据文件与工作表名，确认 `case_id` 与 `output_contract` 字段。
2. **探查表格**（可选但推荐）：
   ```bash
   python3 -B $S/scripts/anomaly_audit.py inspect /input/data.csv /input/workbook.xlsx
   ```
   看列角色（time/sample/batch/channel/group/replicate）、指标列、单位换算与数值占比。
3. **准备 case.json**（若已有则沿用，不改 `case_id`）：写入 `/app/work/case.json`，字段：`case_id`、`inputs`（相对 case 文件或绝对路径）、`options`（可选阈值覆盖）、`output_contract`（把题面要求的输出字段名原样列出）。
4. **运行主分析**：
   ```bash
   python3 -B $S/scripts/anomaly_audit.py run /app/work/case.json /app/output
   ```
   产出 `/app/output/result.json` 与 `/app/output/report.md`（中文报告，按九节组织）。脚本只读输入、只写输出目录，可重复运行（字节级一致）。
5. **校验**：
   ```bash
   python3 -B $S/scripts/anomaly_audit.py verify /app/output/result.json /app/work/case.json
   ```
   `ok=true` 才提交；若 `ok=false`，按 `errors` 修输入或阈值后重跑 `run`，**不要手改 result.json**。
6. **（可选）朴素对照**：`python3 -B $S/scripts/anomaly_audit.py baseline /app/work/case.json /app/work/naive` 生成“全局均值±2SD”朴素基线用于对比，不进入正式结果。
7. **组织最终回答**：按下方“输出契约”的九块内容引用 `result.json` 的字段，保留 `case_id`、状态、来源引用与不确定性。

## 输出契约（五段 + 三块都在 result.json 里）

| 要求 | result.json 字段 | 说明 |
| --- | --- | --- |
| 结果趋势 | `trends`、`group_summaries` | 每条序列方向/斜率/MK p/拐点/平台期；短序列汇总为组内重复的中位数/MAD |
| 异常点 | `anomalies`、`clusters`、`shared_timepoints`、`data_quality` | 每条异常带 `文件#行`、方法（modified z / local deviation / control_shift）、严重度、归因标签；质量项单列且不计入异常 |
| 可能原因 | `cause_candidates` | R01–R12 规则候选，按 `evidence_strength` 降序，含 `support`/`against`/`confound_risk`/`what_would_confirm` |
| 复核步骤 | `review_steps` | 每条候选对应 RV-xx：`targets`（文件/行/行引用/字段）、`instruction`、`pass_criterion`、`fail_action`、预计分钟数与负责人角色 |
| 后续实验建议 | `next_experiments` | NX-xx：优先级、改动、理由、关联原因、证据缺口、资源需求 |
| 实验方案 | `experiment_plan` | 假设 H1–H3、变量、对照、步骤、参数、资源、判读标准 |
| 依据与风险 | `basis_and_risks` | 数据/方法依据、风险与缓解、异常处理说明表 |
| 确认项 | `confirmation_items` | CF-xx：需要人/领域专家确认的事项与原因 |
| 兼有字段 | `case_id`、`status`、`status_reasons`、`summary`、`data_inventory`、`column_mapping`、`unit_normalization`、`uncertainties`、`limitations`、`change_log`、`output_contract` | `output_contract` 是契约回显：把 case.json 里声明的字段名（含别名，如 possible_causes）镜像到顶层并记录 fulfilled/missing |

## 支持的数据布局

- **CSV/TSV/分号/竖线分隔**：跳过 `#` 注释行，保留物理行号；缺失记号（空、NA、NaN、null、--、…）记 gap。
- **XLSX**：用 zipfile + ElementTree 读共享字符串/内联字符串/布尔/数值与多工作表；**日期保持 Excel 序列号**，不自动转日期，需人工确认。
- **JSON**：记录列表、`{columns, rows}`、`{series: {name: {x, y, unit, sample, ...}}}`、`{sheets: {...}}`、以及键为 data/records/rows/tables/items 的包装。
- **长表**按 `time/sample/batch/channel/group/replicate` 列拆序列；**宽表**（每列一个样本/通道）自动识别指标列并按列分别分析。

## 参数覆盖（case.json 的 options）

| 参数 | 默认 | 含义 |
| --- | --- | --- |
| `min_series_points` | 4 | 点数达到该值才按序列分析，否则并入组内重复 |
| `modz_threshold` | 3.5 | 去趋势残差 modified z 阈值（Iglewicz–Hoaglin） |
| `local_window` / `local_ratio_threshold` | 3 / 5.0 | 留一邻域中位数偏离的窗口与阈值（以稳健 sigma 为单位） |
| `mk_alpha` | 0.05 | Mann–Kendall 趋势显著性 |
| `change_point_alpha` / `min_change_points` / `max_change_points` | 0.01 / 6 / 600 | 两段稳健直线拐点检验的 Bonferroni 校正 alpha、最少点数、最多点数 |
| `saturation_min_run` | 3 | 连续相同读数达到该长度且钉在序列极值或 `sensor_range` 边界 → 饱和伪迹 |
| `sensor_range` | null | `[下限, 上限]`，显式量程边界 |
| `min_replicates` | 3 | 组内最少可用重复数，不足记 `replicate_shortfall` |
| `group_shift_threshold` | 3.5 | 与对照（或同侪）中位数之差的稳健 sigma 倍数 |
| `plateau_frac_range` | 0.05 | 平台期判定的波动带宽（相对序列极差） |
| `naive_z_threshold` | 2.0 | 仅用于 `baseline` 朴素对照 |
| `control_names` | `[]` | 对照组名称关键字（如 `["control", "ctrl", "blank", "对照"]`）；不填时按 control/ctrl/blank/对照 等默认词识别 |

统计定义、单位换算表与规则细节见 `references/rules.md`；R01–R12 规则、证据强度公式、复核与后续实验模板见 `references/cause_rules.md`；Harbor 运行契约与字段说明见 `references/output_contract.md`。

## 复核与自查

- `verify` 做 20+ 项检查：必需字段、状态取值、case_id 一致、summary 计数自洽、异常 id 与归因、原因强度排序与引用、复核步骤可执行性、方案/依据/确认项存在，并**回到原始文件重读证据行**核对行号与原始值。
- 提交前随机抽 2 条异常，手算 `modified z = 0.6745*(残差-残差中位数)/MAD` 是否与脚本一致。
- 若 `verify` 报 `source files unavailable` 警告：把 `--extra-dir` 指向数据目录，或保证 case.json 中 `inputs` 路径可解析。
- 若结果 `status=partial`：在回答里保留 `status_reasons`，不要把它改写成“完全确定”。

## 限制与诚实声明

- 只做**假设排序**，不断言因果；所有原因都需日志/复测/领域专家确认。
- 仅分析数值指标；文本列、图片、PDF、Word 正文不解析（记入 `other_columns`）。XLSX 中的公式取缓存值；日期保持序列号。
- 拐点位置只精确到采样点；拐点检验对方差极小的极平滑序列可能出现可疑跳跃，只作待确认假设（保守默认 `change_point_alpha=0.01`）。
- 缺测不插补、不按 0 计；饱和段排除出统计但不删除，原始行号保留。
- 无对照组时只用同侪中位数相对比较，结果标 `partial`，并在后续实验中优先建议补对照。
- 序列点数超过 `max_change_points` 时跳过拐点检验并写明原因；列画像默认最多读 200000 行。
- 全程离线、确定性、仅 Python 3.10+ 标准库；不需要网络，也不消耗额外模型请求。
- 本仓库 `assets/` 全部是**虚构合成样例**，不代表任何真实实验或官方评分答案。

## 合成示例（自测）

```bash
S=/skills/weekly-skill
OUT=$(mktemp -d)
# 1) 一键 demo：生成虚构数据（注入 7 个异常、3 个饱和点、2 个缺测/哨兵），跑方法 + 朴素基线 + verify
python3 -B $S/scripts/anomaly_audit.py demo $OUT/demo
# 2) 运行素材样例（虚构）
python3 -B $S/scripts/anomaly_audit.py run $S/assets/sample_case.json $OUT/sample
python3 -B $S/scripts/anomaly_audit.py verify $OUT/sample/result.json $S/assets/sample_case.json --extra-dir $S/assets
cat $OUT/sample/report.md
```

`demo` 在作者自测中（虚构数据，非官方评分）得到：方法 detect P=R=F1=1.0（TP=7, FP=0, FN=0）、归因 7/7、饱和点 3/3、10 条复核步骤全部可执行、verify 25 项 0 失败；朴素基线（全局均值±2SD）TP=0、FP=3、F1=0.0，且把 3 个饱和点误报为异常、无归因、无复核步骤。

## English keywords

experiment result interpretation; anomaly investigation; root-cause triage; outlier detection; modified z-score; Theil-Sen; Mann-Kendall; change point; saturation; missing data; sentinel values; unit normalization; batch/channel/sample confounding; review checklist; follow-up experiment design; honest status; evidence citations; deterministic; offline; stdlib only.
