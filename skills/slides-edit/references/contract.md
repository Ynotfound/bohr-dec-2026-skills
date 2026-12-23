# slides-edit 输入输出契约（contract）

## 1. 输入目录

默认读取 `/input`（或 `--case` 指定目录）：

- `case.json`（可选但推荐）：`case_id`、`source`（.md/.txt/.pdf/.docx）、`starting_deck`（.pptx）、`template_pptx`（.pptx，可选）、`plan`（.json，可选）、`constraints`、`output_contract`。
- 兼容把上述键放在 `inputs`/`files`/`resources` 子对象；路径可为相对路径（相对 case 目录）。
- 缺省发现：未声明时按文件名模式查找（如 `source`/`paper`/`abstract`；`starting`/`deck`/`draft`；`template`/`master`/`theme`；`edit_plan.json`）。缺少 source 或起始 deck 时 `run` 返回 `status=blocked` 并写 `result.json`。
- `.pptx` 只用标准库 `zipfile` + `xml.etree.ElementTree` 解析；PDF 依赖系统 `pdftotext`（缺失时报 `pdf_text_tool_missing`）；DOCX 读取 `word/document.xml` 段落。

## 2. 输出目录（--out）

| 文件 | 说明 |
| --- | --- |
| `deck.pptx` | 最终可编辑演示文稿（确定性 zip：固定 2026-01-01 时间戳、deflate、未改动部件逐字节保留） |
| `edit_plan.json` | 实际执行的计划（自动计划含密度裁剪后的最终要点） |
| `outline.json` | `slides-edit.outline/1`：每页 `slide/title/bullets/notes/layout/action/source_slide/claim/evidence_count/reason` |
| `evidence_map.json` | `slides-edit.evidence_map/1`：`items[]`（`slide/quote/supports/figure/table/figure_or_table/section`） |
| `diff.json` | `slides-edit.diff/1`：`baseline_sha256`、`final_sha256`、`summary`（pages/changed/text_changed/slide_xml_identical/restyled_only/edited/inserted/deleted/untouched_slides_preserved）与 `pages[]` |
| `versions.json` | `slides-edit.versions/1`：`baseline`、`current`、`versions[]`（`id/kind/path/sha256/label`） |
| `versions/vNNN/deck.pptx` | 各版本快照（v001 起始稿原样，有模板时 v002 模板适配态，其后为最终稿/回滚版本） |
| `render_record.json` | `slides-edit.render/1`：`mode`（`office_pdf`/`html_fallback`）、`is_office_render`、`office_available`、`renderer`、`previews`、`banner`、`slides`、`notes`、`density_estimated` |
| `preview.pdf` 或 `preview.html` | 预览；HTML 回退带横幅 `非 Office 渲染 · HTML fallback` |
| `naive_compare.json` | `slides-edit.naive_compare/1`：朴素基线 vs 本方法自测对比指标 |
| `source_normalized.txt` | 归一化空白后的来源全文（证据引言比对基准） |
| `template_input.pptx` | 输入模板副本（若提供） |
| `result.json` | 最终结果，字段见 §3 |

## 3. result.json 字段

固定字段：

- `case_id`：来自 `case.json`（缺省为目录名）。
- `status`：`ok` / `partial` / `blocked`。手动计划校验失败回退自动计划且仍有验证错误、或回滚后违反约束时为 `partial`；缺少 source/起始 deck 或自动计划仍不合法时为 `blocked`。
- `slide_outline`：同 `outline.json` 内容。
- `evidence_map`：同 `evidence_map.json` 内容。
- `revision`：`versions_file/current/count/entries[]`（id/kind/path/sha256）。
- `render_record`：同 `render_record.json` 内容。
- `deliverables`：键到输出相对路径的映射（deck/plan/outline/evidence_map/diff/versions/render_record/preview/naive_compare/source_normalized/result，有模板时含 template_input）。
- `uncertainty`：对象数组，常见 `kind`：`heuristic_plan`、`plan_validation_failed`、`plan_warning`、`template_layout_fallback`、`title_slot_missing`、`body_slot_missing`、`auto_density_trim`、`contract_field_unmapped`、`verification_failed`、`rollback`、`missing_input`。
- `limitations`：限制说明字符串数组（含渲染回退与估算说明）。
- `changes`：按页变更列表（slide/action/title/text_changed/restyled_only/footer_changed/layout_changed/reason；删除条目带 `source_slide`）。
- `verification`：`{schema, ok, errors, warnings, checks:[{id,name,ok,errors,warnings}], issues:[...]}`，即 V01–V15 摘要（见 rules.md）。

附加字段：`constraints`、`output_contract`、`plan_source`（manual/auto）、`plan_validation`、`template_applied`、`adapt_report`、`source`（format/sha256/note）、`footers`（每页 footer/sldnum 同步结果）、`contract_field_map`。

## 4. output_contract 适配

- 读取 `output_contract.required_fields`（数组）。字段名先在 `result` 中精确匹配；否则通过别名映射填充：`outline/slides` → `slide_outline`；`evidence` → `evidence_map`；`plan` → `edit_plan`；`versions/revision` → `revision`；`diff/changes` → `changes`；`render` → `render_record`；`uncertainties` → `uncertainty`；`limits` → `limitations`；以及 `deliverables/verification/status/case_id`。
- 无法映射的字段写为 `null`，并向 `uncertainty` 追加 `contract_field_unmapped`（说明字段名），绝不编造内容。
- 原有键全部保留，映射关系记录在 `contract_field_map`。

## 5. 运行时 Python API

- `scripts/se_pptx.py`：`Deck`（from_file/from_bytes/copy/put/drop/to_bytes/write）、`parse_slide/slide_content/slide_notes/summary/resolve_boxes`、`set_slot_text/set_notes/add_slide/delete_slide/build_slide_xml/sync_footer/strip_explicit_style`、`template_meta/class_hashes/adapt_to_template/quick_slide/diff_decks`、`build_deck_from_spec/build_sample_decks`、`sha`。
- `scripts/se_plan.py`：`load_case/read_source`、`norm_ws/norm_quote`、`split_sentences/parse_source_sections/tokens/compress_text/extract_fig_table/make_notes`、`validate_plan/build_auto_plan`、`trace_numbers`。
- `scripts/se_check.py`：`slide_density/slide_records/basic_metrics/check_package/check_template/check_images/check_numeric/check_evidence/check_notes/check_fonts/check_privacy/render_deck/write_preview_html/naive_compare/make_naive_deck/verify_dir`。
- `scripts/slides_edit.py`：CLI 入口（inspect/check-plan/run/verify/rollback/build-sample-decks/demo/version）。

## 6. CLI 退出码

- `run`：0=ok，1=partial，2=blocked。
- `verify`：0=全部通过，1=有 error。
- `check-plan`：0=计划合法，1=有 error，2=缺少来源。
- `rollback`：0=恢复完成（输出包含 `verification_ok` 与实际 errors），2=版本或页号不存在。
- `inspect`/`build-sample-decks`/`demo`：0=成功，2=输入不可读。
