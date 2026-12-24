# 数据格式、核验规则与结果契约

本文件对应 `scripts/` 中的实现：`eq_units.py`（单位）、`eq_eval.py`（数值复算与判定）、`eq_symbols.py`（符号表）、`eq_derive.py`（推导依赖图与步骤校验）、`eq_flow.py`（巡检、组装、自查、基线对照）与 `equations.py`（命令行）。

## 1. 命令行与退出码

- 统一入口：`python3 -B /skills/weekly-skill/scripts/equations.py <子命令>`；子命令：`run`（一键主流程：inspect → 自动选源 extract → 重算已有 symbols/checks/derivation 报告 → assemble → check-result；用法 `run <input> --work W [--out result.json] [--case case.json] [--analysis analysis.json]`，写 `$W/run_report.json`，任意异常都会写出兜底 result.json 且退出码 0）、`contexts`（`contexts <input> [--formulas formulas.json] [--symbols F,k_B] [--max 6] [--work W] [--out contexts.json]`，在输入材料中定位符号上下文，写 `contexts.json{contexts{符号: [{file, locator, snippet}]}, missing}`）、`inspect`、`extract`、`symbols`、`substitute`、`derive`、`assemble`、`check-result`、`verify`、`bench`、`demo`。
- 退出码：`0` 正常；`1` 表示 `check-result` 或 `verify` 发现问题；`2` 表示触发 `EqError` 或未预期异常（`E_INTERNAL`），标准输出为 `{"error": 码, "message": 说明}`。
- 所有 JSON 输出为 UTF-8 无 BOM、键排序、两空格缩进、以换行结尾；不含时间戳，重复运行字节一致。
- 输入错误会给出可读诊断：`E_NO_FILE`、`E_READ`、`E_ENCODING`、`E_JSON`（含行列）、`E_XML`（含行列；带 DOCTYPE/命名实体的 XML 会先净化重试再报错）、`E_NO_MATH`（XML 中没有 `<math>` 节点且无未包裹的公式容器）、`E_NO_INPUT`、`E_NO_SYMBOLS`、`E_OUT_EXISTS`。

## 2. 符号表（symbols.json）

- 结构：`{"symbols": [条目, ...]}`，也接受 `{"symbols": {"k_B": {...}}}` 字典形式（键即符号名，自动转成列表）。条目字段：`symbol`、`definition`、`unit`、`range`、`origin`、`locator`。
- `origin` 只能是 `stated`、`inferred`、`common_knowledge`、`unspecified`。
- `stated` 必须有非空 `locator`（推荐 `{"source_id": "eq-0001", "anchor": "章节/句子"}`）；`locator.source_id` 必须出现在已抽取公式的 `source_id` 中，否则 `W_LOCATOR_SOURCE_UNKNOWN`。
- 非 `stated` 且无 `locator` 给出 `W_NO_LOCATOR`；`unit` 缺失给 `W_MISSING_UNIT`（无量纲必须显式写 `"1"`）；`range` 缺失给 `W_MISSING_RANGE`。
- `π` 是内置数学常数：表中可省略（列入 `constants_not_in_table`），若收录应使用 `common_knowledge`，否则 `W_CONSTANT_ORIGIN`。
- 核验发现码（`severity` 为 `error`/`warning`）：`E_BAD_ENTRY`、`E_MISSING_DEFINITION`、`E_BAD_UNIT`、`E_ORIGIN_INVALID`、`E_STATED_NO_LOCATOR`、`E_CONFLICT_DEFINITION`、`E_UNDEFINED`（公式用到但表中未定义，附 `equations`）、`W_DUPLICATE_ENTRY`、`W_UNUSED`、`W_MISSING_UNIT`、`W_MISSING_RANGE`、`W_NO_LOCATOR`、`W_CONSTANT_ORIGIN`、`W_LOCATOR_SOURCE_UNKNOWN`、`W_SYMBOL_WHITESPACE`（符号名含空白，建议改用 `k_B` 这类 TeX 风格键）。
- 报告字段：`table_count`、`used_count`、`defined_used`、`undefined_symbols`、`constants_not_in_table`、`unused_symbols`、`findings`（按严重级、码、符号、消息稳定排序）、`counts`、`status`（`consistent`/`warnings`/`errors`）。

