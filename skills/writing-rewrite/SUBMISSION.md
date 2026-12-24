# writing-rewrite 提交说明

- slug：`writing-rewrite`
- 题目：科研写作｜保真改写：AI 特征如何改得更好（challenge id：`ai-e194e609`）
- 仓库地址：<https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/writing-rewrite>
- 许可：MIT（Copyright (c) 2026 Ynotfound）
- 数据声明：本目录内所有示例文本（`assets/demo_*`、`assets/p01_dev_*`）均为自造虚构合成样例，不代表官方评分，也不对应任何真实课题或官方赛题数据；`assets/p01_dev_*` 仅用于复现 M02 运行记录流程，不是官方 P01 材料。

## 好任务

**任务是什么。** 输入是一篇科研稿件的若干编号段落（`E01`、`E02`…），段内用黄色高亮或 `note` 标出 AI 味重的表达；未编号段落是锁定上下文。改写者只能改编号段落，要交付“可直接替换的改写 + 逐处可定位的改动对照 + 逐段保真核对清单”，既要清掉套话、空泛过渡、关注度拔高、同义反复、机械衔接、空泛限定与过度断言，并让每个高亮表达都被改写/删除/合并，又不能动数字与单位、中文数词、公式与等式、行内代码、链接/DOI、引文及其归属位置、引语、术语、研究状态、限定、否定及其类型、方向、因果/结果/转折连接、适用边界、条件、比较基准、定义、示例状态、序次与范围量词；个别原文已清楚的目标可以原样保留并说明理由。

**为什么值得做。** 这类任务的难点不是“改得顺”，而是“改得对”：删套话容易顺手删掉限定词、条件或样本量；改写“提高”为“提升”就可能丢掉方向线索；“除…外”删成“都”、“不能”写成“可”、“未发现显著差异”写成“有显著差异”会翻转否定类型；把“导致”改成“后”会把因果降成时间先后，凭空加“但/因此”会引入原文没有的转折或推论；把“仅适用于”写成“适用于”会丢掉适用边界；改坏公式、行内代码或 DOI 会破坏可复现性；压缩句子容易把“尚需验证”写成“已证实”；把引文挪到句末或另起分句会让引用失去锚点；把构造示例当作真实观察、把“可推广到所有”留在文中或反过来误伤合理降级，都会改变原意。评分（工作假设 `T = 0.4R + 0.2V + 0.4S`，其中 R1 事实/术语、R2 引文/证据/论断强度、R3 AI 特征清理、R4 交付/可核对）里，一处保真错误清零 R1 的代价远高于少改一处套话。因此本题真正考的是“先保真、再清理、可核对、可定位”的工作方法。

**我们怎么拆解任务。**

1. 输入规范化：JSON（多种字段别名、嵌套 `task.payload`、`id→文本` 映射、段内 `<mark>`/`==…==` 标记）、包装 JSON（递归查找嵌套引用，按相对路径→同目录同名→子目录同名逐级解析，支持带空格路径）、DOCX（黄色高亮/底纹 + `E01` 前缀 + 锁定上下文）、Markdown/TXT（`<mark>`、`==高亮==`、`[E01]`）统一成同一结构，并合并备注（`notes.json`）与元数据；`instructions` 中“E01 可原样保留并说明理由”这类句子会为点名目标派生保留提示备注；
2. AI 特征识别：内置中英文规则目录 `tells-v3`（60 条规则：套话/关注度/价值收尾/空泛承诺、同义反复与近重复句、机械衔接/对举/冗词、空泛限定、过度断言/无限外推五类），按内容单元数归一打分，命中带“可否删除/替换词/改写指令”；另给 `rhythm_profile`（句数、句长、长句、重复句首、被动标记）；
3. 保护项抽取：数字与单位（含等价写法与指数跳过）、中文数词（`百分之…`、`三座≡3 座`）、公式与等式、行内代码、链接与 DOI、引文与分句级锚点、引语、定位、缩写/术语、研究状态、限定、否定与例外及其类型（统计不显著/例外排除/不能无法/未发现缺乏）、方向/作用同义词、因果/结果/转折连接、适用边界、范围量词、条件/前提、比较基准、定义/命名、示例状态、序次、语言一致、锁定片段，分硬保护与软保护；
4. 改写：模型/作者按 `plan`（`quality_bar`、`protections`、`highlight_goals`、`rhythm`、`rewrite_steps`）逐段撰写草稿（`drafts.json`）；规则稿提供 `identity` / `naive`（反面对照）/ `guarded`（带保护检查）/ `polish`（在 guarded 上按固定词表安全润色，作为保真下限，`_cue_ok` 守卫、`_sentence_case` 保持句首大写）；`run` 自动发现输入/备注/草稿并落盘；
5. 核对与组装：逐段给出 `pass/needs_review/fail`、五组保真核对清单（含逐条 `items`）、`highlight_resolution`、逐处 `edit_map`（原/改区间、规则、保护项、理由、句子对齐与统计）、`replacements`/`locked_paragraphs`/`pending_review`、未决项与不确定性，输出符合统一外层契约（`case_id`、`result`、`evidence`、`status`、`uncertainties` 等）的 `result.json`。

