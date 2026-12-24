# reading-equations 提交说明

- slug: `reading-equations`
- challenge id: `challenge-7c37626c`
- 题目: A Skill for Parsing, Explaining, and Checking Equations in Papers（论文公式解析、解释与核验）
- 说明: 本文件中的全部自测数字均来自实际运行；演示与基线使用自造合成样例，不代表官方评分。

## 好任务

论文里的公式多以出版商 XML 中的 Presentation MathML 存在，直接转成扁平文本会丢失分式、根号、上下标与括号层级；变量定义、单位、适用范围常分散在正文中且未必齐全；数值代入最容易在单位换算、符号、数量级和缺值处出错；推导步骤之间还要能对上公式依赖与出处；还有一类材料根本没有公式表示或可复算数据，模型容易反推公式或拿 0 填未知。本题要求一个能解析、解释并核验公式的独立 Skill，正好覆盖“保结构解析 → 符号与出处 → 有单位复算 → 推导链可回查 → 如实报告缺失”这条链路，适合做成离线、确定性、可回查的工具型技能。

## 好作品

- 结构完整：`SKILL.md`、`references/rules.md`（格式、单位、判定、推导链与结果契约）、`references/mathml.md`（MathML 映射与诊断码）、`references/workflow.md`（含容错恢复、推导步骤、缺公式/缺数据分支与 handoff）、`scripts/`（`eq_core`、`eq_mathml`、`eq_units`、`eq_eval`、`eq_symbols`、`eq_derive`、`eq_claims`、`eq_draft`、`eq_flow`、`equations.py` 共 10 个文件）、`assets/`（`demo-case`、`demo-absent` 合成样例，符号表/核验/推导链模板）、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。
- MathML 解析与稳健性：MathML → 规范 LaTeX、无歧义 `linear`、故意丢失括号层级的 `naive`（仅作基线）与 JSON AST；支持不可见运算符 U+2061/U+2062（函数应用/隐式乘法）、U+2063、U+2064（`+`）、`mathvariant`（正体/粗体/双线/花体/哥特/无衬线/等宽，粗体希腊字母走 `\boldsymbol`）、mrow 包裹的上下标底数、单格 `mtable` 解包与多格矩阵 `E_MATRIX`、`mfrac linethickness=0` 二项式 `E_BINOMIAL`、度数上标 `^{\circ}`（U+00B0 与 U+2218）；嵌套深度上限 80（超限扁平化并记 `E_TOO_DEEP`/`truncated`）；XML 损坏/截断时按 `<math>` 块容错恢复（`tolerant_parse`、`recovered_count`、逐条 `W_XML_RECOVERED`，完全无法恢复才报 `E_XML`），`inspect` 同步给出 `tolerant_math_blocks` 提示。带 `DOCTYPE` 的 XML 与 `&nbsp;`、`&alpha;` 等约 110 个命名实体先经 `sanitize_xml_text` 净化重解析；`source_id` 兼容 `id`/`xml:id`/`source-id` 等属性并跳过章节 `@id`，重复 id 自动改名（`W_DUPLICATE_SOURCE_ID`），无 `<math>` 包裹的公式容器自动补包（`W_NO_MATH_WRAPPER`）；`mmultiscripts` 仅结构还原（`E_MULTISCRIPTS`）。
- 符号、单位与数值核验：符号键（`k_B`、`v_rms`、`π` 等）与符号表一致性检查（定义、单位、范围、`origin`、`locator`），符号表兼容列表与字典两种写法并对含空白符号名给出 `W_SYMBOL_WHITESPACE`；精确 `Fraction` 单位表（新增 `M`、`ppm`、`ppb`、`amu`、`mmHg`、`psi`）与 7 维 SI 量纲，单位后紧跟整数（如 `m2`）报 `E_UNIT_SYNTAX`；`Decimal` 34 位复算、一阶不确定度传播；除 `=` 外支持 `<`、`<=`、`>`、`>=`、`≈`、`!=` 关系核验与 `mode=identity` 两侧恒等核验，`∝` 如实归为 `not_applicable/relation_not_comparable`；判定 `pass`/`fail`（`unit_mismatch`、`sign_mismatch`、`order_of_magnitude`、`value_mismatch`、`boundary_equal`、`relation_violated`、`values_equal_within_tolerance` 等）/`insufficient_evidence`/`not_applicable`/`error`/`computed`；缺值永不以 0 填充。每条 check 记录附便利字段 `check_id`、`passed`、`detail`、`evidence{source_id, equation_label, equation_latex}`，`assemble` 输出 `check_results` 精简列表。
- 推导链：`eq_derive` 从公式构建依赖图（LHS 定义与 AST 符号使用，Kahn 拓扑序、确定性平局规则、环路径、`defines_map`），逐条校验推导步骤（`claim`、`uses_formulas`、`symbols`、`justification`、`locator`、`assumptions`/`approximations`/`boundary_conditions`、`approximate`）并给出 `E_UNKNOWN_FORMULA`、`E_MISSING_CLAIM`、`E_STEP_BAD`、`W_*` 发现与 `consistent`/`warnings`/`errors` 状态；`equations.py derive` 输出 `derivation.json` 与 `derivation_report.json`；`assemble` 自动并入 `analysis.derivation`、依赖证据与变化记录；`uses_formulas` 支持 `source_id`、`label`、去括号标号、大小写变体与 `formula-0001` 序号，步骤符号做 `\alpha`↔`α` 归一；推导步骤的 `E_*`/`W_*` 为提示性检查，写入 `status_reasons`/`uncertainty`/`evidence` 但不把基于公式/符号/数值核验得到的 `success` 降为 `partial`，避免可选推导链拖累主结论。
- 契约与自查：`assemble` 保留题面 `output_contract` 全部字段与顶层 `case_id`，兼容 `formulas`/`variables`/`numeric_checks`/`steps`/`dependencies`/`claims` 等字段别名（`claims`/`explicit_claims`/`reported_claims`/`claim_audit`/`stated_claims`/`claim_table`→`claims_audit`）与 `parsed_equations_latex`/`symbol_dictionary`/`substitution_results`/`change_records` 等归一化模糊匹配（`FUZZY_RULES` 取最长命中 token，新增 `*claims*`→`claims_audit`、`*metric*`→`metrics`、`*condition*`→`conditions`，匹配不到仍为 `null` 并列入缺失），契约也接受逗号/分号/换行分隔的字符串与 `outputContract`/`result_schema`/`result_contract`/`expected_output(s)` 键，单层包裹契约对象递归解字段，整数 `case_id` 转字符串（支持 `metadata` 嵌套）；无论契约如何命名都附带规范顶层键 `equations`/`symbols`/`checks`/`derivation`/`derivation_steps`/`formula_dependencies`/`inspection`/`claims_audit`，每条公式含源 XML 行号 `line` 与 `locator{file, line, source_id, label}`，给出 `contract_check`、`provenance.analysis_digest`（无时间戳、重复运行字节一致）；`check-result` 校验结果契约并警告缺失的顶层记录；`verify` 重抽公式、重算报告、重算并对比 `derivation_report.json` 与 `claims_audit.json`（缺 `formulas.json` 但存在 `claims_audit.json` 时只给 claims-only note，不报错）、对比摘要并识别篡改；`inspect` 对无公式/无数据材料给出 `recommended_status` 与 `forbidden_actions`。
- 一键流程与兜底：`run <input> --work W --out result.json` 串起 inspect → 自动选源抽取（`source-formulas` 优先，失败或 0 条自动尝试 `publisher-source` 等下一个来源，已有 `formulas.json` 复用）→ 运行 `eq_claims` 显式指标/条件核对（有断言时写 `$W/claims_audit.json`）→ 重算已有的符号/核验/推导报告（缺失且已抽到公式时用 `eq_draft` 自动起草符号表/核验/推导步并写回 `$W`，记入 `auto_drafted`）→ assemble → check-result，并写 `run_report.json`（含 `auto_drafted` 列表与 `claims_audited` 摘要）；顶层 try/except 在任何异常时写出保留契约字段的 `status=error` 兜底 result.json 且退出码 0。`contexts` 在输入 XML/文本/表格中定位符号上下文（含 `k_B`↔`k B`、`\kappa`↔`κ`），输出 `file`/`locator`/`snippet` 供填 `locator`；契约别名扩展至 `parsed_formulas`、`variable_explanations`、`consistency_checks`、`verification_checks`、`check_results`、`deduction_steps`、`derivation_chain` 等。
- 显式指标/条件核对（`eq_claims`，v6）：`run` 对全部输入材料运行 `audit_claims`：文本按段落/块切分（`_claim_segments`，保持折行整段与 `artifacts/x#seg-N` 定位）、CSV/TSV 按表头 `name/value/unit` 或单位单元格（`#row-N`）、JSON 递归数值与字符串（`measurements.efficiency` 路径式名称），抄录 `metric`/`condition`/`count`/`table_value`/`json_value`/`stated_number` 最多 60 条，附 `locator`、`quote`、`conditions`（`at 350 K`、`after 4 h` 等，`UNIT_STOP` 防吞词）与 `check.status`（`recorded`/`consistent_across_sources`/`conflict`）；`conflicts` 只在同名（≥3 字符）、同量纲、同条件短语下出现 ≥2 个不同数值且定位不同时报告（不悄悄调和）；有显式断言时写 `$W/claims_audit.json` 并自动把无公式材料的 `status` 定为 `partial`（`checks.status=not_applicable_no_formulas`、`equations=[]`、`symbol_table=[]` 占位），无断言时不写该文件并保持 `insufficient_evidence`；自动 `evidence` 增加 `explicit_<kind>`/`claim_conflict`，`uncertainty` 增加冲突说明，`limitations` 说明未复算，`change_log` 增加 `claims` 步骤；`verify` 重算并比对 `claims_audit.json`，无公式仅 claims 时给 note 而非报错；契约别名 `claims`/`explicit_claims`/`reported_claims`/`claim_audit`/`stated_claims`/`claim_table`→`claims_audit`，模糊规则新增 `*claims*`→`claims_audit`、`*metric*`→`metrics`、`*condition*`→`conditions`，多个 token 命中取最长者（如 `symbol_consistency_checks`→`checks`），单层包裹契约对象递归解字段，`case_id` 支持 `metadata` 嵌套。
- 自动起草（`eq_draft`）：`run` 在已有公式但缺少 `$W/symbols.json`/`checks.json`/`derivation.json` 时自动起草并写回，全部带 `auto_draft: true` 与 `origin_counts`/`skipped`/`counts` 说明：符号表只在命中原句定义（`X is/denotes/represents/...`，含并列/复数 `where m and a are ...`）时标 `stated` 并附 `locator{file, anchor, quote}`，定义分句唯一括号单位写入 `unit` 并记 `unit_origin="definition clause in the materials"`，`X ranges from a to b 单位`/`∈ [a, b]`/不等式写入 `range` 与 `range_locator`，有上下文无定义句标 `inferred`，材料未出现标 `unspecified`，`π` 为 `common_knowledge` 单位 `"1"`，显式 `X = 数值 单位` 只进 `example_value`（数值冲突记 `value_note` 且不参与核验）；核验只收录所需非 π 符号都能从正文/表格/CSV 取到显式数值与单位的可数值化公式，`assignments` 带 `evidence` 定位、`tolerance.rel=1e-6`、不写 `expected`（结果落 `computed`），缺值/缺单位公式进 `skipped`，无可用检查时不写 `checks.json`；推导按公式结构生成 `fNN` 复述步与 `dNN` 依赖步（`eq_derive` 校验 0 错误 0 警告），`fNN` 步另从源公式附近原文句子（`assume`/`neglect`/`approximate`/`valid for` 等）摘录带 `[locator]` 的 `assumptions`/`approximations`/`boundary_conditions`（`#near-<id>-before|after`）。`run_report.auto_drafted`、`change_log` 与 `uncertainty` 明示草稿来源，草稿存在时两次运行结果字节一致。
- 工程约束：Python 3.10+ 标准库、离线、稳定排序、UTF-8 无 BOM、坏输入给出带错误码的可读诊断；全部交付文件经 studio 写入，测试过程不产生 `__pycache__`；提交包共 31 个文件、合计 <2MB，只含白名单文本扩展名，示例 XML 内容以 `.txt` 保存。

