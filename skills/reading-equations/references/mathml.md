# MathML 解析规则（MathML parsing rules）

本文件说明 `scripts/eq_mathml.py` 如何把出版商 XML 中的 Presentation MathML 转成 LaTeX、linear（无歧义线性式）、naive（故意丢失括号层级的朴素基线）和 JSON AST。

## 输入选择

- 运行时输入以实际文件为准：优先 `artifacts/source-formulas.xml`（实际 MathML 公式节点的派生子集，保留 `mfrac`/`msub`/`msup` 与公式 id），缺失时再用 `artifacts/publisher-source.xml`；XML 内容也可存放在 `.txt` 文件中（如随包合成示例 `artifacts/source-formulas.txt`），`inspect`/`extract` 按内容识别并同样处理。
- 只读取 XML 中真实存在的 `<math>` 节点，不生成、不补写公式；若 `disp-formula`/`formula`/`equation`/`e` 容器内没有 `<math>` 但直接含 MathML 子节点，则把除 `<label>` 外的子节点视为隐式 `<math>` 内容解析并记 `W_NO_MATH_WRAPPER`。
- 实体与 DOCTYPE：整份 XML 解析失败时先用 `sanitize_xml_text` 去掉 `<!DOCTYPE ...>`（含内部子集）与控制字符，并把 `&nbsp;`、`&alpha;`、`&minus;`、`&times;`、`&rarr;` 等约 110 个常见命名实体替换为数字字符引用后重试；仍失败才进入容错恢复。CDATA 与带命名空间前缀的标签（如 `mml:math`）由标准 XML 解析器处理。
- XML 解析失败且实体净化仍无效（截断、标签未闭合等）时 `extract` 默认 `tolerant=True` 进入容错恢复（恢复片段同样先做实体净化）：定位各 `<math ...>` 起始，截到对应结束标签或下一个 `disp-formula`/`formula`/`equation`，去掉末尾不完整标签并按标签栈配平后解析；从公式前文 3000 字符内的容器 `@id` 与 `<label>` 推出 `source_id`/`label`，每条恢复公式加 `W_XML_RECOVERED`；文档级追加 `tolerant_parse` 与 `recovered_count`；一个块都无法恢复才报 `E_XML`。传 `tolerant=False` 可强制严格解析。
- 公式来源 id 判定顺序：最近的祖先 `disp-formula`/`formula`/`equation`/`e` 的 `@id`/`@xml:id`/`@source-id`/`@source_id`/`@original-id`/`@orig-id` → `<math>` 的同类属性 → 最近的非章节祖先的同类属性（跳过 `sec`/`div`/`body`/`article`/`p` 等容器）→ `formula-0001` 之类的顺序编号。label 取最近祖先或 `<math>` 的 `label` 属性与 `<label>` 子元素文本。重复的 `source_id` 自动改名（`<id>-2`、`<id>-3` 等）并给后者加 `W_DUPLICATE_SOURCE_ID`，保证 id 唯一。

## 节点映射

| MathML | LaTeX | linear（无歧义） | naive（仅基线） | eval_ready |
| --- | --- | --- | --- | --- |
| `mfrac` | `\frac{N}{D}`；`linethickness="0"` 转 `\binom{N}{D}` | `((N)/(D))`；二项式为 `binom(N, D)` | `N / D`；二项式为 `N choose D` | 视子式而定；二项式否（`E_BINOMIAL`） |
| `msqrt` | `\sqrt{...}` | `sqrt(...)` | `sqrt x`（作用于最近的单元） | 视子式而定 |
| `mroot` | `\sqrt[i]{x}` | `(x)^(1/(i))` | 同 linear | 视子式而定 |
| `msup` | `b^{e}`（上标为 `°`/`∘` 时写 `^{\circ}`） | `b^(e)` | `b ^ e` | 视子式而定 |
| `msub` | `b_{s}`（基/下标为 `mrow` 包裹的单个 `mi` 时取该 `mi`） | 符号键 `b_s` | 同 linear | 视子式而定 |
| `msubsup` | `b_{s}^{e}` | `b_s^(e)` | `b_s ^ e` | 视子式而定 |
| `mfenced`（单子项） | 分组 | 同子式 | 同子式 | 是；多子项为 `E_FENCED_MULTI` |
| `mover` | `\overset`/重音命令 | 文本近似 | 同 linear | 否：`E_ACCENT_NOT_EVALUABLE` |
| `munder` / `munderover` | `\underset`/`\overset` | 文本近似 | 同 linear | 否：`E_LIMIT_OPERATOR` |
| `mtable` | 多格逐行拼接；1×1 直接取单元格内容 | 同左 | 同左 | 多格否：`E_MATRIX`；1×1 视子式而定 |
| `menclose` | `\boxed`/`\overline` | 文本近似 | 同 linear | 否：`E_ENCLOSE` |
| `mtext` | `\text{...}` | 文本 token | 原样 | 否：`E_TEXT_IN_EXPRESSION` |
| `semantics` | 取第一个子节点 | 同左 | 同左 | 注释节点计入 `annotation_count` 并被跳过 |

