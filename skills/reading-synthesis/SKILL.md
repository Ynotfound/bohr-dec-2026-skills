---
name: reading-synthesis
description: "多篇研究论文的可追溯比较与综合：读取 /input 下的 task.md、case.json（或 comparison-workorder.json）与语料（JSON/JSONL/TXT/Markdown，PDF 尽力提取文本），按统一字段字典逐篇抽取并保留 source_document_id、paragraph_id、page 页码与逐字原文引文；先做任务/指标/单位/材料/目标物/数据集/条件的可比性判定，再只在可池化组内做定量综合；输出跨文档综合（共识、并排分歧证据、冲突归因、缺口、显式标注不确定的开放问题与启发式置信度）、comparison_matrix、comparability、coverage、divergences、evidence、uncertainty、human_review、change_records 与增量更新血缘，并可用独立 verify 重算校验。触发条件：多篇论文对比表、共同字段比较矩阵、方法/条件对齐、结论一致性或冲突解释、跨文档证据整合、多文档证据综合工作单。English keywords: multi-paper comparison, cross-document synthesis, comparison matrix, comparability check, conflict attribution, evidence locators, coverage statistics, divergence report, page locators, traceable synthesis, verifiable output contract."
---

# reading-synthesis · 多篇论文比较与综合

离线、确定性、仅 Python 3.8+ 标准库的工具型 Skill：把同一研究问题下的多篇论文落到同一套字段上，逐格保留原文定位，先判定可比性再做定量综合，明确区分“原文说了什么”与“综合推断出什么”，并给出跨文档共识/分歧/缺口/开放问题。

## 0. 主流程（先读这一节）

输入在 `/input`，产物在 `/app/output`。**一条命令**即可完成读取 → 抽取 → 比较 → 综合 → 自检：

```sh
python -B -X utf8 /skills/weekly-skill/scripts/synth.py auto
```

（不带参数等同于 `auto`；默认读 `/input`、写 `/app/output`。若 `/input` 没有工作单，auto 还会探查 `/app/work` 与 `/app/work/input`，并用 `task.md` + 语料自动派生工作单。）

建议按下面 5 步做，**先落盘诚实结果，再人工阅读补强**：

1. **探查真实输入（不要假设只有 case.json）**：先列目录再决定，例如
   `python -B -X utf8 -c "import os; [print(os.path.join(r, f)) for r, _, fs in os.walk('/input') for f in sorted(fs)]"`
   以及 `ls -la /input /app/work 2>/dev/null`。常见组合：`/input/comparison-workorder.json` 或 `/input/case.json`（二者必有其一，或由 `task.md` 派生）+ `/input/task.md` + 语料目录（`corpus/`、`papers/`、`documents/` 或直接散在 `/input`；文件可能是 `.json` 多文档包、`.jsonl`、`.txt`、`.md`、`.tex` 或 `.pdf`）。完整阅读 `task.md`。
2. **立即运行 `auto`**：此时已写出 `/app/output/result.json`（含 `case_id` 与 `output_contract` 全部字段）、`report.md`、`verification.json`、`spotcheck.json`。若规则没抽到某些格、PDF 取不到文本、或状态是 `partial`/`failed`，这也是**诚实结果**，已可交付；不要让它变成空文件或编造值。
3. **人工阅读语料做一次校对补强（最关键的一步）**：看 `auto` 摘要里的 `curation`（`top_cells_to_verify` 按文档列出高风险关键格的值、段落号、页码、证据 ID 与截断引文；`what_to_check_first` 是核对要点；`documents_missing_core_cells` 列出缺核心格的文档）与 `/app/output/report.md`，逐篇对照语料原文。规则层是第一步，既可能**漏抽**（改写表述、表格、非英文），也可能**读错**（把引言里的背景材料/背景污染物、对照样品值或小节标题当成主格），所以关键格都要核对：材料、目标污染物、指标、数值与单位、pH/温度/浓度/时间/光照、方法、数据集、结论方向、局限、预算。把规则漏掉或读错的关键格写成显式标注，覆盖同名规则格，保存到 `/app/work/annotations.json`（`auto` 会自动发现它），再运行同一条 `auto` 命令。`quote` 必须是该段落原文的连续子串，否则会被拒绝并记入 `annotations_rejected`。示例：

