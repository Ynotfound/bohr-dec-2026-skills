# reading-synthesis · 多篇论文比较与综合

作品目录见 `GITHUB_URL.txt`。离线、确定性、仅依赖 Python 3.8+ 标准库；用法见 `SKILL.md`，规则见 `references/fields.md` 与 `references/comparability.md`。

## 好任务

同一研究问题下的一组论文，各有自己的字段口径、单位、实验条件和版本。让模型直接写“综合结论”时，最常见的几类错误恰好对应题面关注的问题：把不同染料、不同催化剂、不同数据集的去除率放在一起平均（对不齐）；给出均值却说不清来自哪篇论文哪一段哪一页（查不回）；把同一论文的预印本与正式版、或正文完全相同的副本当作两次独立证据；把“降解率”与“去除率”、K 与 °C、g/L 与 mg/L 混为一谈（填不准）；结论矛盾时只说“存在分歧”而不指出差异来自材料、pH、投加量还是对照（说不清）；只给结论却不说覆盖了多少文献、哪些字段缺失（不完整）；任务书的输出契约在 `task.md` 里而不是工作单里，导致漏字段或改名字段（对不上）；语料增删改后无法说明结果如何变化。

这个 Skill 把多文档比较做成可复核的流水线：统一的 21 字段字典逐篇抽取并保留 `source_document_id`、`paragraph_id`、页码 `page`、逐字引文与字符偏移；先逐对判定可比性，只在可池化团内做定量综合；按主题给出结论关系并把冲突归因到具体条件维度；输出 `cross_document_summary` 把共识、并排分歧证据、缺口与显式标注不确定的开放问题集中呈现；输出维度级分歧清单与覆盖度统计；把原文主张与综合推断分别标记；未报告字段保持 `null` 并进入人工复核；自动合并 `task.md` 的输出契约与 `case_id`；支持增量更新血缘、确定性抽检与独立重算校验；`auto` 零参数即可在平台约定路径上运行。

## 好作品

核心入口是 `scripts/synth.py`（`auto` / `inspect` / `run` / `verify` / `update` / `spotcheck` / `digest` / `demo` / `compare`）。默认直接运行 `auto`，零参数读取 `/input` 并写 `/app/output`：

```sh
python -B -X utf8 /skills/weekly-skill/scripts/synth.py auto
python -B -X utf8 /skills/weekly-skill/scripts/synth.py inspect --input /input
python -B -X utf8 /skills/weekly-skill/scripts/synth.py verify
python -B -X utf8 /skills/weekly-skill/scripts/synth.py spotcheck -n 5 --seed 0
python -B -X utf8 /skills/weekly-skill/scripts/synth.py digest /app/output/result.json
python -B -X utf8 /skills/weekly-skill/scripts/synth.py update <上一版 result.json> <workorder> /app/output
```

`auto` 自动发现 `/input/comparison-workorder.json` 或 `/input/case.json`（都没有时由 `task.md` + 语料派生 `workorder.derived.json`，不改 `/input`），自动加载同目录 `task.md` 合并契约字段与 `case_id`（工作单显式 `case_id` 优先），递归扫描语料（跳过输出目录、`task.md`、`gold.json`、`README` 等，并跳过同名旧结果文件所在目录），一次写出 `/app/output/result.json`、`comparison_matrix.md`、`evidence_cards.md`、`report.md`（五节结构化报告）、`verification.json`、`spotcheck.json`，并用 `result.json["verification"]` 记录 23 项独立复核与抽检摘要。任何输入错误（缺失工作单、坏 JSON、空目录）都会写出结构完整、状态诚实的 `failed` 结果并退出 0，便于平台取回。分步命令仍可单独使用；`--corpus`/`--annotations`/`--extra-dir` 用于子目录语料、经逐字校验的人工标注与追加文档。

规则要点：

