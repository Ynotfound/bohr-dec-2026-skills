# 审查规则与判定表

本表是 `scripts/ra_core.py`、`scripts/ra_rules.py` 与 Agent 复核层的实现依据。脚本规则是确定性的文本启发式：先定位再判定，每条问题必须绑定原文句子摘录；无法从文本确认的条目不报“事实错误”，改列 `needs_review`。Agent 复核层（`add` 命令）补充脚本无法判断、需要通读全文与 `task.md` 才能发现的论证问题，规则码不使用 R1–R10。

## 1. 章节角色与切分

| 角色 | 识别标题（大小写不敏感，中英文） | 用途 |
| --- | --- | --- |
| abstract | abstract, summary, 摘要 | 主张与数字对照 |
| introduction | introduction, background, 引言, 背景 | 承诺与目标 |
| methods | methods, materials and methods, methods and materials, methodology, experimental, experimental procedures, study design, 方法, 材料与方法 | 设计与统计口径 |
| results | results, findings, 实验结果, 结果 | 证据与交付 |
| discussion | discussion, general discussion, 讨论 | 推理、比较、机制 |
| conclusion | conclusion, conclusions, concluding remarks, 结论 | 最终结论强度 |
| limitations | limitations, limitation, 局限 | 保护与披露 |
| backmatter | author contributions, conflicts/competing interests, funding, acknowledg*, supporting/supplementary information, data availability, references, ethics, orcid, abbreviations, keywords, highlights, publisher's note, 致谢/参考文献/利益冲突/作者贡献/基金/补充材料 | 后置部分，不参与主张、保护句与规则判定 |

- 标题识别：Markdown `#` 标题（任意级别，自动剥离 `**`/`*`/`_`/反引号强调，如 `## **Methods**`）与编号标题（`1.`、`2.1`、`2.1.1` 等，要求标题首字母大写或中文、词数 ≤8、不含逗号/分号、不以句末标点结尾），以及短的角色标题行（≤4 词或加冒号/全大写，支持 `**Results**` 这类加粗行；以 `.`/`,`/`;`/`。`/`，`/`?`/`！` 等句末标点结尾的普通句子如 `Results were similar.` 不判为标题）。无标题的纯文本整篇归为 `body`。
- 子标题继承：未识别的子标题（级别更深）继承上级章节角色，避免把 Methods/Results 的子标题误当 `body` 或新章节；识别到后置部分标题后其后内容均为 `backmatter`，`analyze_text` 跳过该部分。
- 结构式摘要：摘要内的短小标题（Background/Methods/Results/Conclusions 等）在检测到后续另有 Introduction 时保持 `abstract` 角色，直到 Conclusions/Conclusions-like 结束；随后的 Introduction 恢复 `introduction`。
- 缺失章节（abstract/methods/results）记入 `unchecked`，不视为作者错误；无 methods/results 时相关规则按第 3 节降级或跳过。

## 2. 句子分类与保护（降低误报）

先判定保护类别，保护句不进入 R1/R3/R5/R6/R7/R8/R10 缺陷规则（R4 跳过 hypothesis/counterfactual/limitation/future_work 与 methods 中的 control），只记录在 `guards[]`：