`mrow`、`mstyle`、`mpadded`、`maction`、`mphantom` 会被展开；`mi`、`mn`、`mo`、`mtext` 为原子。`mi` 若为已知函数名（`sin`、`cos`、`log`、`exp`、`max` 等）按函数处理。`mo` 支持 `+ - * / ^ = < > ≤ ≥ ≠ ≈ ∝` 及括号；其余运算符产生 `E_UNSUPPORTED_OPERATOR`。

不可见运算符：U+2061（函数应用）与 U+2062（隐式乘）在 LaTeX 中不输出字符（`<mi>sin</mi><mo>&#x2061;</mo><mo>(</mo><mi>x</mi><mo>)</mo>` 得 `\sin ( x )`），在 linear 与 AST 中分别按函数调用、乘法处理；U+2063 为空，U+2064 视为 `+`。`mi` 的 `mathvariant`：`normal` 输出 `\mathrm{...}`（希腊字母保持原符号）；`bold`/`bold-italic`/`double-struck`/`script`/`bold-script`/`fraktur`/`sans-serif`/`monospace` 分别输出 `\mathbf`/`\boldsymbol`/`\mathbb`/`\mathcal`/`\mathfrak`/`\mathsf`/`\mathtt`；加粗希腊字母用 `\boldsymbol`。

## 语法与优先级

- 从低到高：关系符（仅顶层一个）→ 加减 → 乘除与隐式乘法（并置即相乘）→ 一元正负号 → 幂（右结合）→ 原子/函数调用。
- 仅允许一个顶层关系符；出现多个（如 `a = b = c`）产生 `E_MULTI_RELATION`。
- 函数名后无括号时按一元参数解析；有括号时按完整表达式解析。
- 结构合法但含不可解析子式时保留公式的 LaTeX/linear 与诊断，`eval_ready=false`；对该公式做数值核验返回 `not_applicable`。
- 常见诊断码：`E_MALFORMED`（子节点数不对）、`E_SYNTAX`、`E_UNBALANCED`、`E_UNEXPECTED_END`、`E_EMPTY`、`E_UNSUPPORTED_TAG`、`E_NON_SYMBOL_SUBSCRIPT`、`E_UNSUPPORTED_OPERATOR`、`E_TEXT_IN_EXPRESSION`、`E_MULTI_RELATION`、`E_MATRIX`、`E_BINOMIAL`、`E_TOO_DEEP`、`E_MULTISCRIPTS`；容错恢复的公式带 `W_XML_RECOVERED`；无 `<math>` 包裹记 `W_NO_MATH_WRAPPER`；重复 id 记 `W_DUPLICATE_SOURCE_ID`。`mmultiscripts`（多组前后上下标）不做数值化：LaTeX/linear 线性拼接基与脚本，`eval_ready=false` 并标 `E_MULTISCRIPTS`。
- 深度保护：`MAX_DEPTH = 80`，超过时不再递归解析，扁平为文本（`latex` 为转义文本，`linear`/`naive` 为原文，`ast` 为 `{"k": "unsupported", "why": "E_TOO_DEEP"}`），`eval_ready=false`、`truncated=true`，符号仅由迭代遍历 `mi` 收集。

## 符号键

- 主体为单字母或单词且下标简单时写成 `base_sub`：`k_B`、`v_rms`、`x_1`。
- 希腊字母保留原字符：`π`、`η`、`λ`。
- 复杂下标写成 `base_{sub}`。
- 每行公式输出 `symbols`（该式用到的键，排序后）与 `symbol_occurrences`；文件级 `symbols` 映射给出每个键出现的次数与所在 `source_id`。
- `naive` 文本不含括号层级，且把分式/根号的覆盖范围压缩成线性写法，专用于朴素基线对照，不可用于严谨核验。

## 公式记录字段

`index`、`source_id`、`label`、`line`（源 XML 1 起始行号：按 `id` 属性所在行推断，重复 id 按原始行顺序对应，逐行 `<math>` 数匹配时回退到 `<math>` 所在行；无法定位时省略）、`latex`、`linear`、`naive`、`ast`、`symbols`、`symbol_occurrences`、`eval_ready`、`content_math`、`annotation_count`、`depth`、`truncated`、`element_counts`、`diagnostics`、`digest`（对该式来源与 LaTeX/linear/AST 的规范化结果取 sha256，不含时间戳）。文档级字段：`tool`、`version`、`source`、`count`、`equations`、`symbols`、`recovered_count`、`tolerant_parse`、`digest`。
