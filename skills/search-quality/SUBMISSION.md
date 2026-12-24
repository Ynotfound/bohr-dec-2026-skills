# search-quality — 文献研究质量评价 Skill 提交说明

- slug：`search-quality`
- challenge id：`challenge-bace1c46`
- 题目：文献研究质量评价 / 科研检索：找到文献，也保留筛选依据
- 仓库地址：https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-quality

> 说明：本文所有数字均来自本 Skill 的自测（合成 demo 样例与单元测试）；自造样例，不代表官方评分。

## 好任务

题目的关键不在“多找几篇”，而在让每一步取舍都留下可复核的依据：检索命中的文献要能说清为什么纳入或排除；质量评价要能定位到原文句子；证据不足时要敢于弃权而不是编造。本 Skill 把这条链路拆成可执行、可验证的固定流程：

1. **保留输入完整性**：`result.json` 始终保留 `case_id` 与全部固定字段，并按输入 `output_contract` 把所有契约字段补齐（含 `ranking`、`references`、`query_log`、`tracking` 等新字段）；无法生产的字段显式写 `not_produced` 与原因，不删除、不编造。坏输入时 `run` 也写出如实的空壳 `result.json`（`status: failed_input`、`self_check.ok=false`）并以退出码 2 报告。
2. **筛选有据**：按字段加权的词汇评分、年份范围、排除短语、DOI/标题去重与元数据冲突检测，输出每篇的 `decision`、`reason_codes`、`reason`、`matched_terms`，所有非纳入结论进入 `omissions`。候选可从任意嵌套的 Crossref/EuropePMC/通用来源响应中识别，字段别名、PubMed `articleids`、字典键记录 ID 与 JATS/HTML 标记统一清洗，夹具标记（`is_fixture`/`synthetic*`）原样保留；重复记录可由同组记录补齐元数据。中文查询用内置双语词表扩展英文检索词，扩展后仍零重叠时转 `borderline_review`（`cross_language_low_overlap`）而非静默排除。根目录及两级子目录均扫描（单个 PDF 放宽到 25MB，其它文本/JSON 仍为 400KB；与可解析 PDF 同名的文本会跳过避免重复），工作流/rubric/契约/引用图/导入状态伴随文件只加载回显不应用。
3. **评价锚定到句**：每个检查点给出 `status`、等级、理由与证据锚点（`block_id`、`page`、`section`、`paragraph`、`char_start`、`char_end`、`quote_sha256`），并汇总到偏倚领域（含 `worst_checkpoint_id`、`finding`、`evidence_quotes`、`checkpoint_details`）、带规则轨迹（`rule_trace`）与 `dimension_counts` 的总体等级，以及四类 `appraisal_dimensions`（研究设计、测量分析、偏倚风险、证据充分性）。线索匹配按标点与换行切句，并对前置/后置否定语境做屏蔽（`not randomized`、`was not reported` 不计正向证据，`no conflict of interest` 等披露句保留，`no control group` 等严重风险整体命中）；输入给出检查点清单时改用输入条目评（支持维度→条目列表字典写法与 `prompt`/`statement` 等问题键；中文问题/关键词经内置双语词表扩展英文线索，英文词附词干变体，并保留筛选后的中文二元组），缺少关键词时派生的线索明确标 `cue_source: derived` 并提示人工确认。
4. **缺证据就弃权**：只有全文才做检查点判断；仅有摘要或元数据的文献统一弃权为 `insufficient_evidence`，摘要线索不会被当作判定依据。
5. **可复核**：独立 `verify` 重新计算等级阈值、逐条回查证据引文是否在原文块中逐字出现，并检查契约字段、排序、引用索引、统计一致性，以及 `rubric` 概览、`appraisal_dimensions`、`review_queue`（`H0001` 起，高/中/低优先级）与 `scope_limits` 边界声明；输出 `review_queue` 汇总待人工复核项（边界筛选、高风险、弃权、未报告、冲突、缺元数据、重复合并）。篡改任一处都会失败。
6. **如实回显过程状态**：输入若带查询日志、迭代、增量导入状态或参考文献图（含嵌套/伴随引用图），脚本只做语料内引用链接（`references` / `tracking.reference_graph`）并原样回显到 `tracking` / `query_log`，输入引用图边标 `origin: input_reference_graph` 且 `applied: false`，`executed_iterations` 恒为 1，`workflow_executed`/`reference_graph_applied`/`import_state_applied` 恒为 `false`，organizer-local 增量导入只记 `import_scope: organizer_local_incremental`，不伪造检索轮次或导入进度；`scope_limits` 明确声明无实时远端覆盖、无全球新颖性/最新发表声明、无编造全文/引文/状态。

