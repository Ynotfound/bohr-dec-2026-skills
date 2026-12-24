---
name: writing-latex
description: "面向 LaTeX 写作与编译任务：离线静态审计源码与模板要求（数学、表格、交叉引用、参考文献、文档结构），解析编译日志定位错误到文件与行号并区分级联根因，做源保持的最小可逆修复并反向回放验证，从材料写作或结构化组稿，检查字数约束、模板、引用与数字溯源，生成可复现构建计划，并按任意输出契约产出 result.json。触发场景：LaTeX、TeX、pdflatex、xelatex、latexmk、BibTeX、biber、编译报错、论文模板、Overleaf、.tex、.bib、写论文、组稿、字数限制、摘要。English keywords include latex, tex, pdflatex, xelatex, lualatex, latexmk, bibtex, biber, latex compilation, compile log, tex log, paper template, manuscript, bibliography, cross-reference, tabular, math mode, offline linter, reproducible build, authoring, word count, fact source map."
---

# writing-latex

离线、确定性的 LaTeX 写作与编译工具集：静态审计 / 日志归因 / 可逆修复 / 从材料写作与结构化组稿 / 写作约束与数字溯源检查 / 构建计划 / 诚实编译 / 结果发射。仅依赖 Python 3.8+ 标准库，不访问网络，不需要安装 TeX。

## 运行契约（Harness 优先）

- 输入通常在 `/input`（`/input/case.json`、`/input/task.md` 及同目录材料，按 `environment/resources.yaml` 相对其所在目录解析）；工作目录 `/app/work`；交付目录 `/app/output`。
- 本 Skill 安装目录记为 `${SKILL_DIR}`（官方运行时为 `/skills/weekly-skill`，即本文件所在目录）。下文命令均可用 `SKILL_DIR="$(cd <本文件目录> && pwd)"` 取得实际路径。
- `/app/output/result.json` 必须保留 `case_id` 与 `output_contract` 的全部字段；无法可靠填写的字段为 `null` 并在 `unfilled_contract_fields` 与 `uncertainty` 说明，绝不编造。
- 所有脚本只写 `/app/output`、`/app/work` 或你指定的 `--out`；输出 JSON 为 UTF-8 无 BOM、LF、键排序、相对路径、无时间戳/随机数，同一输入重复运行逐字节一致。

