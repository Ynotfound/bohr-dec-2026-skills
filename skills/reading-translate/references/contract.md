# 输出契约与交付核对 · reading-translate

## 1. 运行约定

- Skill 安装在 `/skills/weekly-skill`；输入为 `/input/case.json` 与 `/input/task.md`（及题面指定的材料目录）；在 `/app/work` 工作，最终交付写入 `/app/output/result.json`。
- 题面与 `case.json` 的 `output_contract` 是唯一权威契约；本文件给出默认结构与映射方式。
- 所有脚本只依赖 Python 3.10+ 标准库，离线运行，输出 UTF-8 无 BOM、`\n` 换行、键序稳定。

## 2. result.json 结构（build-result 产出）

`build-result` 先深拷贝 `case.json` 的全部字段（含 `output_contract`、`materials`、`language` 等），再写入以下审计字段：

| 字段 | 内容 |
| --- | --- |
| `case_id` | 优先取审计报告中的 `case_id`，否则取 case 原有的 `case_id`/`id`，都没有时为 `unknown-case`（应在 `uncertainty.notes` 说明）。 |
| `status` / `status_reason` | `ok` / `partial` / `untranslated` 及一句计数说明。 |
| `translation.paragraphs[]` | 每段：`id`、`kind`、`section`、`page`、`draft_id`、`alignment`、`confidence`、`source`、`target`、`spans`、`terms`、`issues`、`basis`（确定性判定依据，见 rules 3.2）。`target` 为空表示漏译。 |
| `translation.glossary[]` | 每个术语：`source`、`target`、`aliases`、`forbidden`、`note`、`occurrences_in_source`、`aligned_paragraphs`、`rendered_ok`、`missing`、`forbidden_hits`、`untranslated_paragraphs`。 |
| `translation.untranslated` / `extra_draft` / `extra_draft_blocks` | 漏译段号、多余译文块 id 及其文本。 |
| `issues[]` | 全部问题：`id`、`paragraph`、`code`、`severity`、`category`、`detail`、`evidence.{source,target}`。 |
| `evidence` | `source`（段数/页数/删除的页眉页脚/断词合并数）、`draft`（块数/中文比例/重复块）、`alignment`（每对段号、方式、共享锚点数、置信度）、`summary`（全部指标）。 |
| `uncertainty` | `human_review[]`（`issue_id`、`paragraph`、`code`、`severity`、`heuristic`、`action`）、`heuristic_codes`、`notes`。 |
| `sources` | 工具名与版本、报告 schema、报告状态。 |
| `change_log` | 生成方式与合并记录。 |
| `contract_check` | 当 `output_contract` 声明必需字段时给出：`required_fields`（归一化后的字段名列表）、`present`（输出中存在的字段，支持 `a.b` 点号路径）、`missing`（未满足字段）、`aliased`（由别名自动补齐的字段）。必需字段可写在 `output_contract.required_fields`（列表或 `{"字段名": "说明"}` 字典）、`output_contract.fields`（列表）、`output_contract` 本身（列表）或 case 顶层 `required_fields`（列表）。缺失字段同时追加到 `uncertainty.notes` 与 `change_log`。 |

关键指标（`evidence.summary`）：`aligned_pairs`、`anchor_pairs`、`context_pairs`、`untranslated`、`extra_draft`、`errors`、`warnings`、`infos`、`term_requirements`、`term_ok`、`term_consistency`、`protected_spans_source`、`protected_spans_preserved`、`protected_recall`、`protected_by_category`。

## 3. 与 output_contract 的差异处理

1. 若 `output_contract` 要求的字段名已被上述字段覆盖，`build-result` 会按固定别名表自动补齐并记入 `contract_check.aliased` 与 `change_log`：`paragraphs` / `bilingual` / `bilingual_paragraphs` / `bilingual_pairs` / `translated_paragraphs` / `paragraph_translations` / `translation_paragraphs` / `translations` / `aligned_paragraphs` / `paragraph_pairs` / `parallel_paragraphs` / `translation_pairs` → `translation.paragraphs`；`glossary` / `glossary_terms` / `glossary_table` / `glossary_entries` / `term_table` / `term_glossary` / `terms` → `translation.glossary`；`issue_list` / `problems` → `issues`；`uncertainties` → `uncertainty`；`human_review` / `review_items` → `uncertainty.human_review`；`uncertainty_notes` → `uncertainty.notes`；`summary` / `metrics` / `statistics` / `evidence_summary` → `evidence.summary`；`alignment` / `alignment_pairs` → `evidence.alignment`；`source_evidence` → `evidence.source`；`untranslated` / `untranslated_paragraphs` → `translation.untranslated`。`output_contract` 的必需字段可写在 `required_fields`（列表或字典键）、`fields`（列表）、`output_contract` 列表本身或顶层 `required_fields`；`contract_required()` 统一归一化。别名只在目标字段缺失时生效；若自动口径不符合题意，可在 `extra.json` 中显式提供同名字段覆盖并说明。
2. 若要求额外字段（如 `translated_title`、`term_table`、`answer_notes`、`page_map`）或题面要求回答问题，把值写入 `extra.json`，再执行 `build-result case.json report.json result.json --extra extra.json`；`extra` 中的键会覆盖同名默认键、追加新键，并记入 `change_log`。问答建议写成 `{"answer_notes": [{"question": "...", "answer": "...", "evidence": ["P003"]}]}`，`evidence` 引用段号或原文短句，无法确认时写明 `uncertain`。
3. 不在别名表中的必需字段不会被猜测生成：它们出现在 `contract_check.missing` 中并写入 `uncertainty.notes`，必须用 `extra.json` 显式提供，或在 `uncertainty.notes` 说明为何缺失。
4. `case_id` 必须与 `/input/case.json` 一致（或使用题面指定的编号格式）；报告生成后不要手改 `issues` 与 `summary`，改了会被 `verify` 发现。
5. 不得删除 `case.json` 原有字段，不得写入账号凭据或密钥。`case.json` 内嵌术语表可直接作为 `check` 的术语表参数；没有术语表时传 `none`（或先用 `suggest-glossary` 建候选表并人工填入 `target`）。