- `hypothesis`：`we hypothesize`, `we hypothesised`, `hypothesis was`, `assuming`, `we assume`, `we speculate`, `假定`, `假设`, `猜想`。
- `counterfactual`：`would have`, `could have`, `had we`, `if ... were/had/would`, `would (have) lead/increase/decrease/result/improve/cause/reduce/raise/lower/drive/affect/impact/prevent/worsen/contribute/make ...`, `反事实`, `若能`, `本应`, `假如`。
- `control`：`control group`, `negative/positive control`, `placebo`, `sham control`, `untreated control`, `对照组`, `空白对照`, `阴性对照`（R4 还跳过 methods 中的 control 保护句）。
- `cited_claim`：同时出现引用标记与转述动词/短语。引用标记如 `[12]`、`[1,3-5]`、`(Smith et al., 2020)`、`Smith et al. (2020)`；转述短语如 `reported/shown/demonstrated/suggested/found/... that`、`has been shown`、`previous/prior/earlier/recent/other studies|work|reports`、`an earlier study`、`others have`、`studies have shown`、`已有研究/先前研究/既往研究/研究者发现/据报道`。只有此类句子进入 R2 引用支持检查，不当作作者主张。
- `attributed`：无显式引用标记但明显在转述他人或学界共识的句子，如 `it has been reported that...`、`it is widely believed/recognized/accepted/established that...`、`it has long been established that...`、`well-established/well-known/widely accepted`、`the role of X is widely recognized`、`Previous studies have shown/found...`、`An earlier study found...`、`others have shown...`、`meta-analysis revealed...`、`was reported to...`、`研究表明/据报道/众所周知/公认`。只保护其不被 R1/R6/R7 误判，不触发 R2；若同句在转折词（but/however/yet/whereas/while/although/though）后给出作者自身结果（we/our ... show/find/demonstrate 等、我们发现/结果表明），共识保护让位，按真实主张审查。
- `limitation`：位于 limitations 章节或含 `limitation`, `caveat`, `shortcoming`, `weakness`, `drawback`, `our study cannot`, `we do not claim/measure`, `cannot rule out`, `future work should`, `caution is warranted`, `results/findings should be interpreted (with) caution`, `局限`, `不足`, `尚不能`, `无法排除`, `不无局限` 的句子，视为作者已披露，不再报“未说明局限”。
- `future_work`：面向未来或未做事项的句子不算作者对当前数据的主张，如 `future/further/additional/larger/longer-term studies|research|work|trials ... should/will/are needed/required/warranted/to confirm...`, `these findings need to be confirmed in larger trials`, `a randomized controlled trial is needed to confirm this`, `it remains to be seen / remains to be resolved`, `we did not measure ...`, `beyond the scope of this study`, `merits further investigation`, `未来研究`, `有待进一步研究`, `尚需证实`, `本研究需要进一步证实`, `超出本研究范围`。不进入 R1/R4/R5/R6/R7；同一句若是带引用标记的转述句，优先记为 cited_claim/attributed；若转折后给出作者自身结果，不作 future_work 保护；强度判定前 future_work 分句也会被屏蔽（遇转折词或新作者结果分句停止）。

## 3. 规则表

