# research-slr — 系统文献综述可执行流水线

- 赛题：`challenge-51977f9b`「Systematic Literature Reviews（系统文献综述）」
- slug：`research-slr`
- 版本：`skill_version=1.2.0`；纯 Python 标准库、离线、确定性（PDF 抽取可选使用本机 `pdftotext`/已安装 PDF 库，缺失时自动回退标准库）；入口 `scripts/slr.py`。
- 一句话：把案例给出的结构化文献记录（题录、摘要、可选内嵌全文或本地 PDF/TXT/HTML/JSON/CSV 材料、检索式、研究问题/PICO、纳入排除线索、约束与场景、输出契约，以及 task.md 回退）变成一条可复算、可追溯、可自检的系统文献综述流水线，产出带问题拆解、材料摘要、PRISMA 计数、质量评价、证据矩阵、冲突与不确定性登记的 `result.json`；输出为单行紧凑 JSON（确定性 200KB 体积预算、诊断键 `output_budget`），CLI 仅打印 ≤2KB 紧凑摘要。

## 好任务

系统文献综述是科研、医学、政策、工程综述中的高频任务，但大模型直接写综述常见四类可检查的错误：漏去重或 PRISMA 数字对不上、筛选没有逐条理由和轮次、结论里的「引用」找不到原文出处、把不确定/冲突证据写成确定结论。

本题输入是结构化案例（`research_question`、`scope`/`protocol` 含 PICOC 与纳排标准、`records[]` 含标题/作者/年份/摘要/全文片段/语言/类型/DOI 等、可选 `search`、`sources`/`documents` 辅助映射、本地全文/PDF 材料、`constraints`/`scenario`、`output_contract`），输出契约明确要求多个命名区块。它适合做成 Skills：规则边界清楚、数量恒等式可验、每条结论都能回指到原文偏移，而且完全可以在离线、纯标准库、确定性条件下实现与自测。

难点也具体：同一文献的 DOI/标题变体去重、纳入排除标准要「可执行」而不是口号、两轮筛选（题摘→全文）与人工覆盖的冲突处理、五维质量评价的缺失与暂定标记、方向性结论冲突、证据空白与不确定性、契约字段名中英文同义映射。

## 好作品

**结构**：`SKILL.md` + `references/`（protocol / screening / appraisal / output_contract 四份规则表）+ `scripts/`（8 个仅用 Python 标准库的模块：`slr.py` CLI、`slr_util.py` 工具/规范化/定位器/材料发现与离线 PDF/文本抽取/体积预算、`slr_contract.py` 契约解析、`slr_query.py` 检索式、`slr_core.py` 规范化/去重/标准编译/筛选/PRISMA、`slr_appraise.py` 评价/提取/综合/冲突/空白、`slr_case.py` 装配/拆解/覆盖合并/报告、`slr_report.py` 自检/报告/失败骨架）+ `agents/openai.yaml`（助手元数据）+ `assets/`（虚构合成演示输入与期望值）。共 19 个文件、408744 B（`slr_materials.py` 已并入 `slr_util.py`，新增 `slr_contract.py`，恢复 `agents/openai.yaml`）。

**核心设计（规则可执行、证据可定位、结果可复核）**：