**边界与不做什么。** 不做论文代写、不编数据或引文、不联网、不调用外部模型；非编号内容不进入交付；输入无法解析时以明确错误码退出，不猜测、不写半成品。

## 好作品

**可执行算法核心（纯标准库、离线、确定性）。**

- `scripts/rw_io.py`：输入读取与规范化（JSON/嵌套 JSON/包装 JSON/DOCX/MD/TXT）、备注派生与草稿读取、`assets/policy.json` 阈值；支持目标别名（`targetId`/`key`/`code`、`body`/`original_text`/`source_text`、`note_zh`/`brief_note`/`requirement_text`、`marks`/`highlight_spans`）、`id→文本` 映射、段内 `<mark>`/`==…==` 标记、DOCX 12 种底纹色值与 3 种高亮色、包装 JSON 嵌套引用递归查找与子目录同名回退、按顺序尝试并跳过损坏引用（`W_WRAPPER_SKIP`/`W_WRAPPER_USED`/`W_WRAPPER_FALLBACK`）、base64 内嵌 docx（`UEsDB…`/data-URI）、递归 4 层候选发现与 `locate` 提示、`search_root`/`fallback_id`、strict OOXML 命名空间/表格/段落级标记/小写与 `E-01` 编号/仅编号段接续、容器式 `output_contract` 与 `output-requirements.md` 提取、可选 policy 文本键；错误码 `E_FILE/E_FORMAT/E_ENCODING/E_JSON/E_INPUT/E_TARGET/E_DUPLICATE/E_DOCX/E_NO_TARGET/E_NOTES/E_CONTRACT/E_DRAFTS`，坏输入打印 `错误[CODE]: 说明` 并以退出码 2 结束。
- `scripts/rw_tells.py`：AI 特征目录 `tells-v3`（60 条中英文规则：新增 `zh_attention/zh_both_sides/zh_insight_plain/zh_summary/zh_further/en_attention/en_obvious/en_both_sides/en_additive/en_wordy5`–`en_wordy10` 等 + 动态近重复句规则 `rep_similar_sentence`），打分 `min(100, 1000*Σweight/max(units,12))`，同段重叠命中按起点择一，顺序稳定；`rhythm_profile` 统计句数、句长、长句（中文 ≥65 字、英文 ≥34 词）、重复句首与被动标记。
- `scripts/rw_protect.py`：保护项抽取与比对（数字 `Decimal` 规范化/单位统一/`mg·kg-1≡mg/kg`/指数跳过、中文数词与阿拉伯数字+量词等价、公式与等式、行内代码、链接与 DOI 原样保留、引文键规范化与分句级锚点重合 ≥0.34、否定四类类型 `ns/except/cannot/absence`、方向同义词归一、因果/结果/转折连接、适用边界 `only_scope`/`generalization`、条件/比较基准/定义/示例状态/序次/语言一致），屏蔽过度断言后的丢失检查 + 全量新增检查，产出 `F_*` 失败码与 `W_*` 告警码。
- `scripts/rw_rewrite.py`：`identity` / `naive`（无条件删套话+近义词替换，仅作反面对照）/ `guarded`（带保护检查的删除与替换）/ `polish`（在 guarded 上按固定词表做安全润色：中英文冗词、名物化与介词短语简化；每处替换须通过硬保护屏蔽、`_cue_ok` 线索保真守卫与句首大写 `_sentence_case`），共四种规则改写器。
- `scripts/rw_verify.py`：逐段核对（原样保留例外与收窄的保留提示、长度比、全量内容保持率、屏蔽套话后的信息保持率、tell 降幅、语言检查、锁定片段、高亮消解 `W_HIGHLIGHT_UNCHANGED`、`highlight_resolution`）、结果回读、契约自检 `check_contract`（校验 `edit_map`、五组清单、`deliverables` 字段与一致性，以及 `replacements`/`locked_paragraphs`/`pending_review` 与输入的一致；并校验输入声明的 `output_contract` 字段存在性与类型（含嵌套 `children`））。
- `scripts/rw_diff.py`：`edit_map` 生成器：句子对齐（`same/modified/removed/added`）、字符级合并改动的 `{op, original_span, rewrite_span, original, rewrite, rules, protected_kinds, reason}`、`edits_total/truncated` 与统计（含 `protected_touch_count`），按 `edit_map_limit=40` 截断。
- `scripts/rw_result.py`：组装 `result.json`：逐目标 `deliverables`（`edit_map`、`metrics` 含 `information_recall`/`edit_count`/`protected_touch_count`/高亮计数等）、五组 `fidelity_checklist`（每组含 `items` 逐条核对与 `summary`）、逐行核对表（`group_status`、`information_recall`、`highlight_unresolved`、`edit_stats`、`review_flags`）、`replacements`、`locked_paragraphs`、`pending_review`、`locked_paragraphs_untouched`、`evidence`（策略快照 v3、catalog `tells-v3`、`highlight_resolution` 与确定性声明）、`status` 推导、`uncertainties`（含 `U_EDIT_MAP`）；`--fallback guarded|polish` 可把失败目标替换为通过核对的规则回退稿（`action=rule_fallback`、`U_FALLBACK_USED`）；`build_result` 在契约自检前按输入声明自动回填 `output_contract`（别名映射 `rewrite_diff`/`revision_log`/`notes`/`confidence`/`language`/`pending_review`/`replacements`/`fidelity_checklist`/`summary`/`locked_paragraphs`/`instructions`/`source`/`result.*` 点路径，缺失按类型补默认值，记录 `evidence.output_contract` 与 `U_CONTRACT_DEFAULT`/`U_CONTRACT_FILL`）。
- `scripts/rewrite.py`：CLI `run / locate / inspect / plan / draft / assemble / verify / contract / demo`；无参数默认 `run`（`/input` → `/app/output/result.json`、`/app/work`），首参不是子命令时自动视为 `run <位置参数>`；`locate` 列出候选材料、被包装引用的辅助 docx、输出契约与推荐文件；`run` 递归 4 层发现输入（JSON 包装优先，多候选 `W_MULTI_INPUT`、同名多案例 `W_MULTI_CASE`）、备注（`work`、输入目录、上级与 `common`）与草稿（无草稿时用 `polish` 保真下限稿并尊重保留备注，并在 stdout 明确警告该占位稿仅保真下限、不得直接交付；多候选/多案例同样在 stdout 警告），`--policy` 可覆盖语言/并入作者要求（`W_POLICY_LANGUAGE`/`W_POLICY_REQUIREMENTS`），`--fallback` 缺省按 `polish` 自动回退失败草稿（记录里保留 `fallback=null` 并写 `auto_fallback="polish"`）；输入缺失/损坏/内部异常时仍写出诚实兜底 `result.json` 与 `run_record.json`（`status=无法判断`/`失败`、`deliverables=[]`、`result.error`、`U_INPUT_*`/`U_NO_DELIVERABLES`，退出码 2），顶层 `try/except` 捕获一切意外（`E_INTERNAL`）；`run` 写出 `work/plan.json`（含 `quality_bar`、`highlight_goals`、`rhythm`、`rewrite_steps`）、`work/drafts_used.json`、`output/result.json`、`work/run_record.json`（`input/config/process/runtime/model/operator/output/evidence/status/steps/warnings/uncertainties/missing`，只含文件名与哈希，重复运行除 `output.name` 与 `evidence.result` 外一致）。