- **字段与定位**：21 个规范字段（对象、数据、方法、条件、指标、结论、局限）写入 `field_definitions`；每个矩阵单元格都带 `source_document_id`、`paragraph_id`、`quote`、`char_start`/`char_end`、`evidence_id`，数值格另带 `normalization`（raw、factor、offset、note、formula）；段落提供页码时（JSON 的 `page`/`page_number`/`pageNo`/`页码` 等键、TXT/Markdown 的 `\f` 分页、`page-3-p1` 形式段落 ID）单元格、`evidence[]`、claims、并排证据与共识证据都带 `page`，`verify` 逐条比对。
- **单位归一**：Decimal 运算，记录换算因子与公式：K → °C（−273.15）、h → min（×60）、g/L → mg/L（×1000）、h^-1 → min^-1（÷60）；mM、wt%、绝对质量保留原单位并说明；非 USD 币种仅在 workorder 提供 `exchange_rates` 时换算，否则保留原币种并生成人工复核。
- **可比性**：硬阻断维度 `task / target / metric_family / unit / dataset`，软维度 `material / conditions（pH、温度、浓度、投加量、时间与光源 energy）/ method / baseline / budget / metric_term`；文档对状态为 `poolable`、`comparable_with_conditions`、`noncomparable`、`duplicate` 或 `insufficient_data`。容差默认相对 10%、pH 0.3、温度 2 °C，可被 workorder 覆盖。
- **池化与版本**：只对 `poolable` 极大团内同一 `(metric_family, unit)` 计算 n、均值、最小/最大值，并附 `caveats`；同一 `study_key` 的文档只让规范版本进入综合，副本留在矩阵并列入 `comparability.excluded`，数值或方向不一致时生成高优先级人工复核与 `version_conflict`。正文完全相同的不同文件自动识别为 `identical_content` 并继承同一 `study_key`，按 `same_version_copy` 处理。
- **冲突与分歧**：主题（目标物）级别给出 `conflict` / `consistent` / `partial` / `partial_same_direction_context_differs` / `single_study`；冲突记录列出正反双方证据 `juxtaposed_evidence`（含极性、强度、段落、页码、逐字引文、证据 ID）与归因维度 `attribution_dimensions`；所有文档对的 `divergent`/`conditional` 维度另汇总为 `divergences.items`（含 `severity`、双方值、证据引用）与 `summary`。
- **跨文档综合（cross_document_summary）**：`consensus`（同向且可对齐/部分可对齐主题的限定语、逐字证据与 `evidence_refs`）、`disagreements`（按冲突逐条并排双方引文、归因维度与 `attributions`）、`gaps`（`unreported_field`、`single_study_topic`、`unclear_conclusion_direction`、`noncomparable_pair`、`duplicate_study_version`、`pooling_caveat`、`possibly_off_topic`、`pdf_not_extracted`、`empty_document` 等，带文档与依据）、`open_questions`（全部标记 `is_uncertain: true` 且 `status: "insufficient_evidence"`，附原因与证据引用）与启发式 `confidence`（`moderate_to_high` / `moderate` / `low_to_moderate` / `low` 及 `basis` 计数依据）。所有综合条目 `is_inference: true`，`verify` 会重算并逐项核对（`cross_document_summary_consistent`）。
- **任务书契约与合并**：`output_contract` 支持对象、字段名列表、`{"required": [...]}`、嵌套 `{"output_contract": {...}}` 与字符串；`task.md` 中的 `output_contract` 代码块、标题小节列表与 `case_id:` 自动提取并合并，显式工作单 `case_id` 优先；字段按 exact / alias / fuzzy 映射到规范段（如 `five_section_report`/`report_md`/`summary_of_findings` → `cross_document_summary`、`evidence_cards` → `evidence`、`uncertainty_notes`/`limitations` → `uncertainty`、`method_matrix` → `comparability`、`missing_items` → `unreported`、`run_log` → `change_records`、`status_notes` → `status_reason`）；别名副本在最终状态与 `change_records` 生成后刷新；无法映射的字段写 `null`、记入 `contract_gaps` 与人工复核并使状态降为 `partial`，不编造内容。
- **覆盖度与缺失**：`coverage` 给出 `overall`（文档/列/格/已报告/未报告/覆盖率/主题/字段组覆盖）、`field_groups`（7 组）、`documents`（可用/活跃/重复版本/有页码定位/缺方向或目标物的文档）、`per_document`（已报告与未报告字段、覆盖率、缺失组、角色）与 `missing`；与 `unreported` 一致，绝不插值。
- **增量与抽检**：`update` 写出 `update_lineage`（按 `source_document_id` 与 `content_sha1` 划分新增/删除/修改/未变文档、证据 ID 复用/重排、覆盖度前后对比与摘要，`change_records` 首条为 `update_from_previous`）；`spotcheck` 按 `sha256(seed|文档|列)` 确定性抽样并现场核对引文偏移、证据记录与页码，可发现被篡改的结果。
- **诚实状态与异常输入**：`honest_status_consistent` 禁止在文档缺文本/乱码/空段落、契约缺口、标注被拒或有效文档 <2 时返回 `success`，`failed` 时不得声称已做多文档比较；有段落但抽不到任何核心字段的文档记为 `possibly_off_topic`（不确定性、缺口、medium 复核、状态降为 `partial`）；空 TXT 记为 `empty_document`；空/坏 JSON 或坏 JSONL 行只记 `failed to load ...` 警告；`\ufffd`/控制字符占比超过 5% 记为 `garbled_text` 并生成高优先级复核；重复 `source_document_id` 自动改名；路径含空格或非 ASCII 字符、超长段落、中英文混排均可处理。
- **PDF 尽力提取**：若环境有 `pdftotext`（或 `RS_PDFTOTEXT` 指定的可执行文件）、`pypdf`/`PyPDF2`/`pdfminer` 等，自动提取文本并按 `\f` 分页保留页码、记录 `pdf_text_extracted` 注记；都不可用时回退到纯标准库解析（未压缩或 FlateDecode 内容流的 `Tj`/`TJ`/`'`/`"` 文本操作符、字面量与十六进制字符串，工具名 `stdlib`），仍失败才降级为 `needs_text`、`pdf_not_extracted` 不确定性/缺口/开放问题、高优先级复核与 `partial` 状态。
- **长文本与字段容错**：单文档 JSON 若没有段落数组、只有一个长文本字段（`text`/`content`/`full_text`/`raw_text`/`fulltext` 等），含空行或 `\f` 分页时自动切成多段（分页保留 `page`），便于逐段引文定位；单字段长文本不再整篇挤成一段。
- **主格抽取先做消歧再落格**：材料/目标物按“标题 + 本工作 + 正文计数 + 首末段 − 引言背景/对照语境”打分，结论区按小节标题定位并排除标题句本身；时间按句子语境（效率句优先、TOC/矿化与循环次数降权）取主时间而非最大时间；pH 仅在 `pH` 线索词后就近取值并排除取样间隔/范围；数据集提及若处于否定/未来工作语境（如 “remains untested”）不落格；数值格过滤 “…loss/decrease” 等损失表述并标记比较语境（`than/compared with`）让主值优先；对照材料同时支持 “compared with X” 与句内并列列表；局限句优先显式线索（although … decreases、reusability）而非“成本低”。
- **可复用**：换主题只需改 workorder 的 `fields`、`corpus_dir`、`output_contract` 或语料文件；`--annotations` 可注入经原文逐字校验的人工标注覆盖规则抽取；`curation.top_cells_to_verify` 按文档列出高风险关键格的值、段落号、页码、证据 ID 与截断引文供逐条核对，`digest` 命令把结果压成一份可直接引用（含定位与逐字引文）的紧凑摘要。

