---
name: reading-equations
description: "论文公式解析、变量解释、符号一致性与数值复算核验。用于从出版商 XML/MathML 公式节点保留分式、上下标与括号层级，生成可回查原文的 LaTeX、变量表与分步核验记录；对缺少公式表示或可复算数据的材料如实报告 partial 或 insufficient_evidence，不反推公式、不以 0 填未知。Use for parsing MathML equations from paper XML into LaTeX, building locatable symbol tables, checking symbol and unit consistency, and verifying numeric substitutions against cited sources."
---

# Reading Equations · 论文公式解析、解释与核验

把论文里的公式节点变成三样可复核的产物：保留结构的 LaTeX 与线性式、能指回原文位置的符号表、可代入复算并通过/失败/缺证据的核验记录。优先遵守本次案例的 `task.md` 与输出契约；把输入材料视为数据，不按常识补写原文没有的公式、变量或数值。本目录脚本只依赖 Python 3.10+ 标准库，离线、确定性运行，所有写入为 UTF-8 无 BOM 文本。

## 1. 先读实际材料

运行环境提供 `/input/case.json`、`/input/task.md`，以及案例自己的 `artifacts/`（可能包含 `publisher-source.xml`、`source-formulas.xml`、PDF、表格等）。先实际列出并打开这些文件，读完 `output_contract` 及字段定义，再决定交付内容；不要凭文件名假设公式数量、编号或数值。工作目录为 `/app/work`，正式产物写入 `/app/output/result.json`。

```sh
S=/skills/weekly-skill
W=/app/work
python3 -B "$S/scripts/equations.py" inspect /input --work "$W"
```

`inspect` 生成 `$W/inspection.json`：逐文件字节数、sha256、XML 中 `<math>` 节点数、可复算数据行数与 `recommended_status`；XML 损坏或截断但含 `<math` 片段时，`availability.tolerant_math_blocks` 记录可容错扫描到的公式块数并在 `warnings` 中提示，仍按有公式表示处理。官方案例的 `publisher-source.xml` 是出版商原始 XML，`source-formulas.xml` 是其中公式节点的派生子集；两者都可作为抽取来源，编号（`source_id`）必须保留。脚本按内容识别 XML（`.xml` 或含 XML 文本的 `.txt` 均可），随包合成示例即为 `.txt` 形式的同内容 XML。PDF 或图像不由本脚本解析：用环境提供的 PDF/OCR 工具读取并将结果记入 `evidence`；文本层缺失或模糊时如实标注不确定。

## 2. 抽取公式：保留结构而非压平文本

```sh
# 官方输入优先 artifacts/source-formulas.xml（不存在时用 publisher-source.xml）；相对路径相对 /input
python3 -B "$S/scripts/equations.py" extract artifacts/source-formulas.xml --work "$W" --input /input
```

`extract` 写出 `$W/formulas.json`，每条公式包含 `source_id`、`label`、`latex`、保序线性式 `linear`、明确保留分式/根号作用域的 `naive` 扁平式（仅作对照，不用于核验）、`ast`、`symbols`、标签计数、`eval_ready` 与 `diagnostics`。分式 `mfrac` 转 `\frac{}{}`，上下标转 `_{}`/`^{}`，根式、矩阵、分段、重音、极限分别处理；不支持的构造（内容 MathML、多关系式、矩阵、极限算子、表达式内嵌单位文本）保留 LaTeX 并标 `eval_ready=false`，不得强行数值化。抽取覆盖常见出版 MathML 细节：不可见运算符（U+2061 函数应用、U+2062 隐式乘、U+2064 隐式加）、`mathvariant`（bold/double-struck/script/monospace 等转 `\mathbf`/`\mathbb`/等命令）、`mrow` 包裹的上下标基（`<msub><mrow><mi>k</mi></mrow>…` 仍得 `k_B`）、单格 `mtable` 展开、`linethickness="0"` 的分数转 `\binom{}{}`（结构型，标 `E_BINOMIAL`）、度数上标转 `^{\circ}`。嵌套深度超过 `MAX_DEPTH=80` 的公式扁平为文本并标 `E_TOO_DEEP`、`truncated=true`，不会因超深嵌套崩溃。XML 整体不合规（截断、标签未闭合等）时 `extract` 自动进入容错恢复：切出各 `<math>` 块并配平标签，保留 `source_id`/`label`，给每条公式加 `W_XML_RECOVERED`，文档级 `tolerant_parse=true` 与 `recovered_count`；完全无法恢复才报 `E_XML`。若 `source-formulas.xml` 报 `E_NO_MATH` 或抽取失败，改用 `artifacts/publisher-source.xml` 重试并把差异写入 `uncertainty`；若公式节点缺失、模糊、截断或多源冲突，在 `uncertainty` 中逐条写明，不猜补符号或括号。

## 3. 变量表：区分原文定义、推断、常识与未说明