```json
[{"source_document_id": "doc-a", "paragraph_id": "p003", "field": "value", "value": 92.5,
  "unit": "%", "quote": "achieved 92.5% degradation of methylene blue within 60 min"}]
```

4. **再运行一次 `auto`**：标注会覆盖同名规则格并与其余规则格一起参与可比性/冲突/综合计算，随后自动 `verify`（23 项）与 `spotcheck`。确认摘要里 `verification_ok: true`、`annotations_rejected: 0`。
5. **最终答复**：按 §5 末尾要点向用户简报（`status`、输出文件、覆盖度与缺失、主要共识/分歧及归因、被排除的不可比/重复文档、未报告项、需要人工确认的事项）。全部产物已在 `/app/output`。

硬性提醒：`case_id` 必须保留（工作单显式 `case_id` 优先，其次 `task.md` 中的 `case_id`，否则为工作单文件名主干）；`output_contract` 的**每个**字段都要出现在 `result.json` 顶层并保持类型（已映射的按别名/模糊对齐为同一内容，无法映射的写 `null` 并记入 `contract_gaps`，状态降为 `partial`）；不要把多篇论文写成逐篇摘要，`comparison_matrix` 必须是跨文档共同字段矩阵。

## 1. 适用场景

- 输入：`/input/case.json`（或 `/input/comparison-workorder.json`）、`/input/task.md` 与 `/input` 下的语料目录（文档也可内联在工作单里）。
- 平台约定：Skill 位于 `/skills/weekly-skill`；最终结果写到 `/app/output/result.json`（含原 `output_contract` 全部字段与 `case_id`），硬性上限 ≤50 个 UTF-8 文本文件、单文件 ≤500KB、合计 ≤2MB。
- 任务族：光催化/吸附/材料性能对比、方法矩阵、指标与条件对齐、跨论文结论核对等任何多文档比较与整合；字段字典按 `fields` 扩展（见 `references/fields.md`）。

## 2. 读材料（不要假设内容）

1. 列出 `/input` 全部文件（含子目录），完整阅读 `/input/task.md`；若存在 `/input/comparison-workorder.json` 一并读；否则读 `/input/case.json`。**不要假设文件名固定**：以实际探查到的为准（`*workorder*.json`、`*case*.json` 等；`task.md` 也可能叫 `TASK.md`/`task.txt`）。
2. 区分“工作单”和“语料文档”：`task.md`、`case.json`、`comparison-workorder.json`、`gold.json`、`README` 等不是语料（扫描语料时会自动跳过）。
3. 从 `task.md` / 工作单识别：`case_id`（含 `"case_id": "..."` 这类 JSON 写法）、目标字段组、`output_contract` 字段名（工具会自动从 `task.md` 的 `output_contract` 代码块、标题小节（含 `## 输出要求` / `## Output format` 等）下的项目符号列表与 Markdown 表格、以及 `case_id:` 行提取并合并；工作单显式 `case_id` 优先）、汇率/容差/预算约束。
4. 语料形态容错：多文档 JSON 包、单文档对象（`paragraphs` 数组或 `pages` 页数组，`pages` 支持 `{"page","text"}` 或纯字符串）、JSONL、纯文本/Markdown/TeX（无空行时按行聚合成段落块）、PDF（尽力提取文本）。单文档只有整段长文本（`text`/`content`/`full_text`/`raw_text`/`fulltext`/正文 等键）时，若含空行或 `\f` 分页会自动切成多段（分页时保留 `page`），便于逐段定位引文。不符合已知结构的 JSON 文档会被“按路径展平字符串叶子”为段落并记 `json_flattened_fallback` 注记，而不是静默丢弃。工作单里的文档引用可写相对路径、文件名或省略扩展名的主干（在 `/input`、`corpus_dir` 与子目录内不区分大小写解析）。

