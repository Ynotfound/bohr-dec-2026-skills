---
name: research-novelty
description: "科研选题与创新性评估：对研究设想做可检验性拆解与改写并保留输入自带的边界声明，按给定检索范围与纳排规则筛选来源并汇总检索覆盖，把每条创新陈述回链到逐字核对的证据，区分全新/增量/重复/跨领域迁移/无法确定并给出确定性置信度与补检方向，登记相互冲突的证据并逐条评估可行性前提与资源需求，最后按题面输出契约生成保留全部字段和 case_id 的 result.json、立项决策建议、四交付六内容自检清单与 21 项 verify 自查结果。关键词：科研选题，创新性评估，新颖性边界，证据回链，引文核对，可检验性，可行性前提，冲突证据，novelty assessment, research topic, evidence audit, deterministic, offline。"
---

# research-novelty

面向“科研选题与创新性评估”任务的离线确定性技能：把研究设想拆成可检验要素，把创新陈述、可行性前提与来源材料逐条对齐，基于输入文献集合与选题实时计算筛选结论、检索覆盖、创新陈述的新颖性类别与置信度、冲突证据、可行性资源需求与立项决策，输出有边界、有出处、有不确定性的评估结果与中文简报。所有判断只依据实际输入文件与其中给出的材料，不联网补造文献、数据或结论；换一份输入，筛选、覆盖、类别、置信度、决策与摘要都会随证据变化，不存在固定模板答案。

## 何时使用

- 需要评审一个研究设想/选题：判断研究问题是否可检验、创新点是否已被给定证据覆盖、属于全新/增量/重复/跨领域迁移中的哪一类、证据之间是否矛盾、可行性前提与资源是否具备。
- 输入是结构化或半结构化的 `case.json`（来源、证据记录、研究设想、创新陈述、前提、检索范围/检索协议、输出契约），字段命名与嵌套形式可能与文档示例不同。
- 需要把结果写成严格符合输出契约的 `/app/output/result.json`，并保留 `case_id`、不确定性与变更记录；需要中文简报 `report.md` 说明立项建议与补检方向。

## 先读材料（按优先级）

1. `/input/task.md`：本轮题面、输出契约与预算（64 次请求 / 900 秒 / 16384 tokens）。若题面与技能说明冲突，以题面为准。
2. `/input/case.json`（或实际输入文件）：唯一事实来源。来源原文、证据记录、研究设想、创新陈述、前提与检索协议都在其中；不要依据错误的领域标签补造数据、引文或文献。
3. 技能自带说明：`references/contract.md`（输出契约与写入流程）、`references/method.md`（算法规则、阈值与限制）。

## 工具与命令

以下命令可在任意工作目录执行（脚本按自身路径定位 `assets/`；运行环境通常安装在 `/skills/weekly-skill`）：

```bash
python -B scripts/novelty.py inspect /input/case.json
python -B scripts/novelty.py auto /input /app/output
python -B scripts/novelty.py run /input/case.json /app/work/out
python -B scripts/novelty.py run --input /input /app/work/out
python -B scripts/novelty.py verify /input/case.json /app/work/out
python -B scripts/novelty.py validate-result /app/output/result.json /input/case.json
python -B scripts/novelty.py demo /app/work/demo
```