| 规则 | type / category | 触发条件 | 默认严重度 |
| --- | --- | --- | --- |
| R1 design_overreach | evidence_gap / 证据不足 | 作者主张含确定性/因果性表述（`prove`, `demonstrate`, `confirm`, `guarantee`, `always`, `never`, `establish`, `证明`, `证实`, `必然`；`cause`, `lead to`, `drive`, `result in`, `attributable to`, `导致`, `引起`, `造成` 等，`due to`/`because of` 不计因果触发）且与设计不匹配。先跳过：非 certain/causal 强度；introduction/body 中无“we/our/this study/本研究/本文”等自指的主张；局部限定（`may/might/could/possibly/likely` 后 0–2 词接因果动词、`suggest/appear to/likely to` 同句接因果动词、中文“可能/或许/提示/推测”15 字内接“导致/引起/造成”）；关联句（无因果触发、无绝对化词且含 `associated/correlated/relationship/related to/risk factor/相关/关联`）。判定：**实验设计**仅“certain+绝对化词（prove/guarantee/always/never/证明/必然等）”报 major，普通因果句由实验设计支持不报；**相关性/观察设计**（横断面、问卷、队列、病例对照、回顾性、流行病学/登记库等）在摘要/结论报 critical（若句为 discussion 则需同时含 certain+绝对化词才报，否则仅关联/无限定因果句跳过，其中带因果触发词者报 major、certain 报 critical）；**混合设计**仅 certain+绝对化词报 major；**未知设计**仅 certain+绝对化词报 major，其余不报（由 R6 降级待复核）。 | critical（摘要/结论）或 major |
| R2 citation_support | citation / 证据不足 | 仅检查 `cited_claim` 保护句：无引用文本 → needs_review；引用标识在给定 references 中无匹配条目 → needs_review；匹配后比较转述实词（去引用标记与 previous/shown/have/that 等停用词）与匹配引用文本实词：仅当实词重叠 <2 个且覆盖率 <0.25 才报。全部匹配引用都是**题录型**（文本 <450 字符且含年份/doi/引号/et al/作者首字母缩写）时，无论零重叠还是少量重叠均降级为 needs_review（题录不能确证支持关系）；非题录引用且零重叠报 major；非题录且少量重叠报 needs_review。达到重叠阈值不报。 | major / needs_review |
| R3 promise_not_delivered | consistency / 论证断裂 | 仅当存在 methods 或 results 章节时检查（两者都缺则跳过）；引言/摘要中非保护的目标句（`we aim/investigate/examine/test/assess/...`, `this study aims/...`, `the aim of this study`, `here we`, `本文旨在/本研究...`），按 `and`/`以及`/`并且`/`和`/`、`/`;`/`；` 分句，忽略 `study/effect/investigate/...` 等目标停用词后实词 ≥2 的分句，计算各分句实词在 Methods+Results 文本中的覆盖率；任一分句 <0.75 即报，其中存在 <0.5 的分句报 major，否则报 needs_review（可能为同义改写）。 | major / needs_review |
| R4 cross_number_mismatch | consistency / 口径不一致 | 仅比较 abstract/methods/results/conclusion 的**整群样本量**：匹配 `N participants/patients/adults/subjects/...`（n≥20）及在样本语境中的 sample-size 表达（n≥20）；方法中声明的分组/各臂/各站点/子组样本量（`per group`, `each arm`, `in the treatment group`, `among ... group`, `subgroup of ...` 等）不计入。跳过 hypothesis/counterfactual/limitation/future_work 保护句及 methods 中的 control 保护句。至少两个角色有值且取值不全相同才比较：有 methods 时，摘要/结论/结果中出现 methods 之外的取值即报；无 methods 时比较 abstract 与 results∪conclusion。 | critical（固定） |
| R5 direction_mismatch | consistency / 口径不一致 | 摘要/结论与结果章节的非保护句、无否定词，各自只含一个方向词且方向相反；共同实词（去主题停用词）≥2 个，且**双向包含率**均 ≥0.5（共同词数/摘要侧词数、共同词数/结果侧词数），防止长结果句与短摘要句仅因泛词重合误报；取重合最多的结果句。 | critical |
| R6 causal_language_in_correlational_discussion | reasoning / 推理跳跃 | 讨论/结论中的非保护句在屏蔽非断言片段（第 4 节 `assertion_text`）后含因果动词（`cause`, `lead to`, `drive`, `driven by`, `result in`, `due to`, `because of`, `attributable to` 等）且无因果限定词（`may/might/could/suggest/possibly/likely/associated/correlated/consistent with/...`），且该句未被 R1 报出。相关性设计报 major；未知设计（Methods 无可判定设计词）报 needs_review；实验/混合设计不报。设计判定：Methods 同时出现观察性与实验性词时，仅当存在明确操纵标记（随机分组、对照试验、干预/实验组、`we assigned/treated/...`、动物/细胞实验等）才判 `mixed`，否则判 `correlational`。 | major / needs_review |
| R7 unsupported_comparative | reasoning / 推理跳跃 | 摘要/引言/结果/讨论/结论中出现比较级（`better/superior/outperform/more effective`、`significantly higher/lower/...`、`was higher than`、`优于/显著高于` 等），但句中与 Methods/Results 都没有比较对象或基线词（`than`, `compared with/to`, `versus`, `control group`, `baseline`, `placebo`, `reference group`, `比/对照/基线/相比`）。比较级在屏蔽非断言片段后判定（屏蔽遇转折词或新作者结果分句停止，图表引用本身不豁免）；引用图表句中的缺比较对象比较级仍报 minor。单独出现的 `higher/lower/greater`（如 `higher levels of stress`）不触发。 | minor |
| R8 stats_reporting | norm / 规范与统计报告 | 摘要/结果/讨论/结论中的非保护句宣称显著（`significantly higher/lower/improved/...`, `significant difference/effect/...`, `显著高于/降低/...`）但缺少检验量/统计线索（`p <`, `p =`, `CI`, `95% interval`, `effect size`, `Cohen`, `d =`, `η²`, `OR =`, `HR =`, `β =`, `r =`, `置信区间`）；引用图表句（`Figure 2`, `Fig. S1`, `Table 1`, `图 2`, `表 1`）跳过；纯布尔合规检查，不重算。 | minor |
| R9 limitation_missing | norm / 规范 | 存在 certain/causal 强主张但全文无 limitations 章节/披露句；仅作建议性意见。 | minor |
| R10 numeric_abstract_only | consistency / 证据不足 | 摘要中非保护句含百分比/增减/改善/显著/相关等线索或比较级，其数值（去引用标记后）在 Results 正文数值与样本量中均未出现；忽略非百分比且无小数点的小于 10 的整数及 1900–2100 的年份；每句最多报一条，提示可能位于表格或经换算。 | needs_review |