## 好效果

以下均为自造合成样例上的实测结果（自造样例，不代表官方评分）：

- 演示样例：4 条公式（分式、根号、上下标、隐式乘法）全部 `eval_ready=true`；13 个符号表项检查为 `consistent`（error 0、warning 0）；4 条正式数值核验全部 `pass`；4 步推导链 `consistent`（0 条 finding、0 依赖环）；`assemble` 状态 `success`、必需字段 0 缺失；`verify` 通过（含推导报告重算比对）。在 `demo-case` 上运行 `run`：仅输入时自动起草 13 条符号（stated 0、inferred 1、common_knowledge 1、unspecified 11；符号检查 0 error / 19 warning）与 4 条推导步（`consistent`，0 error / 0 warning），核验因材料缺少齐全显式数值而未写 `checks.json`（4 条公式均记入 `skipped`），状态 `partial` 且契约只缺 `checks`；补入 `symbols.json`/`checks.json`/`derivation.json` 后重跑即得 `success` 且 `check_ok=true`。
- `run` 分支实测：`demo-absent`（无公式、无逐项可复算数据，含显式指标/条件）输出 `partial`，`claims_audit` 抄录 7 条显式声明（2 metric、3 condition、2 table_value，conflicts 0，`checks.status=not_applicable_no_formulas`），契约必需字段 0 缺失、`status_reasons` 与 `uncertainty` 非空、`formula_source=null`、`verify` 通过并给 claims-only note；自造空断言输入（无数字）仍为 `insufficient_evidence` 且不写 `claims_audit.json`；冲突探针（同条件 91 % 与 88 %）记 1 条 conflict 并写入 `uncertainty`；损坏的 `case.json` 触发兜底，退出码 0、`status=error`、`contract_check` 保留；截断的 `source-formulas` 经容错恢复 2 条公式（`tolerant_parse=true`）。
- 自动起草端到端（自造 3 符号 1 公式样例，正文含定义句 `where F is the net force applied to the body` 与 `m = 2.0 kg, a = 3.0 m/s^2, F = 6.0 N`）：一次 `run` 自动写出 `symbols.json`（stated 1 / inferred 2）、`checks.json`（1 条，`computed`，无 `expected`）与 `derivation.json`（1 条 `f01`），状态 `success`、契约 0 缺失、`check-result` 与 `verify` 通过、两次运行 `canon(result)` 完全相同，CLI stdout 的 `auto_drafted` 列出这三份文件；公式记录含 `line=4` 与 `locator`。
- 对照探针（仅用于基线与测试）：符号翻转判 `fail/sign_mismatch`；单位陷阱（期望 `10 J`、计算 `10 N`）判 `fail/unit_mismatch`；缺赋值判 `insufficient_evidence`、`missing_symbols=["a"]` 且不产生 `computed`；关系核验中严格不等式越界判 `fail/relation_violated`（边界相等 `boundary_equal`）、`!=` 相等时判 `fail`、identity 模式两侧偏差超容差判 `fail/value_mismatch`、`∝` 判 `not_applicable/relation_not_comparable`。
- `bench` 朴素基线 vs 结构化流水线（7 条数值核验 = 4 条正式 + 3 条探针）：结构化命中 7/7，朴素命中 3/7；单位敏感项（2 条单位换算 + 1 条单位陷阱）结构化 3/3，朴素 0/3；符号清单结构化 TP 13 / FP 0 / FN 0（precision 1.0、recall 1.0），朴素正则 TP 10 / FP 1（`sqrt`）/ FN 3（`η`、`λ`、`π`）（precision 0.9091、recall 0.7692）；缺项表检测结构化只标出 `["p"]`，朴素误报 `["p", "sqrt"]`。
- 边界与错误：多格矩阵、二项式 `E_BINOMIAL`、超深嵌套 `E_TOO_DEEP`、重音、极限、多子项括号、文本、多关系式、不支持运算符、畸形节点、非符号下标均保留 LaTeX 并置 `eval_ready=false` 且附诊断码；损坏 XML 容错恢复返回 `tolerant_parse=true` 与 `W_XML_RECOVERED`，完全不可恢复或 `tolerant=False` 时报 `E_XML`；带偏移单位（`°C`、`degF`）、未知单位、单位后紧跟整数（`E_UNIT_SYNTAX`）、分数指数、除零、量纲相加不匹配、缺单位、负不确定度均返回明确错误码；无公式材料按是否存在显式指标/条件归为 `partial`（有 `claims_audit`）或 `insufficient_evidence`（无显式断言）并保留不确定性与 `forbidden_actions`。
- 自动化测试：`repo/tests/test_reading_equations_skill.py` 共 61 个用例，覆盖正常、边界、错误、确定性与 CLI（新增自动起草符号/核验/推导、模糊契约别名与字符串契约、公式行号定位、`run` 自动起草端到端与确定性、DOCTYPE/实体、无 `<math>` 包裹、`source-id`/重复 id、`mmultiscripts`、推导提示性语义、别名宽松匹配、check 便利字段、`run` 正反分支与兜底、`contexts` CLI；v6 新增 claims 核对文本/CSV/JSON/条件/冲突/证据与 verify 篡改、空断言分支、最长模糊匹配与嵌套契约/`metadata` case_id、并列定义/括号单位/范围与推导假设摘录），全部通过（61/61）。