- `inspect`：只做规范化与字段映射诊断，打印 `mapping`、来源/陈述/前提 id 列表、检索范围摘要（`queries` / `databases` / `language` / `protocol_status`）、`proposal_boundaries`、契约必填字段与输入问题码；先核对 id 与真实材料一一对应，再采信后续结果。
- `run <case> <outdir> [--labels labels.json]`：完整评估，写出 `analysis.json`、`result.json`、`verification.json` 与中文简报 `report.md`；提供标注文件时另写 `comparison.json`（技能自带朴素基线对照，仅用于自测）。退出码 0 表示已生成；终端摘要给出 `verification_ok`、`contract_missing`、`novelty_summary`、`novelty_classes`、`decision`、`search_coverage` 与 `feasibility_verdict`。
- `auto [input_dir] [outdir] [--work-dir DIR] [--case FILE]`：零参数或目录自动发现（默认 `/input` 与 `/app/output`）。从输入目录寻找 case JSON（兼容 `{case: ...}` 包装与根为列表的文件并记 `CASE_ROOT_LIST`）、task 题面（提取 `output_contract` 并入 effective case）与附加材料（`.md` / `.txt` / `.csv` / `.json` / `.html` / PDF 尽力提取文本）；按内容去重，跳过重复、二进制与不可读文件并逐个记录 `material_scan`；合并为 effective case 后运行同一 9 步流水线，写出 `result.json`、`report.md`、`verification.json`、`analysis.json` 与 `effective_case.json`，并在结果中写入 `input_discovery` 与 `material_scan`。分析异常时仍落盘完整 schema 的诚实骨架（`fallback.used=true`、`status=insufficient_evidence`、`decision=insufficient_evidence`、`verification.failed=["analysis_not_completed"]`），退出码 0 并给出摘要。
- `run --input <dir> <outdir>`：等价于 `auto` 的目录自动发现模式；`run` 既无 case 也无 `--input` 时以 2 退出并输出可读诊断。
- `verify <case> <outdir>`：从原始输入重算并核对 `result.json` 的 21 项检查，退出码 0 通过、3 不通过（并列出失败检查名）。
- `validate-result <result> <case>`：检查结果结构、`case_id` 与输出契约字段覆盖（含别名字段映射），缺失契约字段时列出 `contract field missing: ...` 并以 3 退出。
- `demo <outdir>`：运行自带虚构合成样例 SYN-NOVELTY-001，写出 `analysis.json`、`result.json`、`verification.json`、`comparison.json` 与 `report.md`；第二个虚构样例可用 `run assets/case_demo_alt.json <outdir>` 运行。
- 仅依赖 Python 3.8+ 标准库，离线、确定性、UTF-8 无 BOM；同一输入重复运行字节一致。无需联网检索，也不发起网页请求。

## 运行步骤

1. 读 `/input/task.md` 与输入 JSON；若不确定字段能否被识别，先跑 `inspect` 并人工核对 `mapping`、`source_ids`、`claim_ids`、`premise_ids`、`contract_required_fields`、检索范围摘要与 `proposal_boundaries`。
2. 运行 `run` 把产物写到 `/app/work/out`（工作目录 `/app/work`），查看终端摘要中的 `status`、`verification_ok`、`contract_missing`、`novelty_classes`、`decision` 与 `search_coverage`；若输入目录还含题面或附加材料，可直接运行 `auto /input /app/output`（或 `run --input /input /app/work/out`）一步完成发现、合并、评估与写盘，再核对 `input_discovery` 与 `material_scan`。
3. 运行 `verify` 确认退出码 0；若失败，按 `failed` 检查项修复输入或重跑，不要手工篡改结果字段。
4. 把 `/app/work/out/result.json` 复制为 `/app/output/result.json`（目录不存在则创建），再运行 `validate-result` 确认 `case_id` 与全部契约字段存在。
5. 用中文向用户简要说明（可直接引用 `report.md`）：研究问题可检验性缺口与边界声明、每条创新陈述的范围受限结论/新颖性类别/置信度/补检方向、冲突证据、可行性阻碍前提与资源需求、立项建议与条件；不得把 `not_found_in_scope` 说成“全球首创”。

## 算法核心（确定性 9 步流水线）

