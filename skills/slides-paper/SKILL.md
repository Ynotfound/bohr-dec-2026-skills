---
name: slides-paper
description: 把学术论文（Markdown / LaTeX / 纯文本 / JSON / PDF 文本层）转成可编辑的学术汇报 PPT：确定性抽取“问题—空白—方法—证据—限制—结论”主线，按页数预算与密度上限规划页面，用纯标准库生成 OOXML .pptx（含独立备注页与证据侧栏），并保留逐页证据映射（原文 span、精确引文、图表与 panel 定位），对示意图、悬空引用、补充引用、字体替换风险与预览降级如实披露。
keywords: [slides-paper, paper-to-slides, academic-presentation, pptx, ooxml, evidence-map, citation-traceability, speaker-notes, deterministic, offline]
---

# slides-paper

把一篇论文变成可提交的学术汇报演示，同时给出“每一页从论文哪里来”的逐页证据映射。全程纯 Python 标准库、离线、确定性（同一输入重复运行字节一致）。

## 何时使用

- 需要把论文/预印本整理成组会或会议汇报幻灯片（可编辑 `.pptx`），并希望每页要点、主张、数字都能回溯到原文。
- 需要控制页数预算与密度（标题/主张/要点长度、每页要点数），并处理长标题、超长句压缩且不改写数字与单位。
- 需要诚实区分示意图与实验数据图、处理悬空引用与补充材料引用、评估模板占位符缺口与字体替换风险。

## 快速开始

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/slides_paper.py" demo --out /tmp/slides-demo
python3 -B "$S/scripts/slides_paper.py" inspect --paper /input/paper.md
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output
python3 -B "$S/scripts/slides_paper.py" verify --dir /app/output
python3 -B "$S/scripts/slides_paper.py" version
```

`run` 可选参数：`--renderer auto|office|pdf|none`、`--template-pptx deck.pptx`、`--minutes N`、`--max-slides N`、`--audience "..."`、`--language auto|zh|en`。

## 输入与输出

- 输入：`case.json`（`case_id`、`paper`、可选 `template` / `template_pptx` / `constraints` / `output_contract`）；论文支持 `.md`、`.tex`、`.txt`、`.json`（`text` 字段）、`.pdf`（仅文本层朴素抽取，加密或无文本层时返回 `needs_input`）；模板为 JSON 版式说明或起始 `.pptx` 基线。
- 输出目录：`deck.pptx`、`outline.json`、`evidence_map.json`、`paper_index.json`、`paper_normalized.txt`、`analysis.json`、`naive_compare.json`、`render_record.json`、`preview.html`（无 LibreOffice 时的非 Office 兜底预览；有则 `preview.pdf`/`preview-*.png`）、`result.json`。
- `result.json` 保留 `case_id`，并包含 `status`（`complete` / `partial` / `needs_input`）、`mainline`、`slide_outline`、`evidence_map`、`render_record`、`deliverables`、`uncertainty`、`limitations`、`changes`、`verification`（V01–V15 自检）、`metrics` 与 `naive_comparison`。

## 质量与诚实性

- 15 项自检 V01–V15：pptx 包完整性、页与备注结构、备注质量、密度上限、引文精确性、数字+单位可追溯、证据映射一致、示意图/数据守卫、悬空与补充引用、预算与标题规则、模板/主题一致、字体替换风险一致、输出隐私、渲染记录诚实性、总检。
- 预览诚实：未取得 LibreOffice 渲染时只生成标注为“非 Office 渲染”的 `preview.html`，并记 `is_office_render=false` 与 `uncertainty(office_preview_unavailable)`。
- 不编造：角色缺失、占位符缺口、悬空引用、无法渲染都写入 `uncertainty` 并体现为 `partial` 或 `needs_input`；`verify --dir` 可对输出目录重新独立复核。

## 目录结构

- `scripts/slides_paper.py`：CLI 与管线编排；`sp_extract.py` 解析与索引；`sp_plan.py` 模板/约束/大纲与证据映射；`sp_pptx.py` OOXML 生成与基线读取；`sp_check.py` 预览、V01–V15、指标与朴素基线对照。
- `references/rules.md`：抽取、图表、密度、模板、渲染与状态规则；`references/contract.md`：命令、输入输出字段、V01–V15 与 `output_contract` 适配。
- `assets/`：自造虚构样例（`sample_paper.md`、`sample_case.json`、`sample_template.json`），仅用于演示与自测，不代表任何真实论文或官方评分。
- `../tests/test_slides_paper_skill.py`（仓库 `tests/`）：21 个 unittest 用例。

## 已知限制

- 主线、主张与要点由确定性抽取式启发式选出，不是语义证明；压缩只删子句并用 `…` 标注，不改写数字与单位。
- 不抽取或重绘论文图片，不嵌入字体；版式溢出为字号估算，最终排版请在 Office 中复核。
- PDF 仅支持文本层朴素抽取；扫描件或公式为图片的 PDF 会返回 `needs_input`，需先转文本。
- 未安装 LibreOffice 时只能得到 HTML 兜底预览（非像素级渲染）。
