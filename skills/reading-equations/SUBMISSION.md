# reading-equations 提交说明

- slug: `reading-equations`
- challenge id: `challenge-7c37626c`
- 题目: A Skill for Parsing, Explaining, and Checking Equations in Papers（论文公式解析、解释与核验）
- 说明: 本文件中的全部自测数字均来自实际运行；演示与基线使用自造合成样例，不代表官方评分。

## 好任务

论文里的公式多以出版商 XML 中的 Presentation MathML 存在，直接转成扁平文本会丢失分式、根号、上下标与括号层级；变量定义、单位、适用范围常分散在正文中且未必齐全；数值代入最容易在单位换算、符号、数量级和缺值处出错；推导步骤之间还要能对上公式依赖与出处；还有一类材料根本没有公式表示或可复算数据，模型容易反推公式或拿 0 填未知。本题要求一个能解析、解释并核验公式的独立 Skill，正好覆盖“保结构解析 → 符号与出处 → 有单位复算 → 推导链可回查 → 如实报告缺失”这条链路，适合做成离线、确定性、可回查的工具型技能。

## 好作品

- 结构完整：`SKILL.md`、`references/rules.md`（格式、单位、判定、推导链与结果契约）、`references/mathml.md`（MathML 映射与诊断码）、`references/workflow.md`（含容错恢复、推导步骤、缺公式/缺数据分支与 handoff）、`scripts/`（`eq_core`、`eq_mathml`、`eq_units`、`eq_eval`、`eq_symbols`、`eq_derive`、`eq_flow`、`equations.py` 共 8 个文件）、`assets/`（`demo-case`、`demo-absent` 合成样例，符号表/核验/推导链模板）、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。
- MathML 解析与稳健性：MathML → 规范 LaTeX、无歧义 `linear`、故意丢失括号层级的 `naive`（仅作基线）与 JSON AST；支持不可见运算符 U+2061/U+2062（函数应用/隐式乘法）、U+2063、U+2064（`+`）、`mathvariant`（正体/粗体/双线/花体/哥特/无衬线/等宽，粗体希腊字母走 `\boldsymbol`）、mrow 包裹的上下标底数、单格 `mtable` 解包与多格矩阵 `E_MATRIX`、`mfrac linethickness=0` 二项式 `E_BINOMIAL`、度数上标 `^{\circ}`（U+00B0 与 U+2218）；嵌套深度上限 80（超限扁平化并记 `E_TOO_DEEP`/`truncated`）；XML 损坏/截断时按 `<math>` 块容错恢复（`tolerant_parse`、`recovered_count`、逐条 `W_XML_RECOVERED`，完全无法恢复才报 `E_XML`），`inspect` 同步给出 `tolerant_math_blocks` 提示。
- 符号、单位与数值核验：符号键（`k_B`、`v_rms`、`π` 等）与符号表一致性检查（定义、单位、范围、`origin`、`locator`），符号表兼容列表与字典两种写法并对含空白符号名给出 `W_SYMBOL_WHITESPACE`；精确 `Fraction` 单位表（新增 `M`、`ppm`、`ppb`、`amu`、`mmHg`、`psi`）与 7 维 SI 量纲，单位后紧跟整数（如 `m2`）报 `E_UNIT_SYNTAX`；`Decimal` 34 位复算、一阶不确定度传播；除 `=` 外支持 `<`、`<=`、`>`、`>=`、`≈`、`!=` 关系核验与 `mode=identity` 两侧恒等核验，`∝` 如实归为 `not_applicable/relation_not_comparable`；判定 `pass`/`fail`（`unit_mismatch`、`sign_mismatch`、`order_of_magnitude`、`value_mismatch`、`boundary_equal`、`relation_violated`、`values_equal_within_tolerance` 等）/`insufficient_evidence`/`not_applicable`/`error`/`computed`；缺值永不以 0 填充。
- 推导链：`eq_derive` 从公式构建依赖图（LHS 定义与 AST 符号使用，Kahn 拓扑序、确定性平局规则、环路径、`defines_map`），逐条校验推导步骤（`claim`、`uses_formulas`、`symbols`、`justification`、`locator`、`assumptions`/`approximations`/`boundary_conditions`、`approximate`）并给出 `E_UNKNOWN_FORMULA`、`E_MISSING_CLAIM`、`E_STEP_BAD`、`W_*` 发现与 `consistent`/`warnings`/`errors` 状态；`equations.py derive` 输出 `derivation.json` 与 `derivation_report.json`；`assemble` 自动并入 `analysis.derivation`、依赖证据与变化记录，步骤错误会拉低 `status` 并写入原因。
- 契约与自查：`assemble` 保留题面 `output_contract` 全部字段与顶层 `case_id`，兼容 `formulas`/`variables`/`numeric_checks`/`steps`/`dependencies` 等字段别名，给出 `contract_check`、`provenance.analysis_digest`（无时间戳、重复运行字节一致）；`check-result` 校验结果契约并警告缺失的顶层记录；`verify` 重抽公式、重算报告、重算并对比 `derivation_report.json`、对比摘要并识别篡改；`inspect` 对无公式/无数据材料给出 `recommended_status` 与 `forbidden_actions`。
- 工程约束：Python 3.10+ 标准库、离线、稳定排序、UTF-8 无 BOM、坏输入给出带错误码的可读诊断；全部交付文件经 studio 写入，测试过程不产生 `__pycache__`；提交包只含白名单文本扩展名，示例 XML 内容以 `.txt` 保存。

