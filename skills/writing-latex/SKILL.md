---
name: writing-latex
description: "面向 LaTeX 写作与编译任务：离线静态审计源码与模板要求（数学、表格、交叉引用、参考文献、文档结构），解析编译日志定位错误到文件与行号并区分级联根因，做源保持的最小可逆修复并反向回放验证，生成可复现构建计划，并按任意输出契约产出 result.json。触发场景：LaTeX、TeX、pdflatex、xelatex、latexmk、BibTeX、biber、编译报错、论文模板、Overleaf、.tex、.bib。English keywords include latex, tex, pdflatex, xelatex, lualatex, latexmk, bibtex, biber, latex compilation, compile log, tex log, paper template, manuscript, bibliography, cross-reference, tabular, math mode, offline linter, reproducible build."
---

# writing-latex

离线、确定性的 LaTeX 源码审计 / 日志归因 / 可逆修复 / 构建计划 / 结果发射工具集，仅依赖 Python 3.8+ 标准库（无需安装 TeX，也不访问网络）。

## 运行契约（Harness 优先）

- 运行目录：输入通常在 `/input`（`/input/case.json`、`/input/task.md`，以及按 `environment/resources.yaml` 相对其所在目录解析出的材料）；工作目录 `/app/work`；交付目录 `/app/output`。
- 本 Skill 安装目录为 `${SKILL_DIR}`（官方运行时为 `/skills/weekly-skill`，即本文件所在目录）。下文命令用 `${SKILL_DIR}` 指代实际安装路径，执行前可先 `SKILL_DIR="$(cd <本文件目录> && pwd)"`。
- 所有产物写入 `/app/output`，其中必须包含 `result.json`：保留 `case.json` 的 `case_id` 与 `output_contract` 全部字段（字段类型按契约给值，无法可靠填写的字段为 `null` 并在 `unfilled_contract_fields` 与 `uncertainty` 说明，绝不编造）。
- 只使用 `python3` 标准库；不假设存在 TeX 工具链；`run` 会先立刻保存一个诚实的 `partial` 版 `result.json`，再逐步改进并覆盖为最终结果。