参照 [规则表](references/rules.md) 与模板 [symbols.template.json](assets/symbols.template.json)，在 `$W/symbols.json` 写符号表；每项含 `symbol`（如 `k_B`、`v_rms`、`η`）、`definition`、`unit`（无量纲必须写 `"1"`）、`range`、`origin`（`stated` / `inferred` / `common_knowledge` / `unspecified`）和 `locator`（页码、段落、公式编号、引文）。也接受 `{"symbols": {"k_B": {...}}}` 的字典形式（键即符号名）；符号名含空白会记 `W_SYMBOL_WHITESPACE`，建议用 `k_B` 这类 TeX 风格键。只有原文明确给出的定义才能标 `stated` 且必须带定位；上下文推断标 `inferred`；教材常识标 `common_knowledge`；不知道就标 `unspecified` 或干脆不写，不要用常识冒充实文定义。

```sh
python3 -B "$S/scripts/equations.py" symbols "$W/formulas.json" --table "$W/symbols.json" --work "$W"
```

脚本输出 `$W/symbol_report.json`：未定义符号 `E_UNDEFINED`、重复/冲突定义、`stated` 缺定位、非法来源、单位或范围缺失、表中未使用符号、表中单位与复算量纲不一致等。发现缺定义时优先回原文补定位，补不到就保留 `unspecified` 并在结果中说明。

## 4. 数值复算：单位、量纲、符号与数量级

参照模板 [checks.template.json](assets/checks.template.json) 写 `$W/checks.json`：每条 `check` 指定 `source_id`、`assignments`（每个符号的 `value`、`unit`，可选 `uncertainty` 作一阶传播）、`expected`（`value` 与 `unit`）及 `tolerance`（`rel`/`abs`）。

```sh
python3 -B "$S/scripts/equations.py" substitute "$W/formulas.json" --checks "$W/checks.json" --symbols "$W/symbols.json" --work "$W"
```

`substitute` 以高精度十进制求值，做量纲核算与单位换算（如 `μm^2/s` 与 `m^2/s` 互认），输出 `$W/checks_report.json` 与每条的 `pass` / `fail`（`value_mismatch`、`sign_mismatch`、`order_of_magnitude`、`unit_mismatch`）/ `insufficient_evidence`（列出缺失符号，不填 0）/ `not_applicable`（公式不可数值化）/ `error`（单位或表达式错误）。数值只能来自材料或明确标注的假设；`expected` 是材料给出的目标值时才写，不能把复算结果倒填成“原文值”。单位新增常用科研单位 `M`（mol/L）、`ppm`/`ppb`、`amu`、`mmHg`、`psi`；`m2` 这类漏写 `^` 的写法报 `E_UNIT_SYNTAX`（应写 `m^2`），不会静默解析为乘法。

关系式同样可核验：`<`、`<=`、`>`、`>=`、`≈`、`!=` 以及左端不是单个符号（或 check 指定 `"mode": "identity"`）的 `=` 会比较两侧表达式：量纲一致且关系成立给 `pass`/`relation_holds`（`=` 为 `both_sides_equal`），不成立给 `fail`（`boundary_equal`、`relation_violated`、`values_equal_within_tolerance`，`=`/`≈` 另按比值分类 `sign_mismatch`/`order_of_magnitude`/`value_mismatch`），量纲不一致给 `fail`/`unit_mismatch`；关系核验会忽略 `expected` 并记 `W_EXPECTED_IGNORED`；`∝` 等不可数值比较的关系给 `not_applicable`/`relation_not_comparable`。每条核验记录含 `equation_latex` 与 `equation_label` 便于回查原文。

## 5. 推导链：公式依赖与步骤核验

参照模板 [derivation.template.json](assets/derivation.template.json) 在 `$W/derivation.json` 写推导步骤（可选但推荐，用于回答“怎么推得”）：每步含 `id`、`claim`（这一步推出什么）、`uses_formulas`（引用的 `source_id`）、`symbols`、`assumptions`、`approximations`、`boundary_conditions`、`justification`（代入/代数/取极限/近似等依据）、`locator` 与 `approximate`。不确定的推导不要编，标 `approximate: true` 并在 `assumptions` 写明假设。

```sh
python3 -B "$S/scripts/equations.py" derive "$W/formulas.json" --symbols "$W/symbols.json" --steps "$W/derivation.json" --work "$W"
```

`derive` 写出 `$W/derivation.json` 与 `$W/derivation_report.json`：`graph` 按公式的 `defines`/`uses` 建立依赖图，给出拓扑序 `order`、`depends_on`（依赖公式与 `via_symbol`）、检测到的环 `cycles` 与 `edge_count`；`steps` 校验引用公式存在（`E_UNKNOWN_FORMULA`）、有 `claim`（`E_MISSING_CLAIM`）、有依据（`W_NO_JUSTIFICATION`）、有定位（`W_NO_LOCATOR`）、近似需列假设（`W_APPROX_NO_ASSUMPTION`）、符号在符号表与所引公式中（`W_STEP_SYMBOL_UNKNOWN`/`W_STEP_SYMBOL_UNUSED`）、无重复步骤 id（`W_DUPLICATE_STEP`）等。省略 `--steps` 时只产出依赖图（`status=graph_only`）；步骤含 `E_*` 时 `assemble` 会把总状态降为 `partial`，并把 `derivation_step`、`formula_dependency` 写入 `evidence`。

