# reading-synthesis · 多篇论文比较与综合

作品目录见 `GITHUB_URL.txt`。离线、确定性、仅依赖 Python 3.10+ 标准库；用法见 `SKILL.md`，规则见 `references/fields.md` 与 `references/comparability.md`。

## 好任务

同一研究问题下的一组论文，各有自己的字段口径、单位、实验条件和版本。让模型直接写“综合结论”时，最常见的几类错误恰好对应题面关注的问题：把不同染料、不同催化剂、不同数据集的去除率放在一起平均（对不齐）；给出均值却说不清来自哪篇论文哪一段哪一页（查不回）；把同一论文的预印本与正式版、或正文完全相同的副本当作两次独立证据；把“去除率”与“降解率”、K 与 °C、g/L 与 mg/L 混为一谈（填不准）；结论矛盾时只说“存在分歧”而不指出差异来自材料、pH、投加量还是对照（说不清）；只给结论却不说覆盖了多少文献、哪些字段缺失（不完整）；语料增删改后无法说明结果如何变化。

这个 Skill 把多文档比较做成可复核的流水线：统一的 21 字段字典逐篇抽取并保留 `source_document_id`、`paragraph_id`、页码 `page`、逐字引文与字符偏移；先逐对判定可比性，只在可池化团内做定量综合；按主题给出结论关系并把冲突归因到具体条件维度；输出维度级分歧清单与覆盖度统计；把原文主张与综合推断分别标记；未报告字段保持 `null` 并进入人工复核；支持增量更新血缘与确定性抽检；输出后可用独立命令重算核对。

## 好作品

核心入口是 `scripts/synth.py`（`inspect` / `run` / `verify` / `update` / `spotcheck` / `demo` / `compare`）。在运行环境中的完整流程：

```sh
python -B -X utf8 /skills/weekly-skill/scripts/synth.py inspect /input/case.json
python -B -X utf8 /skills/weekly-skill/scripts/synth.py run /input/case.json /app/output
python -B -X utf8 /skills/weekly-skill/scripts/synth.py verify /input/case.json /app/output/result.json
python -B -X utf8 /skills/weekly-skill/scripts/synth.py spotcheck /input/case.json /app/output/result.json -n 5 --seed 0
```

若 `/input/comparison-workorder.json` 存在则优先使用；语料在子目录时加 `--corpus`，需要人工标注时加 `--annotations`；语料增删改后用 `update <上一版 result.json> <workorder> /app/output` 重跑。`run` 写出 `/app/output/result.json`、`comparison_matrix.md`、`evidence_cards.md`；`verify` 写出 `verification.json` 并以退出码 0/1 表示通过与否；`spotcheck` 写 `spotcheck.json`。

规则要点：

