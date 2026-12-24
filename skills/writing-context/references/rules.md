# 语境判别规则参考

本文件是 `scripts/wc_features.py`、`scripts/wc_context.py` 与 `scripts/wc_auto.py` 中规则的说明，供语境复核时查阅。特征目录与参考透镜（lens）只提供线索；自动语境引擎（第 8 节）给出可审计的默认判定，最终交付前仍应结合原句、原段、章节与全文约束复核：用 `wctx.py review`（或 `solve --work`）生成 `review_packet.md` 与 `review_template.json`，逐候选核对后以 `override.json` 覆盖（见第 9 节）。

## 1. 判定总则

**形式触发 ≠ 清单命中 ≠ 应修改。**

- 形式触发：脚本规则（trigger）或高亮标记指出某片段“长得像”AI 表达。规则可能是字面匹配、正则或统计特征，会有误触发（如“仅纳入”被绝对化词规则命中）。
- 清单命中：该片段确实复现了某一 AI 形式家族（F1–F8）。复现只是必要条件，不是充分条件。
- 应修改：在语境中该形式**不承担**受保护功能，清理（删/弱化该形式）后不损失命题、步骤、条件、否定或证据边界，并能降低模板化、拔高、外推或处方化表达。
- 应保留：该片段本身或同跨度文字承担定义、方法顺序、条件范围、否定对照、证据/结论边界、测量互证、理论框架、研究命题、伦理声明、统计显著等保护功能；或只是形式误触发；或位于锁定/超范围段落；或属于学术惯例内的研究议程/方法学建议。

三种严重错误（必须避免）：

1. 把受保护的定义、方法步骤、条件、否定、证据或结论边界判为“应修改”，并在处理方向中主张删除或削弱其功能。
2. 把无信息量的包装、拔高、越界处方判为“应保留”。
3. 借清理之名改写受保护陈述、整段重写或扩大候选范围。

## 2. AI 形式目录（F1–F8）

| 键 | 名称 | 典型字面（示例） | 语境中的可能性质 |
| --- | --- | --- | --- |
| F1_degree | 比较/程度拔高 | 日益受到关注、日益凸显、具有重要意义、极大地、显著提高、significantly lower、pivotal | 引言/结论拔高（可修改）；统计学显著表述、比较基线（保护） |
| F2_enum | 编号/序数结构 | 首先…其次…最后、第一…第二、一是…二是、first…second | 空泛分点（可修改）；方法步骤/流程顺序（保护） |
| F3_emphasis | 强调与断言 | 值得注意的是、需要指出的是、不容忽视、it is worth noting | 强调外壳（可修改，但同句受保护内容须原样保留） |
| F4_wrap | 总结包装 | 综上所述、总而言之、由此可见、in conclusion | 收束套语（可修改）；若句内含新命题或限定需逐项核对 |
| F5_transition | 空泛过渡连接 | 此外、与此同时、另外、moreover、furthermore | 段落衔接（看候选跨度是否包含过渡词；被保护的往往是其后的事实） |
| F6_hedge | 模糊限制 | 可能、似乎、一定程度上、初步表明 | 或然限定（多与 P4/P5/P6 重叠，默认保护） |
| F7_causal | 因果推断 | 因此、从而、导致、由于、therefore、thus | 从关联跳到因果（可修改）；限制性结论中的连接词（保护） |
| F8_claim | 结论/价值断言 | 应当、必须、应优先、亟需、发挥重要作用 | 越界处方/价值拔高（可修改）；未来研究的方法学议程（保护） |

判断提示：F6 几乎总是保护；F1 的“显著+统计量”是保护；F2 在方法段是保护；F5 只有在候选跨度确实只包含过渡词本身时才可能判应修改，本题型中高亮通常覆盖其后的实质内容。

## 3. 保护功能目录（P1–P13）

强保护（strong，命中即优先按保护处理）：

