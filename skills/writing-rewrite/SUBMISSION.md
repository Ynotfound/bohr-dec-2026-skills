# writing-rewrite 提交说明

- slug：`writing-rewrite`
- 题目：科研写作｜保真改写：AI 特征如何改得更好（challenge id：`ai-e194e609`）
- 仓库地址：<https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/writing-rewrite>
- 许可：MIT（Copyright (c) 2026 Ynotfound）
- 数据声明：本目录内所有示例文本（`assets/demo_*`）均为自造虚构合成样例，不代表官方评分，也不对应任何真实课题或官方赛题数据。

## 好任务

**任务是什么。** 输入是一篇科研稿件的若干编号段落（`E01`、`E02`…），段内用黄色高亮或 `note` 标出 AI 味重的表达；未编号段落是锁定上下文。改写者只能改编号段落，要交付“可直接替换的改写 + 逐处可定位的改动对照 + 逐段保真核对清单”，既要清掉套话、空泛过渡、同义反复、机械衔接、空泛限定与过度断言，又不能动数字与单位、中文数词、引文及其归属位置、引语、术语、研究状态、限定、否定、方向、条件、比较基准、定义、示例状态、序次与范围量词；个别原文已清楚的目标可以原样保留并说明理由。

**为什么值得做。** 这类任务的难点不是“改得顺”，而是“改得对”：删套话容易顺手删掉限定词、条件或样本量；改写“提高”为“提升”就可能丢掉方向线索；压缩句子容易把“尚需验证”写成“已证实”；把引文挪到句末或另起分句会让引用失去锚点；把构造示例当作真实观察、把“可推广到所有”留在文中或反过来误伤合理降级，都会改变原意。评分（工作假设 `T = 0.4R + 0.2V + 0.4S`，其中 R1 事实/术语、R2 引文/证据/论断强度、R3 AI 特征清理、R4 交付/可核对）里，一处保真错误清零 R1 的代价远高于少改一处套话。因此本题真正考的是“先保真、再清理、可核对、可定位”的工作方法。

**我们怎么拆解任务。**

1. 输入规范化：JSON（多种字段别名）、包装 JSON（`brief.json` 只引用同目录 docx/md/txt，支持带空格路径）、DOCX（黄色高亮 + `E01` 前缀 + 锁定上下文）、Markdown/TXT（`<mark>`、`==高亮==`、`[E01]`）统一成同一结构，并合并备注（`notes.json`）与元数据；
2. AI 特征识别：内置中英文规则目录 `tells-v2`（套话/空泛过渡/空泛承诺/引述框架、重复、机械修饰/对举、空泛限定、过度断言/无限外推五类，含近重复句检测），按内容单元数归一打分，命中带“可否删除/替换词/改写指令”；
3. 保护项抽取：数字与单位（含等价写法与指数跳过）、中文数词（`百分之…`、`三座≡3 座`）、引文与分句级锚点、引语、定位、缩写/术语、研究状态、限定、否定与例外、方向/作用、范围量词、条件/前提、比较基准、定义/命名、示例状态、序次、语言一致、锁定片段，分硬保护与软保护；
4. 改写：模型/作者按 `plan` 与规则逐段撰写草稿（`drafts.json`），或使用 `guarded` 带保护检查的确定性规则稿作为回退；`run` 自动发现输入/备注/草稿并落盘；
5. 核对与组装：逐段给出 `pass/needs_review/fail`、五组保真核对清单、逐处 `edit_map`（原/改区间、规则、保护项、理由、句子对齐与统计）、可替换标记、未决项与不确定性，输出符合统一外层契约（`case_id`、`result`、`evidence`、`status`、`uncertainties` 等）的 `result.json`。

**边界与不做什么。** 不做论文代写、不编数据或引文、不联网、不调用外部模型；非编号内容不进入交付；输入无法解析时以明确错误码退出，不猜测、不写半成品。

## 好作品

**可执行算法核心（纯标准库、离线、确定性）。**

