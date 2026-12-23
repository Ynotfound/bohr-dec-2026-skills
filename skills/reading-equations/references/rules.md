# 数据格式、核验规则与结果契约

本文件对应 `scripts/` 中的实现：`eq_units.py`（单位）、`eq_eval.py`（数值复算与判定）、`eq_symbols.py`（符号表）、`eq_flow.py`（巡检、组装、自查、基线对照）与 `equations.py`（命令行）。

## 1. 命令行与退出码

- 统一入口：`python3 -B /skills/weekly-skill/scripts/equations.py <子命令>`；子命令：`inspect`、`extract`、`symbols`、`substitute`、`assemble`、`check-result`、`verify`、`bench`、`demo`。
- 退出码：`0` 正常；`1` 表示 `check-result` 或 `verify` 发现问题；`2` 表示触发 `EqError`，标准输出为 `{"error": 码, "message": 说明}`。
- 所有 JSON 输出为 UTF-8 无 BOM、键排序、两空格缩进、以换行结尾；不含时间戳，重复运行字节一致。
- 输入错误会给出可读诊断：`E_NO_FILE`、`E_READ`、`E_ENCODING`、`E_JSON`（含行列）、`E_XML`（含行列）、`E_NO_MATH`（XML 中没有 `<math>` 节点）、`E_NO_INPUT`、`E_OUT_EXISTS`。

## 2. 符号表（symbols.json）

- 结构：`{"symbols": [条目, ...]}`。条目字段：`symbol`、`definition`、`unit`、`range`、`origin`、`locator`。
- `origin` 只能是 `stated`、`inferred`、`common_knowledge`、`unspecified`。
- `stated` 必须有非空 `locator`（推荐 `{"source_id": "eq-0001", "anchor": "章节/句子"}`）；`locator.source_id` 必须出现在已抽取公式的 `source_id` 中，否则 `W_LOCATOR_SOURCE_UNKNOWN`。
- 非 `stated` 且无 `locator` 给出 `W_NO_LOCATOR`；`unit` 缺失给 `W_MISSING_UNIT`（无量纲必须显式写 `"1"`）；`range` 缺失给 `W_MISSING_RANGE`。
- `π` 是内置数学常数：表中可省略（列入 `constants_not_in_table`），若收录应使用 `common_knowledge`，否则 `W_CONSTANT_ORIGIN`。
- 核验发现码（`severity` 为 `error`/`warning`）：`E_BAD_ENTRY`、`E_MISSING_DEFINITION`、`E_BAD_UNIT`、`E_ORIGIN_INVALID`、`E_STATED_NO_LOCATOR`、`E_CONFLICT_DEFINITION`、`E_UNDEFINED`（公式用到但表中未定义，附 `equations`）、`W_DUPLICATE_ENTRY`、`W_UNUSED`、`W_MISSING_UNIT`、`W_MISSING_RANGE`、`W_NO_LOCATOR`、`W_CONSTANT_ORIGIN`、`W_LOCATOR_SOURCE_UNKNOWN`。
- 报告字段：`table_count`、`used_count`、`defined_used`、`undefined_symbols`、`constants_not_in_table`、`unused_symbols`、`findings`（按严重级、码、符号、消息稳定排序）、`counts`、`status`（`consistent`/`warnings`/`errors`）。

## 3. 单位（eq_units.py）

