---
name: experiment-anomalies
description: "实验结果解读与异常排查技能（experiment-anomalies）。当用户给出实验读数、仪器导出表（CSV/TSV/XLSX/JSON）、重复测量、对照与处理分组、曲线、光谱或计算实验输出（如多 split、多 estimator 的指标汇总），或附带元数据/样本说明工作表，并要求判断趋势、定位异常点、比较因子与设计水平差异、排查可能原因、给出复核步骤、实验方案或下一轮实验建议时触发。技能离线运行、只用 Python 标准库、确定性可复现：先清点 /input 材料并做数据质量/单位口径（含按列语义区分的 % 与应变百分比）筛查，再读取宽表/堆叠工作表/嵌套 JSON 长表并识别注释表（元数据）及其字段链接，然后做 Theil-Sen + Mann-Kendall 趋势、两段稳健直线拐点检验、去趋势残差 modified z 与留一局部偏离的异常判定，按批次/通道/样本/组别/时间点聚类归因，并用共享区组/配对区组做因子-设计对比（水平差异、区组特异离群、无可检测差异）；输出五段内容（结果趋势、异常点、可能原因、复核步骤、后续实验建议）以及实验方案、依据与风险、确认项，回显任意形态的 output_contract 字段，并保留 case_id、诚实状态、来源引用、不确定性与变更记录。English keywords: experimental results interpretation, anomaly investigation, root cause triage, trend test, change point, saturation, data quality, factor comparison, paired blocks, metadata annotation linking, review steps, follow-up experiments, offline deterministic, stdlib only."
---

# 实验结果解读与异常排查（experiment-anomalies）

把“一堆实验读数 / 工作表 / 曲线 / 计算实验输出”变成可提交、可复核的解读：**结果趋势、异常点、可能原因、复核步骤、后续实验建议**，外加实验方案、依据与风险、确认项；并对多水平/多指标/重复区组做因子-设计对比（水平差异、区组特异离群）。

## 先看什么，再跑什么（单个零参数命令）

1. **看输入**：`ls /input`；读 `/input/case.json`（`case_id`、`inputs`/`files`/`data`、`options`、`output_contract`）与 `/input/task.md`，确认材料类型与输出契约。契约的常见写法都支持：JSON Schema（`properties`/`required`）、字段名列表、`{name, required}` 列表、逗号/换行分隔的自由文本。
2. **跑唯一命令**（无需参数、可在任意目录运行）：

```bash
python3 -B /skills/weekly-skill/scripts/analyze.py
```

- 自动读取 `/input/case.json`（缺失时回退到 `/app/work/case.json`），以及 `/input`、case 同目录、`/app/work`（含 `extracted/`）下的全部材料，最多发现 800 个文件。
- 自动写出：`/app/output/result.json`（最终提交）、`/app/output/report.md`（中文报告）、`/app/output/evidence.json`（证据索引）。
3. **确认成功**：退出码 0；stdout 摘要 JSON 中 `ok=true`、`contract_missing=[]`；记下 `status`、`n_tables`、`n_rows`、`n_series_analysed`、`n_anomalies`、`n_factors`、`n_factor_comparisons`、`n_factor_notable`、`n_metadata_linked`；`result_path` 指向 `/app/output/result.json`，且 `result.json` 里 `case_id` 保留、`five_sections` 五键齐全。
4. **可选自检**：`python3 -B /skills/weekly-skill/scripts/analyze.py check /app/output/result.json /input/case.json`（`ok=true` 退出码 0；失败时按 `errors` 修正后重跑）。

- **永不静默退出**：即使 `/input/case.json` 缺失、损坏或内部异常，也会写出诚实的 `result.json`（`status=insufficient_data`/`partial`、`status_reasons`、`input_errors`、`five_sections`），退出码 0。
- 只读输入与 `/app/work`，只写输出目录与 `workdir`；确定性（同输入重跑字节一致）；stdout 摘要为 UTF-8 安全输出（重定向/管道时不被窄控制台编码破坏）。

常用可选参数（需要时再用）：

```bash
python3 -B /skills/weekly-skill/scripts/analyze.py auto \
  --case /input/case.json --outdir /app/output --workdir /app/work \
  --extra-dir /app/work/extracted --supplement /app/work/agent_notes.json
python3 -B /skills/weekly-skill/scripts/analyze.py check /app/output/result.json /input/case.json
```

`check` 校验 `result.json`：必填字段、`case_id`、计数自洽、异常/原因/复核步骤可追溯性、五段内容、契约回显、未解析材料披露，并**回读原始文件核对异常行原始值**；`ok=true` 时退出码 0，否则 1。

## 它怎么工作

