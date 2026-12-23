---
name: reading-synthesis
description: "多篇研究论文的可追溯比较与综合：读取 /input 下的工作单与语料（JSON/JSONL/TXT/Markdown，PDF 需先提取文本），按统一字段字典逐篇抽取并保留 source_document_id、paragraph_id、page 页码与逐字原文引文，先做任务/指标/单位/材料/目标物/数据集/条件的可比性判定，再只在可池化组内做定量综合，输出一致/分歧/不可比标注、维度级分歧清单、冲突归因、覆盖度统计（覆盖率/缺失项/字段组/逐文档）、原文主张与综合推断的区分、证据定位、不确定性、人工复核清单、增量更新血缘与可复算校验。触发条件：多篇论文对比表、共同字段比较矩阵、方法/条件对齐、结论一致性或冲突解释、跨文档证据整合、多文档证据综合工作单。English keywords: multi-paper comparison, cross-document synthesis, comparison matrix, comparability check, conflict attribution, evidence locators, coverage statistics, divergence report, page locators, traceable synthesis, verifiable output contract."
---

# reading-synthesis · 多篇论文比较与综合

一个离线、确定性的工具型 Skill（仅 Python 3.10+ 标准库）：把同一研究问题下的多篇论文落到同一套字段定义上，逐格保留原文定位，先判定可比性再做定量综合，明确区分“原文说了什么”与“综合推断出什么”。

## 1. 适用场景

- 输入是一份比较工作单（`/input/comparison-workorder.json` 或 `/input/case.json`）与一个论文语料目录（也可能文档内联在工作单里），要求交付共同字段比较矩阵、可比性判定、结论一致性与冲突解释、证据定位、不确定性与人工复核。
- 平台运行约定：Skill 位于 `/skills/weekly-skill`，原始输入为 `/input/case.json`、`/input/task.md` 及 `/input` 下的语料；在 `/app/work` 工作；最终结果写入 `/app/output/result.json`（含原 `output_contract` 全部字段与 `case_id`）。
- 适用任务族：光催化/吸附/材料性能对比、方法矩阵、指标与条件对齐、跨论文结论核对等任何“多文档比较与整合”工作单；不限于化学领域，字段字典可按 `fields` 扩展（见 `references/fields.md`）。

## 2. 先读材料（不要假设内容）

1. 列出 `/input` 的全部文件（含子目录），完整阅读 `/input/task.md`；若存在 `/input/comparison-workorder.json` 一并阅读；再读 `/input/case.json`。若 `/input/environment/resources.yaml` 存在，查看已预装的 PDF/文本工具。
2. 识别文档集合：`/input` 下的 JSON / JSONL / TXT / Markdown / PDF。逐个确认它们是“工作单”还是“语料文档”；不要把 `task.md` 当成论文。
3. 识别任务要求：目标字段组（对象、数据、方法、条件、指标、结论、局限）、输出契约字段名（`output_contract` 或 `task.md` 表格中的字段）、`case_id`、任何汇率 / 容差 / 预算约束。

## 3. 选择工作单并映射到工具

| 观察到的情况 | 做法 |
| --- | --- |
| `/input/comparison-workorder.json` 是含 `case_id`/任务/字段/契约 的对象 | 直接作为 `<workorder>` |
| 只有 `/input/case.json`，且含上述键（或把它们包在 `workorder`/`case`/`input` 里） | 直接作为 `<workorder>` |
| 语料在 `/input` 顶层（JSON/TXT 等） | 工具默认扫描 workorder 所在目录并跳过 `task.md`；也可显式 `--corpus /input` |
| 语料在子目录（如 `/input/corpus`、`/input/papers`） | 加 `--corpus /input/<子目录>`；若语料分散在多个子目录，在 `/app/work/workorder.json` 的 `documents` 里列出各文件路径 |
| `case.json` 缺少字段/契约（只在 `task.md` 里写了要求） | 用 Python 标准库在 `/app/work/workorder.json` 写一份派生工作单：保留原 `case_id`，把 `task.md` 的任务描述与字段/契约字段名补进 `task`、`fields`、`output_contract`，并用 `documents`/`corpus_dir` 指向语料。不要改动原始 `/input` 文件 |
| 语料含 PDF | 先照常 `run`：PDF 会记为 `needs_text` 并按“已知限制”处理；若环境能读取 PDF，按 §7 提取文本后重跑 |

