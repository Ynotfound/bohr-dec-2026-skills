# 字段字典、抽取与归一规则

本文件是 `scripts/rs_extract.py`（抽取）、`scripts/rs_align.py`（归一与可比性）与 `scripts/rs_synth.py`（矩阵与综合）共同遵守的字段口径。字段定义会随结果写入 `result.json` 的 `field_definitions`，便于他人复核与复用。

## 1. 共同字段（21 个规范字段）

| 规范键 | 中文标签 | 组 | 定义 | 取值规则 |
| --- | --- | --- | --- | --- |
| `question` | 研究问题/目标 | object | 原文对研究目标或问题的表述 | 取含 aim/objective/this study/本研究 等线索的句子；无则回退到文档标题并标注来源 |
| `task` | 任务动作类型 | object | 研究执行的动作族：degradation、adsorption、synthesis、detection、treatment、prediction、comparison 等 | 动作关键词加权计数判族，保留触发句 |
| `material` | 研究对象/材料/催化剂/吸附剂 | object | 被制备、测试或比较的材料、模型或对象实体 | 优先化学式与专名；记录原文写法并归一别名（见 §4） |
| `target` | 目标对象（污染物/染料/分析物/人群） | object | 被去除、降解、检测或作用的目标物 | 优先命名化合物/染料/离子；通用词仅作兜底 |
| `dataset` | 数据/实验体系来源 | data | 数据集、水样/介质、尺度与版本 | 保留版本号（v1、v2…）；deionized water、real wastewater、batch 等归类 |
| `sample_size` | 样本量/重复数 | data | n=、重复数、样本数或队列人数 | 数值 + 计数单位（replicates/samples/patients） |
| `method` | 方法设置 | method | 合成路线、实验设计、模型或算法 | 记录方法关键词并归一 |
| `condition_ph` | pH | condition | 反应/实验 pH | 数值，无量纲；0–14 之外视为解析异常并提示人工复核 |
| `condition_temperature` | 温度 | condition | 反应温度（排除煅烧/合成温度） | 换算到 °C；煅烧/合成温度不计入反应温度 |
| `condition_concentration` | 目标物浓度 | condition | 初始/目标物浓度 | 换算到 mg/L；mM 等摩尔浓度保留并标注无法离线换算 |
| `condition_dosage` | 催化剂/吸附剂投加量 | condition | 催化剂/材料剂量或负载量 | 换算到 mg/L；wt%、绝对质量保留并标注 |
| `condition_time` | 反应/光照时间 | condition | 降解/吸附/光照持续时间 | 换算到 min；取最长反应时间 |
| `condition_energy` | 光源/能量条件 | condition | 光源类型、功率、截止波长、暗/光条件 | 结构化 `lamp` / `power_w` / `cutoff_nm` |
| `metric` | 评价指标名称与口径 | metric | 指标名称（降解率、去除率、速率常数、吸附容量等） | 归一指标族与术语；区分 degradation / removal / decolorization |
| `value` | 主要指标数值 | metric | 主指标数值、单位、限定符 | 归一单位，同时保留原始字面量与换算公式 |
| `unit` | 主指标单位 | metric | 主指标归一后的单位 | 由 `value` 单元格推导（不单独抽取） |
| `baseline` | 对照/基线 | metric | 对照材料、空白或比较对象 | 归一常见对照（如 TiO2 P25 → `tio2_p25`） |
| `budget` | 成本/预算 | condition | 成本、价格或经济性表述 | 识别币种与数值；无汇率不换算 |
| `direction` | 结论方向与强度 | conclusion | 论文主要结论的方向（positive/negative/neutral/mixed/unstated）与强度（strong/moderate/weak） | 按结论句极性词与强度词判定 |
| `findings` | 主要结论（原文主张） | conclusion | 论文作者的结论句 | 取结论线索句原文，不转述为事实 |
| `limitations` | 局限性 | conclusion | 作者报告的局限、不足或后续工作 | 取局限线索句原文 |

请求字段（`fields`）不在上表时按动态字段处理：保留原列名、按同名字段做规则抽取，抽不到就记为 unreported。`unit` 与 `conditions` 是派生列：分别由 `value` 的归一结果与五个条件字段组合而成，不对应单独的抽取规则。

下表的别名把 workorder 的列名映射到规范字段（大小写、下划线/空格不敏感，见 `FIELD_ALIASES`）：

| 常见别名 | 规范字段 |
| --- | --- |
| pollutant、dye、contaminant、analyte、target_object | `target` |
| catalyst、photocatalyst、adsorbent、study_object、material_or_catalyst | `material` |
| data_source、dataset_version、medium、sample_source | `dataset` |
| sample、samples、n、sample_count | `sample_size` |
| methods、synthesis_method、approach、model | `method` |
| ph | `condition_ph` |
| temperature、temp | `condition_temperature` |
| concentration、initial_concentration | `condition_concentration` |
| dosage、dose、loading、catalyst_dosage、catalyst_loading | `condition_dosage` |
| time、reaction_time、irradiation_time、duration | `condition_time` |
| energy、light、light_source、irradiation | `condition_energy` |
| metrics、indicator、metric_definition、outcome | `metric` |
| result、result_value、effect_value、efficiency、primary_value、outcome_value、numeric_result | `value` |
| units、unit_normalized | `unit` |
| control、comparator、reference_baseline、control_group | `baseline` |
| cost、costs、price、economic、cost_budget | `budget` |
| conclusion_direction、polarity、effect_direction | `direction` |
| finding、conclusion、conclusions、claim、main_conclusion、key_findings | `findings` |
| limitation、limitation_notes、weaknesses | `limitations` |
| conditions、experimental_conditions、reaction_conditions | 派生列 `conditions` |
| research_question、objective、aim、purpose、title、study、paper、citation | `question` |
| task_type、action | `task` |