## 好作品

- **结构**：`SKILL.md`（YAML frontmatter + 中文流程与命令）；`references/rubric.md`、`references/evidence.md`、`references/contract.md`（评分规则、证据锚定与输出契约）；`scripts/` 下 7 个 Python 3.10+ 标准库模块（`sq_io`、`sq_rules`、`sq_search`、`sq_locate`、`sq_eval`、`sq_verify`、`sq_cli`）；`assets/case_demo.json`（标注虚构的合成样例）；`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。
- **算法核心**：字段加权词汇检索（中文查询双语词表扩展与跨语言零重叠转人工复核）与去重/排除/冲突筛选 → 研究类型识别 → 检查点 cue 规则匹配（含否定语境屏蔽；内置量表或输入检查点清单）与逐句证据定位（标点/换行切句）→ 偏倚领域聚合（优先检查点声明的 `bias_domain`，最差检查点 finding 与引句）→ 阈值规则给出总体等级与 `rule_trace`/`dimension_counts` → 四类 `appraisal_dimensions` 与 `review_queue` → 语料内引用图链接 → 独立校验与朴素基线对照。
- **确定性**：无网络、无随机、无时间依赖；排序键固定为（决策组、分数降序、年份降序、doc_id），同一输入重复运行结果逐字节一致。
- **异常处理**：坏 JSON、空文件、非 UTF-8、缺失查询、空候选集、未知研究类型均给出可读错误或显式弃权说明；`run` 遇到不可解析输入仍写出如实的 `failed_input` 空壳结果与 `verify.json`，CLI 以退出码 0/1/2 区分成功、校验失败与输入错误；PDF 优先标准库结构化抽取（按 `/Pages` 页树顺序输出 `[[page N]]`、识别常见章节标题、展开 ObjStm、按 ToUnicode CMap 解码子集/CID 字体、乱码拒收），解析不足时尝试本地 `pdftotext`（若环境可用）与同名伴随文本回退，仍失败记 `pdf_text_extraction_failed` 或 `skipped_unparseable_pdf` 并弃权。
- **测试**：`repo/tests/test_search_quality_skill.py` 共 38 个 unittest 用例，覆盖文本解析（BOM/CRLF/页码标记/分句与换行切句）、规则与证据定位（含否定语境屏蔽与披露白名单）、弃权策略、阈值聚合、筛选去重与冲突、CLI 端到端幂等、篡改检测、错误诊断与朴素基线对照，以及 Crossref/EuropePMC 字段与标记清洗、PDF 抽取（页树顺序/页标记/章节标题、ObjStm/ToUnicode CMap 与乱码拒收、同名伴随文本回退）、目录 JSON/两级子目录/伴随文件扫描（PDF 25MB 放宽、跳过可解析 PDF 的同名文本）、输入检查点清单（维度→条目列表字典、问题键别名、中文双语派生线索与显式中文关键词扩展）、偏倚领域声明优先、`pages`/`extracted_text` 等结构别名、中文查询词表扩展与跨语言回退、引用图/工作流回显/契约映射（单键与 JSON Schema `properties` 包装）、失败输入如实结果、`rubric`/`appraisal_dimensions`/`review_queue`/`scope_limits` 与输入引用图索引；最近一次运行结果为 `Ran 38 tests ... OK`。

## 好效果

合成样例 `assets/case_demo.json`（10 条候选文献，含重复记录、超年份、动物实验、仅摘要/仅元数据、预印本与一篇单臂高风险试验）上的自测结果：

| 指标 | 本 Skill | 朴素基线 |
| --- | --- | --- |
| 筛选纳入数 | 7（另有 0 条待人工、3 条排除、1 条重复合并） | 10（不排除、不去重） |
| 筛选精确率 / 召回率 | 1.0 / 1.0 | 0.7 / 1.0 |
| 逐检查点判定数 | 49（reported 40、reported_with_concern 4、concern_only 5；另 not_reported 15、弃权 89） | 0 |
| 证据锚点数（全部通过 verify） | 53 | 0 |
| 平均覆盖偏倚领域数 | 4.0 | 0.0 |
| 弃权文献数 | 6 | 0 |
| 总体等级分布 | low 1、some_concerns 2、high 1、insufficient_evidence 6 | 全部 acceptable 10 |
| 与合成金标准总体等级一致 | 7/7 | 0/7 |
| `rubric` 内置检查点数 | 27 | — |
| `appraisal_dimensions`（文档数×4 维） | 10 篇，每篇 4 维 | — |
| `review_queue` 待人工复核条数 | 16 | — |
| 输入引用图边索引 | 仅索引所供应边，`applied: false` | — |

- `verify` 返回 `ok: true`，53 条证据逐条回查通过，契约字段映射完整（未识别的 `reviewer_notes` 以 `not_produced` 占位并说明原因）；`ranking`、`references`、`query_log`、`tracking`、`rubric`、`appraisal_dimensions`、`review_queue`、`scope_limits` 均通过一致性核对。
- 重复 DOI 冲突（`case-delta` 与 `dup-delta`）被检出并记入 `conflicts`，重复记录进入 `omissions`。
- 演示命令：`python -X utf8 /skills/weekly-skill/scripts/sq_cli.py demo /tmp/sq-demo`；正式运行：`python -X utf8 /skills/weekly-skill/scripts/sq_cli.py run /input/case.json /tmp/sq-out --input-dir /input`。

## 已知限制

- 筛查与检查点匹配均为确定性的词汇/规则匹配，不理解语义改写与跨语言同义表达（中文查询仅用内置双语词表扩展，未收录领域词可能零重叠并转 `borderline_review`），否定语境为同分句启发式识别，复杂表述需配合人工复核。
- 研究类型识别依赖声明字段与标题/摘要线索，线索缺失时退回通用检查点并记入不确定性。
- PDF 优先标准库结构化抽取（支持 FlateDecode、ObjStm、ToUnicode CMap 与页树页标记；页序与章节标题为启发式，可能误判），仅在内置解析不足时尝试本地 `pdftotext`（若环境存在）与同名伴随文本；加密、扫描件、无 ToUnicode CMap 的复杂 CID 字体或图表仍会失败或拒收并记录，乱码不冒充全文；Word 等二进制仍需环境工具转换；无全文的文献一律弃权，可能低估部分可用摘要支持的结论。
- 输入检查点清单未给关键词时，线索词由条目文本派生（`derived`；英文词附词干变体，中文问题/关键词经双语词表展开英文线索并保留筛选后的中文二元组），仍仅为词面匹配，需人工核对；引用图只链接输入记录内出现的参考文献与输入引用图所供边，不抓取或验证外部引文，不声称实时远端覆盖或全球最新发表；伴随工作流/rubric/契约/引用图/增量导入状态只回显与索引，不执行检索轮次或导入。
- 合成样例仅用于自测，自造样例，不代表官方评分。