`<workorder>` 支持的常用键（未列出的键会被忽略，未知列名按动态字段处理）：`case_id`、`task`、`fields`、`output_contract`（对象或字段名列表）、`corpus_dir`、`documents`/`papers`/`corpus`（路径或内联文档对象）、`exchange_rates`（如 `{"CNY": 0.14}`）、`tolerances`（`relative`、`ph`、`temperature`）。

## 4. 运行步骤

所有命令加 `-B` 以免产生缓存文件；工作目录 `/app/work`，先尽早把诚实的结果写到 `/app/output`，再逐步完善。

```sh
# 1) 只读体检：文档列表、列映射、契约字段、警告（不写文件）
python -B -X utf8 /skills/weekly-skill/scripts/synth.py inspect <workorder> [--corpus DIR]

# 2) 运行完整流水线，写出 result.json、comparison_matrix.md、evidence_cards.md
python -B -X utf8 /skills/weekly-skill/scripts/synth.py run <workorder> /app/output [--corpus DIR] [--annotations /app/work/annotations.json]

# 3) 独立复核（重新抽取/重算/比对），写出 verification.json；通过时退出码 0
python -B -X utf8 /skills/weekly-skill/scripts/synth.py verify <workorder> /app/output/result.json [--corpus DIR] [--annotations /app/work/annotations.json] [--out /app/output/verification.json]

# 4) 可选：语料增删/修改后重跑，并记录与上一版 result.json 的增量血缘（update_lineage）
python -B -X utf8 /skills/weekly-skill/scripts/synth.py update <previous_result.json> <workorder> /app/output [--corpus DIR]

# 5) 可选：确定性抽检样格，现场核对引文偏移与证据记录（写 spotcheck.json；失败退出码 1）
python -B -X utf8 /skills/weekly-skill/scripts/synth.py spotcheck <workorder> /app/output/result.json [-n 5] [--seed 0] [--out /app/output/spotcheck.json]
```

`run` 打印摘要 JSON（`status`、矩阵计数、可池化组与池化统计、排除的重复、未池化文档、各主题关系、冲突、`coverage`、`divergences`、证据/不确定性/复核条目数、校验摘要）并以退出码 0 结束；即使 workorder 损坏也会写出结构完整的 `failed` 结果。`inspect`/`run`/`verify`/`update`/`spotcheck` 的详细规则见 `references/comparability.md`。

流水线做什么（对应评分关注点）：

1. **对得齐**：按字段字典把每篇论文的取值映射到同一套规范字段，记录 `field_definitions`；`material`、`target`、`metric`、`dataset`、`baseline` 归一化（如 methylene blue → `mb`，TiO2 P25 → `tio2`，g/L → mg/L，K → °C，h → min，min^-1 / h^-1 / s^-1 → min^-1）。
2. **填得准**：每个单元格都带 `source_document_id`、`paragraph_id`、`char_start`/`char_end`、逐字整句 `quote`、`evidence_id` 与归一化算式；文档提供页信息时（JSON 的 `page`/`page_number`/`pageNo`/`页码` 等键、TXT/Markdown 的 `\f` 分页、或 `page-3-p1` 形式的 `paragraph_id`）还带 `page`，并同步写入 `evidence[].page` 与 claims；未报告字段写入 `unreported`，绝不插值；空文档、乱码与同文副本均显式记录（见 §7）。
3. **说得清**：先做逐对可比性判定（`poolable` / `comparable_with_conditions` / `noncomparable` / `duplicate` / `insufficient_data`），只在 `poolable` 团内池化；结论按主题给出 `consistent` / `conflict` / `partial` / `single_study` 等关系，冲突归因到材料、条件子维度（pH/温度/浓度/投加量/时间/光源）、对照、数据集、方法或预算；额外的逐对分歧汇总为 `divergences`（维度、严重度、双方值与证据引用）。
4. **查得回**：`evidence[]` 汇总全部定位；`coverage` 给出整体/字段组/逐文档/主题覆盖与缺失项；`verify` 用记录重算并核对引文与页码、计数、池化不变量、覆盖度、分歧清单、增量血缘、契约字段与推断标记。