## 最短路径（零参数 harness 入口）

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" run
```

默认参数：`--case /input/case.json --task /input/task.md --output /app/output --work /app/work`。一次运行依次完成：

1. 容错读取 `case.json`（非法 JSON/缺失/根非对象都不崩溃，记入 `uncertainty`），立刻写出诚实 `partial` 占位 `result.json`。
2. 容错发现输入：case 路径/目录提示、内嵌文件（单字符串 `.tex`、`name`+`content` 列表、多文件映射）、内嵌日志与 spec、`resources.yaml`（相对其目录解析）、`/input` 目录树扫描、`--input-dir`、`--project` 覆盖；主文件取 `main`/`main_tex`/`main_file`/`entry` 或含 `\documentclass` 的最短候选。
3. **两条交付路线自动判定**：
   - 发现输入工程 → 复制到 `/app/work/project`，审计后自动修复，交付 `/app/output/repaired/` 基线；若 `/app/output/repaired/` 已有你的手改文件则保留并生成 `hand_edits.json`（sha256 + unified diff + 行数）。
   - 没有输入工程但 `/app/output/repaired/` 下已有你写的 `.tex`（或 `/app/output` 顶层有 `.tex/.bib/.sty/.cls/.bst` 会被搬入 `repaired/`）→ 作为 `authored_deliverables` 直接采纳：审计、生成 `manifest.json`/`changes.json`/`report.json`，重审验证并进入后续全部步骤。
4. 生成 `plan.json`、`log_report.json`（发现的日志或真实编译日志）、`references.json`、`writing_report.json`（字数/摘要/约束/结构/引用/数字溯源）、`audit.json`。
5. 真实编译（诚实且确定性）：仅当计划引擎（或同族回退引擎）确实在 `PATH` 中才在 `/app/work/build/src` 拷贝上执行：diagnose → （有 bibtex/biber 且存在才执行）bibliography → build，必要时 resolve-references（最多 3 遍，默认每步 60s 超时）；首遍日志已有错误立即停止。`compile.succeeded` 仅在真实运行且日志 0 错误且产出 PDF 时为 true；工具缺失写 `attempted:false` + `reason`，不伪造成功；`compile.json` 不记录耗时，重复运行一致。`--no-compile` 可显式跳过。
6. 写出 `compile.json`、`report.md`、最终 `result.json`；任何异常由顶层捕获，仍写出合法诚实的 `result.json`（`status: blocked` / `error` / `uncertainty`，退出码 0）。

常用覆盖参数：`--case`、`--task`、`--output`、`--work`、`--input-dir`、`--project`、`--spec`、`--main`、`--log`、`--fields`、`--no-compile`、`--compile-timeout`。

## 两条作业路线（按 case 判断）

- **A. 修复既有工程**：`run` → 读 `result.json` 的 `manual_review` 与 `report.md` → 直接编辑 `/app/output/repaired/` 下的源码（保持 UTF-8/换行风格）→ 重跑同一 `run`（手改被采纳并记录 `hand_edits.json`，状态与验证按重审更新）。常见人工项：`DOUBLE_SCRIPT` 改 `x_{i}`、`MATH_DOLLAR_ODD` 补 `$`、`TABULAR_TOO_MANY_COLS` 调整列格式/单元格、模板缺项、引用与 `.bib` 不一致。
- **B. 从材料写作/重写**：先 `brief` 看契约字段、材料、约束与日志；把稿件写到 `/app/output/repaired/`（可手写，或用 `compose --plan` 从结构化 JSON 生成确定性的 `main.tex`+`refs.bib`）；`run` 会采纳并审计。必须包含 `\documentclass`、`\begin{document}`、`\end{document}`；表格/公式/引用/参考文献键与正文一致。根据 `writing_report.json` 的 `constraint_checks`、`checks`、`numbers.unverified` 与 `manual_review` 修改后重跑；需要时 `fill` 补契约字段。
- **自动修复边界**：只覆盖 6 类安全规则（转义正文 `_ ^ &`、转义对齐 `&`、去重宏包、cleveref 调序、补宏包、补 `\end{document}`）；其余必须人工改源码后重跑。**不要**只改 `/app/work` 或只改 `result.json`。
- **状态语义**：`blocked`（无审计 / 剩余阻塞错误 / 验证失败 / 真实编译尝试失败 / 管线异常）、`partial`（未验证或契约字段未填满）、`complete`（门禁非 blocked、验证通过、无失败的真实编译、契约字段全非空）。输出文件：`result.json`、`report.md`、`audit.json`、`plan.json`、`compile.json`、`log_report.json`、`references.json`、`writing_report.json`、`repaired/`、`manifest.json`、`changes.json`、`report.json`（有修复/交付时）以及 `hand_edits.json`（确有手改时）。

## 写作检查（`writing` 子命令与 `run` 内置）

- `title`/`abstract_text`：抽取的标题与清理后的摘要文本；`word_count`：去注释/命令参数后的近似字数（`latin_words`、`cjk_chars`、`total_words`、`chars`，并给出 `abstract` 字数），正文统计剔除 `thebibliography` 等参考文献块，避免书目条目虚增篇幅；`sections` 给出各章节字数。
- `constraint_checks`：从 `case.json`（键名含 word/char/length/token 等；支持 `{"words": {"max": 120, "min": 80}}` 这类嵌套上下限与 `constraints` 列表项）与 `task.md`（如 at most / no more than / no longer than / at least / 80-120 words / 不超过 / 不少于 / 至少 / 字数：N 字；按分句判断 abstract 或摘要范围）抽取总量与摘要上下限，逐条给出 `observed`、`limit`、`passed` 与 `source`。
- `checks`：`has_title`、`has_abstract`、`has_sections`、`has_end_document`、`no_template_violations`、`required_sections`、`citations_defined` 及每条 `constraint_*`；`ok` 为全部通过。
- `numbers` + `source_mapping`：正文数字与材料/任务/case 文本比对，列出 `unverified` 供复核（启发式，不证明造假）；`source_mapping` 逐项可回溯：`materials_files`/`materials_chars`、`number_map`（数字 → 是否核实、材料标签 `sources`、稿件中的 `occurrences` 文件+行）、`citation_map`（引用键 → 定义位置 `defined_in` 与引用位置）、`section_map`（标题/文件/行/字数）、`tables`/`figures`/`equations` 位置、`terms` 术语定义与 `verified_ratio`，可直接填入 `fact_source_map`/`source_trace` 类契约字段。
- `citations`：正文引用键、`.bib` 键、`\bibitem` 与未定义键；`template_issues` 来自审计的 `TEMPLATE_*`。

## result.json 要点

- 固定键：`schema`、`case_id`、`status`、`summary`、`target_artifacts`、`sources`、`changes`、`verification`、`plan`、`log`、`uncertainty`、`manual_review`、`environment`、`limitations`、`contract_source`、`contract_fields`、`contract_fill`、`unfilled_contract_fields`、`contract_warnings`、`references`、`issues`、`compile`、`inputs`（含 `delivery_mode: input_project|authored_deliverables`、`materials`、`constraints`）、`hand_edits`、`tex`（交付主文件全文）、`writing`（写作报告精简版）。`environment.engine_version` 与 `compile.engine_version` 仅在拿到真实编译日志横幅时解析并记录引擎版本，否则为 `null`；写作检查未通过时 `uncertainty` 追加失败检查名列表。
- 契约字段自动填充覆盖：`main`（主文件名）、`main_tex`/`tex`/`source_tex`/`manuscript_content` 类（交付主文件全文，先于 `sources` 匹配）、`repaired_project_dir`/`change_log`/`verification_report`/`build_plan`/`log_findings`/`references_report`/`issue_list`/`summary`、`fact_source_map`/`source_map`/`source_trace`/`provenance` 类（逐项 `source_mapping`）、`word_count`（总数；含 abstract 给摘要数；`word_count_details` 给总数+摘要+分节；`section_word_counts`/`words_per_section` 给分节列表）、`constraint_checks`/`requirements`（约束与必选章节）、`constraint*`/`writing_report` 类（写作报告）、`title`/`abstract`/`language`/`metadata`/`sections`/`tables`/`figures`/`equations`、`document_class`/`packages`/`engine_version`/`pdf_file`/`warnings`/`checklist`、`compile*`、`environment`、`status`、`uncertainty`、`manual_review` 等；未匹配字段保持 `null`，用 `fill` 补值并保留 `case_id`：

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" fill --result /app/output/result.json --fields /tmp/fields.json
```