- 量纲为 7 维 SI 向量 `(m, kg, s, A, K, mol, cd)`，换算因子用精确 `Fraction` 存储，输出形如 `kg m^2 s^-2` 或 `1`。
- 基本与无量纲：`m`、`kg`、`g`（1e-3 kg）、`s`、`A`、`K`、`mol`、`cd`、`1`、`%`、`rad`、`sr`。
- 导出单位：`N`、`J`、`W`、`Pa`、`Hz`、`C`、`V`、`F`、`Ω`/`ohm`、`S`、`T`、`Wb`、`H`；常用补充：`eV`、`Å`/`angstrom`、`L`、`atm`、`bar`、`Torr`、`cal`、`erg`、`u`/`Da`、`min`、`h`/`hr`、`day`。
- 前缀：`da, Y, Z, E, P, T, G, M, k, h, d, c, m, μ, µ, u, n, p, f, a, z, y`；先精确匹配再按最长前缀匹配（如 `mPa` = 毫帕，`nm` = 纳米）。
- 语法：空格或 `*` 表示相乘；`/` 只作用于紧随的一个因子并从左向右结合；`^` 或 `**` 接整数指数；支持上标字符（`²`、`³`、`⁻¹` 等）；支持圆括号。
- 摄氏/华氏等带偏移单位被拒绝（`E_UNIT_OFFSET`），必须先换算为 `K` 等绝对单位再代入；未知单位 `E_UNIT_UNKNOWN`，语法错误 `E_UNIT_SYNTAX`/`E_UNIT_EMPTY`/`E_UNIT_EXPONENT`。

## 4. 数值核验（checks.json）

