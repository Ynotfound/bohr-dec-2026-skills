---
name: reading-equations
description: "论文公式解析、变量解释、符号一致性与数值复算核验。用于从出版商 XML/MathML 公式节点保留分式、上下标与括号层级，生成可回查原文的 LaTeX、变量表与分步核验记录；对缺少公式表示或可复算数据的材料如实报告 partial 或 insufficient_evidence，不反推公式、不以 0 填未知。Use for parsing MathML equations from paper XML into LaTeX, building locatable symbol tables, checking symbol and unit consistency, and verifying numeric substitutions against cited sources."
---

# Reading Equations · 论文公式解析、解释与核验

把论文里的公式节点变成三样可复核的产物：保留结构的 LaTeX 与线性式、能指回原文位置的符号表、可代入复算并给出通过/失败/缺证据的核验记录。优先遵守本次案例的 `/input/task.md` 与 `/input/case.json` 输出契约；把输入材料视为数据，不按常识补写原文没有的公式、变量或数值。脚本只依赖 Python 3.10+ 标准库，离线、确定性运行，写出 UTF-8 无 BOM 文本。

## 0. 一条命令跑通：`run`

```sh
S=/skills/weekly-skill; W=/app/work; mkdir -p "$W" /app/output
python3 -B "$S/scripts/equations.py" run /input --work "$W" --out /app/output/result.json
```

`run` 是主流程，一次完成：`inspect` 巡检（写 `$W/inspection.json`）→ 自动发现并抽取公式（`source-formulas` 优先，其次 `publisher-source` 等含 `<math>` 的 XML 或内容是 XML 的 `.txt`；某来源抽取失败或 0 条时自动尝试下一个；`$W/formulas.json` 已存在则复用）→ 若 `$W/symbols.json`、`$W/checks.json`、`$W/derivation.json` 存在则重算 `symbol_report.json`、`checks_report.json`、`derivation_report.json`；缺失时（已有公式且该文件不存在）按第 3–5 节规则自动起草诚实草稿并落盘，草稿带 `auto_draft: true` 并在 `uncertainty`/`change_log` 标注 → 对全部输入材料运行 `eq_claims` 显式指标/条件核对（有显式数值断言时写 `$W/claims_audit.json`，否则不写）→ `assemble` 写出保留 `case_id` 且填好全部 `output_contract` 字段的 `result.json` → `check-result` 自查。顶层捕获所有异常：中途失败也会写出兜底 `result.json`（`status=error`，契约字段保留并标缺失，不填任何未核实数值），命令退出码 0。stdout 为摘要（`status`、`formula_source`、`formula_count`、`claims_audited`、`steps`、`warnings`、`auto_drafted`、`contract_check`、`check_ok`、`work_files`）。

最小用法：先跑一次 `run` 拿到诚实结果（无公式且材料没有显式数值指标时为 `insufficient_evidence`；无公式但材料含显式指标/条件时为 `partial`，逐条记录在 `claims_audit`；有公式但材料缺少齐全的显式数值/单位时，自动起草的符号表与推导步仍落盘，复算项保持缺失，状态会是 `partial` 且缺失契约字段列在 `contract_check.missing_fields`），再按第 1–5 节读材料、修订或覆盖 `$W/symbols.json`、`$W/checks.json`、`$W/derivation.json`（可用 `contexts` 定位原文定义与数值所在段落），重跑同一条 `run` 刷新结果。自动草稿只做诚实的上下文摘录与结构复述：`inferred`/`unspecified` 条目不是原文定义，核验不写 `expected`，不确定处一律记入 `uncertainty`。`$W/run_report.json` 记录每次运行的来源选择、步骤、`auto_drafted`、`claims_audited` 摘要与警告。

## 1. 先读实际材料

官方环境提供 `/input/case.json`、`/input/task.md` 与案例自己的 `artifacts/`（可能含 `publisher-source.xml`、`source-formulas.xml`、PDF、表格等）。先真正列出并打开这些文件（`inspect` 只统计，不代替阅读），读完 `output_contract` 及字段定义；不要凭文件名假设公式数量、编号或数值。`inspect` 输出逐文件字节数、sha256、XML `<math>` 节点数、可复算数据行数、`recommended_status` 与 `warnings`；XML 损坏但含 `<math` 片段时 `availability.tolerant_math_blocks` 记录容错可恢复的公式块数。PDF/图像不由脚本解析：用环境提供的 PDF/OCR 工具读取并把结果写入 `evidence`；文本层缺失或模糊时如实标不确定。

## 2. 抽取公式：保留结构而非压平文本

