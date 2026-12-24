# 工作流程与校验参考（writing-hedging-remove）

## 1. 端到端流程

1. 读取输入：`load_case(CASE)` 解析 `case.json`（或包含 `case.json` 的目录）。兼容字段别名：稿件 `draft/manuscript/original_text/...`，记录 `records/research_notes/study_record/...`，编辑要求 `editorial_requirements/editorial/instructions/...`，输出契约 `output_contract/contract/...`；若存在 `materials/` 子目录或 `case.json` 内 `materials` 列表，会自动读取并按文件名/名称归类为草稿、记录或编辑要求（递归目录、稳定排序；支持中文文件名；列表元素可为文本、对象，或指向 `/input/materials` 等位置文件的路径字符串 / `{path, name}` 对象）；分句时同一段落内折行会先合并为连续文本再切分，标题行/空行/列表/表格行独立处理；嵌套包装（如 `case`/`input`/`payload` 等对象）会合并顶层与包装内字段；无稿件时可用唯一材料文件兜底；编辑要求解析支持 `and/while/but + 指令动词` 与中文 `并/同时` 拆句、`allowed/permitted to edit`/`editable`/`may (only) revise` 范围提示、`preserve ... exactly`/`word for word`/`leave ... alone` 锁定提示，以及无 `only` 的普通修改动词+点名章节授权（排除否定与整篇指向）。记录解析支持列表、带标题 Markdown（标题提示 `negative/limitation/recommendation/fact/note` 及中文对应词）与键值说明。
2. 概览：`inspect CASE` 输出句数、章节、记录条数、锁定/授权权限、动作计数、不确定性与契约，用于确认输入被正确理解。
3. 生成计划：`analyze_case(case)` 逐句判定（优先级：标题→锁定→范围外→受保护句仅去填充→夸大后撤回→绝对断言→防御性套话→堆叠限定→纯填充→单条限定观察→无需改动），再做跨句后处理：夸大句后的独立撤回句（锚点链，含句首 `However, ...` 与连续多句 OC3 撤回句）与相邻重复弱化（`repeated_weakening`）。绝对断言分层判定（强绝对词 / 弱范围短语+主张谓词，且排除 `was measured/completed/received` 等事实性流程描述），`action=review` 的句子文本不变并列入 kept（`keep_review`）。
4. 应用最小编辑：`apply_plan_to_draft(draft, plan)` 按偏移逆序应用 `trim/rewrite/delete`，不改动其他字符；`build_result(case, plan, revised)` 生成最终结果对象。
5. 复核：`status` 为 `partial`/`needs_review` 时，按 `uncertainties` 逐条处理 `action=review` 的句子（多为需要人工收窄的夸大句、记录冲突、受保护句中的绝对断言或堆叠限定）；人工改写后保留 changes 的 `original/revised/reason/evidence` 以便追溯。
6. 校验：`verify CASE RESULT.json --report REPORT.json`；退出码 0 表示 errors 为空，1 表示校验失败，2 表示输入错误。
7. 输出交付：`run CASE --out DIR` 一步完成 3–6，写出 `result.json`、`revised.txt`、`verify.json`、`plan.md`（默认 `/app/output`；`--strict` 时 verify 失败返回 1；若契约 `output_contract.output_path` 为有效路径则额外写出结果副本，stdout 打印 JSON 摘要）。随后按 `SKILL.md` 的「最终交付」把 `result.text` 全文、主要改动与证据、`status` 与 `uncertainties` 交付给用户。

## 2. 结果对象结构

顶层字段：`case_id`、`result`、`evidence`、`status`、`uncertainties`；若输入契约给出模板字段或 `required_fields`（含 `result.text` 点号路径及 `kept`/`edited_text`/`final_text`/`uncertainty` 别名），会合并/填充进结果，无法自动填充的字段置 `null` 并列入 `uncertainties`（状态转 `partial`）。