1. **输入规范化与字段映射（步骤 1）**：容忍常见中英文字段别名与对象/列表两种写法；`_norm_passage` 兼容 `exact_quote` / `verbatim_quote` / `quote_text` 等引文别名与 `doc_id` / `paper_id` / `locus` / `rationale` 等来源、定位、备注别名；来源字段支持 `fields` 对象或 `[{field/name/dimension, value/text/content}]` 列表，正文兼容 `fulltext` / `body_text` / `paper_text` / `extracted_text` / `abstract_text`；`records` 支持列表或对象映射并保留显式 `verbatim: false`；`premises` 支持类别键对象（如 `{"data": {...}, "compute": "..."}`）；`proposal` 提取 `boundaries`（边界/不声称/不声称全球首创等声明，字符串、列表或对象均转列表）；`scope` 支持顶层 `scope` / `retrieval` / `search_scope` / `protocol` / `review_scope` / `search_protocol` / `screening_protocol` / `retrieval_protocol` / `search_strategy` / `search`，可为字符串、列表或对象，并递归读取嵌套 `screening` / `criteria` / `eligibility` / `rules` / `protocol_detail`，解析“纳入：/排除：/include:/exclude:”前缀与多行协议；`output_contract` 可为对象、列表或字符串：支持 `required_fields` / `properties` / `required` / `deliverables` 等包装键与 json-schema 嵌套（纯 schema 嵌套子属性不被误当顶层字段）、`{name/field/key/section/id}` 字段条目、字段名到说明的映射字典（中文仅保留可映射短名）、反引号字符串（任意字段名）或纯散文（仅保留内置顶层键与 ≤6 字已知中文别名，未知词不加入）；题面围栏 JSON 兼容嵌套与 CRLF，题面散文回退只在契约标记附近保留 schema 已知字段名（未知词不添加）。字段别名扩展兼容 camelCase 正文（`fullText` / `bodyText` / `abstractText` 等）、陈述/前提别名（`claim_text` / `innovation` / `contribution` / `requirement` / `assumption`）与 `components` 别名（`object_of_study` / `outcome_variables` / `control_group` / `research_hypothesis` / `falsification_criterion`）；`inclusion_criteria` 等字段可为 `{"include": [...], "exclude": [...]}` 字典并分别归入纳入/排除词。缺失 `case_id`、空陈述、未知来源引用、重复 id 等都会显式记录进 `issues` / `change_log` / `mapping`，不静默丢弃。

2. **IDF 构建与来源筛选（步骤 2）**：在筛选前基于全部来源全文构建 IDF。显式处置（`included` / `excluded` / `unclear` 字段、`excluded: true` 或 `decision` / `eligibility` / `disposition_decision` 文本）优先；否则命中排除词 → `excluded`；无纳入词表 → `included`；命中纳入词 → `included`；有纳入词表但未命中 → `unclear`，若全部来源均未命中则改标 `unclassified` 并保留在池中并记 `INCLUDE_CRITERIA_UNMATCHED`。匹配 `match_terms` 先做大小写不敏感空白归一化子串匹配；对长度 ≥12 的长筛选标准句，若字面未命中则用词元覆盖率兜底（共享 token ≥3 且覆盖标准句 token 比例 ≥0.6）；`matched_terms` 始终记录原标准词。每条筛选记录附 `year` 与 `date_in_range`；日期范围仅用于核对展示与覆盖汇总，不自动剔除来源。候选池 = `included` + `unclassified`；`excluded` / `unclear` 保留在矩阵中但不参与覆盖打分。

3. **证据矩阵与引文逐字核对（步骤 3）**：来源段落、创新陈述引用、前提引用统一编号，逐条给出 `source_id`、`locator`、`quote`、`field`、`polarity`、`linked_to`、`quote_status`、`quote_match`、`grounded`、`matched_field`。引文匹配 `quote_found` / `quote_match` 先做 NFKC、大小写折叠、字母连字符跨行合并、破折号/弯引号/软连字符归一、压缩连续空白并去首尾引号；普通引文按连续子串（`exact`），含省略号（`...` / `…`）时按分片顺序全部命中（`ellipsis_fragments`）视为逐字核实，空引文 `empty`、其余未命中 `none`；空引文不核对。状态：来源不存在 → `unknown_source`；无原文 → `no_source_text`；逐字命中 → `verified`；未命中 → `mismatch`（记 `QUOTE_NOT_FOUND`）；`verbatim=false` 且有引文 → `not_verbatim`；仅 locator → `locator_only`；都没有 → `no_quote`；缺 locator 且非逐字命中 → `MISSING_LOCATOR`。`grounded` 仅当 `verified`、`locator_only`，或 `not_verbatim` 且带 locator；失败引文不用于支撑前提。陈述近似来源定位 `_locate_evidence` 优先使用该陈述已核实的 grounded 引用（verified 优先），否则依次回退到来源段落、句子、标题，并在 `nearest_sources[].matched_field` 记录匹配依据。