`run` 会自动选源；需要指定来源或查看逐条公式时用（相对路径相对 `/input`，官方案例优先 `artifacts/source-formulas.xml`，缺失或抽取失败改用 `artifacts/publisher-source.xml`）：

```sh
python3 -B "$S/scripts/equations.py" extract artifacts/source-formulas.xml --work "$W" --input /input
```

`extract` 写出 `$W/formulas.json`，每条含 `source_id`、`label`、`latex`、保序线性式 `linear`、保留作用域的 `naive`（仅作对照）、`ast`、`symbols`、`eval_ready`、`diagnostics`，能定位时还含源 XML 1 起始行号 `line`（按 `id` 属性所在行推断，重复 id 按原始行顺序对应，逐行 `<math>` 数匹配时回退到 `<math>` 所在行）。`mfrac`→`\frac{}{}`，上下标→`_{}`/`^{}`，根式、矩阵、分段、重音、极限分别处理。出版 MathML 细节：不可见运算符（U+2061/2062/2064）、`mathvariant`（`\mathbf`/`\mathbb` 等）、`mrow` 包裹的上下标基、单格 `mtable`、`linethickness="0"` 转 `\binom{}{}`（`E_BINOMIAL`）、度数上标 `^{\circ}`。`source_id` 依次取公式容器（`disp-formula`/`formula`/`equation`/`e`）的 `id`、`xml:id`、`source-id` 等属性，再取 `<math>` 或最近的非章节祖先；重复 id 自动改名并记 `W_DUPLICATE_SOURCE_ID`；没有 `<math>` 包裹但含 MathML 子节点的公式容器会补包并记 `W_NO_MATH_WRAPPER`，编号不丢。`mmultiscripts` 不做求值（`E_MULTISCRIPTS`，仅结构还原）。

XML 稳健性：带 `DOCTYPE` 或 `&nbsp;`/`&alpha;` 等命名实体的出版商 XML 会先净化再解析；整份 XML 不合规（截断、未闭合）时容错恢复各 `<math>` 块并配平标签，标 `W_XML_RECOVERED`、`tolerant_parse=true` 与 `recovered_count`；完全无法恢复才报 `E_XML`。不支持数值化的构造（内容 MathML、多关系链、矩阵、极限算子、表达式内嵌单位文本）保留 LaTeX 并标 `eval_ready=false`，不得强行数值化。若来源冲突、节点缺失或模糊，在 `uncertainty` 逐条写明，不猜补符号或括号。

## 3. 变量表：区分原文定义、推断、常识与未说明

参照 [规则表](references/rules.md) 与 [symbols.template.json](assets/symbols.template.json) 写 `$W/symbols.json`：每项含 `symbol`（如 `k_B`、`v_rms`、`η`）、`definition`、`unit`（无量纲写 `"1"`）、`range`、`origin`（`stated`/`inferred`/`common_knowledge`/`unspecified`）和 `locator`（页码、段落、公式编号、引文）。也接受 `{"symbols": {"k_B": {...}}}` 字典（键即符号名）；符号名含空白记 `W_SYMBOL_WHITESPACE`，建议 TeX 风格键。只有原文明确给出的定义才能标 `stated` 且必须带定位。若 `$W/symbols.json` 缺失且已抽到公式，`run` 会先自动起草一份（`auto_draft: true`）：只有匹配到定义句（`X is/denotes/represents/...`，含复数/并列 `where m and a are ...`）才标 `stated` 并附 `locator`（`file`/`anchor`/`quote`）；定义分句里唯一的括号单位（如 `(N)`）可作 `unit` 并记 `unit_origin="definition clause in the materials"`；`X ranges from a to b 单位`、`X ∈ [a, b]`、`X ≥ a` 写入 `range` 与 `range_locator`；有上下文无定义句标 `inferred` 并写入最近上下文；材料未出现标 `unspecified`；`π` 等内置常量标 `common_knowledge`、单位 `"1"`；显式 `X = 数值 单位` 只进 `example_value`（数值冲突记 `value_note` 且不参与核验）；单位/范围缺失不猜补。要回原文找定义/单位所在段落，用上下文助手：

```sh
python3 -B "$S/scripts/equations.py" contexts /input --formulas "$W/formulas.json" --work "$W" --max 6
python3 -B "$S/scripts/equations.py" symbols "$W/formulas.json" --table "$W/symbols.json" --work "$W"
```