## 3. 默认流程：auto（零参数即可运行）

```sh
# 读 /input（自动发现 case.json / comparison-workorder.json / task.md 与语料），写 /app/output
python -B -X utf8 /skills/weekly-skill/scripts/synth.py auto
# 等价：python -B -X utf8 /skills/weekly-skill/scripts/synth.py   （无参数也进入 auto）
# 调试或非默认路径：
python -B -X utf8 /skills/weekly-skill/scripts/synth.py auto --input /input --output /app/output [--annotations FILE]
```

`auto` 做什么：

1. 按顺序寻找 `comparison-workorder.json` → `case.json` → `*workorder*.json`/`*case*.json`（默认输入目录找不到时再探查 `/app/work`、`/app/work/input`）；都没有时用 `task.md` + 语料自动派生工作单（写 `<output>/workorder.derived.json`，不改 `/input`）。
2. 自动加载同目录 `task.md` 并合并契约字段与 `case_id`；递归扫描语料（跳过输出目录、`task.md`、`gold.json`、`__pycache__` 等）；工作单引用解析失败或没有引用时回退扫描工作单所在目录。PDF 依次尝试 `pdftotext`/`pypdf`/`PyPDF2`/`PyMuPDF (fitz)`/`pdfplumber`/`pdfminer`（若环境中可用，并检查提取文本质量），失败则记为 `needs_text`。
3. 运行流水线并**立即写出**：`result.json`、`comparison_matrix.md`、`evidence_cards.md`、`report.md`（五节结构化报告：范围与状态 / 文档清单 / 跨文档共识 / 分歧与冲突归因 / 缺口、不确定性与人工复核）。
4. 在同一次调用内做独立复核与抽检，写出 `verification.json`、`spotcheck.json`，并把摘要附到 `result.json["verification"]`。任何输入错误都会写出结构完整、状态诚实的 `failed` 结果并退出 0（便于平台取回结果）。
5. 自动发现标注：`/app/work/annotations.json` → `<input>/annotations.json` → `<output>/annotations.json`（也可 `--annotations FILE`）。打印的摘要含 `curation`（`top_cells_to_verify` 逐文档列出需要核对的关键格及其段落/页码/引文/证据 ID、`what_to_check_first` 核对要点、哪些文档还缺核心格、标注文件路径与字段格式示例、重跑命令）以及 `annotations_applied`/`annotations_rejected` 计数。

## 4. 运行步骤（分步调试/复核）

```sh
# 1) 只读体检：文档列表、列映射、契约字段、警告（不写文件；--input 可按 /input 自动发现）
python -B -X utf8 /skills/weekly-skill/scripts/synth.py inspect [<workorder>] [--input DIR] [--corpus DIR]
# 2) 仅运行流水线并写 result.json + 三份 md
python -B -X utf8 /skills/weekly-skill/scripts/synth.py run <workorder> <outdir> [--corpus DIR] [--annotations FILE]
# 3) 独立复核并写 verification.json（通过退出 0；默认 workorder/result 可省略用 /input 与 /app/output）
python -B -X utf8 /skills/weekly-skill/scripts/synth.py verify [<workorder>] [<result.json>] [--out FILE]
# 4) 语料增删改后重跑，记录与上一版 result.json 的增量血缘 update_lineage
python -B -X utf8 /skills/weekly-skill/scripts/synth.py update <previous_result.json> <workorder> <outdir>
# 5) 确定性抽检：按种子抽取已报告格，现场核对引文偏移与证据记录
python -B -X utf8 /skills/weekly-skill/scripts/synth.py spotcheck [<workorder>] [<result.json>] [-n 5] [--seed 0]
# 6) 紧凑摘要：逐文档列出已报告格（值 + 段落/页码/证据 ID + 引文）、未报告列、可比性、主题、分歧、缺口与复核项，可直接作为最终答复依据（带 result 路径读现成结果；不带则按 /input 现跑；加 --out 另存 .md）
python -B -X utf8 /skills/weekly-skill/scripts/synth.py digest [<result.json>] [--out FILE]
# 7) 自造样例与朴素基线对照
python -B -X utf8 /skills/weekly-skill/scripts/synth.py demo <outdir>
python -B -X utf8 /skills/weekly-skill/scripts/synth.py compare --out /tmp/rs-compare.json
```

