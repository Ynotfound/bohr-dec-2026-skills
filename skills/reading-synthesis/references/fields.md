# 字段字典、抽取与归一规则

本文件是 `scripts/rs_extract.py`（抽取）、`scripts/rs_align.py`（归一与可比性）与 `scripts/rs_synth.py`（矩阵与综合）共同遵守的字段口径。字段定义会随结果写入 `result.json` 的 `field_definitions`，便于他人复核与复用。跨文档综合层（`cross_document_summary`）、`report.md` 与输出契约映射规则见 `comparability.md`。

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
- 已报告：`status: "reported"`，并带 `source_document_id`、`value`、`unit`（原文单位）、`normalized_value`、`normalized_unit`、`canonical_field`、`paragraph_id`、`quote`（逐字原文片段）、`char_start`、`char_end`（0 起始字符偏移，`quote == text[char_start:char_end]`）、`extraction_method`（`rule` 或 `curated`）、`rule_id`、`evidence_id`（指向 `result.evidence`）；段落带页码时还有 `page`（正整数，1 起始）；数值单元格另带 `normalization: {raw_value, raw_unit, raw_literal, factor, offset, note, normalized_value, normalized_unit, formula}`。

**页码/paged 定位（可选但推荐）**：同一段落或证据的页码按以下优先级确定并原样写入单元格的 `page` 与 `evidence[].page`：

1. JSON/JSONL 段落对象中的显式键：`page`、`page_number`、`page_no`、`pageNum`、`pageNumber`、`page_id`、`pageId`、`页码`（接受正整数或正整数字符串）；
2. TXT/Markdown 中的换页符 `\f`：每段文本按页切分（第一个 `\f` 之前为第 1 页），多页文档的段落带对应页码；单页 TXT 不写 `page`；
3. 若无显式页码，段落 ID 形如 `page-3-p1`、`pg-5-p2`、`page_2_p1` 时，从 ID 前缀解析页码。

`evidence[]` 记录 `page`（若有）；矩阵单元格、`synthesis.claims_from_papers[]` 与 `conflicts` 引用的证据均继承同一页码，`verify` 会逐条比对 `evidence[].page` 与语料段落的 `page` 是否一致。

**PDF 文本提取（尽力而为）**：`.pdf` 文件先按顺序尝试 `RS_PDFTOTEXT` 环境变量或 PATH 中的 `pdftotext -layout`、Python 包 `pypdf`/`PyPDF2`、`pdfminer`；提取到至少 40 个非空白字符视为成功，按换页符 `\f` 分页生成段落（页码规则同 TXT 换页），并在 `inputs.documents[].notes` 记 `code: pdf_text_extracted`、在文档记录 `extraction_tool`。若全部工具不可用或提取失败，则生成 `needs_text: true` 的占位文档与 `notes: [{code: pdf_not_extracted, ...}]`，状态降为 `partial`（见 §6）。