## 好效果

**以下全部为自造样例，不代表官方评分。** `assets/demo/` 含 5 篇虚构论文摘录（ZnO/MB 预印本 v1 与正式版 v2、ZnO 纳米棒/MB、TiO2 P25/MB、g-C3N4/MO），`gold.json` 是其自测期望值。`synth.py compare` 在同一份输入上对比“朴素做法（读取每篇第一个百分比并全部平均）”与本 Skill：

| 指标 | 朴素做法 | 本 Skill |
| --- | ---: | ---: |
| 纳入池化的文档数 | 5 | 2（`demo-2021-zno-mb`、`demo-2022-zno-mb-uv`） |
| 降解率池化均值 | 85.52% | 90.25%（n=2，范围 88.1–92.4） |
| 速率常数池化均值 | 未计算 | 0.01875 min^-1（n=2，范围 0.0165–0.021） |
| 证据定位条数 | 0 | 40 |
| 标注冲突数 | 0 | 2（结论冲突 C01 + 版本冲突 C02） |
| 排除的不可比文档 | 0 | 2（TiO2/MB 与 g-C3N4/MO 上下文不同） |
| 排除的版本重复 | 0 | 1（预印本 91.8% vs 正式版 92.4%） |
| 列出的未报告单元格 | 0 | 8 |