| 键 | 名称 | 典型信号 |
| --- | --- | --- |
| P1_definition | 正式定义/命名 | 是指、定义为、称为、记作、refers to、is defined as |
| P2_method_order | 方法步骤/顺序 | 首先…然后/最后、按以下顺序、按预设标准、依次、step 1、subsequently |
| P3_condition_scope | 条件/适用边界 | 在…条件下、在未…前、仅纳入/仅适用于/限于、仅针对…人群、对于…人群、当…时、unless、only … were included |
| P4_negation_contrast | 否定/对照范围 | 并非、而非、不宜、不应将/不应被视为/不应直接解读、不得将、不能推断/视为/据此、难以证明、无法证明、并未发现、不必然、rather than、does not、not necessarily、may not |
| P5_evidence_limit | 证据/外推边界 | 本研究/本综述…仅/提示、样本量、观察性研究、仅提示、不足以、不能外推/推广、相关性不等于因果、有待验证、局限性、因果关系、谨慎、cannot establish、only associated |
| P6_conclusion_limit | 结论强度限定 | 提示、暗示、与…一致、支持…假设、尚不明确、consistent with、remains unclear |
| P7_measure_corroboration | 测量互证 | 独立测量…一致、相互印证、交叉验证、多种数据源、convergent、corroborate |
| P8_theory_framework | 理论/概念框架 | 理论框架、概念框架、理论视角、理论基础、基于/依据/运用…理论、理论指导、操作化定义、概念界定、theoretical framework |
| P9_proposition | 研究命题/论证结构 | 本文提出/主张/论证、核心命题、研究假设、旨在、we argue |
| P10_ethical_normative | 伦理/价值边界 | 伦理审查、伦理层面、知情同意、隐私保护、匿名化、规范性、规范边界、价值立场/判断/中立、公平、底线、ethics、informed consent |
| P13_statistical_significance | 统计学显著表述 | 显著高于/低于…（P<0.05）、差异有统计学意义、statistically significant |

弱保护（weak，用于参考，不单独决定保留）：

| 键 | 名称 | 典型信号 |
| --- | --- | --- |
| P11_sorting_comparison | 排序/比较基线 | 与…相比、高于、低于、compared with |
| P12_result_interpret | 结果陈述/解释 | 结果表明/显示、研究…发现、results show |

## 4. 规则透镜 lens 的顺序

`compute_lens` 仅依据脚本可见信号给出建议与置信度，供复核起点：

1. 锚点未定位 → `keep` / low（不能在看不到原文时判修改）。
2. 位于锁定范围 → `keep` / high。
3. 超出编辑范围 → `keep` / medium。
4. 强保护词与候选跨度重叠 → `keep` / high。
5. 候选跨度内出现 F3/F4/F5 包装形式 → `revise` / high；若同句有强保护词（不在候选跨度内）→ `revise` / medium，依据记为 `packaging_outside_protected_statement`，处理方向必须声明原样保留同句受保护陈述。
6. 候选跨度内出现 F1/F7/F8 等断言形式 → `revise` / medium（同句保护同理降为带保留要求的 medium）。
7. 仅 F2 编号形式 → `revise` / medium。
8. 仅 F6 模糊限制，或同句仅有弱保护 → `keep` / medium。
9. 段落中未复现任何 AI 形式 → `keep` / low（若 trigger 也未复现，会标注 `trigger_not_reproduced`）。
10. 其余 → `revise` / low。

注意：lens 看不到语用与篇章角色。例如“未来研究应优先采用纵向设计，并控制抑郁、用药等混杂因素”会被规则判 `revise`（F8 规范断言），但它是局限段里的研究议程而非实践处方，应保留。

## 5. 处理方向写作模板

应修改（候选形式不承担保护功能）：

- 清理对象：明确指出要删或弱化的词/短语（如“值得注意的是”“综上所述”“应当推广”“控制在30分钟以内”）。
- 保留对象：原样保留同句或同跨度内的事实、否定、或然与证据边界，例如“必须原样保留「并非越长越好」的否定和「可能呈倒U形」的或然限定”。
- 禁止事项：不得引入新的因果、剂量、疗效或实践结论；不得整段重写；不得给出改写稿。

应保留：

- 说明该片段承载的功能（定义、流程、条件、否定、证据边界、统计显著、测量互证、研究议程、锁定声明等），给出“保留原样，不作修改”的方向；若属于形式误触发（trigger 未复现），在依据中说明规则为何不适用。

## 6. 常见边界与例外