1. **清点材料**：读 `case.json`（`case_id`、`inputs`/`files`/`data`、`options`、`output_contract` 等，容忍中英文别名与自由文本契约），先纳入声明文件，再发现 case 同目录、`/input`、`/app/work`（含 `extracted/`）下最多 800 个已知后缀文件，逐个解析并写入 `materials_inventory`（`parsed / text_only / unparsed / error`）。
2. **多形态解析**（`scripts/sources.py`，纯标准库，遇到不支持的材料只记录不崩溃）：
   - 表格：CSV/TSV/分号/竖线文本（跳过 `#` 注释、保留物理行号、识别标题行后真正的表头）、多工作表 XLSX（共享字符串、前置说明行、日期序列号提示）；同一工作表内由空行/重复表头分隔的**堆叠表**自动拆成 `sheet`、`sheet#2`、`sheet#3`（各自保留表头行号与说明）。
   - JSON：`{columns, rows}`、`{cols, values}`、记录列表、字典列表/字典映射、纯数值数组递归抽取；**嵌套设计结果**（如 `{results:{estimator:{split:{metric:value}}}}` 或 `{estimator:{metric:[...]}}`）自动展开为 `estimator, split, <metrics>` 长表；单层包装容器会自动解包；`case.json` 自身内联数据也可作为表格。
   - 文本：Markdown 管道表、空白对齐数值块；MATLAB `.m` 矩阵；MAT v5/v6（含 zlib 压缩的数值矩阵）；PDF 文字层、DOCX 正文、IPYNB 文本（尽力而为）；ZIP 解压到 `/app/work/extracted/` 后继续解析。
   - 图像、旧版 `.xls/.ods`、无法解析的 MAT/PDF 等：写入 `conversion_hints`，指明可用运行环境工具（`pdf-text-tool`、`ocr-tool`、`office-renderer`、`scientific-python`）转成 CSV/JSON 放入 `/app/work/extracted/` 后重跑 `analyze.py`（自动纳入）。
3. **质量与伪迹优先**（`scripts/tables.py` + `scripts/engine.py`）：缺测/非数值/哨兵值（-999 等）记为 gap，不插补；饱和段（连续相同读数钉在极值/量程边界）、重复 x、混合单位分别记入 `data_quality`，不参与异常排名；单位按量纲归一（strain、force、voltage、temperature 等 9 类 75 别名）并保留原始单位；`%` 按列语义解析：`recovery/yield (%)` 等普通百分比保持 `percent`（系数 1.0），只有应变语义列（`strain (%)` 等）才按应变百分比 ×1e4。每样本仅一个读数的表（如 2 组×6 样本各 1 行）只记一条表级 `single_value_per_sample` 标记，不会为每个组刷屏 `replicate_shortfall`。
4. **统计与异常**：Theil–Sen 斜率 + Mann–Kendall 趋势；两段稳健直线拐点检验（Bonferroni 校正，点数超过 `max_change_points` 跳过并说明）；去趋势残差 modified z（Iglewicz–Hoaglin）与留一局部偏离双通道；重复测量组用中位数/MAD 与对照比较组偏移，重复数不足按上述规则记 `replicate_shortfall` 或表级 `single_value_per_sample`。
5. **注释表识别与因子/设计对比**（`scripts/factors.py`，接入主流程）：
   - 检测元数据/注释表（与宽表同源的宽表伴随表，或以单位/元数据行为主的工作表），按维度 id、数字后缀、行序、索引后缀、标签内 id 把注释字段（如 `batch`、`specimen_id`）挂到序列上；推断链接写明方法、链接数与 caveat，输出到 `annotation_links`（别名 `annotation`）。
   - 对因子维度（如 `estimator`、`batch`、`group`、`metric`）做共享区组/配对区组比较：设计包括 `shared_x_blocks`、`cross_source_shared_x`、`wide_columns_shared_x`、`metric_columns_shared_x`、`paired_blocks_categorical`；每条比较给出共享区组数、逐区组差值、中位差、胜出计数、符号检验 p、离群区组与判定 `level_difference` / `block_specific_outlier` / `no_detectable_difference`，写入 `factor_analysis`（别名 `factor_comparison`），并生成 `factor_comparison` 证据与五段叙述/`report.md` 第 15 节。
