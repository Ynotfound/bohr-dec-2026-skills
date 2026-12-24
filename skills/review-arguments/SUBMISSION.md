# Review Arguments · 论文论证与跨章节一致性审查

## 好任务

论文审查里最难查的不是错别字和格式，而是主张与证据之间的断裂：摘要说“证明因果”，方法却只是横断面问卷；引言承诺分析两个问题，结果只交付一个；摘要写 37%，结果章节找不到这个数；转述句挂了引用，但文献并不支持那句话；讨论里给出的替代解释与图表对不上。通读式审查容易退化成摘要复述，问题只定位到章节，严重度一律标“中”，建议写成“建议补充论证”。

这个 Skill 把论证审查做成两层、可复跑、可逐句核对的流程：脚本层是确定性证据引擎——抽取作者主张并区分引用他人观点、假设/反事实与对照组，按设计、引用文本与跨章节字面逐条比对，每条问题给出原文逐字摘录、字符偏移、类型、可解释的严重度和落到具体句子的修改建议，无法确认的条目标待复核；Agent 层要求通读全文与 `task.md` 的审查面，把脚本判断不了的领域性论证问题写成同样严格的条目，经 `add` 命令校验逐字引文后合并进结果。检查面覆盖表（checklist）逐项记录已查/有问题/待复核/材料受限/未查，不把没查过的面说成通过。它面向“发现问题，也给出证据”的评审交付。

## 好作品

仅依赖 Python 3.10+ 标准库，离线、确定性、稳定排序，输出 UTF-8 无 BOM。在 Skill 目录内运行：

```sh
python -B scripts/review_arguments.py demo /tmp/ra-demo
python -B scripts/review_arguments.py inspect /input/case.json
python -B scripts/review_arguments.py run /input/case.json --out /app/work/ra
python -B scripts/review_arguments.py add /input/case.json /app/output/result.json /app/work/added.json --out /app/output
python -B scripts/review_arguments.py verify /input/case.json /app/output/result.json
```

**流程**　`scripts/ra_core.py` 按 Markdown/编号标题切分章节与句子并保留字符偏移：子标题继承上级角色，结构式摘要保持摘要，作者贡献/利益冲突/致谢/参考文献等后置部分标为 `backmatter` 不参与判定；先判定保护句（hypothesis / counterfactual / control / cited_claim / attributed / limitation / future_work），避免把假设、对照组、带标记转述、无编号转述/共识句（如 well established、widely recognized）与未来工作句（如 future studies should、needs to be confirmed in larger trials）当成作者缺陷（同一句在转折词后给出作者自身结果时共识/未来工作保护让位，按真实主张审查）；强度判定前先屏蔽非断言片段（as shown in Figure 2、Figure 2 demonstrates、prove useful、cause of death、our results in Table 2、whether 从句、no evidence that、does not always lead to、并不能说明、未来工作分句、共识归因分句等），屏蔽遇逗号/分号/句号、转折词与新作者结果分句停止，真实因果与确认断言不受影响；标题解析剥离 **加粗** 并拒绝把以句号结尾的 Results were similar. 当成标题。`scripts/ra_rules.py` 执行 10 条确定性规则：R1 相关设计上的因果/绝对化结论（局部限定、引言非自指主张、纯关联句与实验设计下的普通因果句不报；未知设计仅绝对化表述报），R2 转述与所给引用文本/题录的支持检查（题录型引用与缺引用文本均降级待复核，非题录零重叠报 major，部分重叠待复核；references 可为原始编号字符串并按 1./[1]/1) 自动切条，作者-年份引用按姓名与姓名+年份匹配条目），R3 引言/摘要承诺未在 Methods/Results 交付（覆盖率 <0.5 报 major，部分覆盖待复核；Methods 与 Results 都缺失时跳过），R4 跨章节整群样本量冲突（仅 n≥20 的整群口径，子组/各臂/动物每组样本量、流程中的 randomized to drug X (60 patients) or placebo (60 patients) 与 were included in the final analysis 子集不误报，固定 critical），R5 摘要/结论与结果方向相反（要求共同实词 ≥2 且双向包含率均 ≥0.5），R6 相关性/未知设计讨论中的无限定因果动词（屏蔽非断言片段后判定；Methods 同时出现观察与实验词时仅明确操纵标记才判 mixed，避免把 retrospective cohort 或 patients were treated with 误判为实验设计而漏报；未知设计降级待复核），R7 缺比较对象的比较级（屏蔽非断言片段后判定，引用图表句中的缺比较对象比较级仍报 minor，单独 `higher levels` 不报），R8 显著表述缺统计量（引用图表句跳过，只查报告完整性不重算），R9 无局限披露，R10 摘要数值在结果正文缺失（待复核）。每条 finding 带 `rule`、`type`、`category`、`severity`、`severity_basis`、`location`（章节、句序、段落、字符偏移）、原文精确切片 `quote`、`basis` 与 `suggestion`。结果附带 11 行 `checklist` 检查面覆盖表（主张、证据、引用、推理链、跨章节、方法设计、统计报告、学术规范、事实核对、严重度与修订、Agent 复核），材料不足的面标 `limited`，尚未运行 `add` 时 `agent_review` 标 `not_checked` 而非 `checked`。