4. **研究问题五要素可检验性与边界声明（步骤 4）**：拆为对象 `object`、变量/指标 `variables`、比较基线 `baseline`、预期结论 `expected`、可证伪条件 `falsification`，状态区分 `explicit`（显式字段）、`cue`（线索词，较弱）、`missing`；`testable=true` 当且仅当五项均非 `missing` 且存在设想/要素文本，`score = (5 - |missing|) / 5`。输入自带的边界声明写入 `research_question.boundaries`；有边界时 `boundary_note` 以“设想自带边界声明：…”呈现并进入决策条件，无边界时默认“仅限给定证据范围”。改写模板逐项填入已有文本，缺失项以【待补充：标签】占位，不编造研究设计。

5. **创新陈述类型、覆盖判断、新颖性类别、置信度与补检方向（步骤 5）**：按线索词与显式 `type` 归为 `method` / `data` / `scenario_transfer` / `conclusion_revision` / `unspecified`（`构建/搭建/开发/机制/策略` 归方法类，`data` 仅匹配明确的数据集/基准/语料/数据资源短语）。分词为拉丁词（长度 ≥2）与 CJK 字符二元组；相似度 = `0.5 * cosine(陈述, 来源标题+正文+字段)` + `0.5 * max_chunk cosine(陈述, 标题或最相近句子)`，TF-IDF 余弦，空向量为 0；只与候选池来源比较，取正分前 3 为 `nearest_sources`（含 `source_id` / `source_title` / `score` / `matched_field` / `evidence_id`）。阈值 `HIGH_SIM=0.55`、`PARTIAL_SIM=0.32`：`best_score >= 0.55` → `covered`；`0.32 <= best_score < 0.55` 时若存在回链到近似来源（`score >= 0.32`）且 `quote_status=verified` 的引文 → `covered`（边界说明注明词面部分重合 + 已核实引文回链），否则 `partially_covered`；`< 0.32` → `not_found_in_scope` 并强制附范围限定（即使陈述引用了已核实来源引文也不改写覆盖结论，引文只记入证据矩阵与定位）；空陈述或无候选来源 → `cannot_determine`。每条陈述输出：
   - `novelty_class` / `novelty_class_zh`：`cannot_determine` → `undetermined`（无法确定）；`scenario_transfer` 且 `covered` / `partially_covered` → `cross_domain_transfer`（跨领域迁移）；`covered` → `duplicate`（重复）；`partially_covered` → `incremental`（增量）；`not_found_in_scope` → `new_in_scope`（全新，仅限给定证据范围）。`novelty_assessment.novelty_classes` 汇总五类计数，原 `summary` 四项覆盖结论计数保持不变。
   - `overlap`：`nearest_source_id`、`best_score`、`overlap_dimensions`、`difference_dimensions`、`unknown_dimensions`（任务/方法/数据/评价/结论五维词面命中）、`evidence`（最近来源的证据 id/定位/引文）；`difference_statement` 给出可核查差异说明与“不得说成全球首创”的边界提示。
   - `confidence`：`score` 范围 0.05–0.95（保留两位小数）与 `level`（`high >= 0.75`、`medium >= 0.45`、其余 `low`），`basis` 列出加减分依据。基准 0.85；`cannot_determine` 固定 0.2；`not_found_in_scope` 时候选池 <3 篇 -0.3、最接近分距部分阈值 <0.08 -0.15、候选池 ≥5 且最高分低于 `PARTIAL_SIM - 0.15` +0.05；`covered` / `partially_covered` 时相似度距判定阈值 <0.05 -0.2、最近来源已定位到具体证据记录 +0.05、没有任何字段维度重合计 -0.1；陈述引用有问题 -0.2；涉冲突 -0.15；类型 `unspecified` -0.1。置信度是确定性规则推断，不是统计概率。
   - `followup_search`：`keywords` 用 `top_terms` 从陈述抽取（最多 6 个，排除停用词）；`queries` 由最近来源补检、关键词组合复核、同类型对照工作三类方向生成；空陈述时提示先补写可检验陈述。