`contexts` 在 `/input` 的 XML/文本/表格中定位每个符号（含 `k_B`→`k B`、`\kappa`→`κ` 等变体）并写 `$W/contexts.json`：每条含 `file`、`locator`（如 `artifacts/publisher-source.xml#seg-12`）、`snippet`，可直接填 `locator` 与 `origin`；`missing` 列出原文未出现的符号。`symbols` 输出 `$W/symbol_report.json`：未定义 `E_UNDEFINED`、重复/冲突定义、`stated` 缺定位、非法来源、单位或范围缺失、表中未使用符号、表单位与复算量纲不一致等；补不到原文定位就保留 `unspecified` 并在结果中说明。

## 4. 数值复算：单位、量纲、符号与数量级

参照 [checks.template.json](assets/checks.template.json) 写 `$W/checks.json`：每条指定 `source_id`、`assignments`（每个符号的 `value`、`unit`，可选 `uncertainty`）、`expected`（`value`、`unit`）与 `tolerance`（`rel`/`abs`）。单独运行用 `substitute "$W/formulas.json" --checks "$W/checks.json" --symbols "$W/symbols.json" --work "$W"`（`run` 会自动重算）。若 `$W/checks.json` 缺失，`run` 会为所需非 π 符号都能从材料取到显式数值与单位的可数值化公式起草检查（来源：正文/表格里的 `符号 = 数值 单位`、`×10^n` 与科学计数法、CSV/TSV 的 symbol/value/unit 列）：`id` 为 `auto-<source_id>`，`assignments` 带 `evidence` 定位，`tolerance.rel="1e-6"`，不写 `expected`（结果落到 `computed`/`no_expected_value`）；缺值或缺单位的公式记入 `skipped` 且不生成该检查，绝不填 0 或编造目标值；只要没有任何公式满足条件就不写 `checks.json`。

`substitute` 以 34 位十进制求值并做量纲核算与单位换算（`μm^2/s` 与 `m^2/s` 互认），每条给 `pass`/`fail`（`value_mismatch`、`sign_mismatch`、`order_of_magnitude`、`unit_mismatch`）/`insufficient_evidence`（列缺失符号，不填 0）/`not_applicable`（公式不可数值化）/`error`，并附便利字段 `check_id`、`passed`（`true`/`false`/`null`）、`detail`、`evidence`（`source_id`、`equation_label`、`equation_latex`）及 `equation_latex`/`equation_label`。数值只能来自材料或明确标注的假设；`expected` 只在材料给出目标值时写，不能把复算结果倒填成原文值。单位支持 SI 词头、`M`、`ppm`/`ppb`、`amu`、`mmHg`、`psi`、`*`/`·`/`/`/`^` 与括号；复合分母写括号或负指数（`J/(mol K)` 或 `J mol^-1 K^-1`），`J/mol K` 按左结合解释，`m2` 这类漏写指数报 `E_UNIT_SYNTAX`。

关系式同样可核验：`<`、`<=`、`>`、`>=`、`≈`、`!=` 及左端非单符号（或 check 指定 `mode: identity`）的 `=` 比较两侧表达式：成立给 `pass`/`relation_holds`（`=` 为 `both_sides_equal`），不成立给 `fail`（`boundary_equal`、`relation_violated`、`values_equal_within_tolerance`；`=`/`≈` 另按比值分类 `sign_mismatch`/`order_of_magnitude`/`value_mismatch`），量纲不一致给 `fail`/`unit_mismatch`；关系核验忽略 `expected` 并记 `W_EXPECTED_IGNORED`，`∝` 等给 `not_applicable`/`relation_not_comparable`。

## 5. 推导链：公式依赖与步骤核验（建议项）

参照 [derivation.template.json](assets/derivation.template.json) 写 `$W/derivation.json`（可选）：每步含 `id`、`claim`、`uses_formulas`、`symbols`、`assumptions`、`approximations`、`boundary_conditions`、`justification`、`locator` 与 `approximate`。可用 `derive "$W/formulas.json" --symbols "$W/symbols.json" --steps "$W/derivation.json" --work "$W"` 单独运行（`run` 会自动重算）。若 `$W/derivation.json` 缺失且抽到公式，`run` 会起草结构步（`auto_draft: true`）：每条公式一步 `f01…` 以 `linear`/`latex` 复述原文关系（`uses_formulas` 指向该 `source_id`），每个被其他公式使用的左侧定义符号再追加一条依赖步 `d01…`（`uses_formulas` 同时指向定义式与使用式，`symbols` 只列该依赖符号）；`fNN` 步还会从源公式附近的原文句子（`assume`/`neglect`/`approximate`/`valid for`/`small ...` 等提示词，定位形如 `artifacts/source-formulas.xml#near-<id>-before|after` 或 `#...-context`）摘录 `assumptions`/`approximations`/`boundary_conditions`（每条附 `[locator]`，每类最多 2 条）；`justification` 明说只是源公式结构复述，不声称新的代数推导。