6. **归因与建议**：按（来源, 指标）范围对批次/通道/样本/组别/时间点聚类；原因候选按证据强度排序（均为 `hypothesis_ranked_by_evidence`，`requires_expert_confirmation: true`），每条附支持证据、反对证据、混杂风险、复核步骤 RV-xx、后续实验 NX-xx 与实验方案；区组特异离群会驱动复核步骤与下一轮建议（先复核该区组原始记录，不当作主效应）。
7. **五段叙述 + 证据**：`analyze.py` 把上述真实数字组织成 `result_trends / result_anomalies / cause_narrative / five_sections`（固定五个键：`结果趋势 / 异常点 / 可能原因 / 复核步骤 / 后续实验建议`），并生成 `evidence`（`EV-xxxx`，带 `source/sheet/row/metric` 与摘录；含 `factor_comparison`、`metadata_link` 等类型）和 `document_evidence`（`DOC-xx`，来自文本材料的行级摘录）。
8. **契约回显与别名**：`output_contract` 声明字段优先精确匹配，其次归一化匹配，其次中英文别名（如 `possible_causes → cause_candidates`、`follow_up_experiments → next_experiments`、`risks_and_basis → basis_and_risks`、`五段/主结果 → five_sections`、`实验方案/experimental_plan → experiment_plan`、`factor_comparison/因子对比/对比分析 → factor_analysis`、`annotation/metadata/元数据 → annotation_links`、`数据质量 → data_quality`）；`required_fields` 记录契约中出现的字段名；完全未知的字段回退为摘要对象（`summary`、`five_sections`、`evidence_ids`、`factor_highlights`、`result_trends`、`result_anomalies`、`cause_candidates`、`annotation_linked_series` 与 note）并标 `filled_fields[field]=generic_fallback`；`missing_fields` 始终为空。顶层同时默认带 `possible_causes / follow_up_experiments / factor_comparison / annotation / change_records / sources` 别名副本。

## 输出（`/app/output/result.json`）

| 要求 | 字段 |
| --- | --- |
| 结果趋势 | `trends`（方向/斜率/MK p/拐点/平台期）、`group_summaries`、`result_trends`、`five_sections["结果趋势"]` |
| 异常点 | `anomalies`（`文件#行`、方法、严重度、归因）、`clusters`、`shared_timepoints`、`data_quality`（含表级 `single_value_per_sample`）、`result_anomalies`、`five_sections["异常点"]` |
| 因子/设计对比 | `factor_analysis`（`comparisons`/`comparisons_notable`、`verdict_counts`、`outlier_blocks`）、别名 `factor_comparison`、`annotation_links`（元数据表与字段链接）、`five_sections["结果趋势"]` 对比摘要、`report.md` 第 15 节 |
| 可能原因 | `cause_candidates`（支持/反对/混杂/待确认）、`cause_narrative`、`five_sections["可能原因"]` |
| 复核步骤 | `review_steps`（targets 文件/行/字段、instruction、pass_criterion、fail_action）、`five_sections["复核步骤"]` |
| 后续实验建议 | `next_experiments`、`five_sections["后续实验建议"]` |
| 实验方案 / 依据与风险 / 确认项 | `experiment_plan`、`basis_and_risks`、`confirmation_items` |
| 诚实与可核验 | `case_id`、`status/status_reasons`、`summary`、`data_inventory`（含 `annotation` 标记）、`materials_inventory`、`input_errors`、`evidence`、`evidence_summary`、`document_evidence`、`conversion_hints`、`task_context`、`options_used`、`uncertainties`、`limitations`、`change_log`、`output_contract`、`five_sections`、`skill` |

完整字段定义见 `references/output_contract.md`；统计规则与阈值见 `references/rules.md`；R01–R12 原因规则见 `references/cause_rules.md`。

## 结合运行环境工具（可选，用于未解析材料）

若 `result.json` 的 `materials_inventory` 有 `unparsed/error`，或 `conversion_hints` 非空：

1. 用运行环境提供的工具把材料转成 CSV/JSON 放到 `/app/work/extracted/`（PDF 文字层用 `pdf-text-tool`，扫描图/曲线图用 `ocr-tool`，旧版 Excel 用 `office-renderer` 或 `scientific-python`，MAT v7.3 用 `scientific-python` 导出数组）。
2. 重新运行 `python3 -B /skills/weekly-skill/scripts/analyze.py`：`/app/work/extracted/` 会被自动发现；原材料的解析状态与转换建议仍保留在结果里，便于审计。
3. 若仍无法解析，必须在最终 `five_sections` 或 `limitations` 中明确说明缺口，不得编造数值。

## 可选：Agent 补充结论（`/app/work/agent_notes.json`）

脚本自动生成五段后，可写 `/app/work/agent_notes.json`（或 `--supplement FILE`）补充“只有读过材料/用过工具才能得出的”结论；重跑 `analyze.py` 会自动合并（文件存在即生效）：

