---
name: writing-hedging-remove
description: 科研写作·去除稿件中的冗余防御性表达。在保留事实、数字、引用、必要局限、阴性结果、作者建议与锁定范围的前提下，识别并最小化删改英文/中文科研稿件中的空泛铺垫、防御性套话、夸大后撤回与堆叠模糊限定，输出可追溯的修订稿、变更记录、证据与不确定性，并附带 verify 自检与朴素基线对照。Keywords - academic writing, hedging removal, defensive expressions, manuscript revision, minimal edit, evidence traceability, deterministic self-check.
---

# writing-hedging-remove

科研写作修订技能：去除稿件中冗余、无信息量的防御性/模糊限定表达，同时守住科学边界与证据强度。

## 适用场景

- 输入为一份科研稿件（英文或中文），可附带研究记录（research_notes）与编辑要求（editorial_requirements）。
- 目标是减少空泛铺垫、防御性套话、夸大后撤回、堆叠模糊限定与重复弱化，但不删除阴性结果、设计局限、作者建议，不改动锁定章节、逐字文本、引号内容与授权范围之外的段落。
- 输出保持题目的输出契约字段，并附带完整变更记录、证据索引、状态与不确定性。

## 输入与输出契约

- 约定输入：`/input/case.json`，可选材料目录 `/input/materials/`；工作目录 `/app/work`；结果写入 `/app/output/result.json`。运行时以题目/环境给出的实际契约与路径为准（Harbor 环境下本技能安装于 `/skills/weekly-skill`）。
- 输入字段兼容别名：稿件可为 `draft` / `manuscript` / `text` 等；记录可为 `research_notes` / `records` 等；要求可为 `editorial_requirements` / `editorial` / `instructions` 等；输出契约为 `output_contract` / `contract`。`materials/` 下的草稿、记录、编辑说明文件会被自动归类读取。
- 输出字段：`case_id`、`result.text`、`result.changes[]`、`result.kept[]`、`evidence[]`、`status`、`uncertainties[]`。若契约要求额外字段（如模板字段或 `required_fields`），脚本保留并填入可用值，未填字段列入 `uncertainties`。
- `status` 取值：`complete`（无待复核项）、`partial`（存在需人工复核项，`uncertainties` 非空）、`needs_review`、`incomplete`。

## 工具与命令

仅依赖 Python 3.10+ 标准库，离线、确定性、稳定排序、UTF-8 无 BOM 输出。入口为 `scripts/hedge_scan.py`（包装 `hx_cli.py`）。

```bash
python -B /skills/weekly-skill/scripts/hedge_scan.py inspect /input/case.json
python -B /skills/weekly-skill/scripts/hedge_scan.py audit /input/case.json --out /app/work/audit
# 人工复核 uncertainties / review 项后，将最终结果保存为 /app/output/result.json
python -B /skills/weekly-skill/scripts/hedge_scan.py verify /input/case.json /app/output/result.json --report /app/work/verify.json
python -B /skills/weekly-skill/scripts/hedge_scan.py demo /tmp/hx-demo
```

- `inspect`：输出输入概览（句数、章节、记录条数、权限、计数、不确定性与契约）。
- `audit`：在 `--out` 目录写入 `plan.json`、`plan.md`、`draft_trimmed.txt`、`result.draft.json`；`status=complete` 且无 review 项时可将 `result.draft.json` 作为结果，否则按 `uncertainties` 逐条复核修订。
- `verify`：校验结果 JSON；退出码 0 通过、1 校验失败、2 输入错误；报告含 `checks[]`、`errors[]`、`warnings[]`、`stats`。
- `demo`：运行 `assets/` 下两个自造虚构样例，输出方法稿与朴素基线的对比报告。

## 编辑策略（核心算法）

1. 保护层（优先于删改）：锁定章节、逐字保留文本、引号内片段；授权范围外的章节/句子；阴性结果、设计局限、作者建议；与 research_notes 匹配的记录（词元包含率 + 数字重叠评分）。受保护句只允许去除纯填充前缀，其余保持原样。
2. 空泛填充与铺垫（F/C 规则，如 `It is important to note that`、`值得注意的是`）：仅删除该片段并修正大小写与空格。
3. 无事实承载的防御性套话（V 规则，如 `Other unmeasured factors may...`、`These results should be interpreted with caution.`、`future studies are needed...`）：整句删除，并在 changes/evidence 中记录删除依据与 absence 证据。
4. 夸大后撤回（OC1/OC2，如 `prove ... ; however, this may not hold`）：删除撤回从句，按 SOFTEN_MAP 收窄为证据支持范围（`prove`→`indicate`、`for all patients`→`for the patients analyzed` 等）；若收窄后仍含不安全表述，或句中有数字/引用/记录匹配，则转为 `review` 并写入 `uncertainties`。
5. 堆叠模糊限定（多条 soft hedge 同句）与相邻重复弱化（retraction tail）：保留必要边界，能删的重复弱化句删除，其余标记观察。
6. 所有改动为保持原文偏移的最小编辑；`result.changes[]` 记录原文片段、修订片段、动作、原因与证据引用；未改动句进入 `result.kept[]`；`evidence[]` 含记录引用 `R*`、规则 `RULE-*` 与缺位证据 `A*`。

## 复核要点

- 先 `inspect` 再 `audit`；关注 `uncertainties` 与 `action=review` 的句子，人工收窄夸大表述并核对研究记录，不要凭空改写。
- 必跑 `verify` 且要求 `errors` 为空；`warnings`（如残余候选、clean 稿被改动、状态与不确定性不一致）需人工确认后处理。
- 不得以“去防御”为名删除阴性结果、样本或设计局限、作者建议、引号内文字、锁定章节、数字与引用。

## 已知限制与异常处理

- 规则驱动：跨句指代、反讽、复杂从句中的撤回结构可能仅标记为 `review` 而不自动改写；中英混合长句的分句可能不理想，需要人工复核。
- 输入 JSON 非法、缺少稿件或路径不存在时，向 stderr 输出 `error: ...` 并以退出码 2 结束，不猜测内容。
- 未提供 research_notes 时仅依赖稿件线索保护科学表述，并在 `uncertainties` 中说明。
- `assets/` 中样例均为自造虚构内容，仅用于自测，不代表官方评分或官方样例。

## 参考文件

- `references/rules.md`：规则编号、保护类别与示例。
- `references/workflow.md`：完整流程、输出结构、校验项与排错。
- `assets/demo_case.json`、`assets/demo_case_clean.json`：自造虚构演示样例。
