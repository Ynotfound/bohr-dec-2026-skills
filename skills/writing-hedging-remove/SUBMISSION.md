# writing-hedging-remove

- slug: `writing-hedging-remove`
- challenge id: `challenge-44dab433`
- 题目：科研写作·去除稿件中的冗余防御性表达

## 好任务

- 题目要求对科研稿件做“减法”但不伤科学边界：去掉空泛铺垫、无信息防御性套话、夸大后撤回、堆叠模糊限定与重复弱化，同时保留事实、数字、引用、阴性结果、设计局限、作者建议以及锁定/授权范围。
- 真正的难点在“删得准”与“留得对”同时成立：必须区分单条校准限定（应保留）与防御套话（可删），必须防止把阴性结果或局限句当成模糊表达误删，并且每处改动都要可追溯、可自检，最终交付物还要同时满足“修订全文 + JSON + 证据”的契约。

## 好作品

- 核心设计（一句话）：保护层优先的最小编辑审计引擎——先识别锁定章节/逐字文本/引号片段、授权章节、研究记录匹配与阴性/局限/建议等科学边界，再只对无事实承载的填充片段、防御性套话与夸大后撤回做删减或定向收窄，产出带 `changes/kept/evidence` 的结果并用 `verify` 复核。
- 目录结构：`SKILL.md`；`references/rules.md`、`references/workflow.md`；`scripts/`（`hx_lexicon.py`、`hx_text.py`、`hx_case.py`、`hx_analyze.py`、`hx_cli.py` 与入口 `hedge_scan.py`，仅标准库、离线、确定性、稳定排序、UTF-8 无 BOM）；`assets/demo_case.json`、`assets/demo_case_clean.json`（自造虚构样例）；`agents/openai.yaml`；`SUBMISSION.md`；`GITHUB_URL.txt`；`LICENSE.txt`。
- 一键交付与最终回复规范：新增 `run CASE --out DIR`（默认 `/app/output`）一条命令完成 分析→最小编辑→verify→写出 `result.json`/`revised.txt`/`verify.json`/`plan.md` 并在 stdout 打印 JSON 摘要（`status`、`changes`、`verify_ok`、`uncertainties`、`next_step` 等），`--strict` 可让 verify 失败时返回 1；`SKILL.md` 新增「最终交付（必须遵守）」：最终回答须逐字粘贴 `result.text` 全文，再列主要改动（原文→修订、理由、`R*/E*/A*/RULE-*` 证据）与 `status`/`uncertainties`；JSON 交付须含 `case_id`、`result.text`、`evidence`、`status`、`uncertainties`；干净稿须明确说明保持原文不变；支持 `output_contract.output_path` 写出副本与 `required_fields` 点号路径（如 `result.text`）；`SKILL.md` 增补「最终回复模板」（DW01 全文+改动+status/uncertainties；DW02 JSON；脚本不可用时的诚实手工回退）。
- 规则与保护增强：TRIM 规则 F01–F26 / C01–C13 + 从句级 V30（新增 `It is worth emphasizing/pointing out that ...`、`It is important to remember that ...`、`It should be remembered that ...`、`It is widely known that ...`、`As mentioned above,`、冗余双限定 `may potentially`/`could possibly`→`may`/`could`（F25/F26 支持反向引用展开）、`值得关注的是`、`必须指出的是`、`, these results should be interpreted with caution` 从句裁剪）；防御套话 V01–V28（新增 `may be attributable to unmeasured confounding`、`Additional studies with larger samples are required.`、`results may be affected by residual confounding` 等）；SOFT_HEDGE 增加 `potentially`，堆叠判定按去除冗余双限定后的文本计算；**绝对断言分层判定**（强绝对词直接触发；`for all X`/`in all X`/`all X` 弱范围短语仅在含主张谓词 CLAIM_PRED 或与撤回同句时收窄，纯事实句如 `Weight was measured in all participants at baseline.` 保持原样）；夸大写回（OC1/OC2）在收窄后原数字与引用全部保留时可改写（不再一律因含数字转 review），撤回从句须同时含否定与语义提示 `RETRACT_CLAUSE_HINT`，支持句首 `Although/While ...,` 撤回从句；OC3 撤回尾句支持跨段落与连续多句锚点链（含数字/引用/记录时转 `review`）；`action=review` 句同时以 `keep_review` 列入 `kept`；受保护句含绝对断言时只提示不确定性而不改写；LIMITATION/RECOMMEND/NEGATIVE 覆盖更全（新增 `not significantly different`、`no (significant) difference/effect/...`、`did not show/...`、`single academic medical center`、`no randomization`、`not blinded`、`self-selected` 等），并修正 `confounding` 裸词误保护导致的规则冲突。
- 编辑要求与输入解析：支持 `outside/except the Discussion`、`Revise the Discussion only`、`as-is/as written/intact`、中文「除讨论部分外」与项目符号条目；新增按句号/分号/逗号切分混合指令（`Revise only the Discussion, keep all other sections unchanged.`、`Revise the Discussion only. Keep all other sections unchanged.`、`只修改讨论部分，其余章节保持不变。` 均只授权 Discussion，不误锁全文），「其余/其他章节保持不变」记入 `lock_rest`（仅当未授权任何章节时整稿锁定），冒号后未加引号但逐字出现在稿件中的原文（≥15 字符）按逐字文本锁定 `colon_tail`，章节别名支持反向匹配（中文要求名命中英文章节）；章节名跨语言别名（Discussion↔讨论、Methods↔方法/方法学、Funding↔基金等）；锁定/范围类编辑要求生成 `E*` 证据并写入 `kept[].evidence`；材料支持中文文件名线索、递归扫描、`case.json` 内 `materials` 列表、无稿件字段时唯一材料兜底；记录支持带标题 Markdown 的 `negative/limitation/recommendation/fact/note` 分类。
- 稳健性与边界修正（v1.3）：同一段落内折行的稿件先合并再分句（标题/空行/列表/表格行独立断开，偏移精确对应原文）；F16/F24 句中前置逗号改为保留单个空格并自动重排句首大写（`The data, as shown previously, were ...` → `The data were ...`）；`materials` 列表支持指向材料文件的路径字符串或 `{path, name}` 对象（相对 `case.json` 解析）；范围限定新增 `Changes/Edits are limited/restricted to the X`、中文 `仅对X进行修改` 与 `X以外的内容保持不变`；`completely/entirely/totally/fully` 等副词不再单独触发绝对断言，弱范围短语后接 `was measured/completed/received` 等事实性流程描述时不改写（`All participants completed the 12-week follow-up...`、`In all patients, weight was measured...` 保持原样），真正的弱范围主张仍按 OC2 收窄；`verify` 的 `length_sanity` 对短稿放宽为 warning（原稿 ≥50 词且词数比 <0.4 才报错），避免短讨论删减后误报；契约自动别名新增 `kept`/`edited_text`/`final_text`/`uncertainty`，`run` stdout 仅摘要、文档明确要求读取 `result.json`/`revised.txt` 取全文。
- 契约与健壮性：输出保留 `case_id` 与契约字段（含 `required_fields` 点号路径与别名形态兼容，未填字段列入 `uncertainties`），兼容常见输入/输出字段别名与 `materials/`；`result.kept[]` 覆盖全部未改动句并在每条 changes 中给出 `rules`，证据索引含 `R*`/`E*`/`A*`/`RULE-*`；`verify` 提供 23 类检查（事实数字、引用、锁定章节/文本、授权范围、受保护陈述、变更可追溯、残余防御表达、长度与语言等，含按锁定章节动态生成的 `locked_section_<key>`）；坏输入以 `error: ...` 与退出码 2 报告。
- 自测：`python -B -m unittest discover -s tests -p test_writing_hedging_remove_skill.py`，58 个用例全部通过，覆盖分句与数字/引用抽取、填充删减、`rather than` 保护、防御套话删除及 absence 证据、阴性/局限/建议保护、记录匹配保护、夸大收窄（OC1/OC2）与残留转 `review`、中文稿、锁定章节、引号锁定、授权范围、加载别名与 `materials/`、坏输入错误处理、契约字段、CLI 审计与确定性、`verify` 篡改检测、clean 稿误改警告、朴素基线对照、V17–V25 规则、句首撤回句 OC3（删除/含事实转 review）、编辑要求 outside/except 与中文范围、跨语言章节别名与 `E*` 证据、记录标题分类、中文材料文件名与唯一材料兜底、clean 稿无记录时证据兜底、点号契约字段与 `output_path`、受保护句绝对断言提示、`run` 命令输出与确定性、verify 别名形态兼容、kept 完整划分与 changes.rules，本轮新增的：含数字夸大句保留数字改写（OC1）、弱范围纯事实句（`in all participants`/`from every participant`）不被误改、弱范围+主张谓词改写（OC2）、`may potentially` 堆叠修剪为单限定且不转 review、F22/F24 填充删减、新增阴性/局限保护（`not significantly different`、`single academic medical center`）、跨段落连续 OC3 撤回尾句、逗号与中文「其余章节保持不变」编辑要求、冒号后未加引号逐字锁定、review 句以 `keep_review` 列入 kept、V26/V27 删除及 verify 通过；以及 v1.3 新增的多行折行段落分句与编辑、F24/F16 句中逗号间距、弱范围事实性流程句不被改写、`fully/entirely/completely` 副词事实句不触发绝对断言、`materials` 路径条目加载、`limited/restricted to`/`仅对X进行修改`/`X以外...保持不变` 范围解析、契约 `kept`/`edited_text`/`uncertainty` 别名、弱范围主张仍可改写。
- 说明：`assets/` 中样例均为自造虚构内容，仅用于自测（自造样例，不代表官方评分）。