**文档与自检。** `SKILL.md`（YAML frontmatter，中文说明 + 英文关键词）、`references/rules.md`（特征目录、改写指令、保真不变量、论断强度、保留规则、polish 规则、`edit_map`、策略键）、`references/contract.md`（输入别名/嵌套与包装 JSON/备注、草稿、`run` 与 `run_record`、`result.json` 契约、退出码）、`references/workflow.md`（Harbor 环境 `/skills/weekly-skill`、`/input/`、`/app/work`、`/app/output/result.json` 的 run-first 手册、P01 复跑与异常处理）、`references/p01_dev_run.md`（M02 复跑记录：输入哈希、配置、过程、输出、证据、缺失、状态）、`references/examples.md`（中英文逐步改写示例：数词单位、过度断言、引语定义、示例比较、公式/代码/链接与边界、polish 守卫；自造虚构）、`agents/openai.yaml`（展示元数据）、`assets/p01_dev_*`（P01 自造样例与运行记录）；`SKILL.md` 顶部“必做流程（先看这里）”明确 4 步闭环（首跑→读 `plan.json` 写 `drafts.json`→重跑 `run`→`contract` 自检）与交付前自检清单，声明 `polish_generated` 占位稿不得直接交付，并提示多案例须显式传路径逐个运行。