朴素均值 85.52% 把不同染料（MB 与 MO）、不同材料、真实废水与去离子水、以及同一研究的两个版本混在一起；本 Skill 只池化条件对齐的 ZnO/MB 两篇，并把 TiO2 与 g-C3N4 文档完整保留在矩阵、结论对齐与冲突归因中（标注 `temperature`、`budget` 等未报告 caveat）。自造样例上 `verify` 的 23 项检查全部通过（`cross_document_summary_consistent` 重算一致、`honest_status_consistent` 通过；105 格中 97 格已报告、8 格未报告，矩阵计数不变量成立；15 条原文主张、9 条综合推断、10 条不确定性、9 条人工复核；`cross_document_summary` 含 2 条并排分歧、12 条缺口、5 个开放问题、置信度 `moderate`）。

第二组自造压力样例 `assets/stress/`（4 篇虚构文档：JSON 分页论文、正文相同的无标题副本、JSON 论文 B、含 `\f` 分页与中文表述的 TXT 论文 C，`gold.json` 为期望值）：

| 指标 | 结果 |
| --- | --- |
| 文档 / 矩阵 | 4 篇 × 21 列 = 84 格，81 已报告 / 3 未报告，覆盖率 0.9643，7/7 字段组有报告，4 篇均有页码定位 |
| 同文副本 | `stress-2021-zno-mb-copy` 识别为 `identical_content`，按 `same_version_copy` 排除，数值同为 90%、`discrepancy: false` |
| 可池化组 G1 | `stress-2020-zno-mb` + `stress-2021-zno-mb-films`：降解率均值 92%（n=2，90–94）；速率常数均值 0.022 min^-1（n=2，0.020–0.024）；附 `method unreported` caveat |
| 中文 TXT 论文（不池化） | 55.3%、`negative:strong`、150 min、pH 4.5、1000 mg/L、水热、2 CNY、速率常数 0.008 min^-1 均带页码；因材料/条件/方法/预算差异仅保留在矩阵与结论对齐中 |
| 冲突归因 C01 | MB 主题 ZnO 两篇 positive vs TiO2 negative；归因到材料、条件（pH 7 vs 4.5、投加量 500 vs 1000 mg/L、时间 120 vs 150 min）、方法、预算（USD vs CNY 无汇率，不换算）；`juxtaposed_evidence` 并排 3 条带页引文 |
| 分歧清单 | 11 条维度级分歧（budget 3、conditions 3、material 3、method 2），0 条 hard_blocking，覆盖 3 个文档对 |
| 条目计数 | 33 条证据、12 条原文主张、9 条综合推断、1 条冲突、8 条不确定性、6 条人工复核、3 条未报告项、9 条 change_records；`cross_document_summary` 含 1 条分歧（C01）、5 条缺口、0 个开放问题 |
| 校验与抽检 | `verify` 23 项全部通过；`spotcheck -n 4 --seed 7` 从 81 个候选格抽 4 格，逐条核对引文偏移、证据记录与页码一致；同参数输出逐字节相同 |