## 一键默认流程（零参数）

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" run
```

默认参数：`--case /input/case.json --task /input/task.md --output /app/output --work /app/work`。它会依次：

1. 读取 `case.json`（容错：JSON 非法/缺失/根节点非对象也不崩溃，记为 uncertainty）；立刻写出初始 `partial` 的 `result.json`。
2. 容错发现输入：`case.json` 中的路径/目录提示、内嵌文件字典或字符串（单字符串 `.tex`、`name`+`content` 列表、多文件映射）、内嵌日志与 spec；`resources.yaml`（相对其目录解析）；目录树扫描（自动识别 `.tex`/`.bib`/日志/规范 JSON/模板 spec）；主文件取 `main`/`main_tex`/`main_file`/`entry` 或含 `\documentclass` 的最短候选。多文件与单文件工程均可处理。
3. 把工程复制到 `/app/work/project`，静态审计，写入 `/app/work/repair` 得到可逆修复基线。
4. 交付到 `/app/output`：`repaired/`（含全部工程文件，含图形与数据文件原样复制）、`changes.json`、`manifest.json`、`report.json`。
5. 若 `/app/output/repaired/` 已存在且与自动修复基线不同，将其视为**人工修复**保留：记录 `hand_edits.json`（逐文件 sha256 与 unified diff）、重新生成与交付树一致的 `manifest.json`，并重跑审计做人工修复验证（无剩余可修复项、无新增错误指纹）。
6. 生成 `plan.json`（引擎/参考文献后端/遍次）、`log_report.json`（发现的编译日志：根因/级联/告警/错误类别与提示）、`references.json`（引用-标签-文献一致性报告）、`audit.json`（最终审计）。
7. 真实编译（可选）：仅当构建计划所需工具（如 `pdflatex`/`bibtex` 或 `xelatex`/`biber`）确实在 PATH 中时，在 `/app/work/build/src` 拷贝上按 `plan.json` 步骤执行（每步默认 90s 超时），把真实日志/PDF 复制到 `/app/output/build/` 并写 `compile.json`；**工具缺失时不假装编译**，如实写 `attempted: false` + `reason`。可用 `--no-compile` 显式跳过。
8. 写出 `compile.json`、`report.md`、最终 `result.json`（含 `references`、`issues`、`compile`、`inputs`、`hand_edits`、`tex` 等）。任何异常都被顶层捕获，仍写出合法且诚实的 `result.json`（`status: blocked`、`error`、`uncertainty`）。成功写出 `result.json` 时退出码为 0。

常用覆盖参数：`--case`、`--task`、`--output`、`--work`、`--input-dir`（额外搜索目录）、`--project`（直接指定工程目录）、`--spec`、`--main`、`--log`、`--fields`、`--no-compile`、`--compile-timeout`。

## 结果状态与人工闭环 SOP

- `status` 只有三种且如实反映：`blocked`（无审计 / 仍有阻塞错误 / 验证失败 / 真实编译尝试后失败 / 管线异常）、`partial`（修复未验证或契约字段未填满）、`complete`（门禁非 blocked、验证通过、未发生失败的真实编译、契约字段全部非空）。
- 第一轮 `run` 后查看 `/app/output/result.json` 与 `/app/output/report.md`：
  - `manual_review` 列出全部不可自动修复的阻塞错误（file/line/code/message）。
  - 自动修复只覆盖 6 类安全规则（转义文本 `_^&`、转义对齐 `&`、去重宏包、cleveref 调序、补宏包、补 `\end{document}`），其余必须人工改源码。
- 人工修改：直接编辑 `/app/output/repaired/` 下的源码（保持 UTF-8 与换行风格），典型清单：`DOUBLE_SCRIPT` 用 `x_{i}` 加花括号；`MATH_DOLLAR_ODD` 补齐/修正 `$`；`TABULAR_TOO_MANY_COLS` 删除多余单元格或调整列格式；模板缺失项补章节/宏包/文件；引用类问题核对 `references.json`（未定义引用、重复标签、未用文献键）后改 `.tex`/`.bib`。**不要**只改 `/app/work` 或只改 `result.json`。
- 改完后重新执行同一 `run` 命令：工具保留已改文件，生成 `hand_edits.json`（含 unified diff 与行数统计），更新 manifest，基于重审结果如实更新 `status`。`changes.json` 始终保留自动修复基线的可回放记录（人工改动另见 `hand_edits.json`）。编码/结构与自动基线不一致时，验证方式从反向回放改为重审校验（`hand_edits_adopted`、`no_remaining_fixable`、`no_introduced_errors`、`manifest_regenerated`）。
- 契约字段补值：对确实无法自动映射的字段，把已核实的事实写入 JSON 文件后执行

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" fill --result /app/output/result.json --fields /tmp/fields.json
```

`fill` 保留 `case_id`（忽略篡改尝试并告警），合并值后重算 `contract_fill`、`unfilled_contract_fields`、`status` 与 `uncertainty`，并同步更新 `report.md`。若先 `fill` 后又改源码重跑 `run`，请同时传 `--fields /tmp/fields.json`（或重跑后再 `fill` 一次）。对没有可靠证据的字段保持 `null` 并写明原因，严禁臆造。
- 真实编译：有 TeX 时 `run` 自动尝试；也可手工执行 `plan` 步骤后用 `log` 解析，把日志放到 `/input` 或 `--log` 再 `run`。没有编译日志或未真实执行时，不得声称编译通过；`uncertainty` 会固定说明仅静态结果。

## result.json 要点

- 固定键：`schema`、`case_id`、`status`、`summary`、`target_artifacts`、`sources`、`changes`、`verification`、`plan`、`log`、`uncertainty`、`manual_review`、`environment`、`limitations`、`contract_source`、`contract_fields`、`contract_fill`、`unfilled_contract_fields`、`contract_warnings`、`references`、`issues`、`compile`；`run` 还附加 `inputs`、`hand_edits`、`tex`（交付主文件内容）。
- 契约字段检测：`output_contract` / `outputs` / `output` / `expected_output` / `expected_outputs` / `deliverables` / `result_schema` / `contract`；支持 dict、字符串列表、对象列表、`fields`/`required`/`properties` 包装器及 JSON-Schema 风格；`case_id` 可来自 `case_id`/`id`/`task_id`/`caseId` 或嵌套 `case`/`input`/`data` 对象。
- 输出 JSON：UTF-8 无 BOM、LF、键排序、相对路径；`result.json` 与 `report.md` 不嵌入本机绝对路径。

## 提供的文件

