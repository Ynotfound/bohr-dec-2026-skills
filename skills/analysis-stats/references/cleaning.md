# 清洗、单位与数据库字段规则

`scripts/dataclean.py` 负责加载、类型与单位推断、去重、缺失/离群值台账；`scripts/analyze.py` 的 `effective_role()` 把 `id`、`sample_id`、`编号` 等标识性数值列降为 identifier。所有处理只写入台账，不改原文件、不静默删改。`/app/work` 放中间产物，最终交付以 `/app/output/result.json` 为准。

## 1. 支持输入与行号约定

- CSV/TSV/TXT/DATA（`.data/.dat` 文本表按同规则嗅探分隔符）：编码依次尝试 utf-8-sig、utf-8、gb18030、latin-1；分隔符在首个非空行上嗅探 `, \t ; |`；跳过全空行；空表头补 `col`，重名表头追加 `_2`、`_3`。
- JSON：记录数组；`{columns, rows}`；`{data|records|rows|items|values: [...]}`；或等长列表列加标量列，均可展开为表。
- SQLite（`.db/.sqlite/.sqlite3/.db3`）：只读（`mode=ro`）连接；枚举 `sqlite_master` 中的表和视图（每库最多 3 张，总计最多 4 张）；优先 `SELECT rowid, * ... ORDER BY rowid`，WITHOUT ROWID 表退回扫描序号；BLOB 以十六进制字符串保留。
- `_row`：CSV 为物理行号（表头=1，首条数据=2）；JSON 为 1 起始记录序号；SQLite 为 rowid 或扫描序号。重复、离群、清洗表全部用 `_row` 回溯原始行。

## 2. 类型与有效角色（infer_column）

- 全部非缺失值可解析为数字（支持千分位 `1,234.5`、尾部单位 `1.7 mg/L`、科学计数；单位可带数字如 `kg/m3`、`mg/m^3`、`cm2`，而 `2024-01-05`、`12:30`、`5/6`、`10^3` 仍判为文本）→ `numeric`；仅 {0,1} 两值 → numeric 且 `binary=true`。数值列在写入清洗表前统一经 `_stable_float` 稳定舍入（None 透传；0 → 0.0；|x|<1e-4 用 6 位有效数字；其余 `round(x, 6)`），使内存分析与 `cleaned_data` 的 JSON 数值完全一致，避免并列秩/重复显示值在 `--crosscheck` 复算时漂移。
- 整数、2–10 个取值且列名含 group/class/species/treatment/组/类别/品种/处理 等提示且不含连续量提示 → `categorical`；该列数值在清洗表中统一转为标签字符串（整数存 `"1"`、`"2"`、`"3"`，不出现 `"1.0"`）。
- 非数值列：≤1 个取值 → `constant`；列名末尾词元为 id 类（`looks_like_identifier_name`：如 `sample_id`、`subject_id`、`SampleID`、`编号`、`sid`）或高基数（>90% 且 n≥10）→ `identifier`；≤12 类（或 ≤30 类且 ≤n/3）→ `categorical`；否则 `text`；全为空 → `empty`。
- `analyze.py` 的 `effective_role()` 对数值列同样按词元判断标识列（整名 id/index/rowid/no/num/编号/序号/sid 等，或末尾词元为 id/idx/index/no/num/number，或粘连形式如 sampleid/patientid），判为 identifier 后不参与统计；`malic_acid`、`residual_sugar`、`chlorides`、`validity` 等含 id 字母但非标识列名的变量保持 numeric。constant 列只记入 `cleaning.constant_columns`。
- `analyze.py` 的 `_promote_coded_factor()`：若清洗后没有分类因子，而某个数值列取 3–10 个不同整数水平、列名含 class/group/segment/tier/target/cluster/level/arm/组/类别 等提示或在任务文本中被点名，且任务/意图含比较语境（compare/difference/anova/比较/差异/组间/不同 等），则把它提升为分组因子并从数值结果与预测变量中移除；`_values_by_group` 与 `verify_result.py` 的 `_group_vals` 对整数值浮点统一渲染为 `"0"`、`"1"`、`"2"` 标签，使清洗表、分析分组与独立复算的标签一致。
- 阈值与词表集中在 `dataclean.py` 顶部常量：MISSING_TOKENS、SENTINEL_VALUES、CATEGORICAL_HINTS、CONTINUOUS_HINTS、ID_HINTS、_MASS、_VOL。