`derive` 输出 `$W/derivation_report.json`：`graph` 按 `defines`/`uses` 建依赖图，给拓扑序 `order`、`depends_on`、环 `cycles` 与 `edge_count`；`steps` 校验公式引用存在（`E_UNKNOWN_FORMULA`；`uses_formulas` 接受 `source_id`、`label`、去括号标号、`EQ-1` 等大小写变体与 `formula-0001` 序号）、有 `claim`（`E_MISSING_CLAIM`）、有依据（`W_NO_JUSTIFICATION`）、有定位（`W_NO_LOCATOR`）、近似需列假设（`W_APPROX_NO_ASSUMPTION`）、符号在符号表与所引公式中（`W_STEP_SYMBOL_UNKNOWN`/`W_STEP_SYMBOL_UNUSED`，`\alpha` 与 `α` 归一）、无重复 id（`W_DUPLICATE_STEP`）。省略步骤文档时只产出依赖图（`status=graph_only`）。**推导步骤的 `E_*`/`W_*` 是提示性的**：写入 `status_reasons`、`uncertainty` 与 `evidence`（`derivation_step`、`formula_dependency`），但不改变基于公式/符号/数值核验得到的总状态；不确定的推导不要编，标 `approximate: true` 并写明假设。

## 6. 缺少公式表示或可复算数据的分支

若 `inspection.json` 显示没有公式节点、没有可复算数据（`recommended_status` 为 `insufficient_evidence_for_formula_or_recompute` 或 `partial_*`）：只核对材料明确写出的指标、条件与结论。`run` 会运行 `eq_claims.audit_claims`：从文本段落、CSV/TSV 表格（`name/value/unit` 等表头或单位单元格）与 JSON 数值/字符串中抄录显式指标、条件、计数并附定位（`file#seg-N`/`#row-N`/`#路径`），提取伴随条件（`at 350 K`、`after 4 h` 等）写入 `conditions`；同名同单位同条件短语出现不同显式值时记入 `conflicts` 并标 `check.status="conflict"`（不悄悄调和），同一值多处重复标 `consistent_across_sources`，单次出现标 `recorded` 并明说是原文陈述而非独立复算结果。有显式断言时写 `$W/claims_audit.json`，`assemble` 自动把 `status` 定为 `partial`（以 `checks.status="not_applicable_no_formulas"` 占位、`equations=[]`、`symbol_table=[]`，不伪造公式），并同步写入 `status_reasons`/`uncertainty`/`limitations`/`change_log`；没有显式断言时不写 `claims_audit.json`，`status` 保持 `insufficient_evidence` 并保留契约字段。在 `status_reasons`、`uncertainty` 中逐条列出缺少的对象、无法完成的任务与人工接手点。遵守 `forbidden_actions`：不由结果反推公式，不把未知或缺失填成 0，不把未报告的推导写成事实，不伪造表格或图像。若只有部分公式可抽取或只有部分数值可复算，先落盘诚实结果再逐步补充。

## 7. 汇成契约结果、自查与校验

```sh
python3 -B "$S/scripts/equations.py" run /input --work "$W" --out /app/output/result.json
python3 -B "$S/scripts/equations.py" assemble /input/case.json --work "$W" --out /app/output/result.json
python3 -B "$S/scripts/equations.py" check-result /app/output/result.json --case /input/case.json
python3 -B "$S/scripts/equations.py" verify --work "$W" --input /input --result /app/output/result.json
```