1. **问题拆解与协议编译**：`question_breakdown` 输出 research_question、PICO/PICOC 元素（来自 scope/protocol 的 population/intervention/comparison/outcome/context，或对问题文本的中英文启发式拆解）、研究设计、时间窗、语言、主题词概念与拆解状态；scope 字段别名表（中英文），显式纳入/排除条款支持结构化 `rule` 并做字段/运算符同义词规范化（如 publication_year→year、study_design→type、`>=`→gte、`==`→eq、one_of→in）；派生规则（年份→E4、语言→E5、类型→E3、全文可读→E6、主题词→E1；无 topic_terms 且存在未机检条款时由研究问题自动派生 `D-question-topics`→E1，含词形变体匹配）；`protocol.criteria_inventory` 列出全部条款及其可机检性/stage/规则/处理方式；规则算子输出 `True=触发排除`，元数据缺失给 `uncertain` 而非静默排除；不可机判条款保留并标注；标准带内容哈希版本号；支持 `protocol.json` 叠加与 `change_log`；还支持从 `protocol_text` 或长 `search_strategy` 文本扫描年份区间（含 between X and Y）、仅英文/中文、全文必需、仅 RCT/队列等方案表述；案例给定 `constraints`/`scenario` 原样保留到结果与有界方案。
2. **规范化、材料读取与去重**：中英文别名归一（记录 ID、类型、语言、DOI），DOI 合法格式校验；辅助 `sources`/`documents` 映射按记录 id、source_id、DOI、标题合并，纯文档条目不会重复计为新记录；本地全文支持 `fulltext_path` 与自动发现（case 目录、`sources/` 等常见子目录、`/input` 材料目录、`--fulltext-dir`），按 id/source_id/DOI/标题词自动匹配 PDF/TXT/HTML/JSON/CSV，PDF 依次尝试 `pdftotext`、已安装 PDF 库、标准库 zlib 文本流回退，无法读取时如实记录 `fulltext_path_unreadable`/`unreadable_fulltext_ids` 与不确定性；精确 DOI 优先再按规范化标题 + 年份 + 首作者合并，跨年同名记为疑似重复；每次合并记录 `match_basis`、`merged_fields`、`method_counts` 与 `clusters[].merged_field_provenance`。来源读取错误（`status/error` 等）会标记 `source_error:<detail>`、`fulltext_unavailable_at_source`，保留 `retrieval_status/retrieval_error` 并登记 `source_unavailable`，缺全文按 E6 处理。
3. **检索可核查**：布尔检索式解析器（字段前缀 TI/AB/KW/FT/TS/TX/ALL、AND/OR/NOT、括号、引号、`*` 通配），输出命中/未命中、词项统计，并检查检索式是否漏掉已纳入研究。
4. **两轮筛选与分歧留痕**：题目摘要轮 → 全文轮；决定含 `reason_code`、理由、规则 ID、证据定位器、复核者来源；规则引擎 `include` 决定强制绑定 `matched_criteria`（通过的纳入条款 ID 或 `no_exclusion_triggered`）、`criteria_checked` 与至少一条带定位器的原文证据，全文轮自动继承题摘轮已通过的纳入条款；证据回退顺序全文轮 `fulltext→abstract→title`、题摘轮 `abstract→title→fulltext`，缺失即触发自检 `include_decisions_bound`；优先级 `agent_override > case_provided > rule_engine`；无理由的排除覆盖被拒绝并记录 `override_issues`；规则与自带决定不一致时写入分歧记录并登记 `screening_disagreement`；不确定记录不进入下一轮并登记 `screening_uncertain`；输出 `reason_catalog` 与 `excluded_reason_ids` 使每个排除/存疑记录都有理由代码与明细。
5. **PRISMA 恒等式与流程框**：`identified = duplicates_removed + screened`、`screened = ta_excluded + ta_uncertain + fulltext_assessed`、`fulltext_assessed = ft_excluded + ft_uncertain + included`，并逐项对齐去重与两轮决定明细；新增 10 个 `flow` 框（带 `n`、记录 `ids`、`by_reason`）、`excluded_ids`、`excluded_reason_ids`、`fulltext_missing_ids`、`duplicate_ids`，由自检 `prisma_flow_consistent` 复算。
6. **SLR-Lite 质量评价**：五维（问题清晰、设计报告、样本情境、分析报告、局限偏倚）各 0–2 分，依据文本优先全文≥60 字符、再摘要≥40、再标题；否定守卫（如「No limitations were reported」不算披露）；非全文依据标 `provisional` 且 `high` 封顶为 `moderate`；等级权重 high 1.0 / moderate 0.75 / low 0.5 / not_assessable 0.0。
7. **数据提取与逐字定位**：11 个字段提取（关键发现/方向/局限/样本量等线索词同时覆盖中英文，如「结果」「升高」「未发现」「1200名老年人」「局限」），材料载入的全文同样参与提取；定位器 `field#sN[:Lline][start:end]`，切片必须与原文逐字一致；提供证据矩阵与缺失字段清单。
8. **冲突、综合、空白与不确定性**：方向分类（null > mixed > positive/negative > unclear，含中文线索如未发现/未观察到/升高/降低）→ `directional_conflict` / `mixed_including_null`，每条冲突并排展示双方记录、方向、原文摘录、定位器与质量等级；主张分 `material_fact` / `inference` / `uncertain` 并带支撑记录与置信度；空白（无纳入、年份、语言、方面、提取、冲突、筛选不确定）与 16 类不确定性登记（含 `source_unavailable`、`screening_disagreement`、`screening_uncertain`），均声明「仅限所给语料」。
9. **自检与契约**：15 项 `verify_result` 检查（PRISMA 恒等式与重算、PRISMA flow 框、轮次覆盖、去重账目、质量总分、逐字引用、纳入决定条款/证据绑定 `include_decisions_bound`、契约字段等）；契约解析支持字符串/列表/字典（`properties`+`required`、`required_sections`/`fields`/`keys`/`outputs` 等列表键），case 未声明或声明不完整时回退读取 task.md 中的 `output_contract: {...}` JSON 块或「Output contract/输出契约」章节（`contract.source=task/case+task`）；按直接名/规范化名/中英同义词表/点号路径/关键词模糊别名/输入案例同名字段解析并回写顶层，未解析必需字段仍显式置 `null` → `status=partial`；坏输入给出 `failed` 结果（含完整顶层骨架、question_breakdown 与 materials 骨架）与可读诊断而非崩溃。
10. **分层覆盖与可复核**：支持 `/app/work/overrides.json`（含质量维度覆盖与带证据引用）与 `/app/work/protocol.json` 自动加载；CLI 同时支持位置参数与 `--case/--input`、`--output/--out/-o`、`--task/--task-text`（文本或路径）、`--fulltext-dir`（可重复），并强制 UTF-8 输出；省略参数时默认 `/input/case.json` → `/app/output/result.json`（无 `/app/output` 时当前目录 `result.json`），`inspect`/`verify` 同理；`--work` 写出 10 个中间文件；`verify` 可独立重跑；同一输入结果确定。
11. **可直接引用的综述产物**：除默认栏目外输出 `question_breakdown`、`executive_summary`（中英双语确定性摘要）、`materials`（发现文件、载入全文记录、抽取方式、不可读文件）、`constraints`（K01… 约束登记：案例给定约束 `case_supplied`/`case_input`、年份/语言/全文/离线检索/来源不可用/冲突等）与 `bounded_proposal`（仅基于所给语料的下一步方案、`supplied_constraints`、`supplied_scenario`、存在案例约束时首步 `constraint_respect`、未主张项与审批门）；Markdown 报告同步含 `0. Executive summary`、`7. Bounded proposal and constraints`、`8. Self-verification`。
12. **紧凑可评测输出（保留全部来源定位器与核心区块）**：`result.json` 以单行紧凑 JSON 写出（演示样例 113,977 B，v3 缩进版为 165,063 B，约小 31%）；`slim_result` 改为无损去重，仅删除 `(locator, quote, field, stage, purpose)` 完全相同的重复条目，保留全部不同定位器与引文（演示 77 个定位器全部保留，其中 55 条带引文、20 个 `:provided` 字段定位器，`sources` 22,901 B，`verified_quotes` 36）；确定性 200KB 体积预算（`RESULT_BUDGET_BYTES = 200 * 1024`）仅在超限时启动 `enforce_result_budget`，31 个阶段分两组：先执行 17 个次要文本优先阶段（`empty_meta_fields_dropped` → `records_slimmed` → `report_capped_12000` → `text_fields_capped_600` → `appraisal_labels_dropped` → `matrix_quality_slimmed` → `values_capped_400` → `report_capped_8000` → `screening_aux_dropped` → `text_fields_capped_400` → `values_capped_240` → `report_capped_5000` → `text_fields_capped_240` → `values_capped_160` → `report_capped_3000` → `text_fields_capped_160` → `values_capped_100`），只压缩空字段、记录账本冗余字段、报告 Markdown、长文本/数值字段、评价标签、矩阵摘要与筛选辅助字段，不动引文与定位器；仍超限时才进入 14 个证据兜底阶段（`quotes_capped_480` → `quotes_capped_320` → `quotes_capped_240` → `sources_locators_capped_24` → `quotes_capped_160` → `quotes_capped_120` → `sources_locators_capped_12` → `quotes_capped_80` → `quotes_capped_60` → `sources_locators_capped_6` → `quotes_capped_30` → `sources_locators_capped_3` → `evidence_matrix_quotes_dropped` → `report_capped_2500`），截短引文时同步改写定位器 `[start:end]` 偏移，保持逐字可核验；`output_budget` 记录 `{budget_bytes, initial_bytes, compact_bytes, trimmed, stages_applied}`；`inspect`/`run`/`verify` 的 stdout 均为 ≤2KB 紧凑 JSON 摘要（演示实测 1,665 / 957 / 1,707 B），异常输出截短到 ≤240 字符；SKILL.md 提醒 harness 零参数主命令并给出三行显式命令块、中间产物只写到 `/app/work` 不要放进 `/app/output`、先跑出诚实结果再用 overrides/protocol 补齐人工判断并复跑 `verify` 至 15/15、最终答复给出简洁结构化摘要而非粘贴整份 result.json，并明确不要手工删减判断/引文/定位器或改写 result.json 证据字段来压缩体积；恢复一个虚构最小调用示例（含输入、命令与输出摘录，标注非正式结果）。