## 4. 未译与不确定标注

- 未翻译段落：`target` 留空、产生 `UNTRANSLATED`，状态至少为 `partial`；禁止用摘要或改写填充。该段 `basis` 写明没有对齐的译文块且未编造内容。
- 无法判断处：译文正文保留 `【待核：原文片段】`，并在 `uncertainty.notes` 写明原文位置、两种可能读法与依据缺口；需要人工裁决的问题会进入 `human_review`。
- 启发式标记（`NEG_*`、`HEDGE_*`、`ACRONYM_*`、`LANG_SUSPECT`）即使人工确认无误，也保留在 `issues` 中并在 `notes` 说明为何接受，不伪装成零问题。
- 扫描件/无文字层：记录不可读页码到 `uncertainty.notes` 与 `change_log`，只交付可读范围。
- 问答与依据：题面若要求在翻译之外回答问题或给出依据，回答用 `extra.json` 经 `--extra` 并入 `result.json`；每条回答附可回查依据（段号 `Pxxx`、原文短句或 `=== PAGE n ===` 页码），依据不足时明确标注无法确定并写入 `uncertainty.notes`，不得编造原文没有的结论。
- 区间翻译：题面只要求翻译摘要、某节或某几页时，只交付该区间段落并在 `uncertainty.notes` 或 `extra.json` 写明范围，不擅自补全未要求的段落。
- `build-result` 自动写入的 `uncertainty.notes`：漏译段号与“未编造内容”说明、多余译文块、剩余 error 数、术语表为空或条目错误；这些内容来自报告本身，不得手改报告后直接交付。
- `selfcheck result.json [--case case.json]`：退出码 0 表示 `case_id` 匹配、契约字段齐全、状态与段落/问题计数自洽；退出码 3 时按 `checks` 逐条修正（例如 `status=ok` 却有空译文段或 error 问题）。

## 5. 命令与退出码

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/rt_cli.py" extract paper.pdf work/source.txt
python3 -B "$S/scripts/rt_cli.py" segment source.txt work/segments.json
python3 -B "$S/scripts/rt_cli.py" suggest-glossary source.txt work/glossary_candidates.json [--min-count 2] [--max-terms 60] [--existing work/glossary.json]
python3 -B "$S/scripts/rt_cli.py" worksheet source.txt work/glossary.json work/worksheet.md [--skeleton work/draft_skeleton.txt] [--case-id CASE]
python3 -B "$S/scripts/rt_cli.py" check source.txt draft.txt glossary.json work/report.json --case-id CASE
python3 -B "$S/scripts/rt_cli.py" verify work/report.json source.txt draft.txt glossary.json
python3 -B "$S/scripts/rt_cli.py" build-result case.json work/report.json /app/output/result.json [--extra work/extra.json]
python3 -B "$S/scripts/rt_cli.py" bilingual work/report.json /app/output/bilingual.md
python3 -B "$S/scripts/rt_cli.py" selfcheck /app/output/result.json --case case.json
python3 -B "$S/scripts/rt_cli.py" baseline source.txt draft.txt glossary.json truth.json work/baseline.json
python3 -B "$S/scripts/rt_cli.py" demo /tmp/rt-demo
```

| 退出码 | 含义 |
| --- | --- |
| 0 | 命令成功；`verify` 通过（逐字段一致且恒等式成立）。 |
| 2 | 输入或配置错误：文件不可读、非 UTF-8、疑似 PDF/二进制、空原文、JSON 语法错误（含行列号）、术语表结构错误、report 缺字段或结构非法（如把未经过 `check` 的 JSON 交给 `build-result`）、写入失败。错误以 `{"code": 2, "error": "..."}` 打印，不输出堆栈。 |
| 3 | `verify` / `demo` / `selfcheck` 自查失败：列出不一致的顶层字段、恒等式检查项或结果契约问题；结构损坏的 `report` 也返回 `ok:false` 而非崩溃。 |

## 6. 交付前自查清单

- [ ] `result.json` 存在，含 `case_id`、`status` 与 `output_contract` 要求的全部字段；`contract_check.missing` 为空，或缺失字段已在 `uncertainty.notes` 说明。
- [ ] `selfcheck /app/output/result.json --case case.json` 退出码为 0。
- [ ] `verify` 返回 `ok: true`，或已说明差异原因。
- [ ] 需要双语对照文件时，已用 `bilingual` 从同一份 `report.json` 导出 `bilingual.md`/`bilingual.tsv`，内容与报告一致。
- [ ] `translation.paragraphs[].basis` 与 `evidence.summary` 指标一致，`bilingual.md` 的 `Basis` 行可逐段回读。
- [ ] 若使用了 `suggest-glossary` 候选，所有保留条目的 `target` 已人工填写、噪声已删除。
- [ ] `translation.untranslated` 与 `issues` 中的 `UNTRANSLATED` 一致；未译段没有编造内容。
- [ ] `human_review` 中的启发式条目已逐条回读原文并在 `notes` 给出结论。
- [ ] 题面要求的问答/摘要/抽取等额外字段已通过 `--extra` 合并进 `result.json`，每条回答附段号或原文依据；只译指定区间时未越界补全。
- [ ] 临时文件在 `/app/work`，提交目录不含缓存（`__pycache__`、`.pyc`）或二进制文件。
