# reading-equations 提交说明

- slug: `reading-equations`
- challenge id: `challenge-7c37626c`
- 题目: A Skill for Parsing, Explaining, and Checking Equations in Papers（论文公式解析、解释与核验）
- 说明: 本文件中的全部自测数字均来自实际运行；演示与基线使用自造合成样例，不代表官方评分。

## 好任务

论文里的公式多以出版商 XML 中的 Presentation MathML 存在，直接转成扁平文本会丢失分式、根号、上下标与括号层级；变量定义、单位、适用范围常分散在正文中且未必齐全；数值代入最容易在单位换算、符号、数量级和缺值处出错；还有一类材料根本没有公式表示或可复算数据，模型容易反推公式或拿 0 填未知。本题要求一个能解析、解释并核验公式的独立 Skill，正好覆盖"保结构解析 → 符号与出处 → 有单位复算 → 如实报告缺失"这条链路，适合做成离线、确定性、可回查的工具型技能。

## 好作品

- 结构完整：`SKILL.md`、`references/rules.md`（格式、单位、判定与结果契约）、`references/mathml.md`（MathML 映射与诊断码）、`references/workflow.md`（含缺公式/缺数据分支与 handoff）、`scripts/`（`eq_core`、`eq_mathml`、`eq_units`、`eq_eval`、`eq_symbols`、`eq_flow`、`equations.py` 共 7 个文件）、`assets/`（`demo-case`、`demo-absent` 合成样例与符号表/核验模板）、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。
- 可执行算法核心：MathML → 规范 LaTeX、无歧义 `linear`、故意丢失括号层级的 `naive`（仅作基线）与 JSON AST；符号键（`k_B`、`v_rms`、`π` 等）与符号表一致性检查（定义、单位、范围、`origin`、`locator`）；精确 `Fraction` 单位表与 7 维 SI 量纲；`Decimal` 34 位复算、一阶不确定度传播；判定 `pass`/`fail`（`unit_mismatch`、`sign_mismatch`、`order_of_magnitude`、`value_mismatch`）/`insufficient_evidence`/`not_applicable`/`error`/`computed`；缺值永不以 0 填充。
- 契约与自查：`assemble` 保留题面 `output_contract` 全部字段与顶层 `case_id`，给出 `contract_check`、`provenance.analysis_digest`（无时间戳、重复运行字节一致）；`check-result` 校验结果契约；`verify` 重抽公式、重算报告、对比摘要并识别篡改；`inspect` 对无公式/无数据材料给出 `recommended_status` 与 `forbidden_actions`。
- 工程约束：Python 3.10+ 标准库、离线、稳定排序、UTF-8 无 BOM、坏输入给出带错误码的可读诊断；全部交付文件经 studio 写入，测试过程不产生 `__pycache__`；提交包只含白名单文本扩展名，示例 XML 内容以 `.txt` 保存。

## 好效果

以下均为自造合成样例上的实测结果（自造样例，不代表官方评分）：

- 演示样例：4 条公式（分式、根号、上下标、隐式乘法）全部 `eval_ready=true`；13 个符号表项检查为 `consistent`（error 0、warning 0）；4 条正式数值核验全部 `pass`；`assemble` 状态 `success`、必需字段 0 缺失；`verify` 通过。
- 对照探针（仅用于基线与测试）：符号翻转判 `fail/sign_mismatch`；单位陷阱（期望 `10 J`、计算 `10 N`）判 `fail/unit_mismatch`；缺赋值判 `insufficient_evidence`、`missing_symbols=["a"]` 且不产生 `computed`。
- `bench` 朴素基线 vs 结构化流水线（7 条数值核验 = 4 条正式 + 3 条探针）：结构化命中 7/7，朴素命中 3/7；单位敏感项（2 条单位换算 + 1 条单位陷阱）结构化 3/3，朴素 0/3；符号清单结构化 TP 13 / FP 0 / FN 0（precision 1.0、recall 1.0），朴素正则 TP 10 / FP 1（`sqrt`）/ FN 3（`η`、`λ`、`π`）（precision 0.9091、recall 0.7692）；缺项表检测结构化只标出 `["p"]`，朴素误报 `["p", "sqrt"]`。
- 边界与错误：矩阵、重音、极限、多子项括号、文本、多关系式、不支持运算符、畸形节点、非符号下标均保留 LaTeX 并置 `eval_ready=false` 且附诊断码；带偏移单位（`°C`、`degF`）、未知单位、分数指数、除零、量纲相加不匹配、缺单位、负不确定度均返回明确错误码；无公式材料归为 `insufficient_evidence` 并保留不确定性与 `forbidden_actions`。
- 自动化测试：`repo/tests/test_reading_equations_skill.py` 共 25 个用例，覆盖正常、边界、错误、确定性与 CLI，全部通过（25/25）。

## 演示与复现

```sh
python3 -B /skills/weekly-skill/scripts/equations.py demo /tmp/reading-equations-demo
python3 -B /skills/weekly-skill/scripts/equations.py bench
python3 -B -m unittest discover -s tests -p "test_reading_equations_skill.py"
```

## 已知限制

- 不做 PDF 解析或 OCR，仅有 PDF 时只登记并提示人工 handoff。
- 结构型公式（矩阵、分段、极限/求和、重音、文本、多关系式等）只解释结构，不数值化。
- 单位仅支持整数指数与文中列出的单位/前缀，不支持温度偏移直接参与运算。
- `naive` 基线故意保留括号缺失，仅用于对照，不应用于严谨核验。
- 合成样例只覆盖演示场景，实际论文的覆盖率取决于其 MathML 是否使用受支持的结构。