工作单常用键：`case_id`、`task`、`fields`、`output_contract`（对象/字段名列表/带 `required` 的嵌套对象均可）、`corpus_dir`、`documents`/`papers`/`corpus`、`exchange_rates`、`tolerances`。语料含 PDF 且环境无法提取时，可按 §7 人工提供真实文本 JSON 后重跑。

**流水线要点**

1. **对得齐**：按字段字典映射到 21 个规范字段，记录 `field_definitions`；归一化 material/target/metric/dataset/baseline 与单位（g/L→mg/L、K→°C、h→min、min^-1 统一等）。
2. **填得准**：每格带 `source_document_id`、`paragraph_id`、`char_start`/`char_end`、逐字整句 `quote`、`evidence_id` 与归一化算式；有页信息时带 `page`；未报告写入 `unreported`，绝不插值。
3. **说得清**：逐对可比性（`poolable` / `comparable_with_conditions` / `noncomparable` / `duplicate` / `insufficient_data`），只在 `poolable` 团内池化；按主题给出一致/冲突/部分/单研究关系并把冲突归因到材料、条件子维度、对照、数据集、方法或预算；逐对维度差异汇总为 `divergences`。
4. **综合得出**：`cross_document_summary` 给出共识（同向结论+限定语+逐字证据）、分歧（并排双方证据、归因维度）、缺口（未报告字段、非可比对、重复版本、池化 caveat、偏题/无文本文档）、开放问题（全部 `is_uncertain: true`、`status: "insufficient_evidence"`）与启发式置信度 `confidence`。
5. **查得回**：`evidence[]`、`coverage`（整体/字段组/逐文档/主题/缺失）、`verify` 独立重算并核对 23 项检查（含 `cross_document_summary_consistent` 与 `honest_status_consistent`）。

## 5. 复核

- 先看 `auto` 打印的摘要与 `/app/output/report.md`：`status`/`status_reason` 是否诚实、`coverage.overall`（覆盖率/缺失）、`divergences.summary`、`cross_document_summary` 的共识/分歧/缺口/开放问题/置信度与人工复核项是否符合语料。
- 需要人工抽检时运行 `spotcheck`：给出段落原文、页码与 `char_start:char_end` 现场核对；`ok: false` 退出码 1，应回到语料/标注排查。
- 规则抽取有遗漏或误读时，在 `/app/work/annotations.json` 写显式标注（必须逐字引用原文；验证不通过的会被拒绝并降级状态），再运行 `auto`（自动发现该文件）或 `run --annotations` 与 `verify --annotations`；标注会覆盖规则格，字段名与写法见 `references/fields.md` 的标注示例。
- 语料增删改时用 `update <上一版 result.json> <workorder> <outdir>`：`update_lineage` 列出新增/删除/修改/未变文档、哈希变化、证据 ID 复用/重排与覆盖度变化。
- 永远不要手改 `/app/output/result.json` 去“通过”校验；`verify` 失败时应修正语料/标注/工作单并重跑。
- 最终答复说明：`status`、输出文件、覆盖度与缺失、主要共识/分歧及其归因、被排除的不可比或重复文档、未报告项与需人工确认事项。

## 6. 输出契约

`/app/output/result.json` 顶层固定包含（并按 `output_contract` 别名/模糊对齐，见 `references/comparability.md`）：