## 好效果

运行 `python -B scripts/hedge_scan.py demo <OUTDIR>` 实测（自造样例，不代表官方评分）：

- `demo-hedge-01`（含可删改项与保护项）：方法稿 `changes=5, kept=5, status=complete, verify_ok=True`，可执行项 `5 → 0`，数字保留 `9/9`，受保护陈述保留 `2/2`，词数比 `0.691`，无 warning；朴素基线（宽泛模糊词直接删句 + 去填充）受保护陈述仅保留 `1/2`、数字 `6/9`、删句 7、`verify_ok=False`（6 项错误）。
- `demo-hedge-clean`（无需改动）：方法稿 `changes=0, kept=3, status=complete, verify_ok=True`，原文逐字保留；朴素基线受保护陈述 `1/3`、数字 `0/4`、`verify_errors=4`。
- 一键交付：`run assets/demo_case.json --out <DIR>` 输出 `result.json`/`revised.txt`/`verify.json`/`plan.md`，摘要 `status=complete, changes=5, kept=5, verify_ok=True`；`run assets/demo_case_clean.json` 输出 `changes=0, status=complete, verify_ok=True`；对同一输入运行两次，4 个输出文件逐字节一致。
- 确定性：同一输入重复运行 `audit` / `run` / `demo`，`plan.json`、`plan.md`、`draft_trimmed.txt`、`result.draft.json`、`demo_report.json` 逐字节一致。

已知限制：规则驱动，跨句指代、反讽或复杂从句撤回可能仅标记 `review` 而不自动改写；中英混合长句的分句与收窄需人工复核；未提供 research_notes 时仅依赖稿件线索保护并在 `uncertainties` 说明；若官方输入字段命名特殊或契约要求额外字段，将依赖别名适配或把未填字段列入 `uncertainties` 交由人工补齐。
