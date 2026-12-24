# writing-latex 技能提交说明

> 说明：文中所有数字均来自本技能自带的虚构合成样例（`assets/sample_project`、`assets/sample_log.txt`、`assets/spec.json`、`assets/sample_authoring_plan.json`、`assets/sample_min/`）与 `tests/test_writing_latex_skill.py` 的真实自测输出，属于自造样例，不代表官方评分。样例文献库以纯文本 `assets/sample_project/refs_bib.txt` 随包保存，`demo` 与测试在临时副本中将其恢复为 `refs.bib` 后再审计，因此下列数字保持有效。

## 好任务

`product-arena-07-865de7e4`（Writing 13 · LaTeX Authoring and Compilation）要求代理在无 TeX 环境的约束下处理 LaTeX 写作与编译任务：既要在给定工程上修好源码并留下可复现的编译证据，也要能根据材料写出结构化、可编辑、受字数/模板/引用约束的稿件。现实难点集中在六点：

1. **可编译性**：模板与引擎选择、参考文献后端、多遍编译，以及从编译日志里把错误定位到文件与行号并给出错误类型与修复提示，而不是停在第一条报错。
2. **正确性**：数学模式（`x__i`、`x^2^3`、奇偶 `$`）、表格列数、交叉引用与标签重复、BibTeX 键与引用一致性、模板必选项（章节、宏包、环境、文件）。
3. **可交付性**：产出可继续编辑的源码，修改可追溯、可回滚；无论是自动修复基线还是代理直接写出的稿件，重跑同一入口都能被识别、采纳、审计与记录差异。
4. **写作合规**：正文字数与摘要字数上限、必选章节/模板项、引用全部有定义、正文数字能回溯到给定材料而不是编造。
5. **可复现性**：引擎、宏包/字体版本、命令与遍次记录清楚，换机可重放；无编译器时明确标注仅静态校验，不伪造编译成功；重复运行结果逐字节一致。
6. **契约与异构输入**：`case.json` 形态各异（嵌套契约、JSON-Schema 风格包装、嵌入单字符串 TeX、`resources.yaml` 相对路径、路径字段指向的项目目录、无输入工程只有材料与任务），需要对任意异常保持容错并始终写出诚实的 `result.json`。

## 好作品

`skills/writing-latex/` 提供离线、确定性的纯标准库工具链（Python 3.8+），入口在运行时读取 `/input/case.json` 与 `/input/task.md`、在 `/app/work` 工作、向 `/app/output/result.json` 写出保留 `case_id` 与全部 `output_contract` 字段的结果：