- `case_id`、`status`（`success|partial|insufficient_corpus|failed`）、`status_reason`、`task_summary`
- `inputs`（文档、请求字段、矩阵列、汇率、容差、警告、缺失、标注统计、`task_md` 摘录与提取到的契约字段）
- `field_definitions`、`comparison_matrix`（`columns`/`rows[].cells`/`summary`）、`comparability`（`pairs`/`groups`/`excluded`/`not_pooled`/`summary`）、`conclusion_alignment`（`topics`/`version_checks`）、`conflicts`
- `divergences`、`coverage`、`cross_document_summary`（`consensus`/`disagreements`/`gaps`/`open_questions`/`confidence`）
- `synthesis`（`claims_from_papers` 原文主张 `is_inference:false`、`cross_document_inferences` 综合推断 `is_inference:true`、`quantitative_synthesis`、`not_supported`）
- `evidence`（带 `page`/偏移）、`unreported`、`uncertainty`、`human_review`、`change_records`、`annotations_rejected`、`update_lineage`、`multi_document_comparison`、`verification`
- `contract_mapping`（`mapped` 含 `match: exact|alias|fuzzy`、`gaps`、`contract_fields`）、`contract_gaps`；别名示例：`five_section_report`/`report_md`/`summary_of_findings`/`recommendations`/`open_questions` → `cross_document_summary`、`evidence_cards`/`sources` → `evidence`、`uncertainty_notes`/`limitations`/`notes`/`caveats`/`risks` → `uncertainty`、`method_matrix`/`comparability_checks`/`materials`/`methodology`/`pollutants`/`budget` → `comparability`、`missing_items`/`gaps` → `unreported`、`run_log` → `change_records`、`status_notes` → `status_reason`、`coverage_summary`/`completeness` → `coverage`、`divergence_report` → `divergences`、`lineage` → `update_lineage`、`analysis`/`results`/`detailed_analysis` → `synthesis`、`description`/`question` → `task_summary`、`consistency_check` → `conclusion_alignment`。`output_contract` 为对象时，`format`/`type`/`version`/`required` 等元数据键及长描述性 `description`/`notes`（>48 字符或含换行/句号）不当作字段，短值或空串的同名键仍视为字段；无法映射的字段写为 `null`、记入 `contract_gaps` 并降级为 `partial`，绝不编造

同时写出：`comparison_matrix.md`、`evidence_cards.md`、`report.md`（五节：范围与状态、文档清单、跨文档共识、分歧与冲突归因、缺口/不确定性/人工复核）、`verification.json`、`spotcheck.json`，全部 UTF-8 文本。

## 7. 限制与异常处置