## 3. 单位（eq_units.py）

- 量纲为 7 维 SI 向量 `(m, kg, s, A, K, mol, cd)`，换算因子用精确 `Fraction` 存储，输出形如 `kg m^2 s^-2` 或 `1`。
- 基本与无量纲：`m`、`kg`、`g`（1e-3 kg）、`s`、`A`、`K`、`mol`、`cd`、`1`、`%`、`rad`、`sr`。
- 导出单位：`N`、`J`、`W`、`Pa`、`Hz`、`C`、`V`、`F`、`Ω`/`ohm`、`S`、`T`、`Wb`、`H`；常用补充：`eV`、`Å`/`angstrom`、`L`、`atm`、`bar`、`Torr`、`cal`、`erg`、`u`/`Da`、`min`、`h`/`hr`、`day`；科研常用：`M`（= mol/L = 1000 mol/m^3，可与 `mM` 等词头组合）、`ppm`（1e-6）、`ppb`（1e-9）、`amu`（kg）、`mmHg`（Pa）、`psi`（Pa）。
- 前缀：`da, Y, Z, E, P, T, G, M, k, h, d, c, m, μ, µ, u, n, p, f, a, z, y`；先精确匹配再按最长前缀匹配（如 `mPa` = 毫帕，`nm` = 纳米）。
- 语法：空格或 `*` 表示相乘；`/` 只作用于紧随的一个因子并从左向右结合；`^` 或 `**` 接整数指数；支持上标字符（`²`、`³`、`⁻¹` 等）；支持圆括号。单位因子后紧跟纯数字（如 `m2`、`kg2`）视为漏写指数的语法错误 `E_UNIT_SYNTAX`，提示改写 `m^2`，不再静默解析为乘法。
- 摄氏/华氏等带偏移单位被拒绝（`E_UNIT_OFFSET`），必须先换算为 `K` 等绝对单位再代入；未知单位 `E_UNIT_UNKNOWN`，语法错误 `E_UNIT_SYNTAX`/`E_UNIT_EMPTY`/`E_UNIT_EXPONENT`。

## 4. 数值核验（checks.json）

