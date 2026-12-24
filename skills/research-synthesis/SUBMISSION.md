# Research Synthesis · 深度研究拆解与证据综合

## 好任务

深度研究里最容易被跳过的东西：问题拆成了哪些能独立检索的子问题、每条结论回到哪一段原文、相反结论怎么并列、空白和推荐凭什么成立。常见做法是把原句改成关键词、取第一条命中、遇到冲突选一方或写一句「尚有争议」，推荐方案时越过预算与实验边界。本 Skill 面向此类文献证据综合任务：输入一份 `case.json`（研究问题、来源记录、纳排规则、约束/候选、`output_contract`），输出拆解树、分层检索计划、工具台账、前瞻筛选协议、可逐字回链的证据矩阵、冲突组、强度分级结论、结构化综述、趋势分析、有界方案评估、数据驱动空白与不确定性，离线可复跑。

## 好作品

运行环境：Python 3.10+，仅标准库，离线、确定性、可从任意 cwd 调用；脚本用自身路径定位，不依赖工作目录。

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/synth.py"          # 唯一主命令（零参数）：/input/case.json -> /app/output/result.json
python3 -B "$S/scripts/synth.py" verify /app/output/result.json --case /input/case.json
python3 -B "$S/scripts/synth.py" ingest /input /app/work/case.normalized.json --case-id CASE-1
python3 -B "$S/scripts/synth.py" demo /app/work/rs-demo
```

默认路径可用环境变量 `RS_CASE` / `RS_OUT` 覆盖（仅本地自测用）。`run` 成功后 stdout 只有一行摘要，如 `case_id=SYN-RS-001 status=partial ... verify_ok=True checks=559 out_bytes=72877 truncated=False`；错误只打印截断后的短文本（≤400 字符）。

关键流程：

1. **归一化、去重与契约**：适配 `sources/records/documents/papers` 等布局及别名字段；按 `id:/doi:/title_year:/text:sha256` 合并重复记录；失败、空文本、PDF 无文本层来源进入 `failed_sources` 并说明处置，不当作证据、不伪造原文。`output_contract` 键值原样复制到顶层，缺失必填项补 `null` 并登记于 `uncertainty.missing_contract_fields`；`case_id` 保留输入值（可用 `--case-id` 显式覆盖并记入变更）。工具日志规范化为 `tool_ledger.ingested_log`。
2. **拆解与检索规划**：抽取研究对象、机制/方法、时间窗、比较与证据要求，确定性生成 SQ1–SQ5，带 `depends_on`、检索词、停止条件与预算；同义词布尔检索式被前序覆盖时折叠为 `dedup_of`，按依赖分波。
3. **前瞻筛选协议**：输出 `protocol`（`prospective=true`）含 PICOT、检索策略、纳排标准、抽取表、质量评价、逐条筛选日志、PRISMA 计数、偏差与 8 个必需章节；记录级会计恒等式 `总数 = 纳入 + 排除 + 失败 + 去重` 可核验。
4. **证据回链**：逐句匹配并抽取方向（`supports/contradicts`）、指标、数值、95% CI、样本量、研究设计；每条证据保存 `quote` 在原文的 `char_start/char_end`、`locator` 与 `sub_question_ids`，`verify` 回读原文确认逐字一致。
5. **冲突、结论与结构化综述**：同指标族方向相反或置信区间不相交（`ci_non_overlap`）即登记冲突组，双方并列、列范围因素、不裁决；结论给出 `status`、`strength_grade`、`strength_basis`、`claim_type`、逐条 `citations`；`review` 生成主题、方法对比、共识与分歧、研究议程和叙述。
6. **趋势与有界方案**：`trend` 按年汇总并显式列出缺失年份、不插值；`bounded_proposal` 逐项检查硬约束，缺数据标 `needs_verification`，仅完全满足约束的候选才可推荐，无法评估的约束显式标记，不编造候选。
7. **空白、不确定性与自查**：空白仅来自数据（检索缺口、无定量证据、来源不可用、候选数据缺失、时间覆盖缺口），每条带 `basis` 与 `counts`。`verify` 独立重算并核对契约、引文、回链、冲突、会计/PRISMA、协议、主题、空白计数、趋势与方案判定；任一篡改退出非零。

8. **可评测性与输出预算**：`result.json` 采用确定性紧凑格式（顶层键与顶层列表元素逐行，其余紧凑分隔符），比缩进 pretty 省约 35%；默认 `output_budget` 上限 500,000 字节，常见多来源案例不触发裁剪，超限时只压缩可选细节（缩短过长自由文本 → 精简综述/趋势/冲突/协议/台账的可选副本字段 → 去引用副本冗余键 → 去可选证据扩展字段），**证据行与 `citations` 的完整逐字 `quote` 及 `char_start/char_end` 永不截断、永不省略**，`verify` 始终按原文逐字校验（不放松为前缀匹配）；始终保留 `research_question`、`output_contract` 原字段、`tool_ledger.ingested_log`、失败来源及原因、会计/PRISMA 计数与校验必需结构，裁剪后仍通过 `verify`；`output_budget` 记录 `limit_bytes`、`truncated`、`steps`、`final_bytes`、`limit_met`（压到最简仍超限时如实标 `false`）。`run` 只输出单行摘要，`inspect` 最多列 12 条来源，错误截断；意外异常时写出 `status=insufficient`、`verification.ok=false`、路径脱敏的诚实兜底结果并返回非零。`SKILL.md` 提醒执行 Agent 不要整读大输出。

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

- **合成样例**（6 条记录，4 纳入 / 1 排除 / 1 失败）：9 条证据、1 个冲突组、3 项空白、`partial`，`verify` 559 项检查全过。
- **别名变体样例**（2 条记录）：字段别名归一化后 2 条证据、1 个冲突、2 项 `retrieval_gap`，`verify` 360 项检查全过。
- **空语料样例**（0 条记录）：仍输出完整骨架，`status=insufficient`，5 项 `retrieval_gap`，`verify` 302 项检查全过。
- **协议/趋势/方案样例**（10 条记录，7 纳入 / 1 排除 / 1 失败 / 1 重复）：10 条证据、1 个方向+区间不相交冲突、4 项空白（含 `candidate_data_gap`）、PRISMA 平衡、趋势覆盖 2019–2025 且支持占比由 0.8 降至 0.6、3 个候选中仅 P1 推荐（1 个违规、1 个待核实，9 次约束检查 6 过 2 败 1 未知），`verify` 611 项检查全过；`output_contract` 缺失字段显式登记。

输出体积实测（UTF-8 字节，紧凑格式）：合成 72,877、别名变体 43,253、空语料 37,618、协议 92,165，均 `truncated=false`、`limit_met=true`，为同内容缩进 pretty 输出（109,651 / 62,119 / 50,961 / 138,848）的约 65%。另用自造大样例（每条约 900–1,000 字长段落、90–135 条证据、300–450 条引文）压力测试：6 来源样例（输入 12,980 字节）默认预算输出 273,028 字节、9 来源样例（输入 19,379 字节）389,243 字节，均未触发裁剪、`verify` 2,958 / 4,284 项检查全过；把预算压到 200,000 字节时按序裁剪可选细节至 195,454 / 258,419 字节（后者 `limit_met=false`，如实标注），全部引文与 `citations` 仍保留完整逐字 `quote` 且 `verify` 全过。以上各输出两次运行均字节一致，单行 stdout 约 150 字节（实测 146–156 字节）。

回归测试 `repo/tests/test_research_synthesis_skill.py` 共 48 项，全部通过：覆盖正常/别名/空语料/中文分段定位、缺问题、坏 JSON/非 UTF-8、查询去重、协议与 PRISMA、趋势与有界方案、字段缺失占位、schema 枚举、`ingest` 目录与 PDF 失败、cwd 无关调用、`verify --allow-empty-question`、12 类篡改检测、两次运行一致性、零参数主命令与默认路径、紧凑格式与预算裁剪（默认预算下大样例不裁剪；紧预算裁剪只动可选细节，引文与 citation 完整保留且 `verify` 仍通过、篡改可检出）、严格校验（省略 citation quote 或把引文截为前缀均被 `verify` 拒绝）、自定义/非法预算、`inspect` 来源折叠、`compare` 不内嵌全文与异常兜底（路径脱敏）。

局限：以上数字只描述虚构样例，不代表官方案例、真实实验结果或平台评分；真实增益需由平台固定案例对照得出。内置规则基于词表与正则，适合摘要/段落级语料；全文长文、图表数字、跨语言同义改写与复杂统计口径需由执行 Agent 阅读原文后补充证据字段并重跑 `verify`。检索为离线确定性语料匹配，不声称数据库全量覆盖、全局新颖性或已完成实验。