6. **冲突证据登记（步骤 6）**：同一 `field` 下方向相反（`supports` / `opposes`）的记录成组登记；显式 `contradicts` 按证据 id 或来源 id 匹配登记，匹配不到记 `DANGLING_CONTRADICTS`。`positions` 保留双方原文、定位、极性与核实状态，`resolution=retained_both_no_average`，不做多数表决或平均。受影响且结论为 `covered` / `partially_covered` 的陈述标记 `contested`，重算置信度（-0.15）并追加边界说明。

7. **可行性前提审计与资源/后续动作规划（步骤 7）**：逐条前提核对显式状态、假设线索词、证据引用位置与引文核实：有据且引用已核实/有定位 → `supported_by_material`；显式或线索假设 → `assumption`；无引用且无假设线索或引文未核实/不匹配 → `unsupported` / `unverified`（显式声称 supported 但引文失败会降级并记 `PREMISE_EVIDENCE_UNVERIFIED` / `PREMISE_SUPPORT_UNGROUNDED`）。每条前提输出 `status`、`basis`、`verified_evidence`、`rejected_evidence`、`contested` 与 `next_step`（已由材料支撑时为空字符串，否则按 `data` / `compute` / `experimental` / `time` / `personnel` / `other` 给出补齐或转为显式假设的具体动作）。可行性结论：无前提 → `cannot_determine`；存在 `unsupported` / `unverified` → `blocked_on_unverified_or_unsupported_premises`；仅存在 `assumption` → `feasible_conditional`；全部有据 → `feasible_evidence_backed`。`feasibility.resource_requirements` 按类别汇总 `count`、`status_counts`、`worst_status`（`supported` / `conditional` / `blocked`）、`premise_ids`、`blocking_premise_ids` 与类别级 `next_step`；`feasibility.next_steps` 按输入顺序列出所有未达 `supported_by_material` 的前提动作。

8. **检索覆盖、输出契约与立项决策（步骤 8）**：`search_coverage` 汇总 `queries`（输入检索式，缺省时由纳入关键词用 AND 推导）、`databases`、`language`、`protocol_status`（读取 `protocol_status` / `review_status` / `registration` / `prisma` / `status` / `协议状态`，仅给出协议文本时回退 `reported`，原文保留在 `protocol_status` 或 `protocol_note`）、`criteria`（include/exclude 每项含 `term`、`kind`、`matched_sources` 及原始纳排文本）、`date_coverage`（目标区间、输入来源最小/最大年份、`outside_target`、`unknown_year`、`source_years`）、`field_coverage`（任务/方法/数据/评价/结论五维 `present` / `total` / `missing_sources`）、`pool_composition`（筛选计数 + `pool_size`）、`coverage_note` 与可复现核对步骤 `reproduce_steps`。输出契约经 `nv_policy.resolve_contract` 解析：内置 26 个顶层键按原名接受，别名规则映射到对应章节并在结果顶层以原字段名写出同一内容，子字段别名按目标子载荷写入（`claims` / `核心贡献` → `novelty_assessment.claims`、`premises` → `feasibility.premises`、`boundaries` / `研究边界` → `research_question.boundaries`、`records` → `evidence_matrix`、`search_protocol` / `检索协议` → `search_coverage`、`prior_work` → `comparison_matrix`、`risks_and_mitigations` / `risk_register` → `uncertainties`、`检索关键词` → `search_coverage.queries`、`screening_protocol` / `筛选方案` → `screening`、`资源需求` → `feasibility`）。别名按规则顺序匹配：含 `evidence` / `source` / `quote` / `grounding` / `records` 的字段名优先归 `evidence_matrix`（如 `claim_evidence`、`claim_grounding`），纯陈述/贡献类名称（`claim` / `claims` / `contribution` / `核心贡献`）才归 `novelty_assessment`。`contract_check` 报告 `required` / `present` / `aliases` / `missing`；分析失败 fallback 同样解析别名并保留 `case_id` 与契约字段；无法映射的字段记 `CONTRACT_FIELD_UNMAPPED` 问题与不确定性、置 `status=partial` 与 `status_flags.contract_missing`。`decision` 由确定性规则从状态与各章节计算：五项门槛 `gate_checks`（`evidence_base`、`testable_question`、`novelty_boundary`、`feasibility_premises`、`output_contract`）；建议按优先级 `insufficient_evidence` → `revise_question`（问题不可检验）→ `fix_contract`（契约缺失）→ `revise_claims`（全部陈述 covered）→ `resolve_premises`（存在 unsupported/unverified 前提）→ `proceed_conditional`（有条件可行性、假设、部分重合、范围内空白、冲突或弱要素）→ `proceed`；并输出中文 `recommendation_zh`、`rationale`、`conditions`（含假设、补检条件与设想自带边界声明）、`required_actions` 与 `scope_limit_note`。`summary` 末尾追加立项建议句。