- **零参数主流程**（`latexcheck.py run`）：默认读取 `/input/case.json` 并写出 `/app/output/result.json` 及 `report.md`、`audit.json`、`plan.json`、`compile.json`、`log_report.json`、`references.json`、`writing_report.json`；启动即写入诚实的 `partial` 占位结果，顶层捕获任意异常后仍输出有效的 `blocked` 结果与原因。
- **两条交付路线自动判定**：发现输入工程时走修复基线 + 人工编辑采纳；未发现输入工程但 `/app/output/repaired/` 存在代理写出的 `.tex`（或 `/app/output` 顶层源码会被搬入 `repaired/`）时，按 `authored_deliverables` 直接采纳，生成 `manifest.json`/`changes.json`/`report.json` 并以重审完成验证（`delivered_project_audited`、`no_remaining_fixable`、`no_blocking_errors`、`manifest_generated`）。
- **容错发现**（`tex_case.py`）：解析 case 内的嵌入文件/日志/spec、路径字段指向的项目目录、`environment/resources.yaml`（相对其所在目录与父目录解析）、`/input` 与 `--input-dir` 扫描到的 `.tex`/日志与 `main.tex` 提示；嵌入文件与日志物化到工作目录；多文件项目与单字符串 TeX 项目均可处理。
- **静态审计**（`tex_scan.py` + `tex_rules.py` + `tex_lex.py` + `tex_bib.py`）：45 条规则码；词法层屏蔽注释、`\verb`、`\url`、verbatim 类环境与转义字符；逐文件跟踪数学/表格/环境栈与大括号；模板 spec 规范化并检测必选/禁用项。
- **日志归因**（`tex_log.py`）：支持经典 `! ...` + `l.NN` 与 `-file-line-error`；按括号文件栈归属文件，79 列折行拼接，启发式区分级联错误并指向根因 id；每条错误带 `kind`（11 类）与可操作 `hint`，并汇总 `error_by_kind`；告警按 12 种代码归类并给出 `rerun` / `bibtex` 建议；与源码核对 `line_verified`。
- **源保持可逆修复**（`tex_repair.py`）：6 条修复规则（转义正文特殊字符 `_ ^ &`、转义对齐环境外的 `&`、去重宏包、cleveref 调序、补宏包并去重、补 `\end{document}`），在原始行坐标上记录 `start/end/new/orig`，降序应用、升序反向回放可逐字节还原；保留 BOM 与 CRLF/LF；非源码文件原样复制并标注 `copied_verbatim`；`verify` 校验 manifest 哈希、反向回放、无剩余可修复项、无新增错误。
- **人工编辑采纳**（`run` 重跑）：已存在的 `/app/output/repaired/` 与自动基线不同的文件被保留，生成 `hand_edits.json`（统一差异、增删行数、字节对比），按交付树重生成 `manifest.json` 与 `changes.json` 引用，并用重审校验（`verification_ran`、`hand_edits_adopted`、`no_remaining_fixable`、`no_introduced_errors`、`manifest_regenerated`）。
- **从材料写作与结构化组稿**（`tex_write.py` + `brief`/`compose`/`writing` 子命令）：`brief` 汇总契约字段、材料文本、字数约束与发现结果并给出下一步；`compose_project` 把结构化 JSON 计划（标题/作者/语言/摘要/关键词/递归 `sections`（段落、子节、`equations`、`tables`、`figures`）/`bibliography`（entries 或 bib_text，bibtex/biber）/`packages`/`preamble`/`raw_end`）渲染为确定性的 `main.tex` 与 `.bib`，自动去重宏包、重排 cleveref、补 amsmath/booktabs/graphicx/biblatex/ctex，并拒绝越界主文件名；`build_writing_report` 给出 `title`/`abstract_text`、近似字数（含摘要，正文统计剔除 `thebibliography` 等参考文献块）、分节字数、`constraint_checks`（case.json 普通/嵌套/列表键与 task 文本的 max/min、范围、“不少于/不超过/字数：N 字”等总量或摘要限制，按分句判定 scope）、`checks`（标题/摘要/章节/结尾/模板/必选章节/引用定义/约束）、引用一致性、数字溯源 `numbers`+`source_mapping`（正文数字与材料/任务/case 文本比对，标出 `unverified`；逐项可回溯：`materials_files`、`number_map` 数字→核实/材料标签/稿件行号、`citation_map` 引用键→定义与位置、`section_map`、`tables`/`figures`/`equations`/`terms` 位置）与 `template_issues`。
- **构建计划、引用报告与结果发射**（`tex_build.py`）：按 spec > 魔数注释 > 宏包启发（fontspec/xeCJK/unicode-math → xelatex）推断引擎，按 biblatex 选项/`.bib`/`\bibitems` 推断参考文献后端，输出 diagnose → bibliography → build → resolve-references 步骤、latexmk 备选与输入 sha256 清单；`build_references_report` 给出引用/标签/文献库一致性报告（`writing-latex/references/1`）；`emit` 在嵌套池与 JSON-Schema 风格包装中解析 `output_contract`，按关键字自动填充（含 `main`、`main_tex`/`tex`/`source_tex`/`manuscript_content`、`fact_source_map`/`source_trace`/`provenance`、`word_count`（含 abstract 给摘要数，`word_count_details` 给总数+摘要+分节，`section_word_counts`/`words_per_section` 给分节列表）、`constraint_checks`/`requirements`、`constraint*`/`writing_report` 类、`title`/`abstract`/`language`/`metadata`/`sections`/`tables`/`figures`/`equations`、`document_class`/`packages`/`engine_version`/`pdf_file`/`warnings`/`checklist` 以及原有修复/日志/引用/状态字段）并保留 `case_id`，未匹配字段置空并列明；写作检查未通过时在 `uncertainty` 追加失败项；`fill` 子命令可在保留 `case_id` 的前提下补齐缺口并重算状态与报告。
- **真实编译诚实且确定性**：仅当计划引擎（或同族回退引擎）在 `PATH` 上且未传 `--no-compile` 时才实际编译：diagnose 先行，首遍日志已有错误立即停止，文献后端 bibtex/biber 缺失时跳过并记录 `bib_note` 而不误判失败，build 后仅在存在 rerun/未定义引用等信号时做 resolve-references（最多 3 遍，默认每步 60s 超时）；stdin 置空避免 TeX 交互卡死，只记录步骤、返回码、遍次、日志摘要与 `build/` 产物，不写耗时，并从日志横幅解析 `engine_version`（写入 `compile` 与 `environment`，无日志时为 `null`），工具缺失写 `attempted:false` + `reason`，`succeeded` 需真实运行、日志 0 错误且产出 PDF 三者同时成立。
- **CLI 与资料**：`latexcheck.py` 的 run/brief/compose/writing/fill/inspect/check/repair/verify/log/plan/emit/compare/demo；`SKILL.md` 以运行契约为先并给出零参数最短路径与两条作业路线；`references/rules.md` 与 `references/workflow.md` 完整记录规则码、spec 键、状态机、契约映射与作业流程。
- **虚构样例资产**：`assets/sample_project/`、`assets/sample_log.txt`、`assets/spec.json`、`assets/sample_authoring_plan.json` 均为自造虚构样例；样例文献库以纯文本 `assets/sample_project/refs_bib.txt` 保存（提交包仅接受白名单文本扩展名），`demo` 与测试在临时副本中将它恢复为 `refs.bib` 后再审计。