- **字段与定位**：21 个规范字段（对象、数据、方法、条件、指标、结论、局限）写入 `field_definitions`；每个矩阵单元格都带 `source_document_id`、`paragraph_id`、`quote`、`char_start`/`char_end`、`evidence_id`，数值格另带 `normalization`（raw、factor、offset、note、formula）；段落提供页码时（JSON 的 `page`/`page_number`/`pageNo`/`页码` 等键、TXT/Markdown 的 `\f` 分页、`page-3-p1` 形式段落 ID）单元格、`evidence[]` 与 claims 都带 `page`，`verify` 逐条比对。
- **单位归一**：Decimal 运算，记录换算因子与公式：K → °C（−273.15）、h → min（×60）、g/L → mg/L（×1000）、h^-1 → min^-1（÷60）；mM、wt%、绝对质量保留原单位并说明；非 USD 币种仅在 workorder 提供 `exchange_rates` 时换算，否则保留原币种并生成人工复核。
- **可比性**：硬阻断维度 `task / target / metric_family / unit / dataset`，软维度 `material / conditions（pH、温度、浓度、投加量、时间与光源 energy）/ method / baseline / budget / metric_term`；文档对状态为 `poolable`、`comparable_with_conditions`、`noncomparable`、`duplicate` 或 `insufficient_data`。容差默认相对 10%、pH 0.3、温度 2 °C，可被 workorder 覆盖。
- **池化与版本**：只对 `poolable` 极大团内同一 `(metric_family, unit)` 计算 n、均值、最小/最大值，并附 `caveats`；同一 `study_key` 的文档只让规范版本进入综合，副本留在矩阵并列入 `comparability.excluded`，数值或方向不一致时生成高优先级人工复核与 `version_conflict`。正文完全相同的不同文件自动识别为 `identical_content` 并继承同一 `study_key`，按 `same_version_copy` 处理。
- **冲突与分歧**：主题（目标物）级别给出 `conflict` / `consistent` / `partial` / `partial_same_direction_context_differs` / `single_study`；冲突记录列出正反双方证据与逐对、聚合的归因维度及条件子维度；所有文档对的 `divergent`/`conditional` 维度另汇总为 `divergences.items`（含 `severity`、双方值、证据引用）与 `summary`。
- **覆盖度与缺失**：`coverage` 给出 `overall`（文档/列/格/已报告/未报告/覆盖率/主题/字段组覆盖）、`field_groups`（7 组）、`documents`（可用/活跃/重复版本/有页码定位/缺方向或目标物的文档）、`per_document`（已报告与未报告字段、覆盖率、缺失组、角色）与 `missing`；与 `unreported` 一致，绝不插值。
- **契约适配**：`output_contract` 的字段名按 exact / alias / fuzzy 映射到规范段（如 `comparison_table` → `comparison_matrix`、`comparability_assessment` → `comparability`、`evidence_trace` → `evidence`、`coverage_summary`/`completeness` → `coverage`、`divergence_report` → `divergences`、`lineage` → `update_lineage`）；无法映射的字段写 `null`、记入 `contract_gaps` 与人工复核并使状态降为 `partial`，不编造内容。
- **增量与抽检**：`update` 写出 `update_lineage`（按 `source_document_id` 与 `content_sha1` 划分新增/删除/修改/未变文档、证据 ID 复用/重排、覆盖度前后对比与摘要，`change_records` 首条为 `update_from_previous`）；`spotcheck` 按 `sha256(seed|文档|列)` 确定性抽样并现场核对引文偏移、证据记录与页码，可发现被篡改的结果。
- **异常输入**：空 TXT 记为 `empty_document`；空/坏 JSON 或坏 JSONL 行只记 `failed to load ...` 警告；`\ufffd`/控制字符占比超过 5% 记为 `garbled_text` 并生成高优先级复核；重复 `source_document_id` 自动改名；路径含空格或非 ASCII 字符、超长段落、中英文混排均可处理。
- **可复用**：换主题只需改 workorder 的 `fields`、`corpus_dir`、`output_contract` 或语料文件；`--annotations` 可注入经原文逐字校验的人工标注覆盖规则抽取。

## 好效果

**以下全部为自造样例，不代表官方评分。** `assets/demo/` 含 5 篇虚构论文摘录（ZnO/MB 预印本 v1 与正式版 v2、ZnO 纳米棒/MB、TiO2 P25/MB、g-C3N4/MO），`gold.json` 是其自测期望值。`synth.py compare` 在同一份输入上对比“朴素做法（读取每篇第一个百分比并全部平均）”与本 Skill：

| 指标 | 朴素做法 | 本 Skill |
| --- | ---: | ---: |
| 纳入池化的文档数 | 5 | 2（`demo-2021-zno-mb`、`demo-2022-zno-mb-uv`） |
| 降解率池化均值 | 85.52% | 90.25%（n=2，范围 88.1–92.4） |
| 速率常数池化均值 | 未计算 | 0.01875 min^-1（n=2，范围 0.0165–0.021） |
| 证据定位条数 | 0 | 40 |
| 标注冲突数 | 0 | 2（结论冲突 + 版本冲突） |
| 排除的不可比文档 | 0 | 2（TiO2/MB 与 g-C3N4/MO 上下文不同） |
| 排除的版本重复 | 0 | 1（预印本 91.8% vs 正式版 92.4%） |
| 列出的未报告单元格 | 0 | 8 |

朴素均值 85.52% 把不同染料（MB 与 MO）、不同材料、真实废水与去离子水、以及同一研究的两个版本混在一起；本 Skill 只池化条件对齐的 ZnO/MB 两篇，并把 TiO2 与 g-C3N4 文档完整保留在矩阵、结论对齐与冲突归因中（标注 `budget`、`temperature` 未报告 caveat）。自造样例上 `verify` 的 21 项检查全部通过（`result.json` 105 格中 97 格已报告、8 格未报告，矩阵计数不变量成立；15 条原文主张、9 条综合推断、10 条不确定性、9 条人工复核）。