9. **状态、不确定性与四交付六内容自检（步骤 9）**：汇总 `complete` / `partial` / `insufficient_evidence`；`status_flags` 列出问题拆解缺失、无设想文本、无法确定陈述、未支持前提、引文问题、待定/未分类来源、缺失 `case_id` 与契约缺失等原因。`deliverable_check` 逐项检查四类交付物 `deliverables`（`problem_definition` 研究问题定义、`prior_work_comparison` 已有工作比较、`innovation_identification` 创新点识别、`feasibility_judgment` 可行性判断）与六类内容 `content_coverage`（`question_decomposition` 问题拆解、`search_coverage` 检索覆盖、`evidence_backlinks` 证据回链、`conflicting_evidence` 冲突证据、`synthesis` 综合结论、`research_gaps` 研究空白），每项含 `label_zh`、`present`、状态/摘要或细节，并给出 `all_four_deliverables_present`、`all_six_content_items_present` 与 `contract_missing`。`verify` 独立从输入重算 21 项检查：`case_id_matches_input`、`screening_counts_reconcile`、`claim_verdict_partition`、`claim_verdicts_grounded_and_bounded`、`novelty_classes_consistent`、`absence_claims_registered_as_uncertainty`、`conflicts_have_opposing_positions`、`premise_status_grounded`、`quote_verification_recomputed`、`contract_fields_present`、`required_sections_present`，以及重算一致性的 `status_matches_recomputation`、`conflicts_match_recomputation`、`novelty_matches_recomputation`、`feasibility_matches_recomputation`、`search_coverage_matches_recomputation`、`decision_matches_recomputation`、`deliverable_check_matches_recomputation`、`question_matches_recomputation`、`evidence_matches_recomputation`、`summary_matches_recomputation`。

## 输出契约与最终写入