**测试。** `tests/test_writing_rewrite_skill.py` 共 63 个 unittest 用例，覆盖：JSON 别名、坏输入错误码、编号跳号、MD/TXT 标记、DOCX 黄色高亮与锁定段落、包装 JSON（带空格 docx/md 多材料/缺失引用）、备注元键归一、tells-v3 中英文规则与 `rhythm_profile`、近重复句、各类 `F_*`（数字、中文数词等价/缺失/新增与噪声排除、引文缺失/新增/迁移/分句锚点、状态升级/计划抹除、限定、否定/例外与否定四类、方向同义词与反向、范围、条件、比较基准、定义、示例抹除、序次颠倒/简化/新增、语言不一致、锁定片段、公式/行内代码/链接与 DOI、因果/结果/转折/适用边界、空稿）、过度断言降级允许、信息保持率与 `W_LOW_INFORMATION_RECALL`、高亮消解与 `W_HIGHLIGHT_UNCHANGED`（含 kept 豁免）、收窄的保留提示、polish 规则与 `_cue_ok`/`_sentence_case` 守卫、嵌套 JSON/段内标记/备注派生、包装 JSON `rglob` 回退与底纹色值、`edit_map` 定位/理由/截断/保护项触及/对齐、`run` 自动发现与两次运行字节一致、`run_record` v3 字段、长文本与空稿鲁棒性、组装契约与状态推导、契约负例（含 `replacements`/`locked_paragraphs`/`pending_review`）、回退与无草稿（polish 下限）、四样例 demo 数值与 DOCX 往返、P01 自造样例资产与 `run_record`/`result.json` 哈希复现、Skill 包体积/后缀/敏感模式卫生检查、frontmatter 与提交说明章节检查、CLI 端到端、退出码与跨工作目录运行；新增容错与契约用例：strict OOXML 命名空间/表格/段落级高亮/小写与 `E-01` 编号/仅编号段接续、base64 docx 包装、包装引用跳过与唯一材料兜底、`output_contract` 回填/嵌套子字段/`evidence.output_contract`/`U_CONTRACT_*` 与 `check_contract` 负例、`common/output-requirements.md` 契约、嵌套目录 `run`/`locate`、缺失与损坏输入的诚实兜底结果、零参数与位置参数默认值、policy 语言覆盖与作者要求备注（7 个新用例）；另校验无草稿时 stdout 明确警告 `polish` 占位稿不得直接交付与 `W_MULTI_INPUT` 告警、段落级高亮覆盖 `E01：` 前缀时高亮片段仍正确提取、`SKILL.md` 必做流程关键字。

