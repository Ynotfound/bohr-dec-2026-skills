# MathML 解析规则（MathML parsing rules）

本文件说明 `scripts/eq_mathml.py` 如何把出版商 XML 中的 Presentation MathML 转成 LaTeX、linear（无歧义线性式）、naive（故意丢失括号层级的朴素基线）和 JSON AST。

## 输入选择

- 运行时输入以实际文件为准：优先 `artifacts/source-formulas.xml`（实际 MathML 公式节点的派生子集，保留 `mfrac`/`msub`/`msup` 与公式 id），缺失时再用 `artifacts/publisher-source.xml`；XML 内容也可存放在 `.txt` 文件中（如随包合成示例 `artifacts/source-formulas.txt`），`inspect`/`extract` 按内容识别并同样处理。
- 只读取 XML 中真实存在的 `<math>` 节点，不生成、不补写公式。
- 公式来源 id 判定顺序：最近的祖先 `disp-formula`/`formula`/`equation`/`e` 的 `@id` → `<math>` 的 `@id` → 最近的带 `@id` 祖先 → `formula-0001` 之类的顺序编号。label 取最近祖先的 `<label>` 子元素文本。

## 节点映射

| MathML | LaTeX | linear（无歧义） | naive（仅基线） | eval_ready |
| --- | --- | --- | --- | --- |
| `mfrac` | `\frac{N}{D}` | `((N)/(D))` | `N / D`（丢括号） | 视子式而定 |
| `msqrt` | `\sqrt{...}` | `sqrt(...)` | `sqrt x`（作用于最近的单元） | 视子式而定 |
| `mroot` | `\sqrt[i]{x}` | `(x)^(1/(i))` | 同 linear | 视子式而定 |
| `msup` | `b^{e}` | `b^(e)` | `b ^ e` | 视子式而定 |
| `msub` | `b_{s}` | 符号键 `b_s` | 同 linear | 视子式而定 |
| `msubsup` | `b_{s}^{e}` | `b_s^(e)` | `b_s ^ e` | 视子式而定 |
| `mfenced`（单子项） | 分组 | 同子式 | 同子式 | 是；多子项为 `E_FENCED_MULTI` |
| `mover` | `\overset`/重音命令 | 文本近似 | 同 linear | 否：`E_ACCENT_NOT_EVALUABLE` |
| `munder` / `munderover` | `\underset`/`\overset` | 文本近似 | 同 linear | 否：`E_LIMIT_OPERATOR` |
| `mtable` | 逐行拼接 | 文本近似 | 同 linear | 否：`E_MATRIX` |
| `menclose` | `\boxed`/`\overline` | 文本近似 | 同 linear | 否：`E_ENCLOSE` |
| `mtext` | `\text{...}` | 文本 token | 原样 | 否：`E_TEXT_IN_EXPRESSION` |
| `semantics` | 取第一个子节点 | 同左 | 同左 | 注释节点计入 `annotation_count` 并被跳过 |

`mrow`、`mstyle`、`mpadded`、`maction`、`mphantom` 会被展开；`mi`、`mn`、`mo`、`mtext` 为原子。`mi` 若为已知函数名（`sin`、`cos`、`log`、`exp`、`max` 等）按函数处理。`mo` 支持 `+ - * / ^ = < > ≤ ≥ ≠ ≈ ∝` 及括号；其余运算符产生 `E_UNSUPPORTED_OPERATOR`。

## 语法与优先级

- 从低到高：关系符（仅顶层一个）→ 加减 → 乘除与隐式乘法（并置即相乘）→ 一元正负号 → 幂（右结合）→ 原子/函数调用。
- 仅允许一个顶层关系符；出现多个（如 `a = b = c`）产生 `E_MULTI_RELATION`。
- 函数名后无括号时按一元参数解析；有括号时按完整表达式解析。
- 结构合法但含不可解析子式时保留公式的 LaTeX/linear 与诊断，`eval_ready=false`；对该公式做数值核验返回 `not_applicable`。
- 常见诊断码：`E_MALFORMED`（子节点数不对）、`E_SYNTAX`、`E_UNBALANCED`、`E_UNEXPECTED_END`、`E_EMPTY`、`E_UNSUPPORTED_TAG`、`E_NON_SYMBOL_SUBSCRIPT`、`E_UNSUPPORTED_OPERATOR`、`E_TEXT_IN_EXPRESSION`、`E_MULTI_RELATION`。

## 符号键

- 主体为单字母或单词且下标简单时写成 `base_sub`：`k_B`、`v_rms`、`x_1`。
- 希腊字母保留原字符：`π`、`η`、`λ`。
- 复杂下标写成 `base_{sub}`。
- 每行公式输出 `symbols`（该式用到的键，排序后）与 `symbol_occurrences`；文件级 `symbols` 映射给出每个键出现的次数与所在 `source_id`。
- `naive` 文本不含括号层级，且把分式/根号的覆盖范围压缩成线性写法，专用于朴素基线对照，不可用于严谨核验。

## 公式记录字段

`index`、`source_id`、`label`、`latex`、`linear`、`naive`、`ast`、`symbols`、`symbol_occurrences`、`eval_ready`、`content_math`、`annotation_count`、`element_counts`、`diagnostics`、`digest`（对该式来源与 LaTeX/linear/AST 的规范化结果取 sha256，不含时间戳）。