- `schema_version` 为 `research-novelty/1.1`，`skill.version` 与 `method_meta.version` 为 `1.1.0`。
- `result.json` 顶层字段：`case_id`、`schema_version`、`skill`、`status`、`input_summary`、`research_question`、`screening`、`search_coverage`、`comparison_matrix`、`evidence_matrix`、`novelty_assessment`、`research_gaps`、`conflicts`、`feasibility`、`uncertainties`、`issues`、`summary`、`sources`、`method_meta`、`change_log`、`limitations`、`output_contract`、`contract_check`、`verification`、`decision`、`deliverable_check`（输入契约要求的别名键另在顶层写出）。
- 无论输入契约字段名使用何种别名（如 `research_question` / `question`、`comparison_matrix` / `comparison_table`、`检索覆盖` / `search_coverage`、`交付自查` / `deliverable_check`），结果都保留原始契约要求的字段名与 `case_id`；`contract_check.missing` 应为空，无法映射的字段会如实列出而不是伪造。
- 推荐流程：`run` 输出到 `/app/work/out` → `verify` 退出码 0 → 复制为 `/app/output/result.json` → `validate-result` 退出码 0。若需在结果中补充面向题面的说明，只能新增不破坏已核实字段的附加键，并重新运行 `verify`。
- 诚实性要求：`not_found_in_scope` 只表示给定证据内未见覆盖；`supported_by_material` 只表示材料内有可核实来源；冲突不做多数裁决；置信度是确定性规则分数而非统计概率；立项建议仅限给定输入证据范围；`uncertainties` 与 `change_log` 如实记录输入修正、别名映射与降级。

## 限制与异常处置

- 相似度是词面统计，不是语义理解：同义改写、跨语言、极短文本可能漏判；阈值与“部分重合区间已核实引文回链”规则见 `references/method.md`（低于部分阈值一律判 `not_found_in_scope`，已核实引文不提升覆盖），结论须人工复核。长筛选标准句的词元覆盖兜底可能放宽字面匹配，`matched_terms` 保留原标准词供核对。
- 引文核对做归一化后的逐字/省略号分片匹配（连字符断行、弯引号、破折号、软连字符与空白归一，记录 `quote_match`）；改写、翻译与 OCR 噪声仍会被标为 `mismatch`，此时请回看原文并用 `verbatim: false` 标为转述或修正引文，不得把失败引文当作支撑。
- 不推断“全球首创”；证据池之外的文献无法评估；`followup_search` 只给补检方向，不联网执行检索。证据不足时宁可 `cannot_determine` 或降级状态。
- 诊断与退出码：输入 JSON 损坏/根不是对象/缺来源/字段类型错误时，stderr 输出 `INPUT ERROR:` 或 `FILE ERROR:` 诊断并以 2 退出；`verify`/`validate-result` 不通过以 3 退出。常见输入问题码（`MISSING_CASE_ID`、`SCOPE_NOT_OBJECT`、`UNKNOWN_SOURCE`、`QUOTE_NOT_FOUND`、`MISSING_CLAIM_TEXT`、`MISSING_PREMISE_CATEGORY`、`CONTRACT_FIELD_UNMAPPED` 等）保存在 `issues`，不会静默吞掉。
- 空来源或全部来源被排除：覆盖判断为 `cannot_determine` / `insufficient_evidence`；无创新陈述或无前提时分别输出空列表并在摘要与不确定性中说明，不编造条目。
- `auto` 的目录发现与材料合并是启发式：case JSON 取首个可用候选（按相对路径字典序稳定选择），附加材料只做文本抽取与简单合并（CSV 记录追加到 `records`、JSON 顶层键合并；PDF 由 `nv_pdf` 尽力提取未压缩与 Flate/ASCII85/ASCIIHex/RunLength 过滤链及 ToUnicode CMap 文本，加密、纯图像与 LZW/Crypt 等不支持编码返回空并标 `unreadable`，公式/表格/多栏版式需人工抽查）；扫描件或不可读 PDF 标记 `unreadable` 而不是猜测；空目录、损坏 JSON 与不可用 case 均输出 `insufficient_evidence` 结果，分析异常则输出完整 schema 的诚实骨架（`fallback.used=true`），不编造结论。
- 资源：纯标准库、离线、线性扫描，千条以内记录在秒级完成，不依赖网络或环境变量。

## 自查与两个虚构合成样例对照