## 2. 单元格结构与证据定位

每个矩阵单元格（`comparison_matrix.rows[].cells[<column>]`）为以下两种之一：

- 未报告：`{"status": "unreported", "value": null, "canonical_field": "budget", "reason": "not reported in the supplied document text", "source_document_id": "<文档ID>"}`，同时登记到 `result.unreported`，从不插值、不猜测。
- 已报告：`status: "reported"`，并带 `source_document_id`、`value`、`unit`（原文单位）、`normalized_value`、`normalized_unit`、`canonical_field`、`paragraph_id`、`quote`（逐字原文片段）、`char_start`、`char_end`（0 起始字符偏移，`quote == text[char_start:char_end]`）、`extraction_method`（`rule` 或 `curated`）、`rule_id`、`evidence_id`（指向 `result.evidence`）；数值单元格另带 `normalization: {raw_value, raw_unit, raw_literal, factor, offset, note, normalized_value, normalized_unit, formula}`。

`source_document_id` 来自文档本身（`source_document_id` 字段；缺省时取文件名主干），`paragraph_id` 来自段落本身（缺省时补 `p001`、`p002`…）。证据 ID（`E001`…）按（文档、段落、偏移、引文）去重后顺序分配；任何单元格、综合推断和冲突都通过 `evidence_id`/`evidence_refs` 回到这些定位。

## 3. 单位归一规则（Decimal 运算，记录 factor / offset / formula）

| 字段 | 原文单位 | 归一到 | factor / offset | 备注 |
| --- | --- | --- | --- | --- |
| `value`（效率类） | %、percent、pct、percentage | percent | ×1 | 数值不变，单位统一为 `percent` |
| `value`（速率常数） | min-1、min^-1、/min、1/min | min^-1 | ×1 | |
| | h-1、h^-1、/h、1/h | min^-1 | ×1/60 | formula 形如 `0.06 h-1 x 0.0166666667 -> 0.001 min^-1` |
| | s-1、s^-1、/s、1/s | min^-1 | ×60 | |
| `value`（吸附容量） | mg/g、mgg-1 | mg/g | ×1 | |
| `value`（浓度口径） | mg/L、ug/mL、ppm | mg/L | ×1 | ppm 按稀溶液近似 mg/L 并在 note 标注 |
| `value`（时间口径） | min、h、s | min | ×1 / ×60 / ÷60 | 一般出现在条件字段；value 为时间指标时同理 |
| `condition_ph` | 无单位 pH 值 | pH | ×1 | 仅接受 0–14 |
| `condition_temperature` | °C、C、degC、degrees | °C | ×1 | |
| | K、kelvin | °C | ×1，offset −273.15 | `K to °C: subtract 273.15` |
| `condition_concentration` | mg/L、mg L-1、ug/mL | mg/L | ×1 | |
| | g/L、g L-1 | mg/L | ×1000 | `g/L to mg/L: multiply by 1000` |
| | ppm | mg/L | ×1 | 标注近似 |
| | mM、µM | 保留原单位 | ×1 | note 说明换算为 mg/L 需要摩尔质量 |
| `condition_dosage` | 同上浓度规则 | mg/L | | |
| | wt%、% | wt% | ×1 | 保留，note 说明换算需要悬浮液密度 |
| | mg、g（绝对质量） | 保留原单位 | ×1 | 保留，note 说明换算需要体积 |
| `condition_time` | min、minute(s) | min | ×1 | |
| | h、hr、hour(s) | min | ×60 | |
| | s、sec、second(s) | min | ÷60 | |
| `condition_energy` | W、watt(s) | W | ×1 | |
| | kW | W | ×1000 | |
| | nm | nm | ×1 | 与 lamp、power_w 组成 `{lamp, power_w, cutoff_nm}` |
| `budget` | USD、US$、$、dollar(s) | USD | ×1 | |
| | CNY、RMB、yuan、元、¥；EUR、€ | 原币种 | ×1 | 仅当 workorder 的 `exchange_rates` 给出该币种对 USD 的汇率（如 `{"CNY": 0.14}`）才换算到 USD，并写入 formula；否则保留原币种并提示人工确认 |
| `sample_size` | n=、replicates、samples 等 | `count:<单位>` | ×1 | 计数单位保留 |