## 好效果

以下为合成样例实测（`demo` 与 `tests/test_writing_latex_skill.py`，45/45 通过）。对比数字来自技能内置 `compare` 的朴素基线与端到端自测（自造样例，非官方基准）：

| 维度 | 朴素基线 | 本技能 |
| --- | --- | --- |
| 静态审计 | 主文件 2 条错误、0 条带行号 | 3 文件 17 错误全部带文件+行号，3 告警 5 提示 |
| 日志归因 | 1 条错误、0 定位、0 告警 | 14 错误（11 根因+3 级联）、12 条定位核对、7 告警 |
| 契约回填 | 无自动填充 | 样例 8 字段 8/8；未知字段如实 `null` 并说明 |
| 写作约束与溯源 | 无 | 约束逐条 `observed/limit/passed`；数字可回溯到材料标签与稿件行号 |
| 确定性 | 未保证 | 重复运行 `result.json` 逐字节一致 |



- **静态审计**：朴素基线只扫主文件、只报 2 条错误（`ENV_COUNT_MISMATCH`、`REF_UNDEFINED`）、0 条带行号；完整实现扫 3 个文件，报 17 个错误（17 条全部带文件+行号）、3 个告警、5 个提示，识别 12 项可修复，门禁 `blocked`；子文件中的 `TEXT_SPECIAL_CHAR`、`ALIGN_TAB_OUTSIDE`、`DOUBLE_SCRIPT`、`MATH_DOLLAR_ODD` 与主文件中的表格多列、cleveref 顺序、模板缺失项均正确定位。
- **修复与验证**：12 处修改全部应用、0 处未应用；`verify` 四项检查（manifest_match、replay_match、no_remaining_fixable、no_introduced_errors）全部为 True；修复后剩余 3 个不可自动修复错误（表格多列、双下标、奇偶 `$`），`status` 如实为 `blocked` 并逐条列入 `manual_review`；两个不同目录的副本修复输出逐字节一致，且交付物不含本机绝对路径。
- **端到端主流程**：样例契约 8 字段 8/8 填满，`changes_applied` 为 12，日志报告 14 条错误、引用报告检出 2 个未定义引用，`--no-compile` 时 `compile.attempted` 为假并写明原因；在既有输出上人工修正 3 处剩余错误后重跑，2 个文件被识别为人工编辑，`hand_edits.json` 记录精确差异，5 项校验全真且状态转为 `complete`；嵌入单字符串 TeX、嵌套 JSON-Schema 契约、`resources.yaml` 相对路径、`fill` 补字段均验证通过；非法 JSON 与缺失 case 不崩溃且仍写出诚实结果。
- **从材料写作路线（合成样例）**：对仅有 `case.json`+`task.md`+`materials.txt` 的输入，`compose_project` 生成 3 节 + 1 子节 + 1 表 + 1 公式 + `main.tex`/`refs.bib`，写入两次逐字节一致，审计 0 错误门禁 `clean`；`run` 自动采纳 `authored_deliverables`，6 字段契约（`main`、`main_tex`、`fact_source_map`、`word_count`=51、`constraint_checks`、`summary`）6/6 填充，正文 51 词、摘要 11 词（正文统计剔除参考文献块）、两条约束（总量 ≤120、摘要 ≤60）全部通过，正文数字 1,250/4.5/42.0 溯源为已核实（`source_mapping.number_map` 给出材料标签与稿件行号）、表格与构造数字列入 `unverified` 供复核；两个独立输出目录运行的 `result.json` 逐字节一致；`writing` 子命令在 5 词上限样例上判失败（退出码 1）并列出未核实数字；`brief` 正确汇总契约字段、材料、约束与下一步；越界主文件名计划以退出码 2 拒绝。最小示例 `assets/sample_min/` 实测：`compose`+`run --no-compile` 得 `complete`、契约 6/6、`word_count`=42（摘要 11）、两条约束通过、3/3 数字核实（与 `SKILL.md` 最小调用示例一致）。
- **日志归因**：朴素基线只报 1 条错误、0 条定位、0 条告警；完整解析得到 14 条错误（11 根因 + 3 级联，级联正确挂在根因 id 上）、12 条定位且全部通过源码行核对、7 条告警覆盖 7 种代码，`error_by_kind` 覆盖 6 种错误类型且每条错误均有 `hint`，`rerun_suggested` 与 `bibtex_suggested` 均为真，定位错误数净增 +12。
- **契约发射**：6 字段契约 6/6 填满；加入无法映射字段时 3/4 填满、未知字段置 `null` 并列入 `unfilled_contract_fields`；`--fields` 与 `fill` 可补充自定义字段且保留原 `case_id`；`target_artifacts` 与实际产物（含 `plan.json`、`references.json`、`writing_report.json`）一致；新增自动填充映射（`source_tex`/`manuscript_content`、`source_trace`、`word_count_details`/`section_word_counts`、`title`/`abstract`/`language`、`document_class`/`packages`/`engine_version`/`pdf_file`、`tables`/`figures`/`equations`、`warnings`/`requirements`/`checklist`）均有单测覆盖，缺少写作报告或编译日志时返回未填充而不猜测。
- **健壮性与确定性**：CLI 退出码 0/1/2/3 均有测试覆盖；非空或位于项目内的输出目录、缺失项目、非法 JSON、缺失 case、未知主文件、BOM+CRLF 编码保留、`verify` 检出篡改等边界与错误路径均验证通过；`compile.json` 不含耗时字段，在脚本化工具桩上冒烟验证了 diagnose → bibliography → build 三步两遍成功产出 `build/main.log` 与 `build/main.pdf`，重复运行逐字节一致。

## 已知局限

- 仅静态分析；除非环境中确实存在 TeX 工具并真实运行成功，否则不声称已编译通过。
- 内置宏包/命令表有限，`CMD_UNKNOWN`、`PKG_UNKNOWN_FOR_ENV` 为提示性告警，可能误报；字数为近似统计，数字溯源为启发式复核线索，可能把引用编号/小整数列为未核实，也不构成造假证明。
- 自动修复仅覆盖 6 类规则；结构、数学、表格与引用类错误必须人工修改后重跑由技能采纳并记录。
- 发现逻辑为启发式；字段命名或包装极度特殊的 case 需要显式 `--project`/`--spec`/`--main`/`--input-dir` 覆盖，结果中的 `notes`/`warnings` 会说明实际选择。
- 日志解析依赖 79 列折行与启发式级联判定，异常多文件 jobname 需人工复核；不支持从任意自定义宏展开推断包。
- 非 UTF-8 项目文件报 `SOURCE_NOT_UTF8` 且不会被自动改写。
- 当前仓库共 29 个提交文件（文档、脚本与虚构样例，含 `assets/sample_min/` 4 个示例输入），均小于 500KB、总计约 0.39MB。