## 常用子命令

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" brief   --case /input/case.json --task /input/task.md --input-dir /input
python3 "${SKILL_DIR}/scripts/latexcheck.py" compose --plan /tmp/plan.json --out /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" writing --project /app/output/repaired --materials /input/materials.txt --case /input/case.json --task /input/task.md
python3 "${SKILL_DIR}/scripts/latexcheck.py" run --no-compile
python3 "${SKILL_DIR}/scripts/latexcheck.py" inspect --project /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" check   --project /app/output/repaired --fail-on warning
python3 "${SKILL_DIR}/scripts/latexcheck.py" repair  --project <dir> --out <fresh-out-dir> --verify
python3 "${SKILL_DIR}/scripts/latexcheck.py" verify  --out /app/output
python3 "${SKILL_DIR}/scripts/latexcheck.py" log     --log <file> --project /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" plan    --project /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" emit    --case /input/case.json --out /app/output/result.json --repair-out <out>
python3 "${SKILL_DIR}/scripts/latexcheck.py" demo    --workdir /tmp/writing-latex-demo
python3 "${SKILL_DIR}/scripts/latexcheck.py" compare --project <dir> --log <file>
```

`brief` 输出契约字段/材料/约束/发现的摘要（`--json` 可存盘）；`compose` 接受结构化计划（标题、作者、语言、摘要、关键词、`sections`（段落/子节/`equations`/`tables`/`figures`，递归）、`bibliography`（entries 或 bib_text，backend bibtex/biber）、`packages`、`preamble`、`raw_end`），自动去重宏包、重排 cleveref、补 amsmath/booktabs/graphicx/biblatex/ctex，输出确定性的 `.tex` 与 `.bib`；`writing` 独立检查任意工程。退出码：`0` 成功（`run` 写出 result.json 即 0，状态看 `result.json`）；`1` 阻塞错误/验证失败/写作检查未通过；`3` `--fail-on warning` 或 `--fail-on-errors`；`2` 输入错误（stderr `error: ...`）。

## 最小调用示例（示意输出，自造示例数据）

输入（`assets/sample_min/` 内随包提供）：`case.json` 要求 6 个契约字段并限制 `words <= 60`、`abstract_words <= 30`；`task.md` 为写作要求；`materials.txt` 给出 1,250 samples / 4.5 percent / 42 units；`plan.json` 是结构化组稿计划（标题、摘要、2 节）。以下为示例数据与示意输出，不代表官方评分。

```sh
SKILL_DIR=/skills/weekly-skill
python3 "${SKILL_DIR}/scripts/latexcheck.py" compose --plan "${SKILL_DIR}/assets/sample_min/plan.json" --out /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" run --case "${SKILL_DIR}/assets/sample_min/case.json" --task "${SKILL_DIR}/assets/sample_min/task.md" --input-dir "${SKILL_DIR}/assets/sample_min" --no-compile
```

示意输出（摘录自示例运行生成的 `result.json`，标注为示例，实际数值以运行结果为准）：

```json
{
  "schema": "writing-latex/result/1",
  "case_id": "sample-min-001",
  "status": "complete",
  "contract_fill": {"total": 6, "filled": 6, "missing": []},
  "main": "main.tex",
  "word_count": 42,
  "environment": {"engine": "pdflatex", "engine_source": "default", "engine_version": null},
  "constraint_checks": [
    {"scope": "total", "op": "max", "kind": "words", "observed": 42, "limit": 60, "passed": true, "source": "case.json:limits/words"},
    {"scope": "abstract", "op": "max", "kind": "words", "observed": 11, "limit": 30, "passed": true, "source": "case.json:limits/abstract_words"}
  ],
  "fact_source_map": {"numbers_total": 3, "numbers_verified": 3, "verified_ratio": 1.0,
                      "number_map": [{"number": "1250", "verified": true, "sources": ["task.md", "materials.txt", "plan.json"]}]}
}
```

## 提供的文件

- `scripts/latexcheck.py` — CLI：`run`、`brief`、`compose`、`writing`、`fill`、`inspect`、`check`、`repair`、`verify`、`log`、`plan`、`emit`、`compare`、`demo`。
- `scripts/tex_write.py` — 材料收集、约束抽取、结构化组稿 `compose_project`、写作报告 `build_writing_report`/`compact_writing`、`brief_digest`/`render_brief`。
- `scripts/tex_case.py` — 容错输入发现；`scripts/tex_scan.py` + `tex_rules.py` + `tex_lex.py` + `tex_bib.py` — 45 条规则码静态审计、模板 spec 规范化、词法屏蔽、BibTeX 解析；`scripts/tex_log.py` — 日志解析与级联归因；`scripts/tex_repair.py` — 6 条源保持可逆修复与验证。
- `scripts/tex_build.py` — 引擎/文献后端推断、构建计划、引用报告、契约解析与自动填充、`fill_result`、`render_report`、朴素基线对比。
- `references/rules.md` — 规则码、spec 键、修复规则、日志类别/告警码、自动填充映射；`references/workflow.md` — 两条作业路线、人工修复清单、约束与写作检查说明、限制。
- `assets/sample_project/`、`assets/sample_log.txt`、`assets/spec.json`、`assets/sample_authoring_plan.json`、`assets/sample_min/`（最小调用示例：`case.json`、`task.md`、`materials.txt`、`plan.json`）— 自造虚构样例（非官方任务或评分集）。因扩展名白名单，样例日志保存为 `assets/sample_log.txt`、文献库为 `assets/sample_project/refs_bib.txt`（内容等同 `.bib`）；`demo`/测试在临时副本恢复为 `log`/`refs.bib`。

## 验证（自造样例实测）

- `demo`：静态审计 17 错误 / 3 告警 / 5 提示，12 项自动修复且四项验证全 True，剩余 3 个不可自动修复错误如实 `blocked` 并列入 `manual_review`；日志 14 错误（11 根因 + 3 级联）、12 条定位核对、7 告警。
- 合成写作样例（测试内自造）：`compose` 生成 3 节 + 1 子节 + 1 表 + 1 公式 + 2 文件的工程，审计 0 错误门禁 `clean`，两次生成字节一致；`run` 采纳 `authored_deliverables` 后 6 字段契约 6/6 填充（`main`、`main_tex`、`fact_source_map`、`word_count`=51、`constraint_checks`=2 条、`summary`），正文 51 词、摘要 11 词（正文统计剔除参考文献块），两个独立输出目录的 `result.json` 逐字节一致；`writing` 在 5 词上限样例上正确判失败并列出未核实数字。
- 仓库测试 `tests/test_writing_latex_skill.py` 共 45 个用例通过（含修复/日志/契约/边界测试，以及组稿/写作/路线 B/编译确定性、自动填充扩展、嵌套/列表/范围/中文约束、参考文献剔除与逐项溯源、引擎版本解析与报告写作检查段测试）。

## 边界与限制

- 静态分析为主；只有真实执行构建且日志 0 错误并产出 PDF 才把 `compile.succeeded` 记为 true。
- 内置宏包/命令表有限，`CMD_UNKNOWN`、`PKG_UNKNOWN_FOR_ENV` 为提示性告警；字数与数字溯源为启发式近似，需结合原文复核。
- 自动修复只覆盖 6 类规则；数学、表格、环境、引用与模板类问题需人工修改后重跑。
- 人工修改/直接写作的验证为审计重审（无剩余可修复项、无阻塞错误、manifest 生成）而非反向回放。
- 日志解析基于 79 列折行与启发式级联判定，异常多文件 jobname 需人工复核；无法展开真实 TeX 宏。
- 非 UTF-8 源码报 `SOURCE_NOT_UTF8`，修复不会自动改写。
- 内置样例全部为自造虚构数据，不代表官方评分。