- `scripts/rw_io.py`：输入读取与规范化（JSON/包装 JSON/DOCX/MD/TXT）、备注与草稿读取、`assets/policy.json` 阈值；错误码 `E_FILE/E_FORMAT/E_ENCODING/E_JSON/E_INPUT/E_TARGET/E_DUPLICATE/E_DOCX/E_NO_TARGET/E_NOTES/E_CONTRACT/E_DRAFTS`，坏输入打印 `错误[CODE]: 说明` 并以退出码 2 结束。
- `scripts/rw_tells.py`：AI 特征目录 `tells-v2`（中英文规则 + 新增 `zh_transition/zh_in_depth/zh_notonly/zh_promise/zh_generalize/en_hedge_frame/en_in_depth/en_generalize` 与扩展 `en_sequence/en_worth_noting` + 动态近重复句规则 `rep_similar_sentence`），打分 `min(100, 1000*Σweight/max(units,12))`，同段重叠命中按起点择一，顺序稳定。
- `scripts/rw_protect.py`：保护项抽取与比对（数字 `Decimal` 规范化/单位统一/`mg·kg-1≡mg/kg`/指数跳过、中文数词与阿拉伯数字+量词等价、引文键规范化与分句级锚点重合 ≥0.34、条件/比较基准/定义/示例状态/序次/语言一致），屏蔽过度断言后的丢失检查 + 全量新增检查，产出 `F_*` 失败码与 `W_*` 告警码。
- `scripts/rw_rewrite.py`：`identity` / `naive`（无条件删套话+近义词替换，仅作反面对照）/ `guarded`（带保护检查的删除与替换）三种规则改写器。
- `scripts/rw_verify.py`：逐段核对（原样保留例外、长度比、全量内容保持率、屏蔽套话后的信息保持率、tell 降幅、语言检查）、结果回读、契约自检 `check_contract`（校验 `edit_map`、五组清单、`deliverables` 字段与一致性）。
- `scripts/rw_diff.py`：`edit_map` 生成器：句子对齐（`same/modified/removed/added`）、字符级合并改动的 `{op, original_span, rewrite_span, original, rewrite, rules, protected_kinds, reason}`、`edits_total/truncated` 与统计（含 `protected_touch_count`），按 `edit_map_limit=40` 截断。
- `scripts/rw_result.py`：组装 `result.json`：逐目标 `deliverables`（`edit_map`、`metrics` 含 `information_recall`/`edit_count`/`protected_touch_count` 等）、五组 `fidelity_checklist`、逐行核对表（`group_status`、`information_recall`、`edit_stats`、`review_flags`）、`locked_paragraphs_untouched`、`evidence`（策略快照 v2 与确定性声明）、`status` 推导、`uncertainties`（含 `U_EDIT_MAP`）；`--fallback guarded` 可把失败目标替换为通过核对的规则回退稿（`action=rule_fallback`）。
- `scripts/rewrite.py`：CLI `run / inspect / plan / draft / assemble / verify / contract / demo`；`run` 自动发现输入（文件或目录，多候选记 `W_MULTI_INPUT`）、备注与草稿，写出 `work/plan.json`、`work/drafts_used.json`、`output/result.json`、`work/run_record.json`（只含文件名/sha256/步骤，重复运行除输出文件名外一致）。

**文档与自检。** `SKILL.md`（YAML frontmatter，中文说明 + 英文关键词）、`references/rules.md`（特征目录、改写指令、保真不变量、论断强度、保留规则、`edit_map`、策略键）、`references/contract.md`（输入别名/包装 JSON/备注、草稿、`run`、`result.json` 契约、退出码）、`references/workflow.md`（Harbor 环境 `/skills/weekly-skill`、`/input/`、`/app/work`、`/app/output/result.json` 的 run-first 手册与异常处理）、`references/examples.md`（中英文逐步改写示例，虚构）。

**测试。** `tests/test_writing_rewrite_skill.py` 共 37 个 unittest 用例，覆盖：JSON 别名、坏输入错误码、编号跳号、MD/TXT 标记、DOCX 黄色高亮与锁定段落、包装 JSON（带空格 docx/md 多材料/缺失引用）、备注元键归一、中英文特征目录（含 tells-v2 新增规则与可删性）、近重复句、各类 `F_*`（数字、中文数词等价/缺失/新增与噪声排除、引文缺失/新增/迁移/分句锚点、状态升级/计划抹除、限定、否定/例外、方向、范围、条件、比较基准、定义、示例抹除、序次颠倒/简化/新增、语言不一致、锁定片段、空稿）、过度断言降级允许、信息保持率与 `W_LOW_INFORMATION_RECALL`、`edit_map` 定位/理由/截断/保护项触及/对齐、`run` 自动发现与两次运行字节一致、长文本与空稿鲁棒性、组装契约与状态推导、契约负例、回退与无草稿、四样例 demo 与 DOCX 往返、CLI 端到端与退出码。

## 好效果

以下数字全部来自实际运行 `python3 -B /skills/weekly-skill/scripts/rewrite.py demo <outdir>`（四个自造虚构样例，不代表官方评分；每个样例 2 个锁定段落；`policy=rw-policy-v2`、`catalog=tells-v2`）：