同一段落可产生多个数值单元格（如同一句同时报告降解率与速率常数）：主单元格按指标优先级进入矩阵主列，其余作为该文档同族 `value` 单元格参与证据编目与按 `(metric_family, unit)` 的组内池化。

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
| 材料 `material` | `canon_material` | 下标转数字；去掉 nanoparticles/nanorods/nanotubes/nanosheets/quantum dots/microspheres/films 等形貌与催化剂后缀词；`MATERIAL_ALIASES` 命中即返回，如 ZnO、zinc oxide → `zno`，TiO2、P25、titania、anatase、rutile → `tio2`，g-C3N4、graphitic carbon nitride、carbon nitride → `g-c3n4`，Fe3O4、magnetite → `fe3o4`，另有 chitosan、alginate、mxene、zif-8、mil-88、mof、cu/fe/ni 等；否则取首个词或原串 |
| 目标物 `target` | `canon_target` | 同义词表：methylene blue/亚甲基蓝 → `mb`；methyl orange/甲基橙 → `mo`；rhodamine B/罗丹明 B → `rhb`；tetracycline/四环素及 hydrochloride 形式 → `tc`；Cr(VI) → `cr6`；phenol/苯酚 → `phenol`；另含 methyl red、brilliant green、eosin Y、sulfadiazine、norfloxacin、ofloxacin、doxycycline、atrazine、carbamazepine、2,4-dichlorophenol 及中文铅/铜/锌/镍/镉离子等 |
| 指标 `metric` | `canon_metric` | 归入 `{metric, metric_family, metric_term}`。例：degradation efficiency、photocatalytic degradation rate → `removal_efficiency`/`degradation`；removal efficiency、photocatalytic removal efficiency → `removal_efficiency`/`removal`；color/colour removal、decolorization → `decolorization`；TOC removal、total organic carbon removal → `mineralization`/`toc_removal`；COD removal → `mineralization`/`cod_removal`；pseudo-first-order rate constant、pseudo-first-order kinetic constant、observed rate constant、k_obs、kapp、rate constant → `rate_constant`； adsorption capacity → `adsorption_capacity`；另有 conversion、yield、selectivity、auc、rmse 等 |
| 数据来源 `dataset` | `canon_dataset` | 提取 `version/vN`；族归类：deionized water、DI water、ultrapure water、去离子水、超纯水 → `di_water`；municipal/real wastewater、实际废水 → `municipal_wastewater`；synthetic wastewater、模拟废水 → `synthetic_wastewater`；batch、lab-scale → `batch`；pilot-scale、中试 → `pilot_scale` 等；保留 `dataset_raw` 原文 |
| 对照 `baseline` | `canon_baseline` | 含 P25 或 commercial TiO2 → `tio2_p25`；纯 TiO2 → `tio2`；前三个词含 zno → `zno`；去掉 reference/control/blank 等词后返回 |
| 任务 `task` | 规则词袋 | degradation、adsorption、synthesis、detection、treatment、prediction、comparison 等动作族 |

`metric_family` 相同但 `metric_term` 不同（如 degradation 与 removal）视为同一硬维度族下的术语差异：不阻断可比性，但作为软维度 `metric_term` 记录，阻断直接合并。

## 5. 人工标注覆盖（curated annotations，可选）

规则抽取可能漏掉或误读复杂句式。可用可选参数 `--annotations <file.json>` 传入人工/Agent 审阅后的显式单元格。格式为对象列表（或 `{"cells": [...]}`）；`auto` 未显式给 `--annotations` 时依次探测 `/app/work/annotations.json`、`<input>/annotations.json`、`<output>/annotations.json`：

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

## 6. 语料格式与异常文本