## 5. 复核与人工修正

- 先看 `run` 摘要与 `/app/output/comparison_matrix.md`：`status_reason` 是否可接受、`coverage.overall`（覆盖率/缺失项）、`divergences.summary`（逐对分歧维度）、`pairs` 状态与 `caveats` 是否符合语料；证据章节逐条列出段落、页码与偏移。
- 需要人工抽检时运行 `spotcheck`：它按种子确定性抽取已报告单元格，给出所在段落原文、`paragraph_text` 与页码，并现场核对 `char_start:char_end` 是否等于 `quote`；`ok: false` 时退出码为 1，应回到语料/标注排查而不是手改结果。
- 规则抽取有遗漏或误读时，在 `/app/work/annotations.json` 写显式标注（格式与校验规则见 `references/fields.md` §5：必须逐字引用原文，验证不通过的会被拒绝并降级状态），再 `run ... --annotations` 与 `verify ... --annotations`。
- 语料在任务过程中有增删改时，用 `update <上一版 result.json> <workorder> <outdir>` 重跑：`update_lineage` 列出新增/删除/修改/未变文档、内容哈希变化、证据 ID 复用或重排与覆盖度变化，`change_records` 首条记录 `update_from_previous`。
- 永远不要手改 `/app/output/result.json` 去“通过”校验；`verify` 失败时应修正语料/标注/工作单并重跑。
- 面向用户的最终答复里说明：`status`、输出文件路径、覆盖度与缺失项、主要一致/冲突结论及其归因与显著分歧、被排除的不可比或重复文档、未报告项与需人工确认的事项。

## 6. 输出契约

`/app/output/result.json` 顶层固定包含（同时按 `output_contract` 对齐，见 `references/comparability.md` §7）：

- `case_id`、`status`（`success|partial|insufficient_corpus|failed`）、`status_reason`、`task_summary`
- `inputs`（文档清单、请求字段、矩阵列、交换率、容差、语料警告、缺失文档、标注应用/拒绝计数）
- `field_definitions`（21 个规范字段的定义与取值规则）
- `comparison_matrix`（`columns`、`rows[].cells`（已报告格含 `quote`、`char_start`/`char_end`、`page`、`evidence_id`、`normalization`）、`summary`：文档数/列数/格数/已报告/未报告/不变量检查）
- `comparability`（`tolerances`、`dimension_rules`、`pairs`、`groups`（含 `pooled` 统计）、`excluded`（重复/版本）、`not_pooled`、`comparable_clusters`、`summary`）
- `conclusion_alignment`（`topics`、`version_checks`）、`conflicts`（`conclusion_conflict`、`version_conflict`）
- `divergences`（逐对维度差异 `items`（`D01`…，含 `severity`、双方值、证据引用、条件子维度）与 `summary`）、`coverage`（`overall`、`field_groups`、`documents`、`per_document`、`topics`、`missing`）
- `synthesis`（`claims_from_papers`（`is_inference: false`，带 `page`）、`cross_document_inferences`（`is_inference: true`）、`quantitative_synthesis`、`not_supported`）
- `evidence`（含 `page` 与字符偏移）、`unreported`、`uncertainty`、`human_review`、`change_records`、`annotations_rejected`、`update_lineage`（普通 `run` 为 `null`，`update` 填充）、`multi_document_comparison`、`verification`
- `contract_mapping`（`mapped` 含 `match: exact|alias|fuzzy`、`gaps`、`contract_fields`）、`contract_gaps`；别名含 `coverage_summary`/`completeness` → `coverage`、`divergence_report` → `divergences`、`lineage` → `update_lineage`；无法映射的契约字段写为 `null` 并降级为 `partial`，不编造内容