- `result.text`：修订稿全文；`result.changes[]`：改动条目，含 `id`（C1…）、`sentence`、`section`、`action`（trim/rewrite/delete）、`original`、`revised`（删除时为空串）、`reason`、`evidence`（如 `R5`、`E1`、`RULE-F01`、`A1`）、`rules`（触发的规则编号列表，如 `["F01","V08"]`）。
- `result.kept[]`：所有未改动或锁定/保护/范围外句（含原本无需改动的 `keep_clean`），含 `sentence`（0 起，与 `uncertainties` 中编号一致）、`section`、`action`（keep_locked/keep_out_of_scope/keep_protected/keep_observe/keep_clean/keep_review）、`quote`、`reason`、`tags`、`rules`、`evidence`；结构性标题（`keep_structural`）不计入 kept；非受保护 trim 句只列 changes，受保护句的 trim 同时列 changes 与 `keep_protected` kept，`keep_review` 对应 `action=review` 的待人工复核句（文本不变、写入 `uncertainties`）；changes ∪ kept 覆盖全部非标题句。
- `evidence[]`：证据索引，每条含 `ref`（`R*` 记录、`RULE-*` 规则、`E*` 编辑要求、`A*` 缺位检查）、`source`（research_record/rule/editorial_requirement/absence_check）、`quote`、`used_for`（引用的句子编号）。
- `status`：`complete` 或 `partial`（规则引擎自身产出时，存在任一不确定性即 `partial`，否则 `complete`）。
- `uncertainties[]`：字符串列表，逐条对应需要复核的句子或缺失的章节/字段。

## 3. verify 校验项

- 契约：`case_id` 匹配；`result.text` 非空；`status` 合法；`uncertainties` 为列表；`partial` 状态必须带不确定性；`evidence` 非空；输出契约 `required_fields` 均已出现（`contract_fields`，支持 `result.text` 这类点号路径以及 `revised_text`/`result` 为字符串等常见结果别名形态）。
- 事实与引用：`facts_preserved`（原稿数字集合均保留）、`no_invented_numbers`（新增数字必须出现在研究记录中）、`citations_preserved`、`no_invented_citations`。
- 锁定与范围：`locked_texts_preserved`（逐字文本与引号片段仍在修订稿中）；`locked_section_<key>`（锁定章节正文不变）；`out_of_scope_preserved`（范围外句子原样保留）。
- 科学边界：`protected_statements_preserved`（阴性结果/设计局限/建议等受保护句：未改动时按原句、仅去填充时按修订后句子，在修订稿中有词元包含率 ≥0.7 的对应句）。
- 变更追溯：`changes_present`（文本改动与 changes 条目一致，即 clean 稿不得凭空列改动、有改动不得空列表）；`changes_traceable`（每条改动：`original` 在原文中、`revised` 为新文本子串或删除标记、`reason` 非空、`evidence` 引用均可在 `evidence[]` 中解析）。
- 防御性表达：`residual_hedging_candidates`（对修订稿重新运行分析，不应再出现 trim/rewrite/delete/review 候选；否则 warning）、`hedging_reduced`（原稿存在可执行项时修订后可执行项应减少）。
- 其他：`clean_draft_untouched`（无可执行项时文本应保持不变，否则 warning）、`length_sanity`（修订稿为空报错；原稿 ≥50 词且词数比 <0.4 报错；词数比 <0.65 或 >1.25 记 warning）、`language_preserved`（修订稿语言与原文一致）。

`verify` 兼容常见结果形态：`result` 可为对象或字符串；文本字段别名 `text/revised_text/revised_draft/content`；改动别名 `changes/major_changes/change_log`；单条改动字段别名 `original/before/old/from/quote`、`revised/after/new/to`、`reason/rationale/why`、`evidence/basis/refs/support`。

## 4. 确定性、编码与错误处理

- 全部计算基于正则、集合与稳定排序；JSON 以 `indent=2, sort_keys=True, ensure_ascii=False` 写出，UTF-8 无 BOM、`\n` 换行；相同输入重复运行（`audit`、`run`、`demo`）得到逐字节相同的输出。
- 输入缺失、JSON 非法、缺少稿件或参数错误：stderr 打印 `error: ...` 并以退出码 2 结束；不会写出半成品结果文件。
- 规则无法安全改写时选择 `review` + `uncertainties`，而不是猜测性改写；`verify` 的 warning 需要人工确认后再交付。

## 5. 自测基线

`demo OUTDIR` 会在 `assets/` 中运行 `demo_case.json`（含可删改项与保护项）和 `demo_case_clean.json`（无需改动），分别输出 `plan.json/plan.md/draft_trimmed.txt/result.json/verify.json/naive_draft.txt` 与总览 `demo_report.json`。朴素基线（按宽泛模糊词直接删句 + 去填充）会误删阴性结果与局限句，用于对照说明保护层与 verify 的必要性。所有样例均为自造虚构内容，不代表官方评分。