- 文档输入支持 JSON（单文档对象、文档数组、`{"documents": [...]}`、`{"papers": [...]}`）、JSONL（每行一个文档对象，空行跳过；坏行在警告中记录 `failed to load ...`）、TXT/Markdown 与 PDF 占位。常用键：`source_document_id`、`title`、`study_id`、`version`、`year`、`authors`、`venue`、`paragraphs`（`[{"paragraph_id": "p1", "text": "...", "page": 2}]` 或字符串列表）、`text`、`abstract`、`notes`。TXT/Markdown 的首个 `#` 标题行作为 `title`；含 `\f` 换页符时按页切分成多页段落。输入路径、语料目录与输出目录可以包含空格或非 ASCII 字符（工具全程使用 `pathlib`）。
- 同一 `study_id`（缺省时取归一后的标题）视为同一研究的不同版本，进入重复/版本检查，只让规范版本参与综合；所有版本仍保留在比较矩阵中。
- **相同正文副本**：两篇文档 `paragraph_id` 与正文完全相同时，后加载者自动继承前者的 `study_id`（即使没有写 `study_id`），在 `inputs.documents[].notes` 记 `{"code": "identical_content", "message": "identical text content to <文档ID>"}`，并给出警告；比较阶段按 `same_version_copy` 重复处理（数值/方向一致则 `discrepancy: false`，低优先级人工复核），不会把同一正文当成两次独立证据。
- **task.md 契约合并与 case_id**：`load_all`（以及 `auto`/默认流程）自动读取 workorder 同目录或输入目录的 `task.md`，用 `extract_task_md_contract` 提取 `output_contract` 字段（支持内联 JSON、围栏 JSON 代码块、“输出契约/输出要求/输出字段/output contract”等标题小节下的字段项目符号或 JSON），并合并进工作单已有 `output_contract`（不覆盖已有键）；`case_id: ...` 或 `案例编号：...` 的值仅在工作单未显式给出 `case_id` 时采用。结果记入 `inputs.task_md = {file, excerpt, contract_fields_found}`；字段映射与别名刷新规则见 `comparability.md` §7。
- **语料递归扫描排除项**：`scan_dir` 递归扫描语料目录时排除输出/工作目录（`out`、`output`、`work`、`tmp`、`node_modules`、`__pycache__`、`ver` 及 `out-1`/`output_2`/`run1`/`ver-2` 等命名）与任何包含 `result.json`/`verification.json` 的子目录，并跳过 `result.json`/`verification.json`/`spotcheck.json`、workorder 自身与 `gold`/`answer`/`expected`/`rubric` 等非语料文件，避免把上次输出或评测辅助文件当作语料；`--extra-dir` 只加载其中的 UTF-8 `.json`/`.jsonl`/`.txt`/`.md`/`.markdown`/`.tex` 文件。
- **空文档与空文件**：零字节或只有空白的 TXT 解析为 `paragraphs: []` 并带 `notes: [{"code": "empty_document", ...}]`；空 JSON/坏 JSON 文件不会中断运行，只记录 `failed to load <文件名>` 警告。无段落文档进入 `uncertainty`（`kind: empty_document`）与高优先级 `human_review`，并使状态降为 `partial`。
- **乱码/替换字符检测**：段落文本中 Unicode 替换字符 `\ufffd` 或非打印控制字符（除 `\n\r\t\f`）占比超过 5% 时，标记 `garbled: true`，`inputs.documents[].notes` 记 `code: garbled_text`，并写入 `uncertainty`（`kind: garbled_text`）与高优先级 `human_review`，状态降为 `partial`；已抽取单元格仍保留但提示先修复文本再引用。
- **超长文本**：TXT/JSON 段落按整段处理，不对长度设上限；长段落中的数值句、条件句与结论句仍按句边界定位并给出字符偏移。
- **PDF 尽力提取文本**：遇到 `.pdf` 时按顺序用 `RS_PDFTOTEXT` 环境变量或 PATH 中的 `pdftotext -layout`、Python 包 `pypdf`/`PyPDF2`、`pdfminer` 尝试提取（至少 40 个非空白字符视为成功），按换页符 `\f` 分页生成段落并记 `notes: [{code: pdf_text_extracted, ...}]` 与 `extraction_tool`；提取失败（含纯标准库环境没有可用工具）则生成 `needs_text: true` 的占位文档与 `notes: [{code: pdf_not_extracted, ...}]`，写入 `uncertainty`（`kind: pdf_not_extracted`）、高优先级人工复核与 `cross_document_summary.gaps`，状态降为 `partial`。离线工具不做 OCR；扫描版 PDF 或提取失败时请先把文本转为 UTF-8 `.txt`/`.json` 再放进语料目录或用 `--extra-dir` 重跑（见 `SKILL.md` 的限制与异常处置）。

## 7. 跨文档综合层字段（`cross_document_summary` 与 `report.md`）

- 21 个规范字段经抽取、归一后进入 `comparison_matrix` 单元格与 `evidence[]`；再由 `comparability`（可比性与池化）、`conclusion_alignment`（主题关系）、`conflicts`、`unreported`、`coverage` 与 `uncertainty` 确定性派生出 `divergences` 与 `cross_document_summary`。
- `cross_document_summary` 顶层为 `note`、`consensus[]`、`disagreements[]`、`gaps[]`、`open_questions[]`、`confidence`；共识与分歧条目引用 `evidence_id` 并带逐字 `quote`（分歧另有 `juxtaposed_evidence[]` 并排证据与 `attribution_dimensions`），开放问题全部 `is_uncertain: true`、`status: insufficient_evidence`，置信度为规则启发式（`level` + `basis`）。结构、缺口类型与置信度规则见 `comparability.md` §13。
- `report.md` 是 `cross_document_summary` 的五节可读渲染（1 范围与任务 / 2 文档清单 / 3 跨文档共识 / 4 分歧与冲突归因 / 5 缺口、不确定性与人工复核），与 `result.json` 同源、确定性生成；`verify` 的 `cross_document_summary_consistent` 会按结果重算并严格比对。
