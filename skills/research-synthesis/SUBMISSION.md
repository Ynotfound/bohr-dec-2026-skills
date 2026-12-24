# Research Synthesis · 深度研究拆解与证据综合

## 好任务

深度研究里最容易被跳过的东西：问题拆成了哪些能独立检索的子问题、每条结论回到哪一段原文、相反结论怎么并列、空白和推荐凭什么成立。常见做法是把原句改成关键词、取第一条命中、遇到冲突选一方或写一句「尚有争议」，推荐方案时越过预算与实验边界。本 Skill 面向此类文献证据综合任务：输入一份 `case.json`（研究问题、来源记录、纳排规则、约束/候选、`output_contract`），输出拆解树、分层检索计划、工具台账、前瞻筛选协议、可逐字回链的证据矩阵、冲突组、强度分级结论、结构化综述、趋势分析、有界方案评估、数据驱动空白与不确定性，离线可复跑。

## 好作品

运行环境：Python 3.8+，仅标准库，离线、确定性、可从任意 cwd 调用；脚本用自身路径定位，不依赖工作目录。

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/synth.py" run   # 省略参数时默认 /input/case.json -> /app/output/result.json，可用 RS_CASE / RS_OUT 覆盖
python3 -B "$S/scripts/synth.py" run /input/case.json /app/output/result.json
python3 -B "$S/scripts/synth.py" verify /app/output/result.json --case /input/case.json
python3 -B "$S/scripts/synth.py" ingest /input /app/work/case.normalized.json --case-id CASE-1
python3 -B "$S/scripts/synth.py" demo /tmp/rs-demo
```

关键流程：

1. **归一化、去重与契约**：适配 `sources/records/documents/papers` 等布局及别名字段；按 `id:/doi:/title_year:/text:sha256` 合并重复记录；失败、空文本、PDF 无文本层来源进入 `failed_sources` 并说明处置，不当作证据、不伪造原文。`output_contract` 键值原样复制到顶层，缺失必填项补 `null` 并登记于 `uncertainty.missing_contract_fields`；`case_id` 保留输入值（可用 `--case-id` 显式覆盖并记入变更）。工具日志规范化为 `tool_ledger.ingested_log`。来源仅提供相对文件引用（`file`/`path`/`filename` 等）时按案例文件所在目录读取 TXT/MD/CSV/HTML/JSON/JSONL（HTML 去标签、JSONL 逐行分段）；PDF 记为失败来源 `pdf_text_not_extracted`，绝对路径与 `..` 越界引用被拒绝为 `unsupported_file_reference`，结果仅保留文件名。
2. **拆解与检索规划**：抽取研究对象、机制/方法、时间窗、比较与证据要求，确定性生成 SQ1–SQ5，带 `depends_on`、检索词、停止条件与预算；同义词布尔检索式被前序覆盖时折叠为 `dedup_of`，按依赖分波。
3. **前瞻筛选协议**：输出 `protocol`（`prospective=true`）含 PICOT、检索策略、纳排标准、抽取表、质量评价、逐条筛选日志、PRISMA 计数、偏差与 8 个必需章节；记录级会计恒等式 `总数 = 纳入 + 排除 + 失败 + 去重` 可核验。
4. **证据回链**：逐句匹配并抽取方向（`supports/contradicts`）、指标、数值、95% CI、样本量、研究设计；每条证据保存 `quote` 在原文的 `char_start/char_end`、`locator` 与 `sub_question_ids`，`verify` 回读原文确认逐字一致。
5. **冲突、结论与结构化综述**：同指标族方向相反或置信区间不相交（`ci_non_overlap`）即登记冲突组，双方并列、列范围因素、不裁决；结论给出 `status`、`strength_grade`、`strength_basis`、`claim_type`、逐条 `citations`；`review` 生成主题、方法对比、共识与分歧、研究议程和叙述。冲突类结论按范围/机制/效应/冲突维度分别列出 `CF` 编号、双方来源与代表证据（`EV`、数值/CI）；`synthesis.direct_answer` 给出 `short_answer`、`key_findings[]`、`conflict_summary[]`、`gap_summary[]`、`recommended_id` 与 `bounded_statement`；`review.executive_summary` 等同 `short_answer`，`review.narrative`/`abstract` 以其开头。
6. **趋势与有界方案**：`trend` 按年汇总并显式列出缺失年份、不插值；`bounded_proposal` 逐项检查硬约束，缺数据标 `needs_verification`，仅完全满足约束的候选才可推荐，无法评估的约束显式标记，不编造候选。
7. **空白、不确定性与自查**：空白仅来自数据（检索缺口、无定量证据、来源不可用、候选数据缺失、时间覆盖缺口），每条带 `basis` 与 `counts`。`verify` 独立重算并核对契约、引文、回链、冲突、会计/PRISMA、协议、主题、空白计数、趋势与方案判定；任一篡改退出非零。

8. **有界输出与兜底**：`result.json` 为确定性缩进 JSON（2 空格、UTF-8、键顺序固定）；默认 700,000 字节预算（`config.output_budget` 可覆盖，过小值回退默认），超限时按固定 9 步只压缩可选细节并记录 `output_budget.steps/final_bytes/limit_met`，证据与引文的逐字引文和字符区间永不截断；若契约本身定义了 `output_budget` 字段，预算记录改放 `output_guard`，不覆盖契约值。运行期意外异常写入诚实兜底结果（`status=insufficient`、`verification.ok=false`、`error` 字段、路径脱敏为 `<path>`，退出码非零）；命令行错误信息截断至 600 字符；`compare` 不内嵌完整结果。

9. **直接回答与阅读顺序**：顶层字段按 `case_id`、`status`、`research_question`、`output_contract`（及契约键值）、`summary`、`synthesis`、`review`、`conflicts`、`gaps`、`bounded_proposal`、`protocol`、`trend`、`evidence_matrix`、`uncertainty`、`decomposition`、`search_plan`、`tool_ledger`、`task_profile`、`run_meta`、`changes`、`schema`、`verification`、`output_budget` 输出，决策信息在前、长表在后；`run` 单行 stdout 末尾附 `brief=` 摘要。

适用条件、字段说明与失败处置见 `SKILL.md`、`references/contract.md` 与 `references/rules.md`。

## 好效果

以下全部来自随附的 4 个虚构样例（`assets/synthetic_case.json`、`variant_case.json`、`empty_case.json`、`protocol_case.json`），**是自造样例，不代表官方评分**，未使用任何官方案例、真实文献或预写答案。同一输入的朴素单轮基线与本方法对照（`synth.py compare` 实测，合成样例）：

| 指标 | 朴素单轮基线 | 本方法 |
| --- | ---: | ---: |
| 子问题数 / 依赖边 / 检索式 | 1 / 0 / 1 | 5 / 7 / 5 |
| 检索波次 | 0 | 4 |
| 证据行 / 引文区间通过 verify | 6 / 0 | 9 / 9 |
| 带 citation 的结论 / 已验证 citation | 0 / 0 | 5 / 22 |
| 冲突组如实并列呈现 | 0 | 1 |
| 有计数依据的空白记录 | 0 | 3 |
| 排除范围外来源 / 记录失败来源 | 0 / 0 | 1 / 1 |
| 结构化综述主题 / 方法对比 / 议程 | 0 / 0 / 0 | 5 / 4 / 3 |
| 六类要点覆盖 | 0 / 6 | 6 / 6 |
| 工具调用台账步骤 | 0 | 18（17 ok / 1 failed） |

朴素基线把队列研究 S4（违反纳入设计）也当证据，并把 4 行矛盾证据忽略；本方法排除 S4、登记 S6 解析失败、将支持与矛盾证据并列、给出 5 条带强度与回链的结论，并产出 3 项有计数依据的空白。四个输入的结果随证据变化：

- **合成样例**（6 条记录，4 纳入 / 1 排除 / 1 失败）：9 条证据、1 个冲突组、3 项空白、`partial`，`verify` 559 项检查全过，输出 122,405 字节（`short_answer` 563 字符）。
- **别名变体样例**（2 条记录）：字段别名归一化后 2 条证据、1 个冲突、2 项 `retrieval_gap`，`verify` 360 项检查全过，输出 72,103 字节。
- **空语料样例**（0 条记录）：仍输出完整骨架，`status=insufficient`，5 项 `retrieval_gap`，`verify` 302 项检查全过，输出 60,696 字节。
- **协议/趋势/方案样例**（10 条记录，7 纳入 / 1 排除 / 1 失败 / 1 重复）：10 条证据、1 个方向+区间不相交冲突、4 项空白（含 `candidate_data_gap`）、PRISMA 平衡、趋势覆盖 2019–2025 且支持占比由 0.8 降至 0.6、3 个候选中仅 P1 推荐（1 个违规、1 个待核实，9 次约束检查 6 过 2 败 1 未知），`verify` 611 项检查全过，输出 155,748 字节（`short_answer` 1,266 字符）；`output_contract` 缺失字段显式登记。

上表 4 个样例在默认 700,000 字节预算下均未触发压缩（`output_budget.truncated=false`、`steps=[]`、`limit_met=true`）。测试中另构造 6 来源大样例（输入 12,980 字节）与 9 来源大样例（输入 19,379 字节）：默认预算下分别输出 454,773 / 646,732 字节（顶层前 8 键为 `case_id/status/research_question/output_contract/summary/synthesis/review/conflicts`）、`verify` 2,958 / 4,284 项检查全过且未截断任何引文；将 9 来源样例的 `config.output_budget` 设为 200,000 时，固定 9 步压缩依次触发，输出 444,294 字节（`limit_met=false`），全部证据引文与 citation 逐字保留、字符区间仍通过 `verify`；把 `output_budget` 写进 `output_contract` 时预算记录改放 `output_guard`，契约值不被覆盖。

回归测试 `repo/tests/test_research_synthesis_skill.py` 共 52 项，全部通过：覆盖正常/别名/空语料/中文分段定位、缺问题、坏 JSON/非 UTF-8、查询去重、协议与 PRISMA、趋势与有界方案、字段缺失占位、schema 枚举、`ingest` 目录与 PDF 失败、cwd 无关调用、`verify --allow-empty-question`、12 类篡改检测与两次运行一致性、默认/覆盖预算与大样例定点压缩、契约字段不被预算记录覆盖、`run` 默认路径与环境变量覆盖、意外异常诚实兜底与路径脱敏、`compare` 不内嵌结果、错误信息截断、直接回答与顶层阅读顺序、问句实体/聚焦（中英文与通用领域）、冲突结论分维度差异、无语义效应短语、预算压缩后 `direct_answer` 与契约保留、来源相对文件引用（TXT/HTML/JSONL/PDF/缺失/越界与 `verify`）、Python 3.8 语法与文档版本。

局限：以上数字只描述虚构样例，不代表官方案例、真实实验结果或平台评分；真实增益需由平台固定案例对照得出。内置规则基于词表与正则，适合摘要/段落级语料；全文长文、图表数字、跨语言同义改写与复杂统计口径需由执行 Agent 阅读原文后补充证据字段并重跑 `verify`。检索为离线确定性语料匹配，不声称数据库全量覆盖、全局新颖性或已完成实验。文件引用离线加载不含 PDF 文本抽取、OCR 或二进制办公文档解析；相对引用需由 CLI 或显式 `base_dir` 提供案例目录，缺失时如实记为失败来源。
