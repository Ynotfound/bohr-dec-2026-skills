# research-novelty 提交说明

## 好任务

科研选题与创新性评估是立项、开题和基金申请中反复出现的高风险判断：研究者提出一个设想和若干“创新点”，但很难逐条回答——研究问题是否可检验？创新陈述在给定文献范围内是否已被覆盖，是全新、增量、重复还是跨领域迁移？相互矛盾的证据是否被看见？可行性前提是有材料依据还是隐含假设？需要补检哪些方向、是否应当推进立项？

这道题值得做，因为它要求把“新颖性”从口号变成可核查、有边界、可复核的判断：每条结论必须回链到来源与定位，引文需逐字核对，证据冲突要保留双方，证据不足时要明说不能确定或给低置信度，而不是编造“首创”结论或补造数据。作品还要能适应字段命名各异、嵌套深浅不一的真实输入，并随输入文献集与选题变化给出不同的筛选、覆盖、类别、置信度与决策。这对科研写作、评审辅助和选题决策都有直接价值。

## 好作品

本作品是一个离线、确定性、仅依赖 Python 3.8+ 标准库的技能，可按任意 cwd 调用，通过 `scripts/novelty.py` 提供 `inspect` / `run` / `auto` / `verify` / `validate-result` / `demo` 六个子命令（`run` 另支持 `--input <dir>` 目录自动发现）。评估逻辑是 9 步确定性流水线，结果由输入文献集合、研究设想、检索协议与输出契约经规则计算，不存在固定模板答案；`auto` 可从目录发现 case JSON、题面与附加材料，合并为 effective case 后复用同一管线并写出结果。

**怎么用**

```bash
python -B scripts/novelty.py inspect /input/case.json
python -B scripts/novelty.py run /input/case.json /app/work/out
python -B scripts/novelty.py verify /input/case.json /app/work/out
cp /app/work/out/result.json /app/output/result.json
python -B scripts/novelty.py validate-result /app/output/result.json /input/case.json
python -B scripts/novelty.py auto /input /app/output
python -B scripts/novelty.py run --input /input /app/work/out
```

**关键流程**