## 好效果

以下均为自造合成样例上的实测结果（自造样例，不代表官方评分）：

- 演示样例：4 条公式（分式、根号、上下标、隐式乘法）全部 `eval_ready=true`；13 个符号表项检查为 `consistent`（error 0、warning 0）；4 条正式数值核验全部 `pass`；4 步推导链 `consistent`（0 条 finding、0 依赖环）；`assemble` 状态 `success`、必需字段 0 缺失；`verify` 通过（含推导报告重算比对）。
- 对照探针（仅用于基线与测试）：符号翻转判 `fail/sign_mismatch`；单位陷阱（期望 `10 J`、计算 `10 N`）判 `fail/unit_mismatch`；缺赋值判 `insufficient_evidence`、`missing_symbols=["a"]` 且不产生 `computed`；关系核验中严格不等式越界判 `fail/relation_violated`（边界相等 `boundary_equal`）、`!=` 相等时判 `fail`、identity 模式两侧偏差超容差判 `fail/value_mismatch`、`∝` 判 `not_applicable/relation_not_comparable`。
- `bench` 朴素基线 vs 结构化流水线（7 条数值核验 = 4 条正式 + 3 条探针）：结构化命中 7/7，朴素命中 3/7；单位敏感项（2 条单位换算 + 1 条单位陷阱）结构化 3/3，朴素 0/3；符号清单结构化 TP 13 / FP 0 / FN 0（precision 1.0、recall 1.0），朴素正则 TP 10 / FP 1（`sqrt`）/ FN 3（`η`、`λ`、`π`）（precision 0.9091、recall 0.7692）；缺项表检测结构化只标出 `["p"]`，朴素误报 `["p", "sqrt"]`。
- 边界与错误：多格矩阵、二项式 `E_BINOMIAL`、超深嵌套 `E_TOO_DEEP`、重音、极限、多子项括号、文本、多关系式、不支持运算符、畸形节点、非符号下标均保留 LaTeX 并置 `eval_ready=false` 且附诊断码；损坏 XML 容错恢复返回 `tolerant_parse=true` 与 `W_XML_RECOVERED`，完全不可恢复或 `tolerant=False` 时报 `E_XML`；带偏移单位（`°C`、`degF`）、未知单位、单位后紧跟整数（`E_UNIT_SYNTAX`）、分数指数、除零、量纲相加不匹配、缺单位、负不确定度均返回明确错误码；无公式材料归为 `insufficient_evidence` 并保留不确定性与 `forbidden_actions`。
- 自动化测试：`repo/tests/test_reading_equations_skill.py` 共 40 个用例，覆盖正常、边界、错误、确定性与 CLI，全部通过（40/40）。

## 演示与复现

```sh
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
- 推导依赖图依据公式 LHS 定义与符号使用关系推断，对同名重定义符号采取保守策略；步骤质量取决于人工填写的证据链。
- `naive` 基线故意保留括号缺失，仅用于对照，不应用于严谨核验。
- 合成样例只覆盖演示场景，实际论文的覆盖率取决于其 MathML 是否使用受支持的结构。
