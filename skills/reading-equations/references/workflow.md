# 端到端流程（workflow）

配合 `SKILL.md` 的步骤使用。变量约定：`S=/skills/weekly-skill`、`W=/app/work`、`IN=/input`。始终先通读 `$IN/task.md` 与 `$IN/case.json`：题面是唯一权威，`output_contract` 决定 `result.json` 必须保留哪些字段，`case_id` 必须原样带入结果。

## 第 0 步：一条命令跑通（run）

```sh
python3 -B "$S/scripts/equations.py" run "$IN" --work "$W" --out /app/output/result.json
```

- `run` 依次完成：inspect → 按评分发现并抽取公式（`source-formulas` 优先，其次 `publisher-source` 等含 `<math>` 的 XML/`.txt`，失败自动尝试下一个；已有 `$W/formulas.json` 时复用）→ 运行 `eq_claims` 显式指标/条件核对（材料含显式数值指标或条件时写 `$W/claims_audit.json`，否则不写）→ 若 `$W/symbols.json`、`$W/checks.json`、`$W/derivation.json` 存在则重算三份报告，缺失且已抽到公式时自动起草诚实草稿（`auto_draft: true`，只摘录原文上下文、显式数值与公式结构，不写 `expected`）→ assemble 写 `result.json` → check-result 自查；选源、步骤、`auto_drafted`、`claims_audited` 与警告记入 `$W/run_report.json`。
- 顶层 try/except 捕获任何异常并写出兜底 `result.json`（`status=error`，契约字段保留在 `contract_check`，不填任何未核实值），退出码 0。先跑一次拿到诚实结果（自动草稿只是起点，缺齐全数值时状态多为 `partial`；完全无公式但材料含显式指标/条件时为 `partial` 且逐条记录在 `claims_audit`，连显式断言也没有时才为 `insufficient_evidence`），再按下列步骤核对、修订或覆盖 `$W` 文件并重跑同一条命令。

## 第 1 步：巡检材料

```sh
python3 -B "$S/scripts/equations.py" inspect "$IN" --work "$W"
```

- 结果为 `$W/inspection.json`，含每个文件的字节数、sha256、XML 内 `<math>` 节点数、CSV/TSV/JSON 可复算行数、PDF 列表。
- `availability.formula_representation`：是否存在真实 MathML 公式节点；`availability.recomputable_data_rows`：是否存在可复算的数值表；`pdf_files` 只登记，不做 OCR。
- `availability.tolerant_math_blocks`：XML 解析失败但容错扫描发现 `<math` 块时记录数量（同时计入 `formula_nodes` 并在 `warnings` 提示）；这种情况仍走分支 A，`extract` 会自动容错恢复并在每条公式加 `W_XML_RECOVERED`。
- `recommended_status` 取值与含义：
  - `ready`：公式节点与数值记录都有 → 走分支 A 全流程。
  - `partial_numeric_data_missing`：有公式节点但没有数值表 → 解析与解释公式，只对原文明确给出的数值做核验，否则在结果里说明是 `partial`。
  - `partial_formula_representation_missing`：有数值记录但没有公式表示 → 只核验显式指标与条件，公式推导与复算一律标 `partial` 或 `insufficient_evidence`。
  - `insufficient_evidence_for_formula_or_recompute`：两者都没有 → 只核对显式声明，推导/复算位置标 `partial` 或 `insufficient_evidence`，列出缺失对象与 handoff 点。
- `forbidden_actions`（始终有效）：不得从结果或叙述反推公式；不得以 0 填充未知或缺失值；不得把猜测的定义/推导写成原文所述事实。

## 第 2 步（分支 A）：有公式表示

1. 抽取公式（优先派生子集，保留分式/上下标/来源 id）：
   ```sh
   python3 -B "$S/scripts/equations.py" extract artifacts/source-formulas.xml --work "$W" --input "$IN"
   ```
   若不存在 `artifacts/source-formulas.xml`，改用 `artifacts/publisher-source.xml`；两者都没有则不要运行 extract，进入分支 B/C。XML 文本若以 `.txt` 扩展名提供（随包合成示例即如此），把上面的路径换成该 `.txt` 文件即可，识别与抽取逻辑相同。若 `source-formulas.xml` 抽取报 `E_NO_MATH`（无公式节点）或 `E_XML`（损坏且无法恢复），改用 `publisher-source.xml` 重试并核对来源 id；若抽取结果 `tolerant_parse=true`，说明 XML 被截断或损坏，已恢复 `recovered_count` 条公式（逐条带 `W_XML_RECOVERED`），把这一情况写入 `uncertainty`。