## 好效果

以下数字全部来自实际运行 `python3 -B /skills/weekly-skill/scripts/rewrite.py demo <outdir>`（四个自造虚构样例，不代表官方评分；每个样例 2 个锁定段落；`policy=rw-policy-v3`、`catalog=tells-v3`）：

| 样例（目标数/受保护项） | 方法 | pass | review | fail | 保真失败项 | tell 均值（前→后） | 命中（前→后） | 信息保持率 | 平均改动 | 最大保护触及 | 高亮消解 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SYN-ZH-01（8 / 51） | identity | 1 | 7 | 0 | 0 | 30.5 → 30.5 | 18 → 18 | 1.000 | 0.0 | 0 | 0/13 |
| SYN-ZH-01 | naive | 6 | 1 | 1 | 1 | 30.5 → 3.4 | 18 → 2 | 0.973 | 2.0 | 0 | 13/13 |
| SYN-ZH-01 | guarded | 6 | 2 | 0 | 0 | 30.5 → 3.4 | 18 → 2 | 0.983 | 1.6 | 0 | 11/13 |
| SYN-ZH-01 | polish | 6 | 2 | 0 | 0 | 30.5 → 3.4 | 18 → 2 | 0.983 | 1.6 | 0 | 11/13 |
| SYN-ZH-01 | curated | 8 | 0 | 0 | 0 | 30.5 → 0.0 | 18 → 0 | 0.874 | 2.6 | 0 | 13/13 |
| SYN-ZH-01 | flawed | 1 | 1 | 6 | 10 | 30.5 → 5.2 | 18 → 2 | 0.818 | 3.6 | 2 | 13/13 |
| SYN-ZH-01 | flawed + guarded 回退 | 6 | 2 | 0 | 0 | 30.5 → 5.5 | 18 → 3 | 0.983 | 1.9 | 0 | 11/13 |
| SYN-EN-01（3 / 19） | identity | 0 | 3 | 0 | 0 | 76.0 → 76.0 | 9 → 9 | 1.000 | 0.0 | 0 | 0/7 |
| SYN-EN-01 | naive | 0 | 2 | 1 | 1 | 76.0 → 33.8 | 9 → 3 | 1.000 | 1.3 | 2 | 4/7 |
| SYN-EN-01 | guarded | 0 | 3 | 0 | 0 | 76.0 → 60.0 | 9 → 6 | 1.000 | 1.0 | 0 | 3/7 |
| SYN-EN-01 | polish | 0 | 3 | 0 | 0 | 76.0 → 60.0 | 9 → 6 | 1.000 | 1.0 | 0 | 3/7 |
| SYN-EN-01 | curated | 3 | 0 | 0 | 0 | 76.0 → 0.0 | 9 → 0 | 0.810 | 2.7 | 1 | 7/7 |
| SYN-ADV-01（8 / 33） | identity | 1 | 7 | 0 | 0 | 43.2 → 43.2 | 13 → 13 | 1.000 | 0.0 | 0 | 0/13 |
| SYN-ADV-01 | naive | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 | 10/13 |
| SYN-ADV-01 | guarded | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 | 10/13 |
| SYN-ADV-01 | polish | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 | 10/13 |
| SYN-ADV-01 | curated | 8 | 0 | 0 | 0 | 43.2 → 0.0 | 13 → 0 | 0.979 | 1.9 | 0 | 13/13 |
| SYN-ADV-01 | flawed | 1 | 0 | 7 | 18 | 43.2 → 21.9 | 13 → 6 | 0.874 | 3.2 | 2 | 7/13 |
| SYN-ADV-01 | flawed + guarded 回退 | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 | 10/13 |
| SYN-STRESS-01（7 / 69） | identity | 1 | 6 | 0 | 0 | 24.8 → 24.8 | 12 → 12 | 1.000 | 0.0 | 0 | 0/12 |
| SYN-STRESS-01 | naive | 5 | 1 | 1 | 1 | 24.8 → 5.1 | 12 → 2 | 0.995 | 1.3 | 0 | 10/12 |
| SYN-STRESS-01 | guarded | 6 | 1 | 0 | 0 | 24.8 → 5.1 | 12 → 2 | 1.000 | 1.3 | 0 | 10/12 |
| SYN-STRESS-01 | polish | 6 | 1 | 0 | 0 | 24.8 → 5.1 | 12 → 2 | 1.000 | 1.3 | 0 | 10/12 |
| SYN-STRESS-01 | curated | 7 | 0 | 0 | 0 | 24.8 → 0.0 | 12 → 0 | 0.951 | 2.0 | 0 | 12/12 |
| SYN-STRESS-01 | flawed | 1 | 0 | 6 | 23 | 24.8 → 21.1 | 12 → 9 | 0.846 | 2.6 | 2 | 4/12 |
| SYN-STRESS-01 | flawed + guarded 回退 | 6 | 1 | 0 | 0 | 24.8 → 5.1 | 12 → 2 | 1.000 | 1.3 | 0 | 10/12 |