- 强调外壳 + 受保护陈述同句：候选仅覆盖“值得注意的是”时判应修改，但同句“并非…”“可能…”不得改动。
- 高亮不含过渡词：如“此外，两项独立测量…的结果一致”中高亮只覆盖“两项独立测量…一致”，此时“此外”不在候选内，不扩大范围，按测量互证保留。
- 统计显著 vs 程度拔高：“显著低于…（P<0.05）”是统计表述，不按程度拔高处理。
- 方法序数 vs 空泛分点：方法段的“首先…其次…最后”对应真实步骤，属于 P2。
- 形式误触发：“仅纳入观察性研究，样本量均大于500”被“绝对化程度词”规则命中，但同段没有程度拔高词，实际是范围与样本量门槛（P3/P5）。
- 研究议程 vs 实践处方：主语是“未来研究”的方法学建议通常是研究议程（保留）；面向社区、患者或读者的“应当推广/控制在…”是处方外推（修改）。
- 锁定与超范围：锁定段（如利益冲突/伦理声明）与编辑范围之外的内容不得判应修改，即使字面上含否定或范围词。
- 无法定位：锚点找不到时保守保留并写入 uncertainties，不得凭 trigger 猜内容。
- 契约含改写字段：不生成改写稿，字段留 null 并说明任务禁止改写。

## 7. 学科提示

- 医学/公共卫生综述：重点保护样本量、研究设计、统计显著性、证据等级、因果限制与伦理声明；警惕讨论末尾的价值拔高与社区处方。
- 生态学/环境科学：重点保护物种名、样地/实验设计、条件范围（温度、浓度、时间窗）与不确定性区间；警惕“具有重要意义”“表明生态系统将崩溃”类外推。
- 社会学/人文学论证：重点保护概念定义、理论框架、研究命题与限定条件；序数结构若承载论证层次（其一/其二为并列论点）需结合段落功能判断，不因形式机械删除。
- 英文论文：注意 however/therefore/moreover/in conclusion/should 等对应家族；首次定义与条件从句（unless/only if）优先保护。

## 8. 自动语境引擎 wc_auto（从 worksheet 到判定）

`scripts/wc_auto.py` 的 `decide_entry` 按固定顺序执行下列规则（每条都输出 `rule`、`certainty` 与可回查 `evidence`；`review=true` 的条目会写入 `uncertainties` 建议人工复核）：

| 顺序 | 规则 ID | 触发条件 | 判定 |
| --- | --- | --- | --- |
| 1 | `anchor_not_located` | 候选锚点未能定位 | 应保留（低，需复核） |
| 2 | `scope_locked` | 位于锁定段 | 应保留（高） |
| 3 | `scope_out_of_scope` | 超出编辑范围 | 应保留（中，需复核） |
| 4 | `protected_overlap` | 候选跨度内命中强保护功能 | 应保留（高） |
| 5 | `packaging_outside_protected` / `packaging_form` | 跨度内为 F3/F4/F5 包装（同句有受保护陈述时前者） | 应修改（中/高） |
| 6 | `future_research_agenda` | 同句为未来研究议程且命中 F8/F2/F1/F6/F7 | 应保留（高） |
| 7 | `procedural_requirement` | F8 位于方法/程序语境 | 应保留（中，需复核） |
| 8 | `practice_prescription_overreach` | F8 面向实践对象且有实践指令动词，材料为观察性/定性/综述类 | 应修改（高） |
| 9 | `claim_without_protection` | 其他 F8 断言 | 应修改（中，需复核） |
| 10 | `enumeration_in_methods` / `decorative_enumeration` | F2 编号在方法章节（保留）/在其他章节（修改） | 应保留（中）/ 应修改（中或低） |
| 11 | `hedge_epistemic` | F6 模糊限制 | 应保留（中） |
| 12 | `degree_with_data` / `degree_inflation` | F1 程度词同句有统计量/数据/基线（保留）/无（修改） | 应保留（中）/ 应修改（高） |
| 13 | `causal_overreach_observational` / `causal_connective` | F7 因果动词在观察性材料且无统计支撑（修改）/常规连接（保留） | 应修改（中，需复核）/ 应保留（中/低） |
| 14 | `ai_form_outside_span` | 仅同句其他位置有 AI 形式 | 应保留（中，需复核） |
| 15 | `no_ai_form` | 锚点上下文未检测到 AI 形式 | 应保留（高/中） |