第三组是测试内构造的“虚构”对照输入，用来证明输出随输入变化（均写入临时目录，不随 Skill 打包）：

- `realistic-noise-01`（真实论文口吻的噪声样例，自造）：Demo/压力样例句式较规整，这一组按真实论文常见写法故意加入易误读结构——摘要与引言铺陈 TiO2/ZnO/g-C3N4 与 MB/MO/RhB 背景、正文含 `4. Conclusions.` 小节标题、“pH of the solution was adjusted to 7.0”、TOC 120 min 与效率 60 min 并列、“only 4.1% loss of activity”、“remains untested in real wastewater”、“material cost is low”等。抽取修正前：paper-a 材料误取 `TiO2`、目标物误取 `methylene blue`、pH 缺失、时间误取 120 min、方向 `unstated`、数据集误取 `real wastewater`、findings 误取标题 `Conclusions.`；paper-b 对照未抽出、局限误取“material cost is low”；文档对被判 `noncomparable`（阻断 `target`），无法做同主题对照。修正后：paper-a 取到 `BiOBr`(biobr)/`rhodamine B`(rhb)/pH 7/60 min/93.6%/baseline `TiO2 P25`/`positive:strong`，否定语境不再落 `dataset`，findings 为真实结论句；paper-b 取到 `g-C3N4`(g-c3n4)/pH 5.5/90 min/88.2%/baseline `bulk g-C3N4`、局限含 “reusability decreases”；文档对升为 `comparable_with_conditions`（blocking 空，软差异 material/conditions/baseline/budget），矩阵 36/42 格已报告（修正前 35/42），`verify` 23 项仍全过。`curation.top_cells_to_verify` 为每篇列出 material/target/value/pH/time/baseline/direction 的段落号、页码、证据 ID 与引文；`digest` 输出约 8.8KB 紧凑摘要（含两篇逐格定位、可比性、主题与缺口）。
- `fictional-auto-01`：demo 语料放入子目录 + 无 `case_id` 的 `case.json` + `task.md` 声明 `output_contract`（含 1 个未知字段）。`auto` 合并 `task.md` 契约与 `case_id`，别名映射 `five_section_report` → `cross_document_summary`，未知字段写 `null` 并列入 `contract_gaps`/medium 复核，状态 `partial`，写出 `report.md`、`verification.json`、`spotcheck.json`；连续两次运行 `result.json` 与 `report.md` 逐字节相同。
- `fictional-consensus-02`：仅 `task.md` + 2 篇全新虚构 ZnO/MB 论文（带 `page` 页码、同向 positive 结论），无工作单。`auto` 自动派生 `workorder.derived.json`，结果 `success`，`consensus` 1 条（主题 `mb`、`relation: consistent`、2 条 p.3 并排引文、`is_inference: true`），`report.md` 含 `p.3` 页码定位，独立 `verify` 23 项通过；与 demo 的“0 共识、2 分歧”明显不同。
- 契约变体：`{"required": [...], "format": "json"}`、字段名列表、`{"output_contract": [...]}` 三种写法分别完成映射；别名 `run_log` → `change_records`、`status_notes` → `status_reason` 在最终结果刷新后与规范段一致。
- 异常输入：加入 1 篇偏题文档与 1 个无法解析的占位 PDF → `possibly_off_topic` 与 `pdf_not_extracted` 同时出现、状态 `partial`、23 项校验仍通过；空输入目录与“只有 `task.md` 没有语料”两种情况均由 `auto` 写出结构完整的 `failed` 结果并退出 0；用假工具替换 PDF 提取函数验证 `pdf_text_extracted` 注记、逐页页码与无工具时的 `needs_text` 回退。

