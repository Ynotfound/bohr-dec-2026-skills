---
name: writing-latex
description: "面向 LaTeX 写作与编译任务：离线静态审计源码与模板要求（数学、表格、交叉引用、参考文献、文档结构），解析编译日志定位错误到文件与行号并区分级联根因，做源保持的最小可逆修复并反向回放验证，生成可复现构建计划，并按任意输出契约产出 result.json。触发场景：LaTeX、TeX、pdflatex、xelatex、latexmk、BibTeX、biber、编译报错、论文模板、Overleaf、.tex、.bib。English keywords include latex, tex, pdflatex, xelatex, lualatex, latexmk, bibtex, biber, latex compilation, compile log, tex log, paper template, manuscript, bibliography, cross-reference, tabular, math mode, offline linter, reproducible build."
---

# writing-latex

离线、确定性的 LaTeX 源码审计 / 日志归因 / 可逆修复 / 构建计划 / 结果发射工具集，仅依赖 Python 3.10+ 标准库。

## 适用场景

- 任务给出一份或多份 `.tex` / `.bib` 源码、论文模板要求或编译日志，要求修好可编译性、保证数学/表格/交叉引用/参考文献正确、交付可编辑源码或可复现构建步骤。
- 需要把审计与修复结论按任务自己的 `output_contract` 写入 `result.json`（保留 `case_id` 与全部契约字段）。
- 不依赖本机安装 TeX；若运行环境确有工具链，可用生成的构建计划真实编译并把日志回灌 `log` 子命令。

## 提供的文件

- `scripts/latexcheck.py` — 命令行入口（inspect / check / repair / verify / log / plan / emit / compare / demo）。
- `scripts/tex_scan.py` — 源码静态扫描器；`tex_rules.py` 规则表（45 条规则码）与模板 spec 规范化；`tex_lex.py` 词法屏蔽；`tex_bib.py` BibTeX 解析。
- `scripts/tex_log.py` — TeX 日志解析（经典 `! ... l.NN` 与 `-file-line-error`），文件栈归属、79 列折行拼接、级联归类、源码核对。
- `scripts/tex_repair.py` — 源保持最小修复（去重宏包、cleveref 调序、补宏包、补 `\end{document}`），保留 BOM 与换行风格；反向回放与 manifest 哈希校验。
- `scripts/tex_build.py` — 引擎/参考文献后端推断、构建计划、契约解析与自动填充、朴素基线对比。
- `references/rules.md` — 规则码、spec 键、修复规则、日志告警码、result 状态与自动填充映射。
- `references/workflow.md` — 面向任务的完整作业流程与限制。
- `assets/sample_project/`、`assets/sample_log.txt`、`assets/spec.json` — 自造虚构样例（非官方任务或评分集），用于自检与演示。受提交包文本扩展名白名单限制，样例编译日志保存为 `assets/sample_log.txt`，样例文献库以纯文本 `assets/sample_project/refs_bib.txt` 保存（内容与 `.bib` 完全一致）；`demo` 与测试会把样例工程复制到临时目录并把该文件恢复为 `refs.bib` 后再审计，若直接对样例目录运行 `check` 请先自行复制并改名。

## 快速开始

```sh
python /skills/weekly-skill/scripts/latexcheck.py demo --workdir /tmp/writing-latex-demo
python /skills/weekly-skill/scripts/latexcheck.py check  --project /input/project --spec /tmp/spec.json
python /skills/weekly-skill/scripts/latexcheck.py repair --project /input/project --spec /tmp/spec.json --out /tmp/writing-latex-out --verify
python /skills/weekly-skill/scripts/latexcheck.py log    --log /input/main.log --project /tmp/writing-latex-out/repaired
python /skills/weekly-skill/scripts/latexcheck.py plan   --project /tmp/writing-latex-out/repaired --json /tmp/writing-latex-out/plan.json
python /skills/weekly-skill/scripts/latexcheck.py emit   --case /input/case.json --out /tmp/writing-latex-out/result.json --repair-out /tmp/writing-latex-out --plan /tmp/writing-latex-out/plan.json --log /input/main.log --spec /tmp/spec.json
```

退出码：`0` 成功；`1` 仍有阻塞错误（check）；`3` 触发 `--fail-on warning`（check）或 `--fail-on-errors`（log）；`2` 输入错误（stderr 报 `error: ...`）。`repair --out` 必须是项目树之外的新目录或空目录。

## 工作流（摘要）

1. 读任务描述、`/input` 文件与资源清单，确定主文件、模板要求、引擎与参考文献方式，可核查的要求编码为 spec JSON（键见 `references/rules.md`）。
2. `inspect` / `check` 获取带文件与行号的静态问题清单（数学、表格列数、环境配对、交叉引用、文献键、模板必选项等）。
3. `repair --verify` 自动修复可修复项并生成 `repaired/`、`changes.json`、`manifest.json`、`report.json`；`verify` 校验哈希一致、反向回放、无剩余可修复项、无新增错误。
4. 剩余不可自动修复错误列入 `manual_review`（file / line / message / evidence），需人工改源码后重新审计。
5. 如有真实编译日志用 `log` 归因（根因、级联、告警、是否需重跑 / bibtex）；有 TeX 时按 `plan` 的步骤真实构建。
6. `emit` 按 `case.json` 的 `output_contract` 生成 `result.json`：保留 `case_id` 与全部契约字段；无法自动填充的字段为 `null` 并列入 `unfilled_contract_fields` 与 `uncertainty`；`--fields` 可补充显式值。

## result.json 要点

- `status` 只有三种且如实反映：`blocked`（无审计 / 仍有阻塞错误 / 验证失败）、`partial`（修复未验证或契约字段未填满）、`complete`（门禁通过且字段填满）。
- 固定包含 `case_id`、`status`、`summary`、`changes`、`verification`、`target_artifacts`、`sources`、`plan`、`log`、`manual_review`、`uncertainty`、`environment`、`limitations`、`contract_fields`、`contract_fill`、`unfilled_contract_fields`、`contract_warnings`。
- 输出 JSON 使用 UTF-8 无 BOM、LF、按键排序、相对路径，不嵌入本机绝对路径。

## 验证

- 自造样例实测（`demo`，见 `SUBMISSION.md`）：静态审计 17 个错误 / 3 告警 / 5 提示，可修复 10 项全部修复并验证通过，剩余 5 个需人工处理的错误如实标为 `blocked`；日志解析 14 条错误（11 根因 + 3 级联）、12 条定位且经源码核对、7 条告警。
- 仓库测试 `tests/test_writing_latex_skill.py`（25 个用例）覆盖正常、边界、错误输入与确定性。

## 边界与限制

- 仅静态分析；除非提供真实日志，不声称编译成功。
- 内置宏包 / 命令表有限，`CMD_UNKNOWN`、`PKG_UNKNOWN_FOR_ENV` 为提示性告警，可能误报。
- 自动修复只覆盖 4 类规则，其余问题给出文件与行号由人工修改。
- 日志解析基于 79 列折行与启发式级联判定，异常多文件 jobname 可能需人工复核。
- 非 UTF-8 源码报 `SOURCE_NOT_UTF8` 且不自动改写。
- 内置样例全部为自造虚构数据，不代表任何官方评分。