## 好效果

以下数字全部来自实际自测；输入 `assets/demo_case.json` 是手写虚构记录（`SYNTHETIC DEMO`，17 条，含 DOI/标题变体重复、缺失年份、PDF 文本层错误、案例自带排除决定与规则分歧），**自造样例，不代表官方评分**。

| 指标 | 本方法 | 朴素基线（标题含主题词即纳入） |
| --- | --- | --- |
| 纳入精确率 / 召回率 / F1 | 1.00 / 1.00 / 1.00（TP=4，FP=0，FN=0） | 0.23 / 0.75 / 0.35（TP=3，FP=10，FN=1） |
| 去除重复 | 3（与期望一致） | 0 |
| 排除/不确定理由正确 | 9/9 | 0/9（无理由） |
| 质量等级正确 | 4/4 | 0/4 |
| 方向判定正确 | 4/4 | 0/4 |
| 冲突识别 | 2（与期望一致） | 0 |
| 研究空白识别 | 6（与期望一致） | 0 |
| 不确定性类型与期望一致 | 是 | 否 |
| 逐字核验通过的引用数 | 36 | 0 |
| PRISMA 恒等式一致 | 是 | 否 |
| PRISMA flow 框（带记录 ID） | 10 | 0 |
| 下一步方案步骤 / 约束登记 | 9 / 12 | 0 / 0 |
| 自检通过项 | 15/15，`status=ok` | 未运行 |