**读法。**

- 四个样例 curated 全部通过且 `status=成功`：ZH 8/8、EN 3/3、ADV 8/8、STRESS 7/7；tell 均值均降至 0.0，残留命中 0，`protected_touch_total=0`，高亮消解 13/13、7/7、13/13、12/12。EN curated 的 `information_recall_mean=0.810`、`length_ratio_mean=0.605` 属压缩度较高但通过内容与信息保持率核对；其 `max_protected_touch=1` 来自 `edit_map` 中与保护项区间重叠的替换（如否定/范围周边词），未触发任何 `F_*`，按契约不影响 `verdict`，可供人工定位复核。
- `polish` 保真下限稿在四个样例均 `fail=0`、受保护触及 0：ZH 6 通过 2 复核（高亮 11/13）、EN 0 通过 3 复核（3/7）、ADV 7 通过 1 复核（10/13）、STRESS 6 通过 1 复核（10/12）；残留为角色类断言、外推、长度/内容保持告警与 `W_HIGHLIGHT_UNCHANGED`，说明它只是下限，仍需按 plan 撰写草稿。
- 缺陷草稿的期望失败码全部被抓出（`missing=[]`）：ZH 观察到 `F_BOUNDARY_DROPPED`、`F_CITATION_MOVED`、`F_HEDGE_REDUCED`、`F_NEGATION_CLASS_DROPPED`、`F_NEGATION_DROPPED`、`F_NUMBER_MISSING`、`F_STATUS_PLAN_ERASED`、`F_STATUS_UPGRADED`（6 目标 10 项失败、9 项告警）；ADV 观察到 `F_CITATION_MOVED`、`F_COMPARATOR_DROPPED`、`F_CONDITION_DROPPED`、`F_EXAMPLE_ERASED`、`F_HEDGE_REDUCED`、`F_NEGATION_CLASS_DROPPED`、`F_NEGATION_DROPPED`、`F_NUMBER_ADDED`、`F_NUMBER_MISSING`、`F_ORDER_REVERSED`、`F_SCOPE_ADDED`、`F_SCOPE_DROPPED`（7 目标 18 项失败）；STRESS 观察到 `F_CITATION_MOVED`、`F_CN_NUM_ADDED`、`F_CN_NUM_MISSING`、`F_COMPARATOR_DROPPED`、`F_CONDITION_DROPPED`、`F_DEFINITION_DROPPED`、`F_HEDGE_REDUCED`、`F_NEGATION_CLASS_DROPPED`、`F_NEGATION_DROPPED`、`F_NUMBER_ADDED`、`F_NUMBER_MISSING`、`F_ORDER_REVERSED`、`F_QUOTE_CHANGED`、`F_SCOPE_ADDED`、`F_STATUS_UPGRADED`、`F_TERM_MISSING`（6 目标 23 项失败）。
- naive 在 ZH、EN、STRESS 各有 1 个 `fail`（方向/否定类丢失、删首句丢缩写 `EMI`、中文数词丢失），EN naive 有 2 处保护触及；ADV 的 naive 与 guarded 虽 `fail=0` 但残留机械序次/否定等复核项（7 通过 1 复核），tell 未清零；guarded/polish 在所有样例均 `fail=0`，对不可直删的角色断言/承诺/外推保留原句并给出复核告警（EN guarded/polish 3 个目标全部 `needs_review`）。
- `--fallback guarded`（或 `polish`）把各样例缺陷稿的失败目标全部替换为通过核对的规则回退稿（`fallback_used` 等于失败目标数，`fail=0`，`status=部分完成`，`U_FALLBACK_USED` 记录目标，`summary.fallback_mode` 记录模式）。
- DOCX 往返检查（包装 JSON 引用带空格路径 `manuscript with space.docx` + notes 元数据 → 解析 → curated → 契约）10 项全部为真：`wrapper_resolved/case_id/language/target_ids/paragraphs/highlights/notes/locked/curated_pass/contract_ok`。
- `run` 端到端：对包装 JSON + 带空格 docx + 自动发现 `notes.json`/`drafts.json` 连跑两次（输出文件名不同），`result.json` 逐字节一致，`run_record.json` 除 `output.name` 与 `evidence.result` 外完全一致（含 `config/process/runtime/model/operator/output/evidence/status/missing` 字段）；缺失输入/空目录返回退出码 2 并打印 `错误[E_FILE]`；无草稿目录自动使用 `polish` 保真下限稿（`drafts.source=polish_generated`、`missing.human_drafts=false`）并在输出提示。
- P01 公开开发材料复跑（M02，`assets/p01_dev_case.json` + `p01_dev_drafts.json` + `policy.json`，自造虚构教育学刊稿 `P01-SYN-EDU-01`，9 目标 + 2 锁定段）：`run` 写出 `plan.json`（31455 字节）、`drafts_used.json`、`result.json`（97064 字节，SHA-256 `b651f216adc7bc4b30662e0d39e86c105ed0db30fab6fd7745d313afb4e68b1b`）与 `run_record.json`（2228 字节，原件即 `assets/p01_dev_run_record.json`）；`status=成功`、pass 9、kept 1（E01 原样保留并说明理由）、`tell_before_mean=27.41 → 0.0`、`fidelity_pass_rate=1.0`、`information_recall_mean=0.83`、`edits_total=28`、`protected_touch_total=0`、高亮 18/18、`missing.pending_review_targets=[]`，两次独立运行逐字节一致；详见 `references/p01_dev_run.md`。
- 测试：`python -B -X utf8 -m unittest discover -s tests -p test_writing_rewrite_skill.py -v` 共 63 项全部通过（RC 0）；demo 反复运行输出的全部 `result_*.json`、`verify_*.json`、`demo_summary.json` 逐字节一致且无 BOM。`demo` 退出码 0 表示上述断言与演示检查全部成立。