- `verify` 从输入重算上述 21 项检查，全部通过才返回 0；`deliverable_check` 的四交付/六内容布尔值、`decision`、`search_coverage` 与 `novelty_classes` 均受重算一致性检查保护，篡改任一字段会导致 `verify` 退出 3。
- 脚本内置朴素基线（子串匹配判覆盖、非空问题即视为可检验、信任声明的前提状态、不做引文核对、不登记冲突），用于 `--labels` 对照，不能用于正式判断。
- 虚构合成样例 SYN-NOVELTY-001（`assets/case_demo.json` + `assets/labels_demo.json`）：状态 `partial`、立项建议 `revise_question`、可行性 `blocked_on_unverified_or_unsupported_premises`、筛选 included 6 / excluded 1 / unclear 1、候选池 6 篇、新颖性类别 new_in_scope 2 / incremental 0 / duplicate 3 / cross_domain_transfer 1 / undetermined 1、冲突 1 组、`verify` 21 项全部通过；与朴素基线对照：覆盖判断 7/7 对 2/7、无边界宣称“未见覆盖” 0 条对 7 条、可检验性与缺失要素判断正确对错误、前提状态 6/6 对 5/6、冲突召回 1/1 对 0/1、引文问题召回 3/3 对 0/3、来源筛选 8/8 对 6/8。
- 虚构合成样例 SYN-NOVELTY-002（`assets/case_demo_alt.json`，钙钛矿稳定性选题）：状态 `complete`、立项建议 `proceed_conditional`、可行性 `feasible_conditional`、冲突 0 组、筛选 included 4 / excluded 1 / unclear 0、候选池 4 篇、新颖性类别 new_in_scope 2 / incremental 0 / duplicate 2 / cross_domain_transfer 1 / undetermined 0、`verify` 21 项全部通过；其检索式、创新陈述结论、置信度（5 条中 high 4 / medium 1）、筛选结果与摘要均与 SYN-NOVELTY-001 明显不同，说明输出由输入推导。**两个样例均为自造虚构数据，不代表官方评分。**

## 文件清单

共 19 个文本文件（`scripts/` 8 个脚本），全部 UTF-8 无 BOM。

- `SKILL.md`：本说明。
- `SUBMISSION.md`：提交说明（好任务 / 好作品 / 好效果）。
- `references/contract.md`：运行契约、`result.json` 字段与写入流程。
- `references/method.md`：9 步算法规则、阈值、置信度、冲突/前提/决策规则与限制。
- `scripts/novelty.py`：命令行入口（inspect/run/auto/verify/validate-result/demo，`run` 支持 `--input` 目录自动发现）与中文报告渲染。
- `scripts/nv_io.py`：目录输入自动发现与附加材料合并（`auto_run` / `build_effective_case` / `load_material` / 委托 `nv_pdf` 的标准库 PDF 文本提取 / 内容去重 / `material_scan`），仅标准库、离线、确定性。
- `scripts/nv_pdf.py`：独立的标准库 PDF 文本提取器（FlateDecode / ASCII85Decode / ASCIIHexDecode / RunLengthDecode 过滤链、间接 `/Length`、ToUnicode CMap `bfchar`/`bfrange`、文本操作符与断词/连字清理；加密、图像与不支持编码诚实返回空），Python 3.8+、离线确定性。
- `scripts/nv_policy.py`：共享策略层（结果键、契约别名解析、新颖性类别映射、置信度、补检方向、检索覆盖、资源/后续动作、立项决策与交付自检）。
- `scripts/nv_text.py`：分词、IDF 余弦、句子切分、NFKC 引文匹配、长标准句词元覆盖兜底、关键词抽取、极性/类型/线索词规则。
- `scripts/nv_model.py`：输入规范化与字段映射、边界/检索协议/记录/前提/契约字段提取。
- `scripts/nv_audit.py`：9 步评估主流程、朴素基线与标注对照。
- `scripts/nv_result.py`：结果组装、契约检查、21 项 `verify` 重算校验与 JSON 写出。
- `assets/case_demo.json`、`assets/labels_demo.json`、`assets/case_demo_alt.json`、`assets/example_result.json`：两个虚构合成演示样例、自测标注与示例输出（均非官方数据）。
- `agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`：技能元数据与许可信息。