边界与鲁棒性（均在自造材料上实测）：

- **34 项单元测试全部通过**（`repo/tests/test_reading_synthesis_skill.py`）：两组样例与 gold 一致、引文逐字与偏移、页码定位（JSON 数字/字符串/段落 ID 前缀、TXT `\f`）、单位换算、双语抽取与中文负向结论、版本重复与同文副本、冲突归因、覆盖度与分歧清单重算、`update` 增量血缘与契约别名、`spotcheck` 确定性、契约别名/模糊映射/缺口、标注接受与拒绝、单篇与同研究多版本返回 `insufficient_corpus`、空语料返回 `failed`、坏 JSON 返回 `failed` 且退出码 0、`--corpus`/`--extra-dir`/`/input` 平铺目录（跳过 `task.md` 与 `gold.json`）、重复运行 `result.json` 逐字节一致；新增测试覆盖 `auto` 零参数默认路径与 `report.md`、`task.md` 契约合并、跨文档共识/分歧/开放问题、契约三种嵌套/列表写法、偏题文档、PDF 有工具/无工具两条分支、空输入与仅任务书输入的诚实失败；最新两项覆盖噪声论文主格消歧（前两段所述 `realistic-noise-01`）、`curation.top_cells_to_verify` 与 `digest` 命令（读现成结果/自动现跑/`--out`），以及全部脚本 Python 3.8 语法可解析、顶层仅导入标准库与本地模块、纯标准库 PDF 内容流提取（FlateDecode）与长文本按空行/`\f` 自动切段。
- **异常输入**：空 TXT → `empty_document` 与高优先级复核；零字节/坏 JSON 与坏 JSONL 行只记警告不中断；`\ufffd` 乱码 → `garbled_text`、`partial` 与高优先级复核；偏题文档 → `possibly_off_topic`、medium 复核、`partial`；重复 `source_document_id` 自动改名；路径含空格/中文、超长段落、JSONL、中英文混排均可运行并通过 `verify`。
- **篡改可被发现**：改动引文、证据或单元格页码、归一值、池化均值、把不可比文档塞进池化组、删除契约字段、把原文主张标成推断、把未报告格写成数值、改动 `coverage` 统计、删改 `divergences` 条目或 `update_lineage` 文档划分，`verify` 均以退出码 1 报告对应失败检查；`cross_document_summary` 与诚实状态也会被独立重算比对（`cross_document_summary_consistent`、`honest_status_consistent`）；`spotcheck` 对篡改证据引文返回退出码 1。
- **标注校验**：与原文逐字不符的标注被拒绝，记入 `annotations_rejected` 与人工复核并使状态降为 `partial`。
- **已知限制**：规则抽取面向常见英文/中文句式，复杂写法可能漏抽或误读（例如把比较句中的对照值当主值、非常规语序的条件句），需要 `curation.top_cells_to_verify` 逐条核对并用 `--annotations` 覆盖；同一段落多个数值时矩阵主列只展示优先级最高的主指标，其余数值进入证据编目与分组池化；PDF 仅在环境提供 `pdftotext`/`pypdf`/`pdfminer` 等工具或内容流为未压缩/FlateDecode 纯文本时尽力提取（不联网、不做 OCR、不识破自定义字体编码/扫描件），失败时诚实降级为 `needs_text`/`partial` 并提示人工提供真实文本；`confidence` 是基于覆盖度、可比性与归因完整度的启发式等级，不是统计置信区间；表格与图片无法读取，一律按未报告处理，不估算、不插值。以上结果只反映自造合成材料，没有使用任何官方案例、白板或预写答案，也不代表任何官方得分。