2. 审阅 `$W/formulas.json`：逐条检查 `latex`、`linear`、`eval_ready`、`truncated`、`line`（源 XML 行号）与 `diagnostics`。`eval_ready=false` 的公式（多格矩阵、二项式标记 `E_BINOMIAL`、超深扁平化 `E_TOO_DEEP`/`truncated=true`、分段、极限/求和、重音、文本或带单位表达式、多关系式等）只做 LaTeX 解释与符号说明，不猜测数值语义；在 `uncertainty` 写明原因。
3. 建符号表：先运行 `python3 -B "$S/scripts/equations.py" contexts "$IN" --formulas "$W/formulas.json" --work "$W"` 生成 `$W/contexts.json`（每个符号的 `file`/`locator`/`snippet`，含 `k_B`↔`k B`、`\kappa`↔`κ` 等变体），据此填 `locator` 与 `origin`；再以 `$S/assets/symbols.template.json` 为模板写 `$W/symbols.json`。定义、单位、范围、来源必须来自原文；原文未明确时 `origin` 写 `inferred` 或 `unspecified`，不得写 `stated`；`stated` 必须带可回查的 `locator`（`source_id` + `anchor`）。单位无量纲写 `"1"`。`π` 可省略或用 `common_knowledge`。若 `run` 已自动起草 `symbols.json`（`auto_draft: true`；定义句支持并列/复数，定义分句唯一括号单位与 `ranges from`/`∈`/不等式范围会写入 `unit`/`range`/`range_locator`），把 `origin_counts` 与每条 `locator.quote`/`example_value` 当作线索：核对 `stated` 的定义确为原文原句，`inferred` 补不到定义句就保留 `inferred`，`unspecified` 不强行改 `stated`。然后：
   ```sh
   python3 -B "$S/scripts/equations.py" symbols "$W/formulas.json" --table "$W/symbols.json" --work "$W"
   ```
   修复所有 `E_*`（如 `E_UNDEFINED`、`E_STATED_NO_LOCATOR`、`E_CONFLICT_DEFINITION`、`E_BAD_UNIT`）；`W_*` 无法消除时保留并在结果 `uncertainty`/`limitations` 说明。
4. 写数值核验：以 `$S/assets/checks.template.json` 为模板写 `$W/checks.json`。只代入原文给出的数值与单位（可换算单位，如 `kPa`、`nm`、`mPa s`、`u`）；不要为凑齐公式而编造输入；原文未给的输入就不写，脚本会给出 `insufficient_evidence` 并列出 `missing_symbols`。期望值必须来自原文的明确数值/表格；没有期望值时省略 `expected` 只做计算。`run` 自动起草的 `checks.json`（`auto_draft: true`，`id=auto-<source_id>`）只覆盖能从材料取到显式数值与单位的公式，附 `evidence` 定位且不写 `expected`，可作起点；其 `skipped` 列出缺值/缺单位的公式，不要为它们编造输入。然后：
   ```sh
   python3 -B "$S/scripts/equations.py" substitute "$W/formulas.json" --checks "$W/checks.json" --symbols "$W/symbols.json" --work "$W"
   ```
   逐条查看 `status` 与 `reason`：`fail` 按 `unit_mismatch`、`sign_mismatch`、`order_of_magnitude`、`value_mismatch` 解释，保留原始差异数值，不悄悄修正原文或改单位迁就结果。不等式/近似/恒等式同样可写 check：对 `<`、`<=`、`>`、`>=`、`≈`、`!=` 公式或设 `"mode": "identity"` 的等式，脚本比较两侧表达式并给出 `pass`/`relation_holds`（`=` 为 `both_sides_equal`）或 `fail`（`unit_mismatch`、`boundary_equal`、`relation_violated`、`values_equal_within_tolerance`、`value_mismatch` 等）；`∝` 仅为 `not_applicable`/`relation_not_comparable`。关系式 check 不需要 `expected`（写了会被忽略并记 `W_EXPECTED_IGNORED`）。
5. 写推导链（可选但推荐）：以 `$S/assets/derivation.template.json` 为模板写 `$W/derivation.json`，逐步记录 `claim`、`uses_formulas`、`symbols`、`justification`、`locator`、`assumptions`、`approximations`、`boundary_conditions` 与 `approximate`；只写能从原文/公式核对的步骤，不补编原文没有的推导。`run` 自动起草的 `derivation.json`（`auto_draft: true`）只复述源公式与依赖结构（`fNN`/`dNN`，并从源公式附近原文句子摘录带 `[locator]` 的 `assumptions`/`approximations`/`boundary_conditions`），可在此基础上补充真正由原文支持的推导步或直接沿用。然后运行：
   ```sh
   python3 -B "$S/scripts/equations.py" derive "$W/formulas.json" --symbols "$W/symbols.json" --steps "$W/derivation.json" --work "$W"
   ```
   检查 `$W/derivation_report.json` 的 `graph.order`、`graph.cycles` 与 `steps.findings`：`E_UNKNOWN_FORMULA`/`E_MISSING_CLAIM` 应尽量修复（`uses_formulas` 接受 `source_id`、`label`、去括号标号、大小写变体与 `formula-0001` 序号）；步骤的 `E_*`/`W_*` 是提示性检查，会写入 `status_reasons`/`uncertainty` 但不改变公式/符号/数值核验决定的总状态；无法修复时在 `uncertainty` 说明。若只想看公式依赖图，可省略 `--steps`。
