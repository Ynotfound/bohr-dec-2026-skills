# writing-latex 技能提交说明

> 说明：文中所有数字均来自本技能自带的虚构合成样例（`assets/sample_project`、`assets/sample_log.txt`、`assets/spec.json`）上的真实自测输出与 25 个单元测试，属于自造样例，不代表官方评分。样例文献库以纯文本 `assets/sample_project/refs_bib.txt` 随包保存，`demo` 与测试在临时副本中将其恢复为 `refs.bib` 后再审计，因此下列数字保持有效。

## 好任务

`product-arena-07-865de7e4`（Writing 13 · LaTeX Authoring and Compilation）要求代理在无 TeX 环境的约束下处理 LaTeX 写作与编译任务，现实难点集中在四点：

1. **可编译性**：模板与引擎选择、参考文献后端、多遍编译，以及从编译日志里把错误定位到文件与行号并找出根因，而不是停在第一条报错。
2. **正确性**：数学模式（`x__i`、`x^2^3`、奇偶 `$`）、表格列数、交叉引用与标签重复、BibTeX 键与引用一致性、模板必选项（章节、宏包、环境、文件）。
3. **可交付性**：产出可继续编辑的源码，修改可追溯、可回滚，不能被不可逆重写破坏。
4. **可复现性**：引擎、宏包/字体版本、命令与遍次记录清楚，换机可重放。

任务既有明确的自动评分抓手（错误定位、修复正确性、契约字段完整、构建步骤可复现），又保留开放空间（修复策略、报告结构、是否真实编译），适合考察代理的工程判断与诚实性。

## 好作品

`skills/writing-latex/` 提供离线、确定性的纯标准库工具链（Python 3.10+）：

- **静态审计**（`tex_scan.py` + `tex_rules.py` + `tex_lex.py` + `tex_bib.py`）：45 条规则码；词法层屏蔽注释、`\verb`、`\url`、verbatim 类环境与转义字符，避免误报；逐文件跟踪数学/表格/环境栈与大括号；模板 spec 规范化并检测必选/禁用项。
- **日志归因**（`tex_log.py`）：同时支持经典 `! ...` + `l.NN` 与 `-file-line-error`；按括号文件栈归属文件，79 列折行拼接，启发式区分级联错误并指向根因 id，告警按 12 种代码归类并给出 `rerun` / `bibtex` 建议；与源码核对 `line_verified`。
- **源保持可逆修复**（`tex_repair.py`）：4 条修复规则（去重宏包、cleveref 调序、补宏包并去重、补 `\end{document}`），在原始行坐标上记录 `start/end/new/orig`，降序应用、升序反向回放可逐字节还原；保留 BOM 与 CRLF/LF；`verify` 校验 manifest 哈希、反向回放、无剩余可修复项、无新增错误。
- **构建计划与结果发射**（`tex_build.py`）：按 spec > 魔数注释 > 宏包启发（fontspec/xeCJK/unicode-math → xelatex）推断引擎，按 biblatex 选项/`.bib`/`\bibitems` 推断参考文献后端，输出 diagnose → bibliography → build → resolve-references 步骤、latexmk 备选与输入 sha256 清单；`emit` 解析任意形态的 `output_contract`（dict / 列表 / 包装器），按关键字自动填充并保留 `case_id`，未匹配字段置空并列明。
- **CLI 与资料**：`latexcheck.py` 的 inspect/check/repair/verify/log/plan/emit/compare/demo；`references/rules.md` 与 `references/workflow.md` 完整记录规则码、spec 键、状态机与作业流程。
- **虚构样例资产**：`assets/sample_project/`、`assets/sample_log.txt`、`assets/spec.json` 均为自造虚构样例；样例文献库以纯文本 `assets/sample_project/refs_bib.txt` 保存（提交包仅接受白名单文本扩展名），`demo` 与测试在临时副本中将它恢复为 `refs.bib` 后再审计。

## 好效果

以下为合成样例实测（`demo` 与 `tests/test_writing_latex_skill.py`，25/25 通过）：

- **静态审计**：朴素基线只扫主文件、只报 2 条错误（`ENV_COUNT_MISMATCH`、`REF_UNDEFINED`）、0 条带行号；完整实现扫 3 个文件，报 17 个错误（17 条全部带文件+行号）、3 个告警、5 个提示，识别 10 项可修复，门禁 `blocked`；子文件中的 `TEXT_SPECIAL_CHAR`、`ALIGN_TAB_OUTSIDE`、`DOUBLE_SCRIPT`、`MATH_DOLLAR_ODD` 与主文件中的表格多列、cleveref 顺序、模板缺失项均正确定位。
- **修复与验证**：10 处修改全部应用、0 处未应用；`verify` 四项检查（manifest_match、replay_match、no_remaining_fixable、no_introduced_errors）全部为 True；修复后剩余 5 个不可自动修复错误（数学、表格、环境、重复标签），`status` 如实为 `blocked` 并逐条列入 `manual_review`；两个不同目录的副本修复输出逐字节一致，且交付物不含本机绝对路径。
- **日志归因**：朴素基线只报 1 条错误、0 条定位、0 条告警；完整解析得到 14 条错误（11 根因 + 3 级联，级联正确挂在根因 id 上）、12 条定位且全部通过源码行核对、7 条告警覆盖 7 种代码，`rerun_suggested` 与 `bibtex_suggested` 均为真，定位错误数净增 +12。
- **契约发射**：6 字段契约 6/6 填满；加入无法映射字段时 3/4 填满、未知字段置 `null` 并列入 `unfilled_contract_fields`；`--fields` 显式值可补充自定义字段；`target_artifacts` 与实际产物（含 `plan.json`）一致。
- **健壮性**：CLI 退出码 0/1/2/3 均有测试覆盖；非空或位于项目内的输出目录、缺失项目、非法 JSON、未知主文件、BOM+CRLF 编码保留、`verify` 检出篡改等边界与错误路径均验证通过。

## 已知局限

- 仅静态分析；除非提供真实编译日志，不声称已编译通过。
- 内置宏包/命令表有限，`CMD_UNKNOWN`、`PKG_UNKNOWN_FOR_ENV` 为提示性告警，可能误报。
- 自动修复仅覆盖 4 类规则；结构、数学、表格与引用类错误必须人工修改。
- 日志解析依赖 79 列折行与启发式级联判定，异常多文件 jobname 需人工复核；不支持从任意自定义宏展开推断包。
- 非 UTF-8 项目文件报 `SOURCE_NOT_UTF8` 且不会被自动改写。