`run` 还会在 `/app/output/` 写 `comparison_matrix.md`（人读对比表，含 `## Divergences (dimension-level)` 与 `## Coverage`）与 `evidence_cards.md`（证据卡片，带段落/页码/字符区间）；`verify` 写 `verification.json`；`spotcheck` 写 `spotcheck.json`。这些都是 UTF-8 文本。

## 7. 限制与异常处置

- **PDF**：离线标准库不做 OCR/版式解析。PDF 记为 `needs_text: true`，状态 `partial`，并在 `status_reason`/`human_review` 点明。若运行环境能读取 PDF（用环境提供的工具或模型自身的文件阅读能力），把每篇 PDF 真实文本写成 `/app/work/corpus/<同文件名主干>.json`（`{"source_document_id": "<主干>", "title": "...", "paragraphs": [{"paragraph_id": "p1", "text": "..."}]}`，`paragraph_id` 用可复核的稳定编号，如 `p1` 或 `page-3-p1`），再写一份派生工作单 `/app/work/workorder.json`（保留原 `case_id`、`task`、`fields`、`output_contract`、`exchange_rates`、`tolerances`，把 `corpus_dir` 设为 `/app/work/corpus` 或 `documents` 指向这些 JSON）并重新 `run`/`verify`。只写 PDF 里实际有的文字，不要猜测缺失段落。
- **图表/图片**：无法离线读取；相关字段记为未报告并在 `uncertainty` 中说明，不估算数值。
- **同一论文多版本/重复**：`study_key` 相同即视为同一研究；规范版本进入综合，其余列入 `comparability.excluded` 并生成人工复核（数值/方向不一致为 high）；两版都保留在矩阵里。正文完全相同的不同文件即使没有 `study_id` 也会被识别为 `identical_content` 并继承同一 `study_key`，按 `same_version_copy` 处理，不计为两次独立证据。
- **空文件/空文档**：零字节 TXT 记为 `empty_document` 空文档（高优先级复核、状态 `partial`）；空/坏 JSON 或坏 JSONL 行只记 `failed to load ...` 警告并继续处理其他文档，不中断整次运行。
- **乱码/替换字符**：段落中 `\ufffd` 或控制字符占比超过 5% 时标记 `garbled: true`，写入 `uncertainty`（`garbled_text`）与高优先级复核，状态降为 `partial`；已抽取格保留但提示先修复文本。
- **超长文本与带空格路径**：长段落按句界定位并保留完整偏移；输入/语料/输出路径含空格或非 ASCII 字符均可正常运行。
- **结论矛盾且无法归因**：保留 `conflict` 记录与 `attributed: false`（或列出未消解差异），在 `human_review` 请人工判断，不强行给出谁对谁错。
- **单位无法换算**：如 mM、wt%、绝对质量 mg、未给汇率的非 USD 币种：保留原单位、在 `normalization.note` 说明原因并生成人工复核条目；可在 workorder 提供 `exchange_rates` 后重跑。
- **单篇或空语料**：不足两篇独立文档 → `insufficient_corpus`；无文档/无段落 → `failed`；不把单篇摘要包装成多文档比较（`multi_document_comparison.performed` 为 `false`）。
- **坏输入**：workorder 不是合法 JSON 时 `run` 仍写出 `failed` 结果并退出 0；`verify` 对坏输入给出可读诊断或退出码 1，不崩溃；`update` 读取不到上一版结果时输出 `failed` JSON 并退出 1。

## 8. 合成示例（虚构，非官方案例）

