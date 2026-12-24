# plugin-personal 规则说明

## 1. 表格读取

- 文本类表（CSV/TSV/分号分隔）按 UTF-8（可带 BOM）解码，换行统一为 `\n`；分隔符在 `,`、`\t`、`;` 中按首行引号外出现次数最多者选取，平手时优先逗号。带引号单元格可含分隔符与换行，`row_line` 记录该数据行结束的物理行号，`row_start_line` 记录起始物理行号。
- Markdown 管道表：首个非空行以 `|` 开头即按管道表解析；分隔行（`| --- | :---: |`）跳过；`\|` 还原为 `|`。`row_line` 即该数据行所在物理行号。
- JSON 表：`{"columns": [...], "rows": [[...] 或 [{...}]}`、`{"header": [...], "data": [...]}` 或 `[ {...}, {...} ]`；无物理行号，`row_line` 为 `null`，出处用 `rows[index]` 字段定位。
- 表头不足时以 `colN` 补齐；空数据行的表（仅表头）视为不可读源表。
- 列定位顺序：表头精确匹配 → 忽略大小写与多余空白匹配 → 1–2 个 ASCII 字母按列字母（`A`=1）→ `#3`/`3` 按 1 起始序号。行定位：`row` 为 1 起始数据行号；`row_key` 要求恰好匹配一行（0 行或多行均报错）。

## 2. 数值与不确定度解析

- 主模式：`数值 [e/E指数] [ ± 不确定度 ] [单位]`；另支持 `尾数 ×10^n 单位`。
- 数值记号允许千分位逗号、Unicode 负号 `−`/短横 `–`、前导 `.5`。
- 结果用 `Decimal` 精确表示，输出为去尾零的普通十进制串（`value_decimal`，如 `1.20` → `1.2`），同时保留原数值记号（`value_text`）。不经过二进制浮点，不做四舍五入。
- 无法解析为空、非数字文本（`n.d.`、范围 `10–20`、`<0.1`、带脚注符号等）时：条目 `status=unparsed`，记 `non_numeric_cell`，数值字段为 `null`。

## 3. 单位规范化

- 做法：压缩写法（转小写、去空白/中点点/`^`、上标转普通字符、`μ`→`µ`、`−`→`-`）后查别名表，映射到唯一规范符号。
- 例子：`mAh g-1`、`mA h g^-1`、`mAh/g` → `mAh/g`；`℃`/`degC` → `°C`；`um`/`μm` → `µm`；`mA cm-2` → `mA/cm²`；`mg cm-2` → `mg/cm²`；`M`（精确大写）→ `mol/L`；`h/hr/hours` → `h`。
- 未收录写法原样保留为规范形，`unit_known=false`，不猜测其量纲。
- 表头单位：表头末尾括号/方括号内为已知单位时作为列单位（`header_unit`）。单元格无单位 → 采用表头单位（`unit_from=header`）；单元格自带单位 → 以单元格为准（`unit_from=cell`），若与表头单位规范后不一致，记 `cell_header_unit_mismatch`、条目 `status=unit_mismatch_cell_header`；两处都没有 → `unit_from=none`、`unit_canonical=null`。
- 一致性：按 `quantity`（默认取去掉单位括号的表头）分组；组内规范单位不唯一 → `unit_conflict`，组内条目 `unit_conflict=true`，不自动换算。
- 注意：表头括号内为已知单位（含单字母 `(C)`/`(K)`/`(V)` 等）时会被当作列单位；若括号内容其实是样品标签（如 `Sample (A)`），请改写列名或让单元格自带单位以避免误判。

## 4. 出处字段（provenance）

`source_id`、`file`（相对路径）、`sha256`（源文件完整字节哈希）、`format`、`row`（1 起始数据行）、`row_line` / `row_start_line`、`column`（列字母）、`column_index`（1 起始）、`header`（原表表头文本）。

## 5. 独立复核（verify）

对每个条目：定位源文件（`--source-dir` 优先；否则依次尝试 ledger 目录 / `source_root`、ledger 目录自身、ledger 目录的上一级）→ 计算文件 sha256 与记录比较（`hash_match`）→ 重新解析源表并按行列取单元格 → 比较原文（`raw_match`）→ 重新解析数值与规范单位（`value_match`，`unparsed` 条目要求双方都无法解析）。

| 状态 | 含义 |
| --- | --- |
| `ok` | 哈希、原文、数值/单位三项全部一致 |
| `source_modified_cell_ok` | 文件哈希变了，但被引用的单元格原文与解析结果未变 |
| `raw_mismatch` | 该单元格原文与记录不同（被改动） |
| `value_mismatch` | 原文一致但记录的数值/单位与重新解析不一致（台账被改或解析规则变更） |
| `cell_missing` | 行列越界或列无法解析 |
| `source_missing` / `source_unreadable` | 源文件找不到 / 无法解析 |

`verified=true` 当且仅当条目数 > 0 且所有条目均为 `ok`。

## 6. 稿件引用核对（checktext / draft）

- 引用标记：`[@条目ID]`，ID 由字母开头，可含字母、数字、`_`、`-`。
- 取值规则：在同一行中，引用标记之前 90 个字符内、紧邻标记（结尾距标记 ≤3 个字符）的最后一个“数值 [± 不确定度] 单位”记号；若紧邻处只有“数值 [± 不确定度]”而没有单位记号，也按数值记号处理（随后判 `unit_missing` 或数值不符）。
- 判定顺序：未知 ID（`unknown_entry`）→ 无取值记号（`missing_value_token`）→ 数值不等（`value_mismatch`）→ 缺单位（`unit_missing`）→ 规范单位不同（`unit_mismatch`）→ 不确定度不同（`uncertainty_mismatch`）→ 台账无不确定度但稿件写了（`uncertainty_extra`）→ 台账有不确定度但稿件省略（`uncertainty_omitted`）→ `ok`。
- 未标注引用：同一行中未被任何引用占用的“数值+单位”记号，若其整串或数值部分不在 `untraced_allow` 中，列入 `untraced`。
- `passed=true` 当且仅当至少 1 条引用、无问题条目、无未标注引用。

## 7. 自检 V01–V10 与状态

见 `SKILL.md` 列表。`complete` 需要 V01–V10 全部通过；任何检查失败、选择未解析、稿件缺失均落到 `partial`；无可用源表/条目或 case 不可读为 `needs_input`。

## 8. 朴素基线（naive_comparison）

对照“手工复制单元格文本”的做法，统计：原始单位写法种数 vs 规范单位种数、可回查条目数（0 vs 全部）、表头单位丢失数、不确定度捕获数、可核对稿件数值数、能否发现稿件不一致。