## 4. 主张强度与降级建议

| 原表述线索 | 强度 | 可执行替换（示例） |
| --- | --- | --- |
| prove, demonstrate, confirms, guarantees, establish, 证明, 证实, 必然 | certain | `is consistent with`, `suggests`, `与…一致` |
| causes, leads to, drives, driven by, due to, 导致, 引起, 归因于 | causal | `is associated with`, `may contribute to`, `与…相关` |
| significantly higher/better, superior, 显著优于 | comparative | 补报效应量与区间，或写明比较对象与检验 |
| novel, first, 首次 | novelty | 补文献检索范围与日期，或改为 `in this dataset` |

强度判定前先屏蔽非断言片段（`ra_core.assertion_text`）：证据指引（`as shown in Figure 2`, `Figure 2 demonstrates that`）、惯用语（`prove useful`, `prove to be`, `proof-of-concept`）、名词化（`leading cause of death`, `our results in Table 2`）、`whether/if` 从句，以及明确否认或限定（`no evidence that`, `does not establish`, `does not always lead to`, `causal relationship cannot be established`, `not proof`, `并不能说明`, `并不意味着`, `无证据表明`）。真实断言保留（如 `X causes Y`、`Figure 2 demonstrates that X causes Y` 仍为 causal、`These results confirm that ...` 仍为 certain）；屏蔽范围以逗号/分号/句号为界，并在转折连词（but/however/nevertheless/nonetheless/yet/whereas/while/although/though，中文 但是/但/然而/不过/却）与新的作者结果分句（and we/our results/...）处停止；共识/归因分句只屏蔽该分句本身，future_work 分句也按其边界屏蔽，因此 `did not cause X but causes Y`、`... and our results show ...` 或共识归因后转折的作者声明仍保留。

每条建议必须包含：引用原句片段、具体改法（降级词/补何证据/改哪句）、验证方式（复核哪一节）。禁止只写“建议补充论证”。

## 5. 严重度判据（可在报告中解释）

- `critical`：直接动摇主结论或使结论方向/样本量与数据相反；需在修订前解决。
- `major`：影响核心主张的证据支撑或跨章节对应；可定位并修订。
- `minor`：报告规范、比较基线、建议性完善，不改变主结论。
- `needs_review`：文本证据不足以判定（引用原文不可得、数字需对照原表、未知设计下的因果句），必须由人工复核，不冒充结论。

## 6. Agent 复核层（add 命令）