## 演示与复现

```sh
python3 -B /skills/weekly-skill/scripts/equations.py run /input --work /app/work --out /app/output/result.json
python3 -B /skills/weekly-skill/scripts/equations.py contexts /input --formulas /app/work/formulas.json --work /app/work
python3 -B /skills/weekly-skill/scripts/equations.py demo /tmp/reading-equations-demo
python3 -B /skills/weekly-skill/scripts/equations.py bench
python3 -B /skills/weekly-skill/scripts/equations.py derive formulas.json --symbols symbols.json --steps derivation.json --work work
python3 -B -m unittest discover -s tests -p "test_reading_equations_skill.py"
```

## 已知限制

- 不做 PDF 解析或 OCR，仅有 PDF 时只登记并提示人工 handoff。
- 结构型公式（多格矩阵、二项式标记、超深截断、分段、极限/求和、重音、文本、多关系式等）只解释结构，不数值化。
- 单位仅支持整数指数与文中所列单位/前缀，不支持温度偏移直接参与运算。
- 容错 XML 恢复是尽力而为：只恢复能成对闭合的 `<math>` 块，损坏处缺失的字段无法补全，需在 `uncertainty` 说明。
- `run` 的自动选源按文件名与路径打分，若案例 XML 文件名完全不含 `source-formulas`/`formula`/`publisher` 等词，建议先用 `extract` 指定来源生成 `formulas.json` 再 `run`（已存在时 `run` 直接复用）。
- 推导步骤错误仅作提示不降级，`status=success` 时 `status_reasons` 仍可能列出推导步骤问题，需要结合 `analysis.derivation` 与 `uncertainty` 阅读。
- 推导依赖图依据公式 LHS 定义与符号使用关系推断，对同名重定义符号采取保守策略；步骤质量取决于人工填写的证据链。
- `naive` 基线故意保留括号缺失，仅用于对照，不应用于严谨核验。
- 自动起草是启发式提取（定义句正则、显式数值/单位、CSV/TSV 列与公式 AST 结构），`inferred`/`unspecified` 定义与未核验的 `example_value` 只作线索，不保证覆盖原文语义，正式引用前须人工核对或用自有 `$W` 文档覆盖。
- `claims_audit` 是启发式文本/表格/JSON 抄录（最多 60 条），只识别带单位/介词/赋值语境的数值与常见条件短语；冲突只在同名同量纲同条件下报告，不能替代逐项复算。
- 合成样例只覆盖演示场景，实际论文的覆盖率取决于其 MathML 是否使用受支持的结构。