6. 组装并自查：
   ```sh
   python3 -B "$S/scripts/equations.py" assemble "$IN/case.json" --work "$W" --out /app/output/result.json
   python3 -B "$S/scripts/equations.py" check-result /app/output/result.json --case "$IN/case.json"
   python3 -B "$S/scripts/equations.py" verify --work "$W" --input "$IN" --result /app/output/result.json
   ```
   `assemble` 自动读取 `$W/derivation.json` 与 `$W/derivation_report.json` 并写入 `analysis.derivation`、`evidence`（含 `formula_dependency`、`derivation_step`）与变化记录；契约字段名支持 `formulas`/`variables`/`numeric_checks`/`steps`/`dependencies` 及 `parsed_formulas`、`variable_explanations`、`consistency_checks`、`verification_checks`、`check_results`、`deduction_steps`、`derivation_chain` 等自动别名（含 `claims`/`explicit_claims`/`claim_table`→`claims_audit`），并对 `equation_latex_table`、`symbol_dictionary`、`substitution_results`、`change_records` 这类组合名做最长命中归一化模糊匹配（含 `*metric*`→`metrics`、`*condition*`→`conditions`、`*claims*`→`claims_audit`；匹配不到仍为 `null` 并列入缺失）；契约字段名不同也始终附带规范顶层键 `equations`（含 `line`/`locator`）、`symbols`、`checks`、`derivation`、`derivation_steps`、`formula_dependencies`。如需综合中文摘要或补充原文事实，写 `$W/analysis.json`（可覆盖 `summary`、`status`、`status_reasons`、`fields`、`evidence`、`uncertainty`、`limitations`、`change_log`）后重新 assemble。`check-result` 与 `verify` 都必须退出码 0；`verify` 还会重算并比对 `claims_audit.json`（无公式仅 claims 时给 note 而非报错）；若 `verify` 报摘要、重抽或 `derivation_report.json` 不一致，应修正 `$W` 下输入并重新运行对应步骤与 assemble，禁止手改 `result.json`。

## 第 3 步（分支 B）：有数值记录但无公式表示

- 不运行 extract；不要根据数值反推公式。
- 可运行 inspect 并在 `$W` 保留 `inspection.json`；`run` 会用 `eq_claims` 自动抄录材料中的显式指标/条件（带 `file#seg-N`/`#row-N`/`#路径` 定位与伴随条件，冲突不调和）到 `$W/claims_audit.json`，只核验显式指标、条件与声明（可用 `analysis.json` 的 `fields` 写入核对表；契约字段名 `claims`/`metrics`/`conditions` 可直接取到核对结果）。
- 如原文给出了明确的符号定义表，可手工写 `$W/symbols.json` 并用最小 `formulas.json`（无公式时不要伪造）——更简单的做法是直接通过 `analysis.json` 说明。
- assemble 会自动给出 `insufficient_evidence`（若存在显式符号表报告，或有 `claims_audit.json` 记录了显式指标/条件，则为 `partial`，并补齐 `equations=[]`、`symbol_table=[]` 与 `checks=not_applicable_no_formulas` 占位）；在 `uncertainty`、`limitations`、`status_reasons` 中列明缺少公式表示、无法复算的项目、需人工或补充材料（公式节点、逐项预测、原始数据）的 handoff 点。

## 第 4 步（分支 C）：既无公式也无逐项可复算数据

- 运行 `run "$IN" --work "$W" --out /app/output/result.json`（inspect + claims 核对 + assemble）：记录全部输入与 `inspection.json`，材料含显式指标/条件时写 `$W/claims_audit.json` 并自动给出 `partial`，没有显式断言时才给 `insufficient_evidence`；不要创建 `formulas.json` 或编造公式/数值。
- 核对结果优先采用 `claims_audit`（每条含 `locator`、`conditions` 与 `check.status`，冲突项在 `uncertainty` 说明）；只核对原文明确写出的指标、条件与断言，写入 `analysis.json` 的 `fields` 与 `summary`；`status` 至少为 `partial` 或 `insufficient_evidence`（按题面要求与材料实际情况选择），`status_reasons` 写明原因，`uncertainty`/`limitations` 说明缺失对象与不能完成的推导/复算。
- 参考 `assets/demo-absent/` 的合成示例（虚构材料，仅用于自测）。

## 人工 handoff 与不确定性记录

以下情况必须写入 `uncertainty`/`limitations`/`status_reasons`，而不是静默处理：仅有 PDF 或扫描件；XML 缺公式节点或命名空间异常；XML 截断或损坏经容错恢复（`tolerant_parse`/`W_XML_RECOVERED`）；公式嵌套过深被扁平化（`E_TOO_DEEP`）；推导链缺失、依赖成环或步骤含无法消除的告警；符号定义含糊、单位缺失或与公式量纲冲突；公式为结构型不可数值化；原文期望值与复算不一致；输入值缺失或来源存疑；题面字段无对应产物（填 `null` 并在 `missing_fields` 与说明中体现）。

## 预算与确定性

- 运行环境预算：64 次请求、900 秒、16384 tokens；脚本完全离线、仅用 Python 3.10+ 标准库，不联网、不写缓存。
- 全部中间文件放在 `$W`，最终结果写 `/app/output/result.json`；每次运行结果不含时间戳，重复运行字节一致，便于 `verify` 自查。
