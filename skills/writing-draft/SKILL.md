---
name: writing-draft
description: "基于实验记录、数据表、图注、笔记与参考文献撰写可逐条回溯的科研论文初稿：抽取带定位的证据卡，把每句论断绑定到具体材料与文献，按章节编译成可编辑稿件，检查数值、单位、样本量、引用、章节一致性与 output_contract 字段，缺口显式标注而不编造。Use for evidence-traceable manuscript drafting from research materials with claim-to-source mapping, numeric/citation consistency checks, explicit gap markers and a contract-valid result.json."
---

# Writing Draft · 证据可追溯科研论文成稿

把研究材料写成一份可编辑、可逐条回溯的论文稿，而不是让模型凭记忆补全。流程：读实际输入 → 抽证据卡（数值/单位/样本量/统计量/文献/原句 + 定位）→ 写带标记的草稿 → 编译成干净稿件与契约结果 → 机器复核数字、引用、章节与契约 → 留痕与缺口。以下 Python 3.10+ 脚本离线运行，只依赖标准库。规则细节见 [references/workflow.md](references/workflow.md) 与 [references/checks.md](references/checks.md)，虚构示例在 `assets/`。

## 1. 先读实际输入

1. 打开并通读 `/input/task.md` 与 `/input/case.json`。它们是任务要求，**不是**证据来源，不要从 task.md 抄数字。列出 `/input` 下所有文件（pdf/docx/csv/xlsx/md/txt/json 等）。
2. 运行 `inspect` 查看结构：`case_id`、`output_contract` 字段、任务提到的章节、材料卡概况、参考文献、材料冲突、同目录文件：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/paperdraft.py" inspect /input/case.json
```

3. 非文本材料先用运行环境中已有工具转成文本放到 `/app/work`（PDF 文本工具、ocr、读取 docx 的 XML 等），再用 `cards --extra FILE` 纳入；不要凭文件名猜内容，也不要把领域标签当成事实。
4. 以题面为准：如果任务不是整篇论文（例如改稿、引用核对、双语或结构化产物），脚本仍负责证据抽取、一致性与契约校验，产物形状按题面组织。

## 2. 抽取证据卡

```sh
python3 -B "$S/scripts/paperdraft.py" cards /input/case.json --out /app/work/cards.json --list
```

- 每张卡有 `id`（E001…）、`kind`（number/stat/passage/note/caption/row/reference）、`raw`、`value`、`unit`、`context`、`source` 与 `locator`（JSON 路径 + 字符区间）。`--list` 打印紧凑清单，`cards.json` 存完整卡。
- `summary.material_conflicts` 列出同语境互相矛盾的数值（例：记录 41.8% 而图注 42.3%）。必须写入缺口并保留两者，不得替你选边。
- 文献卡按 `ref_key` 索引；`missing_fields` 标出材料未给出的 year/doi 等，**不得补造**。
- 材料目录中的 `.md/.txt/.csv/.tsv/.json` 会自动纳入（`case.json`、`task.md` 除外）；其他文件用 `--extra`。

## 3. 写带标记的草稿 `/app/work/draft.md`

用 Markdown 写稿：首行 `# 标题`，每节 `## 章节`。正文只使用 cards 中出现的数值、单位、样本量与结论。编译时处理三类标记：

| 标记 | 含义 | 编译结果 |
| --- | --- | --- |
| `[E012]`、`[E012,E015]` | 本句论断由这些证据卡支撑 | 从正文移除，记入 evidence_map |
| `[@R1]`、`[@R1; @R3]` | 引用这些文献卡 | 数字制 `[1,3]` 或作者-年份制 |
| `[[GAP: 原因]]` | 材料缺证据或需人工确认 | 保留为可见 `[GAP: 原因]` 并记入 gaps |

写作要求：

1. 含数值、单位、样本量、统计量的句子必须带能覆盖这些数值的 `[E###]`；引用文献的句子带 `[@key]`。
2. 材料没有的数值、p 值、误差、文献、DOI、年份一律不编；缺就写 `[[GAP: ...]]` 或省略，不要用常识补齐。
3. 结果段只陈述材料给出的观察；因果措辞（proves/causes/导致）只在材料有对照或机制证据时使用，否则用 "is consistent with / may"。
4. 章节按题面与学科模板组织（Abstract/Introduction/Methods/Results/Discussion/Conclusion/Limitations/Data availability/References 或中文对应章节）；参考文献列表默认由 `build` 依据被引文献卡自动生成，不要在草稿里手写假条目。
5. 草稿可反复修改，改后重跑 `build` 与 `check`；证据不足时先交 `status: partial` 的诚实结果，再迭代补全。

## 4. 编译并写出契约结果

在 `/app/work/notes.json` 写配置（虚构示例见 `assets/sample_notes.json`）：