第二组自造压力样例 `assets/stress/`（4 篇虚构文档：JSON 分页论文、正文相同的无标题副本、JSON 论文 B、含 `\f` 分页与中文表述的 TXT 论文 C，`gold.json` 为期望值）：

| 指标 | 结果 |
| --- | --- |
| 文档 / 矩阵 | 4 篇 × 21 列 = 84 格，81 已报告 / 3 未报告，覆盖率 0.9643，7/7 字段组有报告，4 篇均有页码定位 |
| 同文副本 | `stress-2021-zno-mb-copy` 识别为 `identical_content`，按 `same_version_copy` 排除，数值同为 90%、`discrepancy: false` |
| 可池化组 G1 | `stress-2020-zno-mb` + `stress-2021-zno-mb-films`：降解率均值 92%（n=2，90–94）；速率常数均值 0.022 min^-1（n=2，0.020–0.024）；附 `method unreported` caveat |
| 中文 TXT 论文（不池化） | 55.3%、`negative:strong`、150 min、pH 4.5、1000 mg/L、水热、2 CNY、速率常数 0.008 min^-1 均带页码；因材料/条件/方法/预算差异仅保留在矩阵与结论对齐中 |
| 冲突归因 C01 | MB 主题 ZnO 两篇 positive vs TiO2 negative；归因到材料、条件（pH 7 vs 4.5、投加量 500 vs 1000 mg/L、时间 120 vs 150 min）、方法、预算（USD vs CNY 无汇率，不换算） |
| 分歧清单 | 11 条维度级分歧（budget 3、conditions 3、material 3、method 2），0 条 hard_blocking，覆盖 3 个文档对 |
| 条目计数 | 33 条证据、12 条原文主张、9 条综合推断、1 条冲突、8 条不确定性、6 条人工复核、3 条未报告项、9 条 change_records |
| 抽检 | `spotcheck -n 4 --seed 7` 从 81 个候选格抽 4 格，逐条核对引文偏移、证据记录与页码一致；同参数输出逐字节相同 |

边界与鲁棒性（均在自造材料上实测）：

- **28 项单元测试全部通过**（`repo/tests/test_reading_synthesis_skill.py`）：两组样例与 gold 一致、引文逐字与偏移、页码定位（JSON 数字/字符串/段落 ID 前缀、TXT `\f`）、单位换算、双语抽取与中文负向结论、版本重复与同文副本、冲突归因、覆盖度与分歧清单重算、`update` 增量血缘与契约别名、`spotcheck` 确定性、契约别名/模糊映射/缺口、标注接受与拒绝、单篇与同研究多版本返回 `insufficient_corpus`、空语料返回 `failed`、坏 JSON 返回 `failed` 且退出码 0、`--corpus`/`--extra-dir`/`/input` 平铺目录（跳过 `task.md` 与 `gold.json`）、重复运行 `result.json` 逐字节一致。
- **异常输入**：空 TXT → `empty_document` 与高优先级复核；零字节/坏 JSON 与坏 JSONL 行只记警告不中断；`\ufffd` 乱码 → `garbled_text`、`partial` 与高优先级复核；重复 `source_document_id` 自动改名；路径含空格/中文、超长段落、JSONL、中英文混排均可运行并通过 `verify`。
- **篡改可被发现**：改动引文、证据或单元格页码、归一值、池化均值、把不可比文档塞进池化组、删除契约字段、把原文主张标成推断、把未报告格写成数值、改动 `coverage` 统计、删改 `divergences` 条目或 `update_lineage` 文档划分，`verify` 均以退出码 1 报告对应失败检查；`spotcheck` 对篡改证据引文返回退出码 1。
- **标注校验**：与原文逐字不符的标注被拒绝，记入 `annotations_rejected` 与人工复核并使状态降为 `partial`。
- **已知限制**：规则抽取面向常见英文/中文句式，复杂写法可能漏抽或误读，需要 `--annotations` 或人工复核；同一段落多个数值时矩阵主列只展示优先级最高的主指标，其余数值进入证据编目与分组池化；PDF 不离线解析（记为 `needs_text` 并降级为 `partial`，需先提取文本再重跑）；表格与图无法读取，一律按未报告处理，不估算、不插值。以上结果只反映自造合成材料，没有使用任何官方案例、白板或预写答案，也不代表任何官方得分。