`assets/demo/` 是一组自造的光催化染料去除合成语料（5 篇虚构论文摘录：ZnO/MB 预印本 v1 与正式版 v2、ZnO 纳米棒/MB、TiO2 P25/MB、g-C3N4/MO），用于演示接口与核对数字，全部为虚构内容，不代表任何官方案例或评分：

```sh
python -B -X utf8 /skills/weekly-skill/scripts/synth.py demo /tmp/rs-demo        # 写 result.json、两份 md、verification.json
python -B -X utf8 /skills/weekly-skill/scripts/synth.py compare --out /tmp/rs-compare.json   # 朴素做法 vs 本 Skill
```

自测结果（demo）：5 篇 × 21 列 = 105 格（97 已报告 / 8 未报告）；仅 `demo-2021-zno-mb` 与 `demo-2022-zno-mb-uv` 进入可池化组 G1（降解率均值 90.25 percent，n=2；速率常数均值 0.01875 min^-1，n=2）；预印本被识别为旧版本重复且与正式版数值不一致；TiO2 与 g-C3N4 文档不可池化但保留；MB 主题存在结论冲突并归因到材料、pH/投加量/时间与对照差异；共 40 条证据定位、15 条原文主张、9 条综合推断、2 条冲突、10 条不确定性、9 条人工复核；`verify` 21 项检查全部通过。朴素做法把 5 篇的首个百分比直接平均得 85.52%，没有定位、冲突或排除记录。`assets/demo/gold.json` 是这份自造样例的期望值（自测夹具，不是平台答案）。

`assets/stress/` 是第二组自造压力样例（4 篇虚构文档：JSON 分页论文 A、正文完全相同的无标题副本、JSON 分页论文 B、含 `\f` 分页符与中文表述的 TXT 论文 C），同样全部为虚构，不代表任何官方案例或评分：

```sh
python -B -X utf8 /skills/weekly-skill/scripts/synth.py run assets/stress/workorder.json /tmp/rs-stress
python -B -X utf8 /skills/weekly-skill/scripts/synth.py verify assets/stress/workorder.json /tmp/rs-stress/result.json --out /tmp/rs-stress/verification.json
python -B -X utf8 /skills/weekly-skill/scripts/synth.py spotcheck assets/stress/workorder.json /tmp/rs-stress/result.json -n 4 --seed 7 --out /tmp/rs-stress/spotcheck.json
```

自测结果（stress）：4 篇 × 21 列 = 84 格（81 已报告 / 3 未报告，覆盖率 0.9643，7/7 字段组有报告，4 篇均有 page 定位）；副本 `stress-2021-zno-mb-copy` 由相同正文识别为 `identical_content` 并继承 `study-zno-mb`，按 `same_version_copy` 排除（数值同为 90%，`discrepancy: false`）；`stress-2020-zno-mb` 与 `stress-2021-zno-mb-films` 组成 G1（降解率均值 92 percent，n=2，范围 90–94；速率常数均值 0.022 min^-1，n=2，范围 0.020–0.024，带 `method unreported` caveat）；中文 TXT 论文 `stress-2022-tio2-mb` 的 55.3%、`negative:strong`、150 min、pH 4.5、1000 mg/L、水热、2 CNY 与 0.008 min^-1 均带页码抽取，因材料/条件/方法/预算差异仅保留不池化；MB 主题冲突 C01 归因到材料、条件（pH 7 vs 4.5、投加量 500 vs 1000 mg/L、时间 120 vs 150 min）、方法与预算（USD vs CNY 无汇率，未换算）；共 33 条证据、12 条原文主张、9 条综合推断、1 条冲突、8 条不确定性、6 条人工复核、3 条未报告项；`divergences` 11 条（budget 3、conditions 3、material 3、method 2，0 条 hard_blocking，覆盖 3 个文档对）；`verify` 21 项检查全部通过，`spotcheck` 对 4 个抽样格现场核对引文偏移与证据一致。`assets/stress/gold.json` 是这组压力样例的期望值（自测夹具）。