- `contract_values`：把 output_contract 字段映射为值。可用令牌：`@manuscript`、`@abstract`、`@sections`、`@references`、`@cited_references`、`@evidence_map`、`@fact_source_map`、`@checks`、`@gaps`、`@open_questions`、`@status`、`@sources`、`@uncertainty`、`@needs_human_review`、`@changes`、`@title`、`@case_id`、`@all_references`。
- `sections_required`：强制检查的章节名（`abstract`、`introduction`、`methods`、`results`、`discussion`、`conclusion`、`limitations`、`data_availability`、`references`… 或自定义标题词）。不填时从题面关键词自动识别；识别不到则不强加模板。
- `cite_style`：`numeric`（默认）或 `author-year`；另有 `gaps`、`uncertainty`、`needs_human_review`、`changes`、`ignore_abbreviations`、`title`、`keywords`。

```sh
python3 -B "$S/scripts/paperdraft.py" build --case /input/case.json \
  --cards /app/work/cards.json --draft /app/work/draft.md \
  --notes /app/work/notes.json --out /app/output
```

写出 `manuscript.md`（干净可编辑稿，无 `[E###]`/`[@]` 残留，`[GAP: ...]` 保留）、`result.json`、`evidence_map.json`、`check_report.json`。`result.json` 保留 `case_id` 与 output_contract 全部字段：notes 未指定的字段按字段名自动映射（例如 `manuscript*`→稿件、`abstract`→摘要、`*section*`→章节列表、`*reference*`→被引文献、`*evidence/fact/claim*`→证据映射、`*gap/open_question/limitation*`→缺口、`*status*`→状态）；仍无法映射的字段写 `null` 并在 `uncertainty` 说明，**不要编造内容**。`contract_fill` 记录每个字段的填法来源（notes/auto/missing）。

## 5. 复核与自查

```sh
python3 -B "$S/scripts/paperdraft.py" check --case /input/case.json \
  --cards /app/work/cards.json --result /app/output/result.json
python3 -B "$S/scripts/paperdraft.py" verify --case /input/case.json \
  --cards /app/work/cards.json --draft /app/work/draft.md \
  --notes /app/work/notes.json --out /app/output
```

- `check` 校验契约字段是否齐全非空、`case_id` 是否一致、`status` 合法性、有无残留标记，并重新运行稿件检查；存在 high 级问题退出码为 1。按 finding 逐条修正 draft/notes 后重跑。
- `verify` 在临时目录重建并逐字节比对四个产物，确认可复现。
- 关键 finding（详见 [references/checks.md](references/checks.md)）：`UNSOURCED_NUMBER`（稿件数字不在任何证据卡）、`UNIT_MISMATCH`、`EVIDENCE_UNRESOLVED`、`CITATION_UNRESOLVED`、`SECTION_MISSING`、`ABSTRACT_NUMBER_UNSUPPORTED`、`SAMPLE_SIZE_VARIANTS`、`MATERIAL_CONFLICT`、`CONTRACT_FIELD_MISSING/EMPTY`、`MARKER_RESIDUAL`、`REFERENCE_FIELD_MISSING`。
- 收尾人工检查：摘要每个数字都能在结果/方法找到；结果与图表数值一致；局限段写明材料限制；`needs_human_review` 与 `gaps` 非空时 `status` 不能写 `complete`；`/app/output/result.json` 可被 JSON 解析且保留原 `case_id`。

## 6. 异常处置

| 情况 | 处置 |
| --- | --- |
| `output_contract` 形状特殊或未找到 | `inspect` 输出原样列出；以 task.md 字段要求为准写入 `notes.contract_values`；`check` 仍校验 `case_id` 与残留标记 |
| 材料为空或极少 | `cards` 给出 0 卡诊断；稿件只写模板与 `[[GAP: ...]]`，`status` 为 `partial`/`needs_review`，不编造数据 |
| 材料互相矛盾 | `MATERIAL_CONFLICT` 自动写入 `gaps`；草稿两种数值都保留并加 `[[GAP: 请确认]]` |
| 文献缺 DOI/年份 | 记为 `REFERENCE_FIELD_MISSING`，照实渲染（如 `(n.d.)`），不补造 |
| 文献/证据标记打错 | `EVIDENCE_UNRESOLVED` / `CITATION_UNRESOLVED`（high）；核对 `--list` 修正标记 |
| 材料只有 pdf/docx/图片 | 先转为文本（可用环境 PDF/OCR/Office 工具），再 `cards --extra` 或放入 `/input` 扫描范围 |
| 时间/预算不足 | 先 `build` 一部分章节 + 全部契约字段（未知字段 `null` + uncertainty）落盘 `partial`，再增量补全 |

## 7. 文件与演示

- `scripts/paperdraft.py`：入口（inspect / cards / build / check / verify / demo）；`pd_io.py`、`pd_extract.py`、`pd_check.py`、`pd_build.py`、`pd_demo.py` 为标准库模块。
- `references/workflow.md`：标记与 notes 字段、自动映射表、契约形状解析、产物说明；`references/checks.md`：finding 码、数值匹配/冲突窗口/追溯率算法与边界。
- `assets/`：**虚构**示例（合成土壤实验），仅用于演示与自测，不代表任何官方案例。
- 演示（全部输出为虚构样例，离线确定性）：

```sh
python3 -B "$S/scripts/paperdraft.py" demo /app/work/demo
```

对照虚构基线（模板补全、无标记）与本流程在未来源数字、未解析引用、缺章节、样本量冲突、材料矛盾是否上报、论断可追溯率等指标上的差别。详见 `SUBMISSION.md`。