- `slr.py demo` 输出 `PASS`（退出码 0），方法纳入 P/R/F1=1.00 且 10 个 PRISMA flow 框与计数一致；`run --work` 生成 10 个中间文件；带 overrides 的手工复核运行：合法纳入覆盖被接受、无理由的排除覆盖被拒绝并登记 `override_issue`，纳入 ID 与 PRISMA flow 同步更新，引用逐字核验全部通过，自检 15/15。带空格/中文路径的 `--case/--output` 与内联 `--task-text` 调用也已通过测试。
- 紧凑输出与体积预算实测（均为自造样例，不代表官方评分）：demo 的 `result.json` 为单行紧凑 JSON 113,977 B（`output_budget.compact_bytes`=113,976，v3 缩进版 165,063 B，下降约 31%），两次运行逐字节一致，`trimmed=false`；`inspect` / `run` / `verify` stdout 分别为 1,665 / 957 / 1,707 B（均 ≤2KB）；`sources` 保留 77 个定位器（55 条带引文 + 20 个 `:provided`，无重复）、22,901 B，15/15 自检且 `verified_quotes=36`。把 demo 结果预算强制设为 `initial_bytes - 8000` 时 113,976 → 105,846 B（`trimmed=true`），只应用 `empty_meta_fields_dropped`/`records_slimmed`/`appraisal_labels_dropped` 三个次要文本阶段，77 个定位器与 55 条引文全部保留，15/15 自检仍通过。10 条长全文合成案例 105,212 B（`trimmed=false`），100 个定位器全部带引文；32 条长摘要/全文案例 279,209 → 199,765 B（14 个阶段：先应用 12 个次要文本/无损阶段，再进入 `quotes_capped_80`/`quotes_capped_60`/`sources_locators_capped_6` 证据兜底）；40 条案例 342,460 → 204,434 B（17 个阶段，追加 `quotes_capped_30`/`sources_locators_capped_3`/`evidence_matrix_quotes_dropped`）；48 条 405,692 → 239,715 B（18 个阶段）与 56 条 468,924 → 275,508 B（19 个阶段）在全部阶段用尽后仍高于 200KB，如实记录超出预算的 `compact_bytes`；上述案例均 `verify` 15/15 通过且重复运行逐字节一致。
- 新功能自测（均为自造虚构样例，不代表官方评分）：(a) 调用 `run case.json --fulltext-dir <extra>` 仅传 case 一项位置参数即可在 cwd 写出 `result.json`，从额外目录匹配并读取 `ext-M1.txt` 作为全文，15/15 通过；`verify`/`inspect` 带 `--fulltext-dir` 同样识别；缺失 case 时仍写 `status=failed` 全部骨架并 exit 2。(b) 本地材料测试：在临时案例目录构造最小 PDF 与 `sources/D2.txt`，自动发现 2 个文件并载入 2 条记录全文，`materials` 摘要与 `change_log` 记录抽取方式，15/15 通过；无真实 case 文件且未传 `--fulltext-dir` 时不做目录扫描，避免误读工作区。(c) 两个明显不同的虚构合成案例：案例 A（英文，间歇性禁食 vs 工作记忆，5 条记录）纳入 4 条、质量 4 条 high、方向 positive/negative/null 混合、冲突 2 类、空白 4 类、`framework=heuristic`；案例 B（中文，PM2.5 与心血管事件队列，3 条记录）纳入 B1/B2 两条、E1 排除 1 条、质量 2 条 moderate、方向 B1=positive/B2=null、冲突 1 类 `mixed_including_null`、空白 5 类（含 `conflicting_evidence`）、`framework=provided`、PICO 逐项来自案例；两者 15/15 自检通过且问题拆解/纳入集合/等级分布/冲突/空白/综合主张/约束/报告均显著不同。
- 坏输入（非法 JSON）返回 `status=failed`、退出码 2，仍保留全部顶层区块并在 `uncertainty` 登记 `pipeline_failed`；篡改结果后 `verify` 退出码 1 并指出失败检查项。
- 单元测试 `repo/tests/test_research_slr_skill.py` 共 49 个用例，自测命令 `python -B -X utf8 -m unittest discover -s tests -p "test_research_slr_skill.py" -v`：`Ran 49 tests in ~15s / OK`（退出码 0）。覆盖原有 36 项 + v3 新增 8 项（PDF 抽取与本地材料自动发现/匹配、来源/文档辅助映射不重复计数、task.md 问题与输出契约回退、规则字段/运算符同义词与 `criteria_inventory`、`include_decisions_bound` 与证据绑定、`question_breakdown` 与案例约束/场景/有界方案、CLI 省略参数与 `--fulltext-dir`/坏输入兜底、两个明显不同的虚构合成案例输出差异）+ 5 项紧凑输出/预算测试（demo 紧凑输出与 `slim_result` 无损去重断言：预算为 200KB、77 个定位器键唯一、≥55 条带引文、20 个 `:provided`；`_shrink_quote` 定位器偏移一致；强制预算裁剪后 15/15 自检仍通过并记录 `output_budget_trimmed`；中等预算裁剪只触发次要文本阶段、保留全部 77 个定位器与 55 条引文；40 条长文本案例 CLI 结果 ≤200KB 且 stdout ≤2KB、两次运行逐字节一致）。