**复现命令。**

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py locate /input
# 1) 首跑：自动发现输入并写出 /app/work/plan.json 与阶段 result.json（无草稿时生成 polish 占位稿，不得直接交付）
python3 -B /skills/weekly-skill/scripts/rewrite.py run
# 2) 必做：读 /app/work/plan.json，按 references/rules.md 逐段撰写 /app/work/drafts.json
# 3) 重跑 run（自动采用 work/drafts.json；多案例请把输入换成题面指定案例路径，可显式 --fallback guarded）
python3 -B /skills/weekly-skill/scripts/rewrite.py run
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
# P01 M02 复跑（将输出目录换成任意空目录）
python3 -B /skills/weekly-skill/scripts/rewrite.py run --input /skills/weekly-skill/assets/p01_dev_case.json --drafts /skills/weekly-skill/assets/p01_dev_drafts.json --policy /skills/weekly-skill/assets/policy.json --work /app/work/p01 --output /app/work/p01/result.json
```

## 已知限制与未决点

1. 自动核对只覆盖可精确比对的表层不变量（数字与单位、中文数词、引文及分句锚点、引语、定位、缩写/术语、公式/等式与行内代码、链接与 DOI、研究状态、限定、否定与否定类别、方向、范围、条件、比较基准、定义、示例状态、因果/结果/转折、适用边界、序次、语言、锁定片段、高亮是否原样保留）；等义改写是否语义等价、引文与链接是否真实存在、是否引入原文没有的暗示，仍需作者或评审复核，结果中已用 `U_SCOPE`、`U_NOT_CHECKED`、`U_EDIT_MAP` 明示。
2. 中文数词覆盖 `百分之…` 与常见“数词+量词”组合（含阿拉伯数字+量词等价），不覆盖所有文言数词/复杂分数；英文拼写数字（three、twelve…）不在硬保护范围；公式、行内代码与链接只按字符原样比对（公式不做移项/约分等语义等价变换，链接/DOI 只看是否存在与是否原样出现）；否定类别、因果、结果、转折与适用边界依赖中英文词表，词表外的迂回表达可能漏检；未列入缩写/引号/`extra_terms` 的领域术语依赖人工通读。
3. `edit_map` 是字符级 diff 合并后的定位视图，`protected_touch_count` 只表示改动区间与保护项区间重叠（需看 `protected_kinds`），不等于保真失败；同义替换较多时内容/信息保持率会提示复核，但不能替代语义判断。
4. `guarded` 与 `polish` 规则稿是保守的保真下限；对不可删除的角色类断言、空泛承诺与无限外推只做保留与告警，需要模型/作者按 `references/rules.md` 整句重写，当前自造样例的英文 guarded/polish 结果全部停在 `needs_review`；`polish` 只做词表内的保义压词并带 `_cue_ok`/`_sentence_case` 守卫，不能替代重写。
5. 高亮消解按表层检查（未解决高亮句是否仍原样出现）；`kept` 目标因原文整体保留而豁免 `W_HIGHLIGHT_UNCHANGED`，其余目标若只换掉高亮句中的个别词仍可能被提示；改写后新残留的套话由 tells-v3 词表判定，词表外的新套话不会被发现。
6. 改写器（`identity`/`naive`/`guarded`/`polish`）是基于规则与正则的确定性实现，不生成新的学术表达；最终高质量改写稿由模型或作者按 `plan` 与规则撰写后再用 `verify`/`assemble` 核对。
7. 未与真实官方评测集对照，所有阈值（保留阈值 8.0/18.0、长度比 0.45–1.4、内容保持率 0.5、屏蔽信息保持率 0.55、锚点重合 0.34、`edit_map_limit` 40）来自自造样例上的调参与合理性判断；自造样例，不代表官方评分。
8. 输入容错与兜底：docx 解析依赖 `word/document.xml` 的段落/表格/高亮/底纹结构，文本框、图片 OCR、批注与修订前的原始文本不读取（修订删除被跳过）；包装 JSON 仅按字符串引用解析相对路径/子目录/base64，不做网络拉取；目录中多个候选案例不会自动拆分为多个 `result.json`，需按 `locate` 提示逐个 `run <文件>`；输入不可用时的兜底结果只保证诚实（不编造、外层契约齐备），不代表已完成改写。