脚本规则覆盖不到、需要通读全文与 `task.md` 的论证判断由 Agent 补充：

- 条目写入 `added.json`（字段见 [契约](contract.md) 第 4 节），经 `add` 合并；`quote` 必须来自稿件，先逐字匹配，失败后按空白折叠与 Unicode 规范化匹配并回填原文精确切片；`rule` 默认 `A` 且不得用 R1–R10 保留编号，`type` ∈ `evidence_gap`/`fact_error`/`citation`/`consistency`/`reasoning`/`norm`/`suggestion`。
- 每条需写 `basis`、`severity_basis` 与非泛化的 `suggestion`；无法确认的内容不使用确定缺陷字段，而放入 `uncertainties`（`item`/`reason`/`needs`），合并后同时出现在 `needs_review[]`（`rule: INPUT`）。
- `extra_fields` 用于提交契约中脚本无法自动映射的额外字段；值为 `null` 时写入 `uncertainties`/`needs_review`（`rule: CONTRACT`）并把 `status` 置为 `partial`。
- 可选 `facet` 对应第 7 节检查面：填规范 id 时并入该行并参与状态统计，其他名称作为额外检查面追加；`needs_review` 严重度不会把检查面标成 `issues`。
- `result.json` 不存在时以脚本基线为起点重算；与确定性基线按 `(rule, quote)` 去重，重复调用幂等；校验失败整批不写入（退出码 2）。成功合并后 `verification.agent_reviewed` 为 `true`，检查面 `agent_review` 由基线 `not_checked` 变为按 Agent 条目判定的 `checked`/`issues`/`needs_review`。

## 7. 检查面（checklist）映射

| 检查面 id | 说明 | 关联规则 |
| --- | --- | --- |
| claims | 作者主张抽取与强度 | R1, R3, R6, R7 |
| evidence_support | 结论是否有证据支撑 | R1, R2, R10 |
| citation_support | 引用是否支持转述 | R2（无引用文本时 `limited`） |
| reasoning_chain | 推理跳跃与因果混用 | R6, R7 |
| cross_section | 摘要/方法/结果/讨论口径一致 | R3, R4, R5, R10（无结果章节时 `limited`） |
| method_design | 设计与结论强度匹配 | R1, R6（无方法章节时 `limited`） |
| stats_reporting | 统计报告完整性 | R8 |
| academic_norms | 规范与局限披露 | R9 |
| fact_check | 文内数值/方向一致性 | R4, R5, R10 |
| severity_revision | 严重度校准与修改建议 | 全部 findings |
| agent_review | Agent 逐条复核（基线 `not_checked`；`add` 后按无 facet 的 Agent 条目变为 `checked`/`issues`/`needs_review`） | 全部无 facet Agent 条目 |

## 8. 已知边界

- 只处理纯文本；`materials/` 下的 PDF/Word/图片不自动解析（记入 `unchecked` 的 `material:<文件名>`）；缺正文且存在 PDF 时错误信息提示先提取文本层或 OCR；扫描版、空文本、非 UTF-8 进入异常处置。
- 标题角色、设计识别与引用转述识别都是标题/词表启发式：子标题继承、结构式摘要与后置部分基于 Markdown/编号/短标题规则；无标题、异常排版或纯文本时可能退化为 `body` 或 `unknown` 设计；`attributed` 与 `future_work` 句子仅受保护不参与 R2 校验；共识/未来工作保护在同一句转折后出现作者自身结果时不生效（按真实主张审查），非断言与 future_work 分句屏蔽遇转折/新作者分句停止；未来工作、共识转述与明确否认也可能因措辞新颖未被保护，需 Agent 复核补充。
- 数字/方向检查基于字面与词表和双向包含率，近义改写、单位换算、分组/亚组样本量和表格数值需人工确认（转 `needs_review`）。
- 本技能不重算统计、不做查重与文献真实性核验；引用支持以提供的引用文本或摘要为限，外部事实无法离线确认时写入 `uncertainties`。
