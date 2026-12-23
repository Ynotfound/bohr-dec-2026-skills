# writing-rewrite 提交说明

- slug：`writing-rewrite`
- 题目：科研写作｜保真改写：AI 特征如何改得更好（challenge id：`ai-e194e609`）
- 仓库地址：<https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/writing-rewrite>
- 许可：MIT（Copyright (c) 2026 Ynotfound）
- 数据声明：本目录内所有示例文本（`assets/demo_*`）均为自造虚构合成样例，不代表官方评分，也不对应任何真实课题或官方赛题数据。

## 好任务

**任务是什么。** 输入是一篇科研稿件的若干编号段落（`E01`、`E02`…），段内用黄色高亮或 `note` 标出 AI 味重的表达；未编号段落是锁定上下文。改写者只能改编号段落，要交付“可直接替换的改写 + 逐段保真核对清单”，既要清掉套话、同义反复、机械衔接、空泛限定与过度断言，又不能动数字、引文、术语、研究状态、限定、否定、方向与范围量词；个别原文已清楚的目标可以原样保留并说明理由。

**为什么值得做。** 这类任务的难点不是“改得顺”，而是“改得对”：删套话容易顺手删掉限定词或样本量，改写“提高”为“提升”就可能丢掉方向线索，压缩句子容易把“尚需验证”写成“已证实”，把引文挪到句末会让引用失去锚点。评分（工作假设 `T = 0.4R + 0.2V + 0.4S`，其中 R1 事实/术语、R2 引文/证据/论断强度、R3 AI 特征清理、R4 交付/可核对）里，一处保真错误清零 R1 的代价远高于少改一处套话。因此本题真正考的是“先保真、再清理、可核对”的工作方法。

**我们怎么拆解任务。**

1. 输入规范化：JSON（含多种字段别名）、DOCX（黄色高亮 + `E01` 编号前缀）、Markdown/TXT（`<mark>`、`==高亮==`、`[E01]`）统一成同一结构，未编号段落进入锁定上下文；
2. AI 特征识别：内置中英文规则目录 `tells-v1`（套话/重复/机械/空泛限定/过度断言五类，含近重复句检测），按内容单元数归一打分，命中带“可否删除/替换词/改写指令”；
3. 保护项抽取：数字与单位、引文及归属锚点、引语、定位、缩写/术语、研究状态、限定、否定与例外（除…外）、方向/作用、范围量词，分硬保护与软保护；
4. 改写：模型/作者按规则逐段撰写草稿，或使用 `guarded` 带保护检查的确定性规则稿作为回退；
5. 核对与组装：逐段给出 `pass/needs_review/fail`、五组保真核对清单、可替换标记、未决项与不确定性，并输出符合统一外层契约（`case_id`、`result`、`evidence`、`status`、`uncertainties` 等）的 `result.json`，保持原输入字段不丢。

**边界与不做什么。** 不做论文代写、不编数据或引文、不联网、不调用外部模型；非编号内容不进入交付；输入无法解析时以明确错误码退出，不猜测、不写半成品。

## 好作品

**可执行算法核心（纯标准库、离线、确定性）。**

- `scripts/rw_io.py`：输入读取与规范化（JSON/DOCX/MD/TXT）、草稿读取、`assets/policy.json` 阈值；错误码 `E_FILE/E_FORMAT/E_ENCODING/E_JSON/E_INPUT/E_TARGET/E_DUPLICATE/E_DOCX/E_NO_TARGET/E_CONTRACT/E_DRAFTS`，坏输入打印 `错误[CODE]: 说明` 并以退出码 2 结束。
- `scripts/rw_tells.py`：AI 特征目录 `tells-v1`（30 余条中英文规则 + 动态近重复句规则 `rep_similar_sentence`），打分 `min(100, 1000*Σweight/max(units,12))`，同段重叠命中按起点择一，顺序稳定。
- `scripts/rw_protect.py`：保护项抽取（含数字 `Decimal` 规范化与单位统一、引文键规范化、引文锚点窗口重合 ≥ 0.34）与逐项比对，产出 `F_*` 失败码与 `W_*` 告警码。
- `scripts/rw_rewrite.py`：`identity` / `naive`（无条件删套话+近义词替换，仅作反面对照）/ `guarded`（带保护检查的删除与替换）三种规则改写器。
- `scripts/rw_verify.py`：逐段核对（含原样保留例外、长度比、内容单元保持率、tell 降幅）、结果回读、契约自检 `check_contract`。
- `scripts/rw_result.py`：组装 `result.json`：逐目标 `deliverables`、五组 `fidelity_checklist`、`locked_paragraphs_untouched`、`evidence`（含策略快照与确定性声明）、`status` 推导（`成功/部分完成/无法判断/失败`）、`uncertainties`；`--fallback guarded` 可把失败目标替换为通过核对的规则回退稿（`action=rule_fallback`）。
- `scripts/rewrite.py`：CLI `inspect / plan / draft / assemble / verify / contract / demo`，确定性、无网络、无随机、无时间戳写入主体。

**文档与自检。** `SKILL.md`（YAML frontmatter，中文说明 + 英文关键词）、`references/rules.md`（特征目录、改写指令、保真不变量、论断强度阶梯、保留规则）、`references/contract.md`（字段别名、草稿格式、输出契约、退出码）、`references/workflow.md`（Harbor 环境 `/skills/weekly-skill`、`/input/`、`/app/work`、`/app/output/result.json` 的运行手册与异常处理）。