```json
{
  "five_sections": {
    "可能原因": ["补充：某批次与对照组同时漂移，提示仪器预热不足（见 claims[0]）"]
  },
  "claims": [
    {"id": "CLM-01", "claim": "第 3 批与对照同时偏移", "sources": ["data.csv", {"file": "notes.pdf", "page": 2}]}
  ],
  "uncertainties": ["单位 mV 与 ue 是否同一采集卡待确认"],
  "confirmation_items": ["请实验者确认第 3 批是否更换传感器"],
  "status": "partial",
  "status_reason": "存在未解析图片，结论仅覆盖表格部分"
}
```

合并规则（如实记录在 `agent_synthesis` 与 `change_log`）：

- `five_sections` 按中文键名前置合并；`claims` 逐条校验所引 `sources` 是否能在 `materials_inventory` 中找到（`agent_claims[].all_sources_found`），并以 `agent_authored: true` 加入 `evidence`；未提供来源的推断不会被当成已验证事实。
- 可选覆盖：`trends`、`anomalies`、`cause_candidates`、`review_steps`、`next_experiments`、`experiment_plan`、`basis_and_risks` 等结构化字段；`status` 只能被改得更严格（`complete → partial → insufficient_data`），不能升级。
- 若覆盖了结构化字段，请同时给出对应的 `five_sections` 叙述，保持结果一致；不知道的不要写，不要把推测写成确定结论。

## 核心原则

1. **不造数据**：不编造湿实验测量、原因结论或重复数；没有对照就说没有（`no_control_scopes`，状态 `partial`）。
2. **伪迹优先**：饱和段、缺测、哨兵值、未知单位、重复 x 先标记并排除出异常候选。
3. **相关不等于因果**：原因候选全部是待验证假设，需日志/复测/领域专家确认；因子对比的 `level_difference` 只表示水平间存在稳定差异，`block_specific_outlier` 提示个别区组异常而非常态主效应。
4. **诚实状态**：`complete`（数据完整+有对照+无未解析材料）/`partial`（有缺口、无对照、存在质量标记或未解析材料）/`insufficient_data`（没有可分析读数），理由写入 `status_reasons`。
5. **可追溯**：异常、原因、复核步骤、因子对比与元数据链接都带 `文件#行` 与 `EV-xxxx` 证据编号；`check` 会回到原始文件重读核对（Excel、嵌套 JSON、文本表格等均用同一套解析器）。
6. **歧义保留**：阈值未校准、单位不明、口径冲突、注释表链接为推断（如数字后缀/行序）时写入 `uncertainties` 与 `confirmation_items`。

## 限制与诚实声明

- 只做假设排序，不断言因果；元数据链接若靠数字后缀/行序推断，必须先核对（结果内有 `caveat`）。
- 因子/设计对比只在水平间存在共享区组时成立；每样本只有一个读数时无法做样本内趋势，只能做配对/分组水平比较。
- 图片曲线、扫描谱图与 PDF 矢量曲线数值不解析；PDF 只尽力抽取文字层；XLSX 日期保持序列号；MAT 只读数值矩阵（v7.3/HDF5 需外部工具）；DOCX/IPYNB 只取文本与内嵌表格。
- 拐点只定位到采样点；极平滑序列可能出现可疑跳跃，只作待确认假设。
- 缺测不插补；饱和段排除出统计但不删除原始行号。
- 大表自适应性能：总点数很大时自动收紧 `max_change_points`（超过则跳过拐点并记录原因）、`max_mk_points`（Mann–Kendall 等步长抽样并在 `trend.method` 注明）与 `max_slope_points`，生效值见 `options_used`；文件发现上限 800 个（超限时只解析先发现的材料并保留清单）。
- 全程离线、确定性、仅 Python 3.10+ 标准库（可选依赖 pandas/scipy/pypdf/fitz 仅在环境中已安装且有用时尝试，不要求）。
- 本仓库 `assets/` 全部是**虚构合成样例**，不代表任何真实实验或官方评分答案。

## 合成示例（自测，全部虚构）

```bash
S=/skills/weekly-skill
OUT=$(mktemp -d)
python3 -B $S/scripts/analyze.py auto --case $S/assets/sample_mixed_case.json --outdir $OUT/out --workdir $OUT/work
python3 -B $S/scripts/analyze.py check $OUT/out/result.json $S/assets/sample_mixed_case.json
python3 -B $S/scripts/anomaly_audit.py demo $OUT/demo        # 旧版方法/朴素基线对照自测（虚构）
```

## English keywords

experiment result interpretation; anomaly investigation; root-cause triage; outlier detection; modified z-score; Theil-Sen; Mann-Kendall; change point; saturation; missing data; sentinel values; unit normalization; factor comparison; paired blocks; block-specific outlier; metadata annotation linking; JSON schema output contract; batch/channel/sample confounding; multi-format material parsing; stacked xlsx; nested JSON; MATLAB; PDF text; review checklist; follow-up experiment design; honest status; evidence citations; deterministic; offline; stdlib only.