- `scripts/latexcheck.py` — CLI：`run`（harness 入口）、`fill`、`inspect`、`check`、`repair`、`verify`、`log`、`plan`、`emit`、`compare`、`demo`。
- `scripts/tex_case.py` — 容错输入发现（case 字段/内嵌文件与日志/spec、resources.yaml、目录扫描、项目文件清单）。
- `scripts/tex_scan.py` + `tex_rules.py` + `tex_lex.py` + `tex_bib.py` — 45 条规则码静态审计、模板 spec 规范化、词法屏蔽与 BibTeX 解析；含 `MAIN_NOT_FOUND` 保护。
- `scripts/tex_log.py` — 日志解析、文件栈归属、79 列折行拼接、级联归因、错误类别 `kind` 与修复提示 `hint`、`error_by_kind` 统计。
- `scripts/tex_repair.py` — 6 条源保持可逆修复规则，保留 BOM 与换行风格；反向回放与 manifest 哈希校验；非源码文件原样复制。
- `scripts/tex_build.py` — 引擎/参考文献后端推断、构建计划、引用一致性报告 `build_references_report`、契约解析/自动填充、`fill_result`、`render_report`、朴素基线对比。
- `references/rules.md` — 规则码、spec 键、修复规则、日志错误类别与告警码、result 状态与自动填充映射。
- `references/workflow.md` — 作业流程、人工修复清单、hand-edit 采纳与 fill 流程、限制。
- `assets/sample_project/`、`assets/sample_log.txt`、`assets/spec.json` — 自造虚构样例（非官方任务或评分集）。因提交包扩展名白名单，样例日志保存为 `assets/sample_log.txt`，样例文献库以 `assets/sample_project/refs_bib.txt` 保存（内容与 `.bib` 一致）；`demo` 与测试会在临时副本中恢复为 `log`/`refs.bib` 再审计。

## 其他子命令（按需）

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" demo --workdir /tmp/writing-latex-demo
python3 "${SKILL_DIR}/scripts/latexcheck.py" inspect --project /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" check   --project /app/output/repaired --fail-on warning
python3 "${SKILL_DIR}/scripts/latexcheck.py" repair  --project <dir> --out <fresh-out-dir> --verify
python3 "${SKILL_DIR}/scripts/latexcheck.py" verify  --out /app/output
python3 "${SKILL_DIR}/scripts/latexcheck.py" log     --log <file> --project /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" plan    --project /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" emit    --case /input/case.json --out /app/output/result.json --repair-out <out>
python3 "${SKILL_DIR}/scripts/latexcheck.py" compare --project <dir> --log <file>
```

退出码：`0` 成功（`run` 写出 result.json 即返回 0，状态以 `result.json` 为准）；`1` 仍有阻塞错误或验证失败（check/repair/verify/demo）；`3` 触发 `--fail-on warning` 或 `--fail-on-errors`；`2` 输入错误（stderr 为 `error: ...`）。

## 验证（自造样例实测）

- `demo`：静态审计 17 个错误 / 3 告警 / 5 提示，自动修复 12 项并四项验证全 True，剩余 3 个不可自动修复错误如实标为 `blocked` 并逐条列入 `manual_review`；日志解析 14 条错误（11 根因 + 3 级联）、12 条定位且通过源码核对、7 条告警，错误类别覆盖 `math_mode`/`table`/`undefined_environment`/`undefined_command`/`math_script`/`fatal`。
- `run` 合成 harness 流程：8 字段契约 8/8 填充；内嵌单字符串工程、resources.yaml、人工修复采纳、异常/缺失 case、`fill` 补值均有测试；引用报告可指出未定义引用/引用标签/重复标签与未用文献键。
- 仓库测试 `tests/test_writing_latex_skill.py` 共 36 个用例通过。

## 边界与限制

- 静态分析为主；只有真实执行了构建且日志无错误时才把 `compile.succeeded` 记为 true，否则如实标注原因。
- 内置宏包/命令表有限，`CMD_UNKNOWN`、`PKG_UNKNOWN_FOR_ENV` 为提示性告警，可能误报。
- 自动修复只覆盖 6 类规则；数学、表格、环境、引用与模板类问题需人工按 `manual_review` 修改后重跑 `run`。
- 人工修改后的验证基于重审（无剩余可修复项、无新增错误指纹）而非反向回放；自动基线仍可用 `verify` 回放。
- 日志解析基于 79 列折行与启发式级联判定，异常多文件 jobname 可能需人工复核；无法解析真实 TeX 宏展开。
- 非 UTF-8 源码报 `SOURCE_NOT_UTF8`，修复不会自动改写；`repaired/` 中该文件缺失会在 `report.json` 的 skipped 记录。
- 内置样例全部为自造虚构数据，不代表任何官方评分。