- 每个 check 字段：`id`（缺省 `check-01` 顺序编号，重复给 `W_DUPLICATE_ID`）、`source_id`（必须是已抽取公式的 `source_id`，否则 `error`/`E_UNKNOWN_SOURCE`）、`assignments`（`{符号: {"value": 数值, "unit": 单位, "uncertainty": 可选}` }`）、`expected`（`{"value": 数值, "unit": 单位}`，省略则只计算）、`tolerance`（`{"rel": 默认 1e-6, "abs": 默认 0}`，相对/绝对容差）。
- 计算使用 `Decimal` 34 位精度；给出 `uncertainty` 时做一阶不确定度传播，结果写入 `computed.sigma`。
- `assignments` 未给 `unit` 时回退到符号表 `unit` 并记 `unit_sources[符号]="symbol_table"`；两者都没有则 `error`/`E_MISSING_UNIT`。
- 缺失赋值（或 `value` 为 `null`）→ `insufficient_evidence`、`reason=missing_symbol_values`、`missing_symbols` 排序输出；绝不以 0 填充。
- 内置常数只有 `π`，未赋值时自动使用高精度值（不占赋值）。
- 关系式核验：`eval_ready=false` 的公式返回 `not_applicable`、`reason=formula_not_evaluable`。`=` 且左端是单个符号（未设 `mode: "identity"`）时按等式求右端并记 `target_symbol`；左端不是符号时沿用 `W_LHS_NOT_SYMBOL`（只算右端），若 check 设 `mode: "identity"` 则与 `<`、`<=`、`>`、`>=`、`≈`、`!=` 一样进入两侧比较：量纲不一致 → `fail`/`unit_mismatch`（`E_UNIT_MISMATCH`）；记 `close = |L−R| ≤ max(abs, rel × max(|L|, |R|))`；`=`/`≈` 在 `close` 时 `pass`/`relation_holds`（`=` 为 `both_sides_equal`），否则 `fail` 并按比值分类 `sign_mismatch`/`order_of_magnitude`/`value_mismatch`；`!=` 在 `close` 时 `fail`/`values_equal_within_tolerance`，否则 `pass`/`relation_holds`；`<`/`>` 要求方向严格成立且不 `close`（否则 `fail`/`boundary_equal` 或 `relation_violated`）；`<=`/`>=` 在方向成立或 `close` 时通过；`∝` 及其他非数值关系返回 `not_applicable`/`relation_not_comparable`。关系核验结果含 `relation`、`computed{lhs_value, rhs_value, lhs_si_dims, rhs_si_dims, …}`、`difference_si`、`relative_error`、`tolerance`；若 check 同时给了 `expected` 会忽略并记 `W_EXPECTED_IGNORED`；不成立时加诊断 `E_RELATION`。
- 计算期错误转为 `status=error`、`reason=<错误码>`：`E_DIV_ZERO`、`E_DOMAIN`、`E_ARG_DIMENSION`、`E_UNIT_ADD_MISMATCH`、`E_UNIT_FRACTIONAL_POWER`、`E_EXPONENT_DIMENSION`、`E_UNSUPPORTED_FUNCTION`、`E_MISSING_SYMBOL`、`E_BAD_UNIT`、`E_NEGATIVE_UNCERTAINTY`、`E_BAD_CHECK`。
- 判定顺序与 `status`/`reason`：
  - `computed` / `no_expected_value`：未给期望值。
  - 期望单位缺失且结果非无量纲 → `error`/`E_MISSING_UNIT`；无量纲自动用 `"1"`。
  - 量纲不一致 → `fail` / `unit_mismatch`（附诊断 `E_UNIT_MISMATCH`，不给差值）。
  - 一致：`|计算值 − 期望值(SI)| ≤ max(abs×期望单位因子, rel×|期望值(SI)|)` → `pass` / `within_tolerance`；否则 `fail`，原因依次判定：`sign_mismatch`（比值<0 且 `|abs(比值)−1| ≤ max(10×rel, 1e-3)`）、`order_of_magnitude`（比值落在 `10^c` 的 ±2% 内，c∈[−12,12] 且 c≠0，记 `magnitude_factor`）、其余 `value_mismatch`。
- 其他诊断：左侧不是单纯符号 `W_LHS_NOT_SYMBOL`（只计算右端）；多余赋值 `W_UNUSED_ASSIGNMENT`；通过、数值不符或量纲不符时若计算量纲与符号表所载单位量纲不一致给 `W_UNIT_INCONSISTENT_WITH_TABLE`；每条核验记录含 `equation_label`，并附便利字段：`check_id`（= `id`）、`passed`（`pass`→`true`、`fail`/`error`→`false`、其余→`null`）、`detail`（`status: reason` 及 `diff_si`/`rel_err` 摘要）、`evidence`（`{source_id, equation_label, equation_latex}`）。`assemble` 另提供 `check_results` 精简列表供契约字段使用。
- 报告字段：`count`、`counts`（各状态计数）、`status`（`empty`/`partial`/`failures_found`/`all_passed`）、`checks`（每项含 `equation_latex`、`equation_label`、`unit_sources`、`computed{value, si_dims, si_dims_vector, sigma?, value_in_expected_unit?}`（关系式为 `lhs_value`/`rhs_value`/`lhs_si_dims`/`rhs_si_dims`）、`expected{value, unit, si_value, si_dims}`、`difference_si`、`relative_error`、`tolerance`、`relation`、`diagnostics` 等）。
- `assets/demo-case/checks.json` 中 `checks` 用于正式演示，`probes` 仅用于 `bench` 的朴素基线对照，不进入演示流水线。

## 5. 推导链（derivation.json / derivation_report.json）

- `derivation.json`：`{"steps": [步骤, ...]}`（或直接列表）。步骤字段：`id`（缺省 `step-01` 顺序编号）、`claim`（必填，这一步推出什么）、`uses_formulas`（引用的公式列表：`source_id`、`label`、去括号标号、`EQ-1` 等大小写变体或 `formula-0001` 序号都解析到规范 `source_id`）、`symbols`、`assumptions`、`approximations`、`boundary_conditions`（字符串或字符串列表）、`justification`、`locator`、`approximate`（布尔）。
- 依赖图（`eq_derive.build_dependency_graph`）：每个公式节点含 `source_id`、`label`、`defines`（`=` 左端的单符号，否则 null）、`uses`（AST 中出现的符号去掉 `defines` 与内置常数 `π`）、`depends_on`（`[{source_id, via_symbol}]`，当 `uses` 中的符号由另一公式 `defines` 时建立有向边）；输出 `nodes`、`order`（按原始顺序稳定取最小的 Kahn 拓扑序）、`acyclic`、`cycles`（检测到的环路径，首尾相同；无环为空列表）、`edge_count`、`defines_map`。
- 步骤校验发现码：`E_STEP_BAD`（步骤不是对象）、`E_MISSING_CLAIM`、`E_UNKNOWN_FORMULA`（`uses_formulas` 引用了不存在的 `source_id`）、`W_NO_FORMULA_LINK`（未引用任何公式）、`W_NO_JUSTIFICATION`、`W_NO_LOCATOR`、`W_APPROX_NO_ASSUMPTION`（`approximate=true` 但未列 `assumptions`）、`W_DUPLICATE_STEP`、`W_STEP_SYMBOL_UNKNOWN`（声明的符号不在符号表中）、`W_STEP_SYMBOL_UNUSED`（声明的符号不在所引公式的 defines/uses 中）。步骤符号比较前会做归一（`\alpha`↔`α`、`{\mu}`↔`\mu`、`\mathrm{x}`↔`x`）。每条 finding 含 `code`、`severity`、`step_id`、`message` 及可选 `symbol`/`source_id`。
- `derivation_report.json`：`tool`、`version`、`status`（`graph_only`/`consistent`/`warnings`/`errors`）、`counts{formula_count, edge_count, cycle_count, step_count, step_warnings, step_errors}`、`graph`（同上）、`steps{count, steps, findings, counts{error, warning}, status, digest}`、`digest`。步骤文档不合法（既非列表也无 `steps` 列表）→ `E_BAD_STEPS`；公式文档不合法 → `E_BAD_FORMULAS`。
- 命令行：`equations.py derive <formulas.json> [--symbols symbols.json] [--steps derivation.json] [--work W] [--out report.json]`；给出 `--steps` 时把步骤写入 `$W/derivation.json`，总是写出 `$W/derivation_report.json`，标准输出摘要（`status`、`counts`、`order`、`cycles`、`nodes`、`steps`、`findings`、`digest`、`written`）。

## 6. 结果 result.json 契约

- 顶层固定字段：`case_id`、`task`、`status`（`success`/`partial`/`insufficient_evidence`/`error`）、`status_reasons`、`summary`、题面 `output_contract` 的每个必需字段、`analysis{equations, symbol_report, checks_report, derivation, inspection}`、`evidence`、`uncertainty`、`limitations`、`sources`、`change_log`、`contract_check{contract_source, required_fields, provided_fields, missing_fields, case_id_source, case_id_found}`、`provenance{tool, version, synthetic_example, inputs_digest, analysis_digest}`。
- `case_id` 取 `case.json` 顶层 `case_id`/`caseId`/`caseID`/`id`，或 `case`/`input`/`meta` 嵌套同名键。
- 必需字段来源：`case.json` 的 `output_contract`/`outputContract`/`contract`/`result_schema`/`required_fields`（列表；或含 `fields`/`required_fields`/`required`/`result_fields`/`output_fields`/`schema`/`properties` 的对象；或对象键名去掉元数据键）。取值优先级：`analysis.json` 的 `fields` 覆盖 → 自动映射 → `analysis.json` 同名顶层键 → 别名对应顶层键 → `null`（记入 `missing_fields`，绝不编造内容）。自动映射含 `equations`/`formulas`、`symbols`、`symbol_table`、`symbol_report`、`checks`、`checks_report`、`verification`、`derivation`、`derivation_report`、`derivation_steps`、`formula_dependencies`、`inspection`、`status`、`case_id`、`summary`、`sources`、`evidence`、`uncertainty`、`limitations`、`change_log`；别名表 `FIELD_ALIASES`：`formulas`/`formula_table`/`formula_list`/`parsed_formulas`/`formula_parsing`/`equations_list`→`equations`；`variables`/`variable_table`/`symbol_definitions`/`symbols_table`/`variable_explanations`/`symbol_explanations`/`explained_variables`→`symbols`；`numeric_checks`/`substitution_checks`/`consistency_checks`/`verification_checks`/`numeric_verification`→`checks`，`check_results`→`check_results`（精简核验记录列表）；`derivations`/`derivation_report`/`derivation_chain`→`derivation`；`steps`/`deduction_steps`/`reasoning_steps`/`derivation_steps_list`→`derivation_steps`；`dependencies`/`formula_dependency_graph`/`formula_graph`→`formula_dependencies`。`derivation` 来自 `$W/derivation_report.json`（缺失时由 `formulas.json`、`symbols.json` 与 `$W/derivation.json` 重新计算）；`derivation_steps` 为步骤列表，`formula_dependencies` 为依赖图节点列表。
- 自动状态：有公式时取 `success`；若存在 `error`/`insufficient_evidence`/`not_applicable` 核验、未运行数值核验或缺符号表报告，降为 `partial`；`fail` 数量、推导步骤错误数与依赖环写入 `status_reasons`；**推导步骤的 `E_*` 错误是提示性的，不再把总状态降为 `partial`**（只把 `N derivation step error(s) found; see derivation_report` 与步骤 finding 写入 `status_reasons`/`uncertainty`，仍保留在 `analysis.derivation` 与 `evidence`）；结构型公式（`eval_ready=false`）在 `status_reasons` 说明。无公式时取 `insufficient_evidence`（若有显式符号表则 `partial`）。`analysis.json` 可覆盖 `status`、`status_reasons`、`summary`、`fields`、`evidence`、`uncertainty`、`limitations`、`change_log`。非 `success` 必有非空 `status_reasons`。自动 `evidence` 含 `formula`、`symbol_definition`、`formula_dependency`、`derivation_step`、`numeric_check`；`uncertainty` 汇总巡检告警、公式诊断、符号与核验问题、推导环与步骤 finding；`change_log` 依次记录 `extract`/`symbols`/`substitute`/`derive`/`assemble`。
- `provenance.inputs_digest` 为 `sources` 规范化 JSON 的 sha256；`analysis_digest` 为 `{status, equations, symbol_report, checks_report, derivation, inspection}` 规范化 JSON 的 sha256；不含时间戳，可重复校验。
- `check-result`：`problems` 包括缺 `case_id` 或不匹配、缺必需字段、`status` 非法、非 `success` 缺 `status_reasons`、`insufficient_evidence` 缺 `uncertainty` 与 `limitations`；`warnings` 包括必需字段为 `null`、`success` 但 `missing_fields` 非空、`case.json` 未声明 `case_id`、顶层缺少 `sources`/`evidence`/`uncertainty`/`limitations`/`status_reasons`、非 `success` 但 `status_reasons` 为空。
- `verify`：重新巡检输入（文件 sha256 对比）、重抽公式并与 `formulas.json` 规范化结果比对（含容错恢复情形，容错参数与 `extract` 默认一致）、重算符号报告、核验报告与推导报告（读取 `$W/derivation.json` 作为步骤输入并与 `derivation_report.json` 比对；缺该文件时仅提示 note）、对 `result.json` 运行契约检查并重算 `analysis_digest`；结果写入 `verification.json`（`ok`、`problems`、`notes`、`checked` 含 `derivation_report`），`ok=false` 时退出码 1。
- `run` 与兜底：`run_case` 每次重写 `inspection.json`；`formulas.json` 存在时复用，否则按 `discover_sources` 排序（文件名含 `source-formulas` 100 分、含 `formula`/`equation` 60 分、含 `publisher`/`source` 40 分、路径含 `artifact` +15、`.xml` +5；有容错块但无 math 节点或解析失败扣分）逐个尝试抽取直到得到 `count>0`；已有 `symbols.json`/`checks.json`/`derivation.json` 时重算对应报告；随后 assemble 并把 `check-result` 结果写入 `run_report.json`。`fallback_result(case_path, message)` 读取 `case_id` 与契约字段，写出 `status=error`、`status_reasons`/`uncertainty` 记录错误、契约字段全部存在（未知填 `null` 并列入 `missing_fields`）的兜底结果；`run` 顶层捕获任何 `Exception`，失败时先尝试写 `--out` 再退回 `$W/result.json`，始终退出码 0。
