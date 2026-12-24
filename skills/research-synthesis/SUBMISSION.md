# Research Synthesis · 深度研究拆解与证据综合

## 好任务

深度研究里最容易被跳过的东西：问题拆成了哪些能独立检索的子问题、每条结论回到哪一段原文、相反结论怎么并列、重复或不合格的来源有没有被清理、空白凭什么说有。常见做法是把原句改成关键词、取第一条命中、遇到冲突选一方或写一句「尚有争议」、把同一篇文献的不同副本当两条独立证据。本 Skill 面向这类文献证据综合任务：输入一份 `case.json`（研究问题、来源段落、纳排规则、`output_contract`），输出拆解树、检索计划、工具台账、可逐字回链的证据矩阵、冲突组、结论、数据驱动空白与不确定性，离线可复跑。

## 好作品

运行环境：Python 3.8+，仅标准库，离线、确定性。命令：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/synth.py" run /input/case.json /app/output/result.json
python3 -B "$S/scripts/synth.py" verify /app/output/result.json --case /input/case.json
python3 -B "$S/scripts/synth.py" demo /tmp/rs-demo
python3 -B "$S/scripts/synth.py" compare assets/synthetic_case.json /tmp/comparison.json
```

`run` 默认读 `/input/case.json` 写 `/app/output/result.json`（0/1/2 个位置参数均可，`RS_CASE`/`RS_OUT` 可覆盖），任何异常都写出诚实兜底结果并保持退出码 0；`verify` 不通过时退出码 1。

关键流程：

1. **归一化与契约**：适配 `sources/records/documents/papers` 等别名及 `doc_id/abstract/pub_year` 等字段；失败或空文本来源进入 `failed_sources`，不当作证据。`output_contract` 原样保留并平铺到顶层，`required_fields` 缺失项补 `null` 并登记；`case_id` 原样保留。
2. **重复记录去重**：按 DOI（忽略 `doi.org/` 前缀与大小写）、PMID/PMCID/arXiv、规范化「标题+年份」、≥120 字符归一化全文 SHA-256 识别重复来源；保留首条，其余记入 `evidence_matrix.excluded`（`DUP`）、`uncertainty.duplicate_records`、台账 `source.dedup` 与 `duplicate_records_removed` 局限，不参与证据与结论。
3. **拆解与检索规划**：抽取对象、时间窗、比较与机制特征，确定性生成 SQ1–SQ5（范围、机制/方法、定量效果、冲突与边界、空白），带 `depends_on`、停止条件与预算（默认 `max_candidates=120`）；检索式含同义词布尔组合，被前序覆盖的查询折叠为 `dedup_of`，按依赖分波并行/串行。
4. **证据回链与通用指标**：按句切分段落，用「维度必需词 + 聚焦词」规则匹配，抽取方向、指标、数值、95% CI、样本量，并记录 `quote` 在原文的 `char_start/char_end`；`metric_family` 除内置临床家族外，用英文通用结果短语 + 提问极性归并任意领域指标（如生物炭→`yield`、电池掺杂→`capability`），置信区间跨过无效值（0 或比值 1）、符号回退与非显著 p 值会改写方向；`verify` 逐字回读。
5. **冲突与综合**：同 `metric_family` 方向相反或区间不相容即登记冲突组，双方并列、不裁决；结论标注 `supported/conflicting/single_source/insufficient_evidence` 与 `material_fact/inference/undetermined`；空白只写有计数依据的检索缺口、单来源、无定量证据或来源不可用。
6. **自查与兜底**：`verify` 独立核对 `case_id`、契约字段、全部引文区间、结论回链、冲突双方、空白计数，并拒绝引用已排除/已去重来源的证据，发现 `error` 记录即报错；篡改任一环节都会使退出码非零。`run` 遇坏输入（非 JSON、非对象、缺问题、文件不存在、非 UTF-8）不崩溃：写兜底结果（`status=insufficient`、`error`、`verification.ok=false`、原契约字段保留）并输出 `fallback=True` 摘要。工具台账记录每步工具、参数、状态与失败处置；输入自带 `tool_log` 会规范化为 `ingested_log`。

适用条件、字段说明与失败处置见 `SKILL.md`、`references/contract.md` 与 `references/rules.md`。

## 好效果

以下全部来自随附的虚构样例 `assets/synthetic_case.json`（6 个来源：1 个 PDF 文本层缺失、1 个队列研究应排除、1 组 HbA1c 方向冲突、3 项数据驱动空白），**是自造样例，不代表官方评分**，未使用任何官方案例或预写答案。同一输入的朴素基线与本方法对照（`synth.py compare` 实测）：

| 指标 | 朴素单轮基线 | 本方法 |
| --- | ---: | ---: |
| 子问题数 / 依赖边 | 1 / 0 | 5 / 7 |
| 检索波次 | 0（单查询） | 4 |
| 证据行 / 引文区间通过 verify | 5 / 0 | 9 / 9 |
| 冲突组如实并列呈现 | 0 | 1 |
| 有计数依据的空白记录 | 0 | 3 |
| 排除范围外来源 / 记录失败来源 | 0 / 0 | 1 / 1 |
| 六类要点覆盖 | 1 / 6 | 6 / 6 |
| 工具调用台账步骤 | 0 | 13 |

朴素基线把 S4（队列研究，违反纳入设计）也当证据，且遇到 S2 的无显著差异仍只引用第一条支持结论；本方法排除 S4、登记 S6 失败、把 S1/S3/S5 与 S2 的冲突并列，产出 2 项无定量证据空白与 1 项来源不可用空白。`variant_case.json` 验证字段别名、必需字段与 `retrieval_gap`；`empty_case.json` 在空语料下仍输出完整骨架并标记 `insufficient`（5 项检索缺口）。另一份虚构压力夹具 `assets/protocol_case.json`（10 条来源记录，电池材料领域）实测：`partial`、9 条证据、1 组 `capability` 冲突（S1/S3/S5 对 S2/S6/S10）、4 项空白、5 条结论（3 冲突/1 单来源/1 无证据）；S9 以 `doi` 判为 S1 的重复记录并进入 `DUP` 排除与 `duplicate_records`（`compare` 中 `duplicate_records_excluded=1`，与规则排除的 S7 分开计数），S8 记为失败，`verify` 42 项检查全过；朴素基线在该样例上 8 条证据 0 条通过区间校验、忽略 3 条相反方向证据。

回归测试 `repo/tests/test_research_synthesis_skill.py` 共 37 项（正常、字段别名、空语料、中文分段定位、缺问题与坏输入的兜底写出、默认路径与环境变量、重复记录去重与引文拒绝、通用指标家族与极性、verify 篡改检测、Python 3.8 语法、两次运行逐字节一致），全部通过；合成样例上 `verify` 执行 39 项检查并全部通过。

局限：以上数字只描述虚构样例，不代表官方案例或平台评分，真实增益需由平台固定案例对照得出。内置规则基于词表与正则，适合摘要/段落级语料；通用指标短语只覆盖英文，中文未知指标仍归 `general`；全文长文、图表数字与跨语言同义改写需由执行 Agent 阅读原文后补充证据字段并重跑 `verify`。