- **PDF**：优先尝试环境可用工具（`pdftotext` / `pypdf` / `PyPDF2` / `PyMuPDF (fitz)` / `pdfplumber` / `pdfminer`，或环境变量 `RS_PDFTOTEXT`），都不可用时回退到纯标准库解析（未压缩或 FlateDecode 压缩的内容流，支持 `Tj`/`TJ`/`'`/`"` 与转义/十六进制字符串，工具名 `stdlib`），并校验提取文本非空、非乱码；成功则逐页（`\f` 分页）保留页码并记 `pdf_text_extracted` 注记，失败记为 `needs_text`、状态 `partial`、高优先级复核与 `pdf_not_extracted` 缺口/开放问题。需要时可把 PDF 真实文本写成 `/app/work/corpus/<主干>.json`（`{"source_document_id","title","paragraphs":[{"paragraph_id","text"}]}`）并在派生工作单里指向它后重跑；只写 PDF 里实际有的文字，不猜测。
- **偏题/无核心字段文档**：文档有段落但 task/material/target/value/direction 一个也抽不到，且除标题 `question` 外至多只有 1 类其它字段（近乎偏题/空白）时，记为 `possibly_off_topic` 不确定性/缺口与 medium 复核，状态降为 `partial`。若已抽出多类其它字段（如方法、条件、数据集、结论）只是核心格没被规则命中，则记 `sparse_extraction` 不确定性/缺口与 medium 复核，**不**强制降级；核心空格保持未报告并建议用标注补全。
- **未知 JSON 结构**：文档 JSON 不符合已知模式（无 `paragraphs`/`pages`/`text` 等）时，按 JSON 路径把字符串叶子展平为段落（`paragraph_id` 取路径名）并记 `json_flattened_fallback` 注记；若展平后仍无文本则按 `empty_document` 处理。
- **纯文本无空行**：`.txt`/`.md` 的每个分页只有一段（无空行）且 ≥3 行、行长中位数 ≥30 时，按句末标点聚合为段落块，避免整页粘成一段影响引文与偏移定位。
- **诚实状态**：`verify` 的 `honest_status_consistent` 禁止在文档缺文本/乱码/空段落、契约缺口、标注被拒或有效文档 <2 时返回 `success`；`failed` 时不得声称已做多文档比较。
- **图表/图片**：无法离线读取；字段记未报告并在 `uncertainty` 说明，不估算。
- **同一论文多版本/重复**：同 `study_key` 或正文完全相同即视为同一研究；规范版本进入综合，其余列入 `comparability.excluded` 并生成复核（数值/方向不一致为 high）；两版都保留在矩阵。
- **空文件/空文档/乱码**：零字节或空段落记为 `empty_document`；坏 JSON/JSONL 行记警告并继续；`\ufffd`/控制字符占比 >5% 标 `garbled: true` 并降级 `partial`。
- **超长文本与带空格/非 ASCII 路径**：长段落按句界定位保留完整偏移；单字段长文本按空行/分页切段；路径含空格或中文可正常运行。`auto` 摘要单次输出约数 KB（含 `curation.top_cells_to_verify` 截断引文），不会倾倒完整 `result.json`；`result.json` 内容本身不做截断，全部格与引文都在文件中。
- **矛盾无法归因/单位无法换算**：保留 `attributed: false` 与冲突记录并请人工判断；无法换算时保留原单位、说明原因并生成复核（可在 workorder 提供 `exchange_rates` 后重跑）。
- **单篇或空语料**：不足两篇独立文档 → `insufficient_corpus`；无文档/无段落 → `failed`；不把单篇包装成多文档比较。
- **坏输入**：坏 workorder 时写出结构完整 `failed` 结果并退出 0；`verify` 给出可读诊断或退出码 1；`auto` 遇空输入目录也写出诚实 `failed` 结果与 `verification.json`；`update` 读不到上一版时输出 `failed` JSON 并退出 1。

## 8. 合成示例（虚构，非官方案例）

`assets/demo/`：5 篇虚构光催化论文摘录（ZnO/MB 预印本 v1 与正式版 v2、ZnO 纳米棒/MB、TiO2 P25/MB、g-C3N4/MO）。自测：5×21=105 格（97 已报告/8 未报告）；仅 `demo-2021-zno-mb` 与 `demo-2022-zno-mb-uv` 进入 G1（降解率均值 90.25 percent，n=2；速率常数均值 0.01875 min^-1，n=2）；预印本为旧版本重复且数值不一致；MB 主题冲突归因到材料、条件与对照；40 条证据、15 条原文主张、9 条综合推断、2 条冲突、10 条不确定性、9 条人工复核；`cross_document_summary` 含 2 条分歧（并排引文）、12 条缺口、5 个开放问题；`verify` 23 项全过。`gold.json` 为自造夹具。`assets/stress/`：4 篇虚构文档（含相同正文副本与中文 `\f` 分页 TXT），84 格（81 已报告/3 未报告），G1 降解率均值 92 percent、速率常数均值 0.022 min^-1，C01 归因到材料/条件/方法/预算；33 条证据、12 条主张、9 条推断、1 条冲突、8 条不确定性、6 条复核、3 条未报告；`verify` 23 项全过，`spotcheck` 通过。以上均为虚构样例，不代表任何官方案例或官方评分。