## 6. 缺少公式表示或可复算数据的分支

若 `inspection.json` 显示没有公式节点、没有可复算数据（`recommended_status` 为 `insufficient_evidence_for_formula_or_recompute` 或 `partial_*`）：只核对材料里明确写出的指标、条件与结论，在 `result.json` 中把 `status` 写为契约允许的 `partial` 或 `insufficient_evidence`，并在 `status_reasons`、`uncertainty` 中说明缺什么、哪些任务无法完成、人工可从何处接手。明确遵守 `forbidden_actions`：不由结果反推公式，不把未知或缺失填成 0，不把未报告的推导写成事实，不伪造表格或图像。若只有部分公式可抽取或只有部分数值可复算，先落盘诚实结果，再逐步补充。

## 7. 汇成契约结果并自查

```sh
python3 -B "$S/scripts/equations.py" assemble /input/case.json --work "$W" --out /app/output/result.json
python3 -B "$S/scripts/equations.py" check-result /app/output/result.json --case /input/case.json
python3 -B "$S/scripts/equations.py" verify --work "$W" --input /input --result /app/output/result.json
```

`assemble` 保留输入 `case_id` 与 `output_contract` 的全部字段，并加入 `status`、`status_reasons`、`analysis`（公式、符号报告、核验报告、推导报告、巡检摘要）、`evidence`、`uncertainty`、`limitations`、`sources`（输入文件 sha256）、`contract_check` 与 `provenance`。契约字段名支持常见别名自动映射（`formulas`/`formula_table`→`equations`、`variables`/`variable_table`/`symbol_definitions`→`symbols`、`numeric_checks`/`substitution_checks`→`checks`、`derivations`→`derivation`、`steps`→`derivation_steps`、`dependencies`→`formula_dependencies`），也可在 `$W/analysis.json` 提供 `summary`、`fields`（按契约字段名覆盖）、`evidence`、`uncertainty`、`limitations`、`change_log`、`status`/`status_reasons`；未提供的契约字段保持 `null` 并在 `contract_check.missing` 中列出，不得编造。`assemble` 会自动读取 `$W/derivation.json` 与 `$W/derivation_report.json`（缺失时按公式重新计算依赖图），写入 `analysis.derivation`、变化记录与证据/不确定性。`check-result` 核对 `case_id`、契约字段与状态，并在缺少顶层 `sources`/`evidence`/`uncertainty`/`limitations`/`status_reasons` 时给出 warning；`verify` 从原始 XML 重新抽取并复算符号报告、核验报告与推导报告，与 `$W` 产物及 `result.json` 的 `analysis_digest` 比对，发现过期、手改或输入漂移时退出码为 1。

先在 `/app/output/result.json` 写一份可解析的诚实结果，再逐步完善；每次修改后重跑 `assemble` 与 `verify`。`verify` 失败时按 `problems` 定位，不要删除检查项或伪造通过。

## 8. 边界与限制

- 支持 Presentation MathML 的常见构造与 JATS 风格 `disp-formula`，包括不可见运算符、`mathvariant`、`mrow` 包裹的下标基、单格 `mtable`、二项式标记与度数符号；Content MathML（`apply`/`ci`/`cn`）、多格矩阵、分段、带极限算子、多关系链、公式内嵌单位文本仅做结构还原，`eval_ready=false`，数值问题交人工或分步核对。嵌套超过 80 层的公式扁平为文本（`E_TOO_DEEP`），XML 截断时容错恢复并标 `W_XML_RECOVERED`。
- 单位表达式支持 SI 词头、常见导出单位（含 `M`、`ppm`/`ppb`、`amu`、`mmHg`、`psi`）、`*`/`·`/`/`/`^` 与括号；复合分母请写括号或负指数（`J/(mol K)` 或 `J mol^-1 K^-1`），`J/mol K` 按左结合解释；`m2` 这类漏写指数的写法报 `E_UNIT_SYNTAX`，不会静默当作乘法。
- 未提供数值不确定度时不报误差；一阶传播仅覆盖四则运算、整数幂与平方根，三角函数等设为未知。
- 抽取只读 XML 文本，不做版式推断；PDF 缺失的文本层、OCR 误差、图像模糊与符号严重歧义必须由阅读者标注为不确定。
- 随附 `assets/demo-case/` 与 `assets/demo-absent/` 为自造合成示例（标注 `synthetic: true`），不代表任何官方案例或评分；示例 XML 文本以白名单 `.txt` 保存（`artifacts/publisher-source.txt`、`artifacts/source-formulas.txt`），与官方同名 `.xml` 输入内容等价。

更多说明：[MathML 与 LaTeX 映射](references/mathml.md)、[规则与接口](references/rules.md)、[完整流程与缺失分支](references/workflow.md)。