1. 规范化与字段映射诊断：容忍中英文字段别名、对象/列表写法、嵌套 `scope`/检索协议、对象形式的 `records` 与类别键形式的 `premises`、json-schema `properties`/`required`、字段映射字典、反引号或纯散文（纯散文仅保留内置顶层键与 ≤6 字已知中文别名，未知词不加入）与题面散文（仅保留 schema 已知名）等契约形状、camelCase 正文与陈述/前提/components 别名、`inclusion_criteria` 的 include/exclude 字典；记录 `mapping` 与输入问题码，不静默丢数据；提取设想自带的边界声明。
2. IDF 构建与来源筛选：先基于全部来源建 IDF，再按显式处置与纳排规则给出 `included` / `excluded` / `unclear` / `unclassified`；长筛选标准句按词元覆盖率（共享 token ≥3 且比例 ≥0.6）兜底并在 `matched_terms` 记原词；记录每条来源年份与 `date_in_range`；排除与待定来源保留在矩阵中但不进入覆盖打分。
3. 证据矩阵与引文核对：来源段落、创新陈述引用、前提引用统一编号；引文按 NFKC + 大小写折叠 + 连字符跨行合并 + 破折号/弯引号/软连字符 + 空白归一后逐字核对，支持省略号分片按序命中（`verified` / `mismatch` / `not_verbatim` / `unknown_source` 等），每条证据记录 `quote_match`（`exact` / `ellipsis_fragments` / `empty` / `none`）；定位优先使用陈述自身已核实引用，否则回退段落、句子、标题并记录 `matched_field`。
4. 研究问题拆解与边界声明：拆为研究对象、关键变量/指标、比较基线、预期结论、可证伪条件五项，区分显式/线索/缺失；缺失项在改写模板中以【待补充】标出；输入边界写入 `research_question.boundaries` 与 `boundary_note`。
5. 创新陈述覆盖、类别、置信度与补检：按线索与声明归类为方法/数据/场景迁移/结论修正（`构建/搭建/开发/机制/策略` 归方法类，`data` 仅匹配明确的数据集/基准/语料/数据资源短语）；使用中文字符二元组 + 拉丁词的 IDF 余弦相似度（整段 0.5 + 最相近句子/标题片段 0.5），阈值 0.55/0.32；部分重合但有已核实引文回链到近似来源时按覆盖处理；低于部分阈值一律判 `not_found_in_scope` 并强制附“仅限给定证据范围，不等于全球首创”（即便陈述引用了已核实来源引文，也只在证据矩阵与定位中记录，不改写覆盖结论、不补造 `nearest_sources`）。按规则映射为 `new_in_scope` / `incremental` / `duplicate` / `cross_domain_transfer` / `undetermined` 五类并计数；每条给出 `overlap`（最近来源/重合/差异/未知维度/证据）、`difference_statement`、`confidence`（0.05–0.95，high ≥0.75、medium ≥0.45、low，含 basis 加减分依据）与 `followup_search`（关键词 + 补检方向）。
6. 冲突证据登记：同字段方向相反的记录成组保留，不投票、不平均；相关陈述标 `contested` 并重算置信度。
7. 可行性前提审计与资源规划：逐条核对显式状态、假设线索与引文核实；引文不匹配或缺失时降级为 `unverified` / `unsupported`，给出结论（含 `blocked_on_unverified_or_unsupported_premises` / `feasible_conditional` / `feasible_evidence_backed`）、条件与阻碍项；新增每条前提的 `next_step`、按类别聚合的 `resource_requirements`（count/status_counts/worst_status/blocking_premise_ids/next_step）与按前提列出的 `next_steps`。
8. 检索覆盖、契约补齐与立项决策：新增 `search_coverage`（检索式/数据库/语言/协议状态、纳排词命中来源、日期覆盖含目标区间与区间外来源、五维字段覆盖、候选池构成、可复现核对步骤）；按 `nv_policy.resolve_contract` 共享别名规则保留全部契约字段和 `case_id` 并报告 `contract_check`（子字段别名如 `claims` / `核心贡献` → `novelty_assessment.claims`、`premises` → `feasibility.premises`、`boundaries` → `research_question.boundaries`、`records` → `evidence_matrix`、`search_protocol` → `search_coverage`、`prior_work` → `comparison_matrix`、`risks_and_mitigations` → `uncertainties`、`检索关键词` → `search_coverage.queries` 按目标子载荷写出；别名按规则顺序匹配，含 `evidence` / `source` / `quote` / `grounding` / `records` 的字段名优先归 `evidence_matrix`（如 `claim_evidence`、`claim_grounding`），纯陈述/贡献名才归 `novelty_assessment`；fallback 骨架同样解析别名并保留 `case_id` 与契约），缺失字段记 `CONTRACT_FIELD_UNMAPPED` 并置 `partial`；新增 `decision`（五项门槛 `evidence_base` / `testable_question` / `novelty_boundary` / `feasibility_premises` / `output_contract`，按优先级的 `recommendation` 如 `proceed_conditional` / `revise_question` / `fix_contract`，以及 `rationale` / `conditions` / `required_actions` / `scope_limit_note`）；`summary` 末尾追加立项建议句。
9. 交付自检与输出自查：新增 `deliverable_check` 检查四类交付物（研究问题定义、已有工作比较、创新点识别、可行性判断）与六类内容（问题拆解、检索覆盖、证据回链、冲突证据、综合结论、研究空白）；`run`/`demo` 另写中文简报 `report.md`；`verify` 从输入重算 21 项检查（含 `novelty_classes_consistent` 与 `search_coverage` / `decision` / `deliverable_check` 三项重算一致性）并据此返回退出码。
10. 目录自动发现与材料合并（`auto` / `run --input`，`nv_io.py`）：按相对路径字典序递归扫描输入目录，识别 case JSON（支持 `{case: ...}` 包装与根为列表的文件，记 `CASE_ROOT_LIST`；缺失/损坏记 `CASE_JSON_MISSING` / `CASE_JSON_INVALID`）、题面（提取 `output_contract` 并入，记 `CONTRACT_FROM_TASK`）与附加材料（`.md`/`.txt` 作为新来源、`.csv` 追加记录、`.json` 顶层键合并、`.html` 去标签、PDF 由 `nv_pdf` 用标准库提取未压缩与 Flate/ASCII85/ASCIIHex/RunLength 过滤链及 ToUnicode CMap 文本（加密/图像/不支持编码诚实返回空并标 `unreadable`）；按内容去重、跳过二进制、不可读文件标 `unreadable`，逐文件记录 `material_scan`）；合并后运行同一 9 步管线，另写 `effective_case.json` 并在结果顶层附 `input_discovery` / `material_scan`；分析异常时输出保留完整 schema 的诚实骨架（`fallback.used=true`、`status=insufficient_evidence`、`verification.failed=["analysis_not_completed"]`、`contract_check` 列 present/aliases/missing，可映射别名照常填充），仍以退出码 0 落盘。