**Agent 层**　`SKILL.md` 要求 Agent 先 `inspect --sentences`（逐句给出章节、字符偏移、保护/主张标签、强度与原文的定位索引）再通读全文和 `task.md`，把脚本未覆盖的论证问题写入 `added.json` 并调用 `add`：引文须出现在原文（先逐字匹配，跨行空白或弯引号/破折号/连字等排版差异按空白折叠与 Unicode 规范化匹配并回填原文精确切片，整句外层包裹的成对引号自动剥离后重试；不存在才拒收，退出码 2 且不写文件），自动定位章节/句序/偏移，拒绝保留规则编号 R1–R10、非法严重度、空泛建议；`result.json` 缺失时直接从确定性基线重算；支持 `extra_fields` 补充契约字段，值为 `null` 时写入 `uncertainties`/`needs_review` 并把状态降为 `partial`，不编造。按 `(rule, quote)` 去重且重复调用幂等，多次调用保留此前写入的 `uncertainties`、`needs_review` 与额外 `contract_fields`（待复核条目不会重复追加），不确定内容用 `uncertainties` 记录并同步进 `needs_review`，随后重算 summary/evidence/status/checklist/contract_fields 与 report.md；成功后 `verification.agent_reviewed` 为 `true`，`checklist` 的 `agent_review` 状态由基线 `not_checked` 变为 `checked`/`issues`/`needs_review`。退出码 2 时按错误列表修正 `added.json` 重跑，不手改结果绕过校验。

**契约与自检**　`result.json` 保留输入 `case_id` 与 `output_contract` 全部字段（常见别名映射到 findings/status/evidence/checklist/report 等；未知字段置 `null` 并写入 `uncertainties`），包含 `status`（pass/issues/partial/incomplete，由 findings 与未检查项派生）、`summary`、`claims`、`guards`、`evidence`、`needs_review`、`unchecked`、`uncertainties`、`verification`、`checklist`。`checklist` 每行 `{facet, label, status, count, findings, note}`；`verify` 重算并核对 `case_id`、契约字段、摘录逐字出现且偏移一致（重复句子的第二处出现按自身偏移校验，规范化定位的 Agent 条目也按落盘原文切片逐字校验）、编号连续、严重度合法、建议非泛化短语、计数与状态自洽、确定性规则子集与基线一致、Agent 条目字段完整、checklist 覆盖全部规范面且引用编号存在；退出码 0/1/2 分别表示通过、校验失败、输入错误。坏 JSON、空文件、非 UTF-8、缺正文、仅提供 PDF（提示先提取文本层并记入 `unchecked`）、缺章节、缺引用、超长截断均输出可读诊断并按 `incomplete`/`partial` 诚实降级。

**边界**　不负责润色、查重、参考文献格式和原始数据重分析；规则是文本启发式，科学正确性、外部事实与表格数值需人工按 `needs_review` 或 `uncertainties` 复核。章节角色、设计识别与无编号转述保护都基于标题/句式启发式，纯文本无标题或异常排版可能退化为 `body` 或 `unknown` 设计，需结合通读判断。

## 好效果

随附三份完全虚构的合成材料（`assets/sample_case.json`、`assets/sample_edge.json` 与 `assets/sample_agent_added.json`），`demo` 用同一条命令同时运行本方法与朴素基线。基线模拟常见做法：对摘要、引言、讨论、结论的每个句子都报“medium”，只给章节名，建议统一写“建议补充论证，加强逻辑”。

