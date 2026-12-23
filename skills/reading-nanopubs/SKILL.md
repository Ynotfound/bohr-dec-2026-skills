---
name: reading-nanopubs
description: "从论文段落确定性抽取原子化声明、逐字证据偏移与可验证纳米出版物（Nanopublication）；支持自检、基线比较与离线演示。"
---

# reading-nanopubs

把论文材料（case.json 或 workorder.json）转为原子声明、逐字证据索引与可验证的
Nanopublication 记录；本地规则、无网络、仅用 Python 标准库、输出确定。

## 场景
- 阅读论文段落，产出可核查的 claim 与 evidence 偏移。
- 审计逐字引用与数值支撑，对比朴素基线并生成自检报告。

## 输入与输出
- 输入 `case.json`：`case_id`、`paper`、材料（`paragraphs`/`pages`/纯文本文件）、可选
  `output_contract`；不可读材料记录不确定性并跳过。
- `prepare` 输出 `workorder.json`，保留 `preserved` 附加字段。
- 输出 `result.json`：`case_id`、`status`、`claims`、`nanopublications`、
  `evidence_index`、`sources`、`duplicate_groups`、`uncertainties`、`checks`、
  `summary`、`output_contract_fields`、`run`；契约字段全部回填。

## 命令（任意目录可用）
- `inspect <input>`：识别 case/workorder，输出段落数、页码等。
- `prepare <input> -o wo.json`：规范化输入。
- `run <input> -o result.json`：抽取声明并输出结果。
- `verify <input> result.json`：重算审计；返回 0 通过、1 有问题、2 输入错误。
- `compare <input> result.json [-o cmp.json]`：对比朴素基线并打印指标。
- `demo <新目录>`：非空目录报错；写出 result.json、claims.csv、naive.json、
  comparison.json、report.md、verify.json。

## 规则与错误
- 17 个受控关系；推断句标 `indirect`；逐字绑定 `char_start`/`char_end`，禁止改写
  或空证据；主语继承、模糊限定、报告空白、重复与数值冲突均记录检查。
- 错误以 `error:` 输出到 stderr，不泄露 traceback；覆盖缺失文件、非法 JSON、非
  UTF-8 输入。详见 `references/rules.md` 与 `references/contract.md`。