| 样例（目标数/受保护项） | 方法 | pass | review | fail | 保真失败项 | tell 均值（前→后） | 命中（前→后） | 信息保持率 | 平均改动 | 最大保护触及 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SYN-ZH-01（8 / 43） | identity | 2 | 6 | 0 | 0 | 29.1 → 29.1 | 17 → 17 | 1.000 | 0.0 | 0 |
| SYN-ZH-01 | naive | 7 | 0 | 1 | 1 | 29.1 → 1.5 | 17 → 1 | 0.969 | 2.1 | 0 |
| SYN-ZH-01 | guarded | 7 | 1 | 0 | 0 | 29.1 → 3.4 | 17 → 2 | 0.983 | 1.6 | 0 |
| SYN-ZH-01 | curated | 8 | 0 | 0 | 0 | 29.1 → 0.0 | 17 → 0 | 0.858 | 2.9 | 0 |
| SYN-ZH-01 | flawed | 2 | 0 | 6 | 7 | 29.1 → 0.0 | 17 → 0 | 0.810 | 3.6 | 2 |
| SYN-ZH-01 | flawed + guarded 回退 | 7 | 1 | 0 | 0 | 29.1 → 3.4 | 17 → 2 | 0.975 | 1.9 | 0 |
| SYN-EN-01（3 / 14） | identity | 0 | 3 | 0 | 0 | 76.0 → 76.0 | 9 → 9 | 1.000 | 0.0 | 0 |
| SYN-EN-01 | naive | 0 | 2 | 1 | 1 | 76.0 → 33.8 | 9 → 3 | 1.000 | 1.3 | 2 |
| SYN-EN-01 | guarded | 0 | 3 | 0 | 0 | 76.0 → 55.4 | 9 → 5 | 1.000 | 1.3 | 0 |
| SYN-EN-01 | curated | 3 | 0 | 0 | 0 | 76.0 → 0.0 | 9 → 0 | 0.810 | 2.7 | 1 |
| SYN-ADV-01（8 / 27） | identity | 1 | 7 | 0 | 0 | 43.2 → 43.2 | 13 → 13 | 1.000 | 0.0 | 0 |
| SYN-ADV-01 | naive | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 |
| SYN-ADV-01 | guarded | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 |
| SYN-ADV-01 | curated | 8 | 0 | 0 | 0 | 43.2 → 0.0 | 13 → 0 | 0.979 | 1.9 | 0 |
| SYN-ADV-01 | flawed | 1 | 0 | 7 | 16 | 43.2 → 21.9 | 13 → 6 | 0.874 | 3.2 | 2 |
| SYN-ADV-01 | flawed + guarded 回退 | 7 | 1 | 0 | 0 | 43.2 → 12.5 | 13 → 3 | 1.000 | 1.1 | 0 |
| SYN-STRESS-01（7 / 57） | identity | 4 | 3 | 0 | 0 | 24.8 → 24.8 | 12 → 12 | 1.000 | 0.0 | 0 |
| SYN-STRESS-01 | naive | 6 | 1 | 0 | 0 | 24.8 → 5.1 | 12 → 2 | 0.995 | 1.3 | 0 |
| SYN-STRESS-01 | guarded | 6 | 1 | 0 | 0 | 24.8 → 5.1 | 12 → 2 | 1.000 | 1.3 | 0 |
| SYN-STRESS-01 | curated | 7 | 0 | 0 | 0 | 24.8 → 0.0 | 12 → 0 | 0.938 | 2.0 | 0 |
| SYN-STRESS-01 | flawed | 1 | 0 | 6 | 21 | 24.8 → 21.1 | 12 → 9 | 0.846 | 2.6 | 2 |
| SYN-STRESS-01 | flawed + guarded 回退 | 6 | 1 | 0 | 0 | 24.8 → 5.1 | 12 → 2 | 1.000 | 1.3 | 0 |

**读法。**