| 方法 | 报出条数 | 精确率 | 召回率 | 句级定位率 | 可执行建议率 | 严重度一致率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 朴素基线 | 13 | 0.7692 (10/13) | 0.8333 (10/12) | 0.0000 | 0.0000 | 0.0000 |
| 本 Skill | 12 | 1.0000 (12/12) | 1.0000 (12/12) | 1.0000 | 1.0000 | 1.0000 |

本方法在 `sample_case` 报出 12 条：4 critical、3 major、3 minor、2 needs_review；4 条保护句（假设、3 条引用转述）未误报，其中引用 [1] 的转述因所给引用文本共享 5 个实词被判为有支撑，引用 [3] 无关键词重叠报 major，引用 [4] 缺引用条目记待复核，摘要 37% 在结果正文缺席记待复核。基线 `checklist` 中 `agent_review` 为 `not_checked`（其余检查面按规则与材料给出 `checked`/`issues`/`limited`/`needs_review`）。`sample_edge`（随机对照、对照组、假设句与弱化讨论）报出 0 条、状态 `pass`，说明保护机制不会把对照与假设当缺陷。对 `sample_case` 结果调用 `add` 合并 `sample_agent_added.json` 中的 1 条 Agent 条目后：findings 13 条（F13 规则 A，位于摘要，`evidence` 来源 `agent_review`）、`verification.agent_findings` 为 1、`verification.agent_reviewed` 为 `true`、`citation_support` 检查面状态为 `issues` 并列出 F13、`agent_review` 检查面变为 `checked`，`verify` 通过；同一条目重复 `add` 不产生重复；伪造引文、保留规则编号、非法严重度、泛化建议或非对象 `extra_fields` 会被拒绝（退出码 2）且原文件逐字节不变。`verify` 对 12 条基线 finding 的摘录与偏移全部校验通过；篡改摘录、删改契约字段、伪造严重度或通用建议、删除 checklist 规范面都会被 `verify` 拒绝（退出码 1）。两次独立运行产出的 `result.json` 与 `report.md` 逐字节一致。

回归测试位于仓库 `tests/test_review_arguments_skill.py`，59 项 unittest 覆盖 frontmatter 与必需文件、样例规则与标注对齐、保护句、契约字段保留、verify 篡改进出、坏输入与不完整体降级、中英文稿件、字段别名、materials 目录、缺引用待复核、方向冲突合成例、CLI 退出码与两次运行字节一致、demo 对照产物、checklist 覆盖与受限状态、Agent 层 add 合并/幂等/拒收/不确定项/verify 篡改、重复句子偏移、千分位与分组样本量、单独 higher、因果限定与部分重叠、部分目标覆盖，以及新增行为：Markdown/编号标题角色继承、后置部分排除与结构式摘要、无编号转述与引言主张保护、相关性关联句与未知设计降级、整群样本量 R4 与 R5 双向包含率、题录型引用降级、无 Methods/Results 时 R3 跳过、图表句跳过 R8、规范化引文定位与缺失 result 时 add 回退、extra_fields 合并与 null 置 partial、agent_review 基线 not_checked 与 add 后状态切换；v4 精度与流程回归：future_work 与 well-established/widely recognized 共识保护、非断言片段屏蔽（图表指引/惯用语/名词化/否定句）同时保留真实因果与确认断言、设计判定避免假 mixed、流程各臂与纳入分析子集不误报 R4、编号引用字符串与作者-年份匹配、加粗标题与句末标点不误判标题、外层引号剥离与多次 add 保留既有不确定项及额外契约字段、`inspect --sentences` 逐句索引、仅 PDF 输入的取文提示；v5 保守修复：共识/未来工作保护在转折后含作者结果时让位（引用转述优先识别），非断言与 future_work 屏蔽遇转折词/新作者分句停止，复合句真实主张仍触发 R6，恢复检查引用图表句中的缺比较对象比较级，R4 跳过 future_work 句样本量。

以上数字全部来自随附自造样例的自测，**自造样例，不代表官方评分**；未使用官方固定案例，未预写正式答案，也不对平台相对基础 Agent 的收益作任何推断。