**演示命令**：

```bash
# 本地仓库内
python -B -X utf8 skills/research-slr/scripts/slr.py demo /tmp/slr_demo
# 运行环境内
python -B /skills/weekly-skill/scripts/slr.py demo /tmp/slr_demo
# 正式运行
python -B /skills/weekly-skill/scripts/slr.py run   # 零参数主命令：默认 /input/case.json → /app/output/result.json
```

**已知限制**：

- 质量评价与字段提取是基于线索词和句子的启发式，不是语义理解；语言以中英文为主，其他语言只做基础规范化。
- 方向冲突按整体结论与 `overall_finding` 粗粒度分组，不细分到每个结局指标。
- 规则引擎只能检查元数据可判条款；依赖全文内容的条款保留为 `not_machine_checkable` 并进入不确定性登记。
- 全文来自案例记录或本地材料文件；不抓取网络。PDF 抽取为尽力而为：优先本机 `pdftotext`、已安装 PDF 库，最后用标准库 zlib 文本流回退；不做 OCR，扫描版/加密/超大 PDF 会标记不可读并登记不确定性，可先抽取为 TXT 后放入 `/app/work/fulltexts/` 重跑。来源读取错误按 `E6`/`source_unavailable` 记录，不解析或猜测缺失全文；prose 方案只解析常见中英文限制表述，复杂规则须结构化给出；结论与空白只针对所给记录集合，不代表真实世界文献全貌。
- 契约字段只能映射到已实现的区块；声明了未知字段时给出 `unresolved_fields` 并降级为 `partial`，不会编造内容。
- 体积预算在 200KB 内优先压缩空字段、记录冗余字段、报告 Markdown 与长文本/数值等次要文本，不减少引文与定位器；只有第一组 17 个次要文本阶段用尽仍超限时，才作为最后手段截短引文（并同步改写定位器偏移）并收缩单来源定位器数量；极端超大规模案例若 31 个阶段全部用尽仍可能高于 200KB，实际字节与生效阶段见 `output_budget`（`compact_bytes`/`stages_applied`）。