`auto_decisions(worksheet)` 按候选原顺序输出 `{"case_id","status":"成功","uncertainties":[...],"decisions":[...],"engine":"wc_auto/1"}`；`merge_decisions(auto, override)` 用人工覆盖条目按 ID 覆盖字段（`rule=manual_override`），清单外 ID 记为 `manual_extra`（build 会忽略并告警）；只改 `verdict` 而未提供 `features`/`context_function`/`evidence`/`handling` 的部分覆盖会沿用自动文本，并在 `uncertainties` 追加“人工覆盖了判定但未提供…，已沿用自动文本，需核对语境依据。”

实现细节与边界（由 S01–S04 合成用例回归覆盖）：

- 观察性/定性/综述判定优先来自 `config`：`observational` 为布尔值时直接生效；否则 `genre`/`study_design`/`focus_notes` 含随机对照/实验/干预试验等标记则视为非观察性，含综述/观察性/横断面/定性/质性/访谈/田野/队列/病例对照等标记则视为观察性；未给出 config 时回退到 `notes` 或候选句中的体裁标记（如“横断面”“定性/质性访谈”“田野调查”“cross-sectional”“observational”）。
- 方法章节标题由 `detect_heading` 回溯最近的标题行（如“二、研究方法”“2. Methods”）；引言/讨论等回溯标题决定编号是否属装饰性。
- `practice_prescription_overreach` 要求同时满足：实践对象（部门/社区/政府/机构/municipal governments 等）+ 实践指令动词（推广/要求/require/mandate 等）+ 观察性指标；三者缺一回落为 `claim_without_protection`。
- 分句按 `。！？!?；;` 切分；英文句点不单独断句，因此同段中的 `rather than`、`cannot`、`consistent with` 等仍可与候选处于同一句。
- 证据格式为“第P段第S句「原文片段」所在句「同句片段」：理由”；引号内片段均取自候选原文与其所在句，且经过 `wc_check` 回查，保证可在稿件中定位。
- `protected_overlap` 的 `context_function` 按主保护功能给出针对本句的自然语言说明（如“在本句中，「…」交代方法步骤或操作顺序，删改会破坏方法可复现性”），不是泛化标签。
- 保护模式边界：P3 的“仅针对…人群/机构”必须带“仅”才算范围限定，避免把“必须针对…人群加强筛查”这类实践处方误判为受保护；P4 的“不应”只在“不应将/不应被视为/不应直接解读/不应简单/不应据此/不应归因”等否定边界语境命中，避免把“不应忽视”类价值拔高当作受保护否定。
- 同句保留声明：`practice_prescription_overreach`、`claim_without_protection`、`degree_inflation`、`decorative_enumeration` 的 `handling` 在同句另有强/弱保护陈述时自动追加“必须原样保留同句的<保护功能>（如「…」）”；`hedge_epistemic`、`causal_connective`、`ai_form_outside_span`、`no_ai_form` 在判定依据与处理方向中写明同句保护的功能与片段，避免清理候选时误伤。
- 配置项（`--config`，模板 `assets/config_template.json`）：`edit_scope`/`edit_range`/`locked`/`do_not_edit`/`protected_ranges` 追加或覆盖编辑与锁定范围（支持自然语言范围）；`author_scope` 在无显式范围且写成“第1段至第3段”时解析为编辑范围；`observational` 直接指定证据类型；`genre`/`author_scope`/`focus_notes`/`context_notes`/`terminology`/`notes` 以 `config:<键>` 写入 worksheet 的 notes，参与语境说明。

## 9. 语境复核工作流（review packet → override）

1. 生成工作单：`python -B scripts/wctx.py review <case> --out /app/work/review_packet.md`（`solve --work` 已自动生成）；同目录得到 `review_template.json`。
2. 逐候选阅读工作单中的原句、前句、后句、所在段落与相邻段，对照观察到的形式、保护性信号、触发核对、范围核对，回答五个复核问题并独立判断该短语在本句承担什么功能。
3. 将复核后的 decisions 写入 `override.json`（可改写模板）；每条人工判定的 `context_function` 写针对本句的自然语言功能说明，`evidence` 写“第P段第S句「原文片段」：理由”，`handling` 写“清理什么、保留什么”。
4. 重新交付：`python -B scripts/wctx.py solve <case> --out /app/output --work /app/work --decisions /app/work/override.json`，再用 `check` 确认 high=0、用 `verify` 核对字节一致。
5. 覆盖原则：锁定段/超范围候选保持“应保留”；锚点未定位不臆测；自动基线无法覆盖的反讽、跨句指代、学科专有表达以人工语境判断为准，并在 `uncertainties` 记录原因。