- 每个 check 字段：`id`（缺省 `check-01` 顺序编号，重复给 `W_DUPLICATE_ID`）、`source_id`（必须是已抽取公式的 `source_id`，否则 `error`/`E_UNKNOWN_SOURCE`）、`assignments`（`{符号: {"value": 数值, "unit": 单位, "uncertainty": 可选}` }`）、`expected`（`{"value": 数值, "unit": 单位}`，省略则只计算）、`tolerance`（`{"rel": 默认 1e-6, "abs": 默认 0}`，相对/绝对容差）。
- 计算使用 `Decimal` 34 位精度；给出 `uncertainty` 时做一阶不确定度传播，结果写入 `computed.sigma`。
- `assignments` 未给 `unit` 时回退到符号表 `unit` 并记 `unit_sources[符号]="symbol_table"`；两者都没有则 `error`/`E_MISSING_UNIT`。
- 缺失赋值（或 `value` 为 `null`）→ `insufficient_evidence`、`reason=missing_symbol_values`、`missing_symbols` 排序输出；绝不以 0 填充。
- 内置常数只有 `π`，未赋值时自动使用高精度值（不占赋值）。
- 仅支持等式 `=`；`<`、`>`、`≤`、`≥`、`≠`、`≈`、`∝` 等返回 `not_applicable`、`reason=relation_not_equality`；`eval_ready=false` 的公式返回 `not_applicable`、`reason=formula_not_evaluable`。
- 计算期错误转为 `status=error`、`reason=<错误码>`：`E_DIV_ZERO`、`E_DOMAIN`、`E_ARG_DIMENSION`、`E_UNIT_ADD_MISMATCH`、`E_UNIT_FRACTIONAL_POWER`、`E_EXPONENT_DIMENSION`、`E_UNSUPPORTED_FUNCTION`、`E_MISSING_SYMBOL`、`E_BAD_UNIT`、`E_NEGATIVE_UNCERTAINTY`、`E_BAD_CHECK`。
- 判定顺序与 `status`/`reason`：
  - `computed` / `no_expected_value`：未给期望值。
  - 期望单位缺失且结果非无量纲 → `error`/`E_MISSING_UNIT`；无量纲自动用 `"1"`。
  - 量纲不一致 → `fail` / `unit_mismatch`（附诊断 `E_UNIT_MISMATCH`，不给差值）。
  - 一致：`|计算值 − 期望值(SI)| ≤ max(abs×期望单位因子, rel×|期望值(SI)|)` → `pass` / `within_tolerance`；否则 `fail`，原因依次判定：`sign_mismatch`（比值<0 且 `|abs(比值)−1| ≤ max(10×rel, 1e-3)`）、`order_of_magnitude`（比值落在 `10^c` 的 ±2% 内，c∈[−12,12] 且 c≠0，记 `magnitude_factor`）、其余 `value_mismatch`。
- 其他诊断：左侧不是单纯符号 `W_LHS_NOT_SYMBOL`（只计算右端）；多余赋值 `W_UNUSED_ASSIGNMENT`；通过或数值不符时若计算量纲与符号表所载单位量纲不一致给 `W_UNIT_INCONSISTENT_WITH_TABLE`。
- 报告字段：`count`、`counts`（各状态计数）、`status`（`empty`/`partial`/`failures_found`/`all_passed`）、`checks`（每项含 `equation_latex`、`unit_sources`、`computed{value, si_dims, si_dims_vector, sigma?, value_in_expected_unit?}`、`expected{value, unit, si_value, si_dims}`、`difference_si`、`relative_error`、`tolerance`、`diagnostics` 等）。
- `assets/demo-case/checks.json` 中 `checks` 用于正式演示，`probes` 仅用于 `bench` 的朴素基线对照，不进入演示流水线。

## 5. 结果 result.json 契约

- 顶层固定字段：`case_id`、`task`、`status`（`success`/`partial`/`insufficient_evidence`/`error`）、`status_reasons`、`summary`、题面 `output_contract` 的每个必需字段、`analysis{equations, symbol_report, checks_report, inspection}`、`evidence`、`uncertainty`、`limitations`、`sources`、`change_log`、`contract_check{contract_source, required_fields, provided_fields, missing_fields, case_id_source, case_id_found}`、`provenance{tool, version, synthetic_example, inputs_digest, analysis_digest}`。
- `case_id` 取 `case.json` 顶层 `case_id`/`caseId`/`caseID`/`id`，或 `case`/`input`/`meta` 嵌套同名键。
- 必需字段来源：`case.json` 的 `output_contract`/`outputContract`/`contract`/`result_schema`/`required_fields`（列表；或含 `fields`/`required_fields`/`required`/`result_fields`/`output_fields`/`schema`/`properties` 的对象；或对象键名去掉元数据键）。取值优先级：`analysis.json` 的 `fields` 覆盖 → 自动映射（`equations`/`formulas`、`symbols`、`symbol_table`、`symbol_report`、`checks`、`checks_report`、`verification`、`inspection`、`status`、`case_id`、`summary`、`sources`、`evidence`、`uncertainty`、`limitations`、`change_log`）→ `analysis.json` 同名顶层键 → `null`（记入 `missing_fields`，绝不编造内容）。
- 自动状态：有公式时取 `success`；若存在 `error`/`insufficient_evidence`/`not_applicable` 核验、未运行数值核验、缺符号表报告，降为 `partial`；`fail` 数量写入 `status_reasons`；结构型公式（`eval_ready=false`）在 `status_reasons` 说明。无公式时取 `insufficient_evidence`（若有显式符号表则 `partial`）。`analysis.json` 可覆盖 `status`、`status_reasons`、`summary`、`fields`、`evidence`、`uncertainty`、`limitations`、`change_log`。非 `success` 必有非空 `status_reasons`。
- `provenance.inputs_digest` 为 `sources` 规范化 JSON 的 sha256；`analysis_digest` 为 `{status, equations, symbol_report, checks_report, inspection}` 规范化 JSON 的 sha256；不含时间戳，可重复校验。
- `check-result`：`problems` 包括缺 `case_id` 或不匹配、缺必需字段、`status` 非法、非 `success` 缺 `status_reasons`、`insufficient_evidence` 缺 `uncertainty` 与 `limitations`；`warnings` 包括必需字段为 `null`、`success` 但 `missing_fields` 非空、`case.json` 未声明 `case_id`。
- `verify`：重新巡检输入（文件 sha256 对比）、重抽公式并与 `formulas.json` 规范化结果比对、重算符号报告与核验报告、对 `result.json` 运行契约检查并重算 `analysis_digest`；结果写入 `verification.json`（`ok`、`problems`、`notes`、`checked`），`ok=false` 时退出码 1。