## 3. 缺失

- 缺失记号（strip 后大小写不敏感）：空串、na、n/a、nan、null、none、nil、?、-、--、---、#n/a、#na、missing、unknown、未知、缺失、缺、无、空、—、/；JSON null 与 SQLite NULL 同属缺失；非有限浮点也算缺失。
- 台账：`cleaning.missing[col] = {n, n_missing, tokens}`；原始缺失记号计数在 `tokens` 中，便于发现占位符。
- 缺失统一转为 None，**不插补、不补 0、不整行删除**。每个分析按涉及变量做完整观测（成对/成组删除），并写出 `n_used` 与 `n_excluded_missing`（相关与回归同样报告因缺失被剔除的行数）。
- 任一列有缺失时自动生成缺失比例图（超过 10% 的列标红），见 `charts` 的 `missing_bar`。

## 4. 重复记录

- 判定：整行所有列（缺失视为同一记号，去首尾空白）完全相同；保留首次出现的行，其余列入 `removed: [{row, duplicate_of}]`，并记录 `rule` 与 `action`。
- 计数：`accounting.formula = n_rows_analyzed = n_rows_input - n_exact_duplicates_removed`；`duplicates_report` 与 `cleaning.tables[*].duplicates` 给出同一份明细。
- 敏感性：存在重复时，`sensitivity.include_exact_duplicates` 会把重复行放回重跑主方法，报告 n_used、p 与显著性是否改变。

## 5. 离群值

- 只标记不删除：`outliers[col]` 给出 `n`、`n_iqr_15/rows_iqr_15`（Q1−1.5×IQR, Q3+1.5×IQR）、`n_extreme_3iqr/rows_extreme_3iqr`（3×IQR）、`n_modified_z/rows_modified_z`（|0.6745(x−中位数)/MAD|>3.5）、`bounds_1.5iqr`、`bounds_3iqr`、`extreme_values`；n<4 或 IQR=0 时不判定。
- 敏感性：`sensitivity.exclude_extreme_outliers_3iqr` 剔除 3×IQR 极端点后重跑主方法，给出 excluded_rows、n_used、statistic、p_value、significant，用于判断结论是否被极端值驱动。
- 主分析保留全部非缺失观测；`outliers_report.policy` 写明该策略。

## 6. 哨兵值与常量列

- 候选哨兵码 999、9999、99999、−999、−9999、−99999：先统计命中行，再检查是否落在其余取值（优先非哨兵值）的 1.5×IQR 围栏之外（`_sentinel_is_extreme`；其余值 n<4 时视为可疑；IQR=0 时要求超出其余值范围）；只有“精确哨兵码 + 极端值”同时满足才登记在 `cleaning.tables[*].sentinels`，条目含 `value/rows/count/rule="exact_sentinel_code_and_extreme_vs_rest"`，避免把真实测量范围内的 999（例如 proline 500–1600 中的 999）误报；表格台账同时写 `sentinel_policy` 说明该门控。不擅自当缺失，命中时在 manual_review 与 `anomalies.uninterpretable` 提示人工确认是否为占位码。
- 若 -1 只是少量出现且其余值大多为正，仍单独标记为“疑似 -1 缺失哨兵”（规则见各列 note），与上述极端门控相互独立。
- 去重后只有一个不同值的列记入 `cleaning.constant_columns`，不进入推断分析。

