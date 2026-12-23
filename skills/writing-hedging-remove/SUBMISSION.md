# writing-hedging-remove

- slug: `writing-hedging-remove`
- challenge id: `challenge-44dab433`
- 题目：科研写作·去除稿件中的冗余防御性表达

## 好任务

- 题目要求对科研稿件做“减法”但不伤科学边界：去掉空泛铺垫、无信息防御性套话、夸大后撤回、堆叠模糊限定与重复弱化，同时保留事实、数字、引用、阴性结果、设计局限、作者建议以及锁定/授权范围。
- 真正的难点在“删得准”与“留得对”同时成立：必须区分单条校准限定（应保留）与防御套话（可删），必须防止把阴性结果或局限句当成模糊表达误删，并且每处改动都要可追溯、可自检。

## 好作品

- 核心设计（一句话）：保护层优先的最小编辑审计引擎——先识别锁定章节/逐字文本/引号片段、授权章节、研究记录匹配与阴性/局限/建议等科学边界，再只对无事实承载的填充片段、防御性套话与夸大后撤回做删减或定向收窄，产出带 `changes/kept/evidence` 的结果并用 `verify` 复核。
- 目录结构：`SKILL.md`；`references/rules.md`、`references/workflow.md`；`scripts/`（`hx_lexicon.py`、`hx_text.py`、`hx_case.py`、`hx_analyze.py`、`hx_cli.py` 与入口 `hedge_scan.py`，仅标准库、离线、确定性、稳定排序、UTF-8 无 BOM）；`assets/demo_case.json`、`assets/demo_case_clean.json`（自造虚构样例）；`agents/openai.yaml`；`SUBMISSION.md`；`GITHUB_URL.txt`；`LICENSE.txt`。
- 契约与健壮性：输出保留 `case_id` 与契约字段（含 `required_fields` 别名补齐与未填字段不确定性说明），兼容常见输入/输出字段别名与 `materials/` 目录；`verify` 提供事实数字、引用、锁定章节、锁定文本、授权范围、受保护陈述、变更可追溯、残余防御表达、长度与语言等 21 项检查；坏输入以 `error: ...` 与退出码 2 报告。
- 自测：`python -B -m unittest discover -s tests -p test_writing_hedging_remove_skill.py`，25 个用例全部通过，覆盖分句与数字/引用抽取、填充删减、`rather than` 保护、防御套话删除及 absence 证据、阴性/局限/建议保护、记录匹配保护、夸大收窄（OC1/OC2）与残留转 `review`、中文稿、锁定章节、引号锁定、授权范围、加载别名与 `materials/`、坏输入错误处理、契约字段、CLI 审计与确定性、`verify` 篡改检测、clean 稿误改警告、朴素基线对照。
- 说明：`assets/` 中样例均为自造虚构内容，仅用于自测，不代表官方评分。

## 好效果

运行 `python -B scripts/hedge_scan.py demo <OUTDIR>` 实测（自造样例，不代表官方评分）：

- `demo-hedge-01`（含可删改项与保护项）：方法稿 `changes=5, kept=5, status=complete, verify_ok=True`，可执行项 `5 → 0`，数字保留 `9/9`，受保护陈述保留 `2/2`，词数比 `0.691`，无 warning；朴素基线（宽泛模糊词直接删句 + 去填充）受保护陈述仅保留 `1/2`、数字 `6/9`、删句 7、`verify_ok=False`（6 项错误）。
- `demo-hedge-clean`（无需改动）：方法稿 `changes=0, verify_ok=True`，原文逐字保留；朴素基线受保护陈述 `1/3`、数字 `0/4`、`verify_errors=5`。
- 确定性：同一输入重复运行 `audit` / `demo`，`plan.json`、`plan.md`、`draft_trimmed.txt`、`result.draft.json`、`demo_report.json` 逐字节一致。

已知限制：规则驱动，跨句指代、反讽或复杂从句撤回可能仅标记 `review` 而不自动改写；中英混合长句的分句与收窄需人工复核；未提供 research_notes 时仅依赖稿件线索保护并在 `uncertainties` 说明；若官方输入字段命名特殊或契约要求额外字段，将依赖别名适配或把未填字段列入 `uncertainties` 交由人工补齐。