- 四个样例 curated 全部通过且 `status=成功`：ZH 8/8、EN 3/3、ADV 8/8、STRESS 7/7；tell 均值均降至 0.0，残留命中 0，`protected_touch_total=0`。EN curated 的 `information_recall_mean=0.810`、`length_ratio_mean=0.605` 属压缩度较高但通过内容与信息保持率核对；其 `max_protected_touch=1` 来自 `edit_map` 中与保护项区间重叠的替换（如否定/范围周边词），未触发任何 `F_*`，按契约不影响 `verdict`，可供人工定位复核。
- 缺陷草稿的期望失败码全部被抓出（`missing=[]`）：ADV 期望并观察到 `F_EXAMPLE_ERASED`、`F_CONDITION_DROPPED`、`F_COMPARATOR_DROPPED`、`F_ORDER_REVERSED`、`F_CITATION_MOVED`；STRESS 期望并观察到 `F_CN_NUM_MISSING`、`F_QUOTE_CHANGED`、`F_CONDITION_DROPPED`、`F_ORDER_REVERSED`、`F_DEFINITION_DROPPED`、`F_NUMBER_MISSING`、`F_CITATION_MOVED`；ZH 缺陷稿抓出 6 个目标 7 项失败（含数字缺失、状态升级/计划抹除、引文迁移、否定丢失、限定削减）。
- naive 在 ZH 把“提高到”换成“提升到”丢失方向词被判 `fail`、在 EN 删首句时丢掉缩写 `EMI` 被判 `fail`；ADV/STRESS 的 naive 虽 `fail=0` 但残留机械序次/否定等复核项（7 通过 1 复核、6 通过 1 复核），tell 未清零；guarded 在所有样例均 `fail=0`，对不可直删的角色断言/承诺/外推保留原句并给出复核告警。
- `--fallback guarded` 把各样例缺陷稿的失败目标全部替换为通过核对的规则回退稿（`fallback_used` 等于失败目标数，`fail=0`，`status=部分完成`，`U_FALLBACK_USED` 记录目标）。
- DOCX 往返检查（包装 JSON 引用带空格路径 `manuscript with space.docx` + notes 元数据 → 解析 → curated → 契约）10 项全部为真：`wrapper_resolved/case_id/language/target_ids/paragraphs/highlights/notes/locked/curated_pass/contract_ok`。
- `run` 端到端：对包装 JSON + 带空格 docx + 自动发现 `notes.json`/`drafts.json` 连跑两次（输出文件名不同），`result.json` 逐字节一致，`run_record.json` 除 `output.name` 外完全一致；缺失输入/空目录返回退出码 2 并打印 `错误[E_FILE]`；无草稿目录自动使用 `guarded_generated` 并在输出提示。
- 测试：`python -B -X utf8 -m unittest discover -s tests -p test_writing_rewrite_skill.py -v` 共 37 项全部通过（RC 0，约 12 秒）；demo 反复运行输出的全部 `result_*.json`、`verify_*.json`、`demo_summary.json` 逐字节一致且无 BOM。`demo` 退出码 0 表示上述断言与演示检查全部成立。

**复现命令。**

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
python3 -B /skills/weekly-skill/scripts/rewrite.py run --input /input --output /app/output/result.json --work /app/work
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

## 已知限制与未决点

1. 自动核对只覆盖可精确比对的表层不变量（数字与单位、中文数词、引文及分句锚点、引语、定位、缩写/术语、研究状态、限定、否定与例外、方向、范围、条件、比较基准、定义、示例状态、序次、语言、锁定片段）；等义改写是否语义等价、引文是否真实存在、是否引入原文没有的暗示，仍需作者或评审复核，结果中已用 `U_SCOPE`、`U_NOT_CHECKED`、`U_EDIT_MAP` 明示。
2. 中文数词覆盖 `百分之…` 与常见“数词+量词”组合（含阿拉伯数字+量词等价），不覆盖所有文言数词/复杂分数；英文拼写数字（three、twelve…）不在硬保护范围；公式按数字、符号与单位表层保护，不推导移项/约分等语义等价变换；未列入缩写/引号/`extra_terms` 的领域术语依赖人工通读。
3. `edit_map` 是字符级 diff 合并后的定位视图，`protected_touch_count` 只表示改动区间与保护项区间重叠（需看 `protected_kinds`），不等于保真失败；同义替换较多时信息保持率会提示复核，但不能替代语义判断。
4. `guarded` 规则稿是保守下限；对不可删除的角色类断言、空泛承诺与无限外推只做保留与告警，需要模型/作者按 `references/rules.md` 整句重写，当前合成样例的英文 guarded 结果全部停在 `needs_review`。
5. 改写器（`guarded`/`naive`）是基于规则与正则的确定性实现，不生成新的学术表达；最终高质量改写稿由模型或作者按 `plan` 与规则撰写后再用 `verify`/`assemble` 核对。
6. 未与真实官方评测集对照，所有阈值（保留阈值 8.0/18.0、长度比 0.45–1.4、内容保持率 0.5、屏蔽信息保持率 0.55、锚点重合 0.34、`edit_map_limit` 40）来自自造样例上的调参与合理性判断；自造样例，不代表官方评分。