**测试。** `tests/test_writing_rewrite_skill.py` 共 22 个 unittest 用例，覆盖：JSON 别名、各类坏输入错误码、编号跳号告警、MD/TXT 标记、DOCX 黄色高亮与锁定段落、中英文特征目录、近重复句、各类 `F_*` 保真破坏（数字缺失/新增、引文缺失/新增/挪位、状态升级、限定削减、否定/例外丢失、方向丢失、范围增减、锁定片段改动、空稿）、原样保留例外、guarded 永不破坏保真而 naive 会、组装契约与状态推导、回退与无草稿情形、英文样例全流程、CLI 端到端与错误码、两次运行的字节级确定性。

## 好效果

以下数字全部来自实际运行 `python3 -B /skills/weekly-skill/scripts/rewrite.py demo <outdir>`（自造合成样例，不代表官方评分）：

| 样例 | 方法 | pass | needs_review | fail | 保真失败项 | tell 均值（前→后） | 内容保持率 | 长度比 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SYN-ZH-01（8 段） | identity 原样不动 | 2 | 6 | 0 | 0 | 29.1 → 29.1 | 1.000 | 1.000 |
| SYN-ZH-01 | naive 无条件删套话+近义词替换 | 7 | 0 | 1 | 1 | 29.1 → 1.5 | 0.788 | 0.836 |
| SYN-ZH-01 | guarded 带保护规则稿 | 7 | 1 | 0 | 0 | 29.1 → 3.4 | 0.801 | 0.836 |
| SYN-ZH-01 | curated 按目标撰写并核对 | 8 | 0 | 0 | 0 | 29.1 → 0.0 | 0.717 | 0.799 |
| SYN-ZH-01 | flawed 植入缺陷草稿 | 2 | 0 | 6 | 7 | 29.1 → 0.0 | 0.677 | 0.774 |
| SYN-ZH-01 | flawed + guarded 回退 | 7 | 1 | 0 | 0 | 29.1 → 3.4 | 0.813 | 0.862 |
| SYN-EN-01（3 段） | identity | 0 | 3 | 0 | 0 | 76.0 → 76.0 | 1.000 | 1.000 |
| SYN-EN-01 | naive | 0 | 2 | 1 | 1 | 76.0 → 33.8 | 0.751 | 0.736 |
| SYN-EN-01 | guarded | 0 | 3 | 0 | 0 | 76.0 → 55.4 | 0.853 | 0.883 |
| SYN-EN-01 | curated | 3 | 0 | 0 | 0 | 76.0 → 0.0 | 0.600 | 0.605 |

**读法。**

- curated 中文样例 8/8 通过、`status=成功`，tell 均值 29.1→0.0；英文样例 3/3 通过，tell 76.0→0.0。
- 缺陷草稿的 6 个目标被抓出 7 项保真失败：漏写 `0.45 mg/L`（`F_NUMBER_MISSING`）、把“拟开展”改成“已完成”（`F_STATUS_PLAN_ERASED` + `F_STATUS_UPGRADED`）、把引文挪到句末（`F_CITATION_MOVED`）、删掉“除砾石组外”（`F_NEGATION_DROPPED`）、把“不能据此判断因果关系”改成“可以判断因果关系”（`F_NEGATION_DROPPED`）、删掉“可能”（`F_HEDGE_REDUCED`）。
- naive 在中文样例把“提高到”换成“提升到”而丢失方向词（`F_DIRECTION_DROPPED`），在英文样例删掉首句时丢掉缩写 `EMI`（`F_TERM_MISSING`）；guarded 在两个样例均无保真失败，但对不可直删的角色类断言保留原句并给出复核告警（中文 E07 `W_UNCHANGED_TELLS`），因此 status 为 `部分完成`（7 通过、1 复核、0 失败）。
- `assemble --fallback guarded` 能把缺陷草稿的 6 个失败目标全部替换为通过核对的规则回退稿（`fallback_used=6`、`fail=0`），结果自洽：`status=部分完成`，理由为“保真核对全部通过，但有 1 个目标留有复核项: E07”。
- 测试：`python -m unittest discover -s tests -p test_writing_rewrite_skill.py -v` 共 22 项全部通过（RC 0）；demo 两次运行输出的 `result_zh_curated.json`、`result_en_curated.json`、`result_zh_fallback.json`、`demo_summary.json` 逐字节一致且无 BOM。`demo` 退出码 0 表示“curated 全通过且成功、flawed 至少 1 个失败、回退稿无失败”三项断言全部成立。

**复现命令。**

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback guarded
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

## 已知限制与未决点

1. 自动核对只覆盖可精确比对的表层不变量（数字与单位、引文及锚点、引语、定位、缩写/术语、研究状态、限定、否定与例外、方向、范围、锁定片段）；等义改写是否语义等价、引文是否真实存在、是否引入原文没有的暗示，仍需作者或评审复核，结果中已用 `U_SCOPE`、`U_NOT_CHECKED` 明示。
2. 中文数词（“三座”“百分之十”）和英文拼写数字不在硬保护范围；未列入缩写/引号/`extra_terms` 的领域术语依赖人工通读。
3. `guarded` 规则稿是保守下限；对不可删除的角色类断言（如“扮演着至关重要的角色”“plays a pivotal role”）只做保留与告警，需要模型/作者按 `references/rules.md` 整句重写，当前合成样例的英文 guarded 结果全部停在 `needs_review`。
4. 改写器（`guarded`/`naive`）是基于规则与正则的确定性实现，不生成新的学术表达；最终高质量改写稿由模型或作者按 `plan` 与规则撰写后再用 `verify`/`assemble` 核对。
5. 未与真实官方评测集对照，所有阈值（保留阈值 8.0/18.0、长度比 0.45–1.4、内容保持率 0.5、锚点重合 0.34）来自自造样例上的调参与合理性判断；自造样例，不代表官方评分。