**输入输出**

- 输入：`/input/case.json`（来源、证据记录、研究设想、创新陈述、前提、检索范围/检索协议、输出契约）与 `/input/task.md`；字段别名、嵌套协议与对象写法由规范化层处理，`/app/work` 为工作目录。`auto` / `run --input` 时输入为一个目录（默认 `/input`），自动发现其中的 case JSON、题面与附加材料（`.md`/`.txt`/`.csv`/`.json`/`.html`/PDF）并合并为 effective case。
- 输出：`/app/output/result.json`（`schema_version=research-novelty/1.1`，`skill.version=1.1.0`），包含 `case_id`、`status`、`research_question`、`screening`、`search_coverage`、`comparison_matrix`、`evidence_matrix`、`novelty_assessment`（含每条 `novelty_class` / `overlap` / `difference_statement` / `confidence` / `followup_search` 与五类计数）、`research_gaps`、`conflicts`、`feasibility`（含 `resource_requirements` / `next_steps`）、`uncertainties`、`summary`、`decision`、`deliverable_check` 及输入契约要求的其他字段，附带 `issues`、`change_log`、`limitations`、`contract_check`、`verification`。`run` 同时写出 `analysis.json`、`verification.json` 与中文简报 `report.md`；`auto` / `run --input` 另写 `effective_case.json` 并在结果顶层附 `input_discovery` 与 `material_scan`，分析异常降级时结果含 `fallback`（`used` / `reason` / `note`）且 `verification.ok=false`、`failed=["analysis_not_completed"]`。
- 技能包共 19 个文本文件（`SKILL.md`、`SUBMISSION.md`、`references/contract.md`、`references/method.md`、`scripts/` 8 个脚本（`scripts/nv_io.py`：目录自动发现、材料合并与诚实 fallback 骨架；`scripts/nv_pdf.py`：独立标准库 PDF 文本提取，Flate/ASCII85/ASCIIHex/RunLength 过滤链、ToUnicode CMap、断词/连字清理，加密/图像/不支持编码诚实返回空）、`assets/` 4 个虚构样例/标注/示例输出、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`），全部 UTF-8 无 BOM。

**适用条件与限制**

- 只对给定证据范围内材料负责：`not_found_in_scope` 不是全球首创证明，`supported_by_material` 不是现实可行性证明，`new_in_scope` 仅限给定证据范围。
- 相似度为词面统计而非语义理解，同义改写、跨语言与极短文本可能漏判；阈值基于合成样例校准，迁移领域需抽检。长筛选标准句的词元覆盖兜底可能放宽字面匹配，已保留原词供核对。
- 置信度与立项建议是确定性规则分数/规则映射，不是统计概率或资助结论；`followup_search` 只给补检方向，不联网执行检索。
- 引文核对为归一化后的逐字/省略号分片匹配，转述、翻译、OCR 噪声需标 `verbatim: false` 或修正引文，否则报 `mismatch`。
- 日期范围用于覆盖汇总与 `date_in_range` 标记，不自动剔除来源；冲突不做多数裁决；未知输入会产生可读的 `INPUT ERROR:` 诊断与退出码 2。
- `auto` 的目录发现与材料合并是启发式：case JSON 取首个可用候选，附加材料只做文本抽取与简单合并（PDF 尽力解析未压缩与 Flate/ASCII85/ASCIIHex/RunLength 过滤链及 ToUnicode CMap 文本，加密、纯图像与 LZW/Crypt 等不支持编码返回空并标 `unreadable`，公式/表格/多栏版式需人工抽查），不猜测内容；空目录、损坏 JSON 与不可用 case 均输出 `insufficient_evidence` 结果，分析异常输出完整 schema 的诚实骨架而不是编造结论。

## 好效果

自测使用两个自造虚构合成样例与脚本内置朴素基线（子串匹配判覆盖、问题非空即视为可检验、直接信任输入的前提状态、不核对引文、不登记冲突、不筛除来源）。**均为自造样例，不代表官方评分。**

**样例一：SYN-NOVELTY-001**（`assets/case_demo.json` / `assets/labels_demo.json`，8 篇虚构来源、10 条证据记录、7 条创新陈述、6 条可行性前提）

| 对照项 | 本技能 | 朴素基线 |
| --- | --- | --- |
| 创新陈述覆盖结论（7 条） | 7/7（100%） | 2/7（28.57%） |
| 无边界地宣称“未见覆盖”的陈述数 | 0 | 7 |
| 研究问题可检验性与缺失要素判断 | 正确（不可检验，缺“可证伪条件”） | 错误（判为可检验且无缺失） |
| 可行性前提状态（6 条） | 6/6（100%） | 5/6（83.33%） |
| 冲突证据召回（1 组） | 1/1（100%） | 0/1（0%） |
| 引文问题召回（3 处不匹配/未知来源） | 3/3（100%） | 0/3（0%） |
| 来源筛选（8 篇） | 8/8（100%） | 6/8（75%） |

- 本样例运行结果：`status=partial`；筛选 included 6 / excluded 1 / unclear 1 / unclassified 0；候选池 6 篇；新颖性类别 `new_in_scope=2`、`incremental=0`、`duplicate=3`、`cross_domain_transfer=1`、`undetermined=1`；7 条陈述置信度为 high 5 / medium 1 / low 1，C1 因涉冲突重算为 0.55（medium）；`feasibility.verdict=blocked_on_unverified_or_unsupported_premises`；`decision.recommendation=revise_question`（五门槛中 `testable_question` 与 `feasibility_premises` 未过）；`deliverable_check` 四交付与六内容均为 true；`verify` 21 项检查全部通过；`contract_check.missing=[]`。

**样例二：SYN-NOVELTY-002**（`assets/case_demo_alt.json`，虚构钙钛矿稳定性选题，5 篇虚构来源、5 条创新陈述、4 条可行性前提，其中 1 篇来源被排除、2 条前提（Q1、Q3）带逐字引文证据）

- 运行结果：`status=complete`；筛选 included 4 / excluded 1 / unclear 0 / unclassified 0；候选池 4 篇；新颖性类别 `new_in_scope=2`、`incremental=0`、`duplicate=2`、`cross_domain_transfer=1`、`undetermined=0`；5 条陈述置信度 high 4 / medium 1（K3 部分重合为 `cross_domain_transfer`，分数 0.65）；冲突 0 组；`feasibility.verdict=feasible_conditional`（Q2、Q4 为假设并列入 `next_steps`，Q1、Q3 有据无后续动作）；`decision.recommendation=proceed_conditional`（五项门槛全过）；`verify` 21 项检查全部通过；`contract_check.missing=[]`。
- 与样例一的差异：`case_id`、`status`、`decision.recommendation`、`novelty_classes`、`search_coverage.queries`（`微电网 AND 负荷` 对 `(钙钛矿 AND 稳定性) AND (钝化 OR 老化)`）、`comparison_matrix`、`summary` 与 `report.md` 字节均不同；说明筛选、覆盖、类别、置信度、可行性与决策随输入文献集与选题变化，而非固定模板。

**目录自动发现自测（自造虚构目录，非官方样例）**

- 合法目录（`case.json` + `task.md` + `notes.md` + `evidence.csv` + `extra.json`，虚构合成）：`auto` 与 `run --input` 均退出码 0，`mode=auto`、`result_written=true`；`result.json` 中 `input_discovery={"case_path":"case.json","task_path":"task.md"}`，`material_scan` 记录 `notes.md` ingested / `evidence.csv` merged / `extra.json` merged，`contract_missing=[]`，`verify` 与 `validate-result` 通过；两次独立目录运行 `result.json` / `analysis.json` / `verification.json` / `report.md` / `effective_case.json` 字节一致。
- 材料去重与二进制/PDF 边界：重复文本 `skipped_duplicate`、PNG `skipped_binary`、无文本 PDF `unreadable`、含压缩文本流（FlateDecode）PDF `ingested` 且生成来源 `origin=paper.pdf`、加密 PDF（`/Encrypt`）标 `unreadable`。`nv_pdf` 自测覆盖未压缩、Flate+ToUnicode CMap（`bfchar`/`bfrange` 输出 `Spabc`）、ASCII85+Flate、ASCIIHex+Flate（间接 `/Length`）、断词连字符合并输出 `A sparse attention module improves accuracy pinball loss`、加密/损坏/空输入返回空串。
- 诚实降级：空目录记 `CASE_JSON_MISSING`、损坏 JSON 记 `CASE_JSON_INVALID`，均为 `status=insufficient_evidence` 且 `verify` 通过；不可用 case（`sources` 类型错误）输出完整 schema fallback：`fallback.used=true`、`verification.ok=false` 且 `failed=["analysis_not_completed"]`、`contract_missing=["funding_statement_xyz"]`，`novelty_audit` → `novelty_assessment` 别名照常填充且与 canonical 载荷相等，`report.md` 为评估未完成简报。

**工程与验证数字**

- `tests/test_research_novelty_skill.py` 共 48 个测试，全部通过（命令 `python -B -X utf8 -m unittest discover -s tests -p "test_research_novelty_skill.py" -v`，结果 `Ran 48 tests ... OK`；在未设置 `PYTHONUTF8` 的默认环境下同样通过），覆盖文本规则（含 NFKC 引文、`match_terms` / `top_terms`）、规范化别名（含嵌套协议列表、对象 records、`verbatim: false`、类别键 premises、字典契约条目）、新颖性类别/置信度/补检、重叠差异与 grounded 回链、检索覆盖与日期/字段统计、契约缺失别名与 `fix_contract` 决策、四交付六内容自检与 `verify` 新检查防篡改、两个合成输入输出随输入变化、覆盖判断、冲突保留双方、前提降级、引文与未知来源、筛选处置、问题可检验性、空来源边界、verify 防篡改、确定性字节一致、CLI 错误诊断与朴素基线对照，以及 11 项新增用例：引文省略号/断词/弯引号归一与 `quote_match`、claim_type 线索修复与长标准句词元覆盖匹配（英文低覆盖句不误命中）、components 别名与假设线索边界（`待确认`/`assuming` 命中，`尚未`/`待核实` 不误判）、契约提取形状（json-schema/映射字典/自由文本/包装字典）与纯散文仅保留内置键/已知中文短别名、题面散文仅保留 schema 已知名与 CRLF 围栏 JSON、结果子字段载荷与未知字段缺失、压缩 PDF 过滤器与 ToUnicode/加密诚实为空、`auto` 摄入压缩 PDF 与加密 PDF unreadable、低词面相似但已核实同源引文仍判 `not_found_in_scope`（不提升覆盖）、`constraints` 归前提而非边界声明、别名优先级（`claim_evidence`/`claim_grounding` → `evidence_matrix`，`claims`/`research_claim` → `novelty_assessment`）；连同原有 6 项目录自动发现/合并/fallback 用例。
- 同一输入重复运行 `result.json`、`analysis.json`、`verification.json`、`comparison.json`、`report.md` 字节一致，输出为 UTF-8 无 BOM；`auto` / `run --input` 另写 `effective_case.json`，同输入目录重复运行的五个产物同样字节一致；`assets/example_result.json` 为 SYN-NOVELTY-001 的 `demo` 运行结果，`verify` 通过。
- CLI 在 `main()` 开头对 `sys.stdout` / `sys.stderr` 做受 try/except 保护的 UTF-8 `reconfigure`，在任意区域设置（含未设 `PYTHONUTF8` 的 Windows 控制台）下输出中文 JSON 摘要均可读，`test_cli_error_diagnostics_are_readable` 默认环境通过。全部脚本经 `ast.parse(feature_version=(3,8))` 校验兼容 Python 3.8+，仅标准库、离线确定性，无时间戳或随机数。
- 演示命令：`python -B /skills/weekly-skill/scripts/novelty.py demo /app/work/demo`；第二样例：`python -B /skills/weekly-skill/scripts/novelty.py run /skills/weekly-skill/assets/case_demo_alt.json /app/work/demo-alt`；目录自动发现：`python -B /skills/weekly-skill/scripts/novelty.py auto /input /app/output`。

官方固定案例与评分由平台运行，本提交未包含任何预生成正式答案；材料缺失、无法判断与运行失败分别通过 `status=insufficient_evidence`、`cannot_determine` 与退出码 2/3 区分。