未识别的单位不报错：保留原值、`normalized_value` 为空（或原值），并在 `normalization.note` 说明 `unit ... not recognized for field ...; raw value kept`，同时触发人工复核条目。归一化结果以 6 位小数展示；`normalization.formula` 记录不可变形的算式，形如 `0.5 g/L x 1000 -> 500 mg/L`（有 offset 时为 `298 K + (-273.15) -> 24.85 °C`），`normalization.note` 记录文字说明（如 `g/L to mg/L: multiply by 1000`、`K to °C: subtract 273.15`）。`scripts/synth.py verify` 会用记录的 factor/offset 重算 `normalized = raw × factor + offset` 并逐格比对。

## 4. 规范键（canonical）归并规则

| 维度 | 归并函数 | 规则与示例 |
| --- | --- | --- |
| 材料 `material` | `canon_material` | 下标转数字；去掉 nanoparticles/nanorods/composite/catalyst 等后缀词；`MATERIAL_ALIASES` 命中即返回，如 ZnO、zinc oxide → `zno`，TiO2、P25、titania → `tio2`，g-C3N4、graphitic carbon nitride → `g-c3n4`，否则取首个词或原串 |
| 目标物 `target` | `canon_target` | 同义词表：methylene blue/亚甲基蓝 → `mb`；methyl orange/甲基橙 → `mo`；rhodamine B → `rhb`；tetracycline → `tc`；Cr(VI) → `cr6`；phenol/苯酚 → `phenol` 等 |
| 指标 `metric` | `canon_metric` | 归入 `{metric, metric_family, metric_term}`。例：degradation efficiency → `removal_efficiency`/`degradation`；removal efficiency → `removal_efficiency`/`removal`；pseudo-first-order rate constant、rate constant → `rate_constant`；TOC removal → `mineralization`/`toc_removal`； adsorption capacity → `adsorption_capacity`；另有 conversion、yield、selectivity、auc、rmse 等 |
| 数据来源 `dataset` | `canon_dataset` | 提取 `version/vN`；族归类：deionized water、DI water、ultrapure water → `di_water`；municipal/real wastewater → `municipal_wastewater`；synthetic wastewater → `synthetic_wastewater`；batch、lab-scale → `batch`；pilot-scale → `pilot_scale` 等；保留 `dataset_raw` 原文 |
| 对照 `baseline` | `canon_baseline` | 含 P25 或 commercial TiO2 → `tio2_p25`；纯 TiO2 → `tio2`；前三个词含 zno → `zno`；去掉 reference/control/blank 等词后返回 |
| 任务 `task` | 规则词袋 | degradation、adsorption、synthesis、detection、treatment、prediction、comparison 等动作族 |

`metric_family` 相同但 `metric_term` 不同（如 degradation 与 removal）视为同一硬维度族下的术语差异：不阻断可比性，但作为软维度 `metric_term` 记录，阻断直接合并。

## 5. 人工标注覆盖（curated annotations，可选）

规则抽取可能漏掉或误读复杂句式。可用可选参数 `--annotations <file.json>` 传入人工/Agent 审阅后的显式单元格。格式为对象列表（或 `{"cells": [...]}`）：

```json
[
  {"source_document_id": "demo-2023-tio2-mb", "paragraph_id": "p3", "field": "value",
   "quote": "TiO2 P25 achieved a degradation efficiency of 60.3%", "value": 60.3, "unit": "%"},
  {"source_document_id": "demo-2023-tio2-mb", "paragraph_id": "p2", "field": "temperature",
   "quote": "25 °C", "value": 25, "unit": "°C"}
]
```

规则：

- `source_document_id`、`paragraph_id`、`field`、`quote` 必填；`quote` 必须逐字出现在对应段落（超出段落时在段落内找不到即拒绝），`paragraph_id` 可为 `__title__` 表示标题。
- 可带 `value`、`unit`、`raw_literal`、`metric`、`polarity`、`strength` 等字段；数值仍按 §3 归一。
- 通过校验的标注覆盖该（文档, 字段）的规则抽取结果，`extraction_method` 记为 `curated`，并在 `change_records` 中记录覆盖了哪条规则单元格。
- 任何校验失败（未知文档、段落不存在、引文对不上）都不会被采用：列入 `annotations_rejected`、写入 `human_review`，并使状态降为 `partial`。`verify` 会重新校验每条标注与语料的一致性。

## 6. 语料格式

- 文档输入支持 JSON（单文档对象、文档数组、`{"documents": [...]}`、`{"papers": [...]}`）、JSONL、TXT/Markdown 与 PDF 占位。常用键：`source_document_id`、`title`、`study_id`、`version`、`year`、`authors`、`venue`、`paragraphs`（`[{"paragraph_id": "p1", "text": "..."}]` 或字符串列表）、`text`、`abstract`、`notes`。
- 同一 `study_id`（缺省时取归一后的标题）视为同一研究的不同版本，进入重复/版本检查，只让规范版本参与综合；所有版本仍保留在比较矩阵中。
- PDF 不做离线 OCR：遇到 `.pdf` 时生成 `needs_text: true` 的占位文档，状态降为 `partial`，提示先用环境自带工具提取文本后转为 JSON/TXT 再重跑（见 `SKILL.md` 的限制与异常处置）。