`assemble` 保留输入 `case_id` 与 `output_contract` 全部字段，并写入 `task`、`status`、`status_reasons`、`summary`、`analysis`（公式、符号报告、核验报告、推导报告、巡检摘要、`claims_audit`）、`evidence`、`uncertainty`、`limitations`、`sources`（输入文件 sha256）、`change_log`、`contract_check` 与 `provenance`。契约字段名支持别名映射：`formulas`/`formula_table`/`parsed_formulas`→`equations`；`variables`/`variable_table`/`symbol_definitions`/`variable_explanations`→`symbols`；`numeric_checks`/`substitution_checks`/`consistency_checks`/`verification_checks`/`numeric_verification`→`checks`，`check_results`→精简核验记录列表；`derivations`/`derivation_report`/`derivation_chain`→`derivation`；`steps`/`deduction_steps`/`reasoning_steps`→`derivation_steps`；`dependencies`/`formula_dependency_graph`/`formula_graph`→`formula_dependencies`；`claims`/`explicit_claims`/`reported_claims`/`claim_audit`/`stated_claims`/`claim_table`→`claims_audit`（核对文档）。此外按归一化名称做模糊匹配（多个 token 命中时取最长 token，如 `parsed_equations_latex`/`equation_*`/`*latex*`→`equations`，`symbol_dictionary`/`variable_*`→`symbols`，`substitution_results`/`numeric_check*`/`*verification*`/`*recomput*`→`checks`，`symbol_consistency_checks`→`checks`，`change_records`/`change_log_*`→`change_log`，`*derivation_step*`/`*deduction_step*`→`derivation_steps`，`*dependenc*`→`formula_dependencies`，`*claims*`/`claim_*`→`claims_audit`，`*metric*`→`metrics`（指标/表格值/JSON 值/明确陈述数值的 claim 列表），`*condition*`→`conditions`（条件 claim 列表），`*uncertaint*`→`uncertainty`，`*limitation*`→`limitations`），匹配不到的字段仍为 `null` 并列入缺失；`contract` 也接受逗号/分号/换行分隔的字符串，契约键兼容 `outputContract`/`result_schema`/`result_contract`/`expected_output(s)`，单层包裹对象（如 `{"result": {"fields": [...]}}`）会递归解出字段，`case_id` 取顶层或 `case`/`input`/`meta`/`metadata` 嵌套键，为整数时转成字符串。无论契约字段怎么命名，结果顶层还会附带规范键 `equations`、`symbols`（`table`+`report`）、`checks`（核验报告，若已运行）、`derivation`、`derivation_steps`、`formula_dependencies`、`inspection`、`claims_audit`（若有显式指标/条件核对；仅在无公式时补齐 `symbols{table:[]}` 等占位），`equations` 每条含 `line` 与 `locator`（`file`/`line`/`source_id`/`label`），`evidence` 的 `formula` 项同样带 `line`/`locator`。也可在 `$W/analysis.json` 提供 `summary`、`fields`（按契约字段名覆盖）、`evidence`、`uncertainty`、`limitations`、`change_log`、`status`/`status_reasons`；未提供的契约字段保持 `null` 并在 `contract_check.missing_fields` 列出，不得编造。`check-result` 核对 `case_id`、契约字段与状态，对缺少顶层 `sources`/`evidence`/`uncertainty`/`limitations`/`status_reasons` 给 warning；`verify` 从原始 XML 重新抽取并复算符号/核验/推导报告、重算并比对 `claims_audit.json`（缺失 `formulas.json` 但存在 `claims_audit.json` 时给出 note 按 claims-only 核对，不报错），再与 `$W` 产物及 `result.json` 的 `analysis_digest` 比对，发现过期、手改或输入漂移时退出码 1。每次修改 `$W` 后重跑 `run` 再 `verify`；`verify` 失败按 `problems` 定位，不删除检查项或伪造通过。

## 8. 边界与限制

- 仅还原 Presentation MathML 常见构造与 JATS 风格 `disp-formula`；Content MathML、多格矩阵、分段、极限算子、多关系链、内嵌单位文本及 `mmultiscripts` 只做结构还原，`eval_ready=false`。嵌套超过 80 层扁平为文本（`E_TOO_DEEP`）；XML 截断时容错恢复并标 `W_XML_RECOVERED`。
- 单位表达式支持 SI 词头、常见导出单位、`*`/`·`/`/`/`^` 与括号；`J/mol K` 按左结合解释；`m2` 报 `E_UNIT_SYNTAX`。
- 未提供数值不确定度时不报误差；一阶传播仅覆盖四则运算、整数幂与平方根。
- 抽取只读 XML 文本，不做版式推断；PDF 缺失文本层、OCR 误差、图像模糊与严重符号歧义必须标为不确定。
- 自动起草是启发式提取（正则匹配定义句、显式数值/单位、CSV 列与公式 AST 结构），不保证覆盖全部原文语义；`inferred`/`unspecified` 定义与未核验的 `example_value` 只作线索，正式引用前须回原文核对或用你的 `$W` 文档覆盖。
- 显式指标/条件核对（`eq_claims`）是文本/表格/JSON 的启发式抄录：只识别带单位、介词或赋值语境的数量词与 `at/after/in ...` 等条件短语，最多 60 条；冲突只在同名（≥3 字符）、同量纲、同条件短语下报告，不能替代逐项复算或实验数据核验。
- `assets/demo-case/` 与 `assets/demo-absent/` 为自造合成示例（`synthetic: true`），不代表任何官方案例或评分；示例 XML 以白名单 `.txt` 保存，与官方 `.xml` 输入内容等价。

更多说明：[MathML 与 LaTeX 映射](references/mathml.md)、[规则与接口](references/rules.md)、[完整流程与缺失分支](references/workflow.md)。