## 7. 单位

- 表头单位：`name (mg/L)`、`name [mg/L]`、`name（mg/L）` 拆出 `base_name` 与 `header_unit`。特殊写法经 `_normalize_unit_label` 归一：`Cement (component 1)(kg in a m^3 mixture)` → base_name `Cement (component 1)`、unit `kg/m^3`；`Concrete compressive strength(MPa, megapascals)` → base `Concrete compressive strength`、unit `MPa`；普通单位如 `mg/L`、`day` 原样保留。
- 数值尾部单位：`1.7 mg/L` 解析为数值 1.7、单位 mg/L；`μ` 归一为 `µ`。
- 可换算维度：质量（ng/ug/µg/mcg/mg/g/kg）、体积（ul/µl/ml/dl/l）、质量/体积、质量/质量、体积/体积。
- 一列出现多个同维度单位时，统一到“表头单位（若同维度）否则出现最多的单位”；`unit_ledger = {display_unit, dimension, units_seen, conversions, n_values_converted, status}`，清洗表存换算后的数值，`status="converted"`。
- 只有一个单位时不做缩放：`status="observed_only"`（若表头给出同维度不同单位则换算到表头单位，`status="converted"`）；数值列全部无单位后缀但表头带单位时 `status="header_unit_only"`。
- 同列多个单位但不可互换（维度不同或含 `U`、`U/mL`、`%`、`cells` 等不可换算单位）：`status="mixed_incompatible"`，保留原始数值、unit 置空，并写入 manual_review（单位不明/冲突类），不得把不同单位硬当成同一口径比较。
- 混合不可换算单位、无法解析的文本取值或单位冲突都会进入 manual_review；`units[col]` 台账给出 units_seen 与处理说明。

## 8. SQLite 字段台账（database_fields）

- 每个 SQLite 表输出：`table, sql(DDL), rowid_available, numeric_as_text_total` 与 `columns[col] = {declared_type, typeof_counts{null,integer,real,text,blob}, numeric_parsed_from_text, status, notes}`。
- status 取值：
  - `consistent`：声明类型与实际存储类一致（声明数值列存数值，或声明文本列存非数值）；
  - `declared_text_parsed_numeric`：声明 TEXT，实际为数字字符串，已按数值解析并统计 `numeric_parsed_from_text`；
  - `mixed_storage_classes`：同列混有数值与文本存储类（例如 SQLite 的 TEXT 亲和性会把插入的 REAL 转成文本）；
  - `declared_numeric_parsed_text`：声明为数值类型但以文本存储并解析为数值。
- `notes` 写明该列被如何处理（保留文本/解析数值/单位换算）；`numeric_as_text_total` 是全表“以文本存储但按数值使用”的计数汇总；字段类型与单位可疑时同时写入 manual_review。
- 数据库连接失败、缺表或空表：在 `anomalies.failed_queries_or_steps` 与 inputs 文件元数据中给出可读原因，不编造数据。

## 9. 台账落点速查

| 主题 | result.json 字段 |
| --- | --- |
| 行数恒等式 | `accounting.tables[*]`、`accounting.totals` |
| 缺失 | `cleaning.tables[*].missing`、`missing_report.tables[*]` |
| 重复 | `cleaning.tables[*].duplicates`、`duplicates_report.tables[*]` |
| 离群 | `cleaning.tables[*].outliers`、`outliers_report`、各分析的 `sensitivity` |
| 哨兵/常量 | `cleaning.tables[*].sentinels`、`constant_columns` |
| 单位 | `data.tables[*].columns[*]`（base_name/header_unit/unit/unit_ledger） |
| 数据库字段 | `database_fields.tables[*]` |
| 清洗表 | `cleaned_data[*].records`（含 `_row`） |
| 产物与自检 | `artifacts`（文件 bytes/sha256）、`self_check`（逐表行数恒等式与质量检查） |
