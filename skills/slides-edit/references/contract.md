# slides-edit 输入输出契约（contract）

## 1. 输入目录

默认读取 `/input`（或 `--case` 指定目录；`run` 未给参数时默认 `--case /input --out /app/output`）：

- `case.json`（可选但推荐）：`case_id`、`source`（.md/.txt/.pdf/.docx/.markdown/.html/.htm，可为单个文件或文件列表）、`starting_deck`（.pptx）、`template_pptx`（.pptx，可选）、`plan`（.json，可选）、`constraints`、`output_contract`。`--case` 也可直接传单个 JSON 文件路径（其所在目录作为输入基线）。
- 兼容嵌套（`inputs`/`files`/`resources`/`materials`/`assets`/`artifacts`/`attachments`）、常见别名（`source_file/source_path/paper/manuscript/material/input_text/document`；`starting_pptx/deck/deck_pptx/draft_deck/initial_deck/input_deck`；`template/template_file/master/master_pptx/brand_template`；`edit_plan/plan_file`；`caseId/case-id/id`；`limits/requirements/settings/rules` 内约束别名如 `max_points/slides/target_slides`）。路径可为相对路径（相对 case 目录）。
- 约束会被校验：非数字/越界回退默认值并记 `constraint_invalid` 到 `case_issues`。`output_contract` 由 `se_plan.normalize_output_contract` 统一归一为 `{"required_fields": [...]}`：支持列表、以逗号/分号/换行分隔的字符串、对象字段清单（键名 `required_fields/requiredFields/required_keys/requiredKeys/fields/output_fields/outputFields/required_outputs/requiredOutputs/required/must_include/mustInclude/must_output/include/outputs/keys`）以及字段映射对象（值为 `{..., "required": false}` 的项跳过）；未给字段清单时把所有非元数据/非布尔字段名作为要求项。
- `task.md` 兜底：`case.json` 缺 `slide_count/minutes/audience/language` 时，从同目录 `task.md`（或 `task.txt`/`task.markdown`）用 `se_plan.parse_task_constraints` 保守推断缺失键，写入 `issues`（`task_md_constraint_inferred`）与 `load_case()["task_md"]`；已由 `case.json` 声明的键不覆盖，无法确定的句子忽略。
- 缺省发现：未声明时按文件名模式查找（如 `source`/`paper`/`abstract`；`starting`/`deck`/`draft`/`original`/`current`/`slides`/`presentation`，且跳过含 `template`/`brand`/`theme`/`master` 而又不含 deck 关键词的 .pptx；`template`/`master`/`theme`；`edit_plan.json`）。`case_issues` 记录 `input_dir_missing/case_json_missing/case_json_invalid/declared_file_missing/input_not_found` 等发现问题。
- 缺少 source 时 `run` 返回 `status=blocked`（退出码 2）并写 `result.json`；起始 deck 缺失或不可读时：有可用模板则以模板为基线（`uncertainty.generated_from_template_only`，模板副本写为 `template_input.pptx`），否则生成确定性 16:9 空白基线 deck（`uncertainty.generated_without_starting_deck`）；模板不可读/无可用母版分别记 `template_unreadable`/`template_unusable` 并继续无模板流程；计划不可读记 `plan_unreadable` 回退自动计划。
- `.pptx` 只用标准库 `zipfile` + `xml.etree.ElementTree` 解析；PDF 文本回退链：`pdftotext -enc UTF-8`（外部，plain 读取顺序；输出为空再试 `-layout`）→ 可选 Python 库（pypdf/PyPDF2/pdfminer/fitz）→ 内置标准库启发式解析（Flate/ToUnicode/CMap 子集，文本≥40 字符直接采用，否则留作最后回退，`source.note` 说明）→ 可选 OCR（poppler `pdftoppm`/`pdftocairo` 200dpi 栅格化前 4 页 + `tesseract`，先默认语言、无文本再试 `chi_sim+eng`，`source.note` 记 `tesseract OCR`、语言、页数与人工核对提示）；全部失败报 `pdf_text_tool_missing`/`pdf_text_extract_failed`。HTML 去 script/style 与标签并反转义；多来源按声明顺序拼接并写入 `source.files[]`（`name/format/sha256/chars`）。DOCX 读取 `word/document.xml` 段落；演示文稿内嵌位图/嵌入对象不解析也不做 OCR（OCR 仅用于来源扫描 PDF 的文本提取）。

## 2. 输出目录（--out）

| 文件 | 说明 |
| --- | --- |
| `deck.pptx` | 最终可编辑演示文稿（确定性 zip：固定 2026-01-01 时间戳、deflate、未改动部件逐字节保留） |
| `edit_plan.json` | `slides-edit.plan/1`：实际执行的计划（自动计划含密度裁剪后的最终要点与每页 `role`；外部计划经归一化/补全后的结果） |
| `outline.json` | `slides-edit.outline/1`：每页 `slide/title/bullets/notes/layout/action/source_slide/claim/role/transition/evidence_count/reason` |
| `evidence_map.json` | `slides-edit.evidence_map/1`：`items[]`（`slide/quote/supports/figure/table/figure_or_table/section/locator`） |
| `page_standard.json` | `slides-edit.page_standard/1`：逐页标准 `slides[]`（`slide/source_slide/action/role/layout/title/bullets/notes/claim/transition/evidence_count/evidence_quotes/text_sha256`）与 `case_id`；`text_sha256` 由 `se_check.page_standard_sha` 计算，V16 逐页比对 deck |
| `figure_audit.json` | `slides-edit.figure_audit/1`：`source_mentions`、`media_parts`、`cited_without_embed`、`bitmap_data_policy`、`slides[]`（逐页 `citations/pictures/charts/embedded/note`）；未嵌入引用记 `uncertainty.figure_not_embedded` |
| `run_log.json` | `slides-edit.run_log/1`：`case_id/tool_version/tool_schema/source_sha256/final_sha256/plan_source/versions/steps[]/artifacts{}`；`steps` 覆盖 discover_input/read_source/plan/template/build/outputs/verification（rollback 后附加 `rollback`），`artifacts` 绑定 9 个交付物 SHA-256；`discover_input.task_md_inferred` 记录从 `task.md` 推断到的约束 |
| `diff.json` | `slides-edit.diff/1`：`baseline_sha256`、`final_sha256`、`summary`（pages/changed/text_changed/slide_xml_identical/restyled_only/edited/inserted/deleted/untouched_slides_preserved）与 `pages[]`（含 `baseline_title/baseline_bullets/baseline_notes` 与 `final_title/final_bullets/final_notes`，供 V03/V09 审计） |
| `versions.json` | `slides-edit.versions/1`：`baseline`、`current`、`versions[]`（`id/kind/path/sha256/label`） |
| `versions/vNNN/deck.pptx` | 各版本快照（v001 起始稿原样，有模板时 v002 模板适配态，其后为最终稿/回滚版本） |
| `render_record.json` | `slides-edit.render/1`：`mode`（`office_png`/`office_pdf`/`html_fallback`）、`is_office_render`、`office_available`、`renderer`（`libreoffice+poppler`/`libreoffice`/null）、`previews`（Office 渲染时为 `preview.pdf` 加 `preview-NN.png`；回退时为 `preview.html`）、`png_previews`、`office_binary`（仅文件名，找到时）、`banner`（Office 渲染为空字符串）、`slides`、`notes`、`density_estimated` |
| `preview.pdf`（及可选 `preview-NN.png`）或 `preview.html` | 预览；LibreOffice 成功时写 `preview.pdf`，若 `pdftoppm`/`pdftocairo` 可用再以 80dpi 输出前 12 页 `preview-NN.png`（`office_png`）；无 LibreOffice 或失败时写 `preview.html`，带横幅 `非 Office 渲染 · HTML fallback` |
| `naive_compare.json` | `slides-edit.naive_compare/1`：朴素基线 vs 本方法自测对比指标（`naive/edited/rows`），另含 `efficiency`（`naive_passes/edited_cli_runs/automated_checks_in_verify` 与约束违规、溢出页、显式字体、数值问题等确定性对比计数，无时间戳） |
| `source_normalized.txt` | 归一化空白后的来源全文（证据引言比对基准） |
| `template_input.pptx` | 输入模板副本（若实际提供或模板作为基线） |
| `result.json` | 最终结果，字段见 §3 |

## 3. result.json 字段

固定字段：

- `case_id`：来自 `case.json`（缺省为目录名）。
- `status`：`ok` / `partial` / `blocked`。手动计划校验失败回退自动计划且仍有验证错误、回滚后违反约束、或存在未映射的 `output_contract` 字段（V15 error）时为 `partial`；缺少 source 或自动计划仍不合法/构建失败时为 `blocked`（无 `deck.pptx`，仅有诚实的 `result.json`）。起始 deck 缺失不再 blocked，而是按模板或空白基线生成并记入 `uncertainty`。
- `slide_outline`：同 `outline.json` 内容。
- `evidence_map`：同 `evidence_map.json` 内容。
- `revision`：`versions_file/current/count/entries[]`（id/kind/path/sha256）。
- `render_record`：同 `render_record.json` 内容（Office 渲染含 `png_previews`/`office_binary`/`previews` PDF+PNG；回退含 `png_previews=[]` 与失败说明）。
- `deliverables`：键到输出相对路径的映射（deck/plan/outline/evidence_map/page_standard/figure_audit/run_log/diff/versions/render_record/preview/naive_compare/source_normalized/result，模板副本存在时含 template_input）。
- `uncertainty`：对象数组，常见 `kind`：`heuristic_plan`、`plan_normalized`、`plan_auto_completed`、`plan_validation_failed`、`plan_unreadable`、`plan_warning`、`template_layout_fallback`、`template_unreadable`、`template_unusable`、`title_slot_missing`、`body_slot_missing`、`generated_from_template_only`、`generated_without_starting_deck`、`starting_deck_unreadable`、`auto_density_trim`（含 `plan_source/final_text`，auto 与 manual 计划都可能出现）、`figure_not_embedded`、`naive_compare_failed`、`contract_field_unmapped`、`verification_failed`、`rollback`、`missing_input`、`runtime_error`，以及 `case_*` 前缀的输入问题（如 `case_task_md_constraint_inferred`）。
- `limitations`：限制说明字符串数组（含渲染回退与估算说明）。
- `changes`：按页变更列表（slide/action/title/text_changed/restyled_only/footer_changed/layout_changed/reason；删除条目带 `source_slide`）。
- `verification`：`{schema, ok, errors, warnings, checks:[{id,name,ok,errors,warnings}], issues:[...]}`，即 V01–V17 摘要（见 rules.md；含 V16 `page_standard_consistency`、V17 `run_log_integrity`）。
- `edit_plan`：实际执行的 `slides-edit.plan/1` 计划；`page_standard`：同 `page_standard.json`；`figure_audit`：同 `figure_audit.json`；`run_log`：同 `run_log.json`（含验证步骤最终状态）。这四项使契约字段 `plan/page_standard/figure_audit/run_log` 可直接解析。`naive_compare`：同 `naive_compare.json`（含 `efficiency`）；`adapt_report`：模板适配报告（`layout_map` 覆盖全部旧版式名→目标模板版式名，`slide_layouts[]` 含每页 `from/to/matched_by`，以及 `template_sha256/media_renamed/restyled_*/footers_*`）。

附加字段：`constraints`、`output_contract`、`plan_source`（manual/auto）、`plan_validation`（含 `plan_completed`）、`plan_normalized_notes`、`plan_completed`（仅外部计划触发归一化/补全时出现）、`template_applied`、`adapt_report`、`source`（format/sha256/note/files）、`footers`（每页 footer/sldnum 同步结果）、`contract_field_map`、`contract_field_unmapped`、`completeness`、`task_md`。

- `completeness`（`slides-edit.completeness/1`）：固定六键 `paper_mainline/page_structure/figure_citations/narrative_logic/template_constraints/export_rendering`，每项 `{covered, artifacts, detail}`；`covered` 由本次运行数据计算（outline、证据逐字命中计数、图表引用页数、角色序列、模板是否应用、渲染模式/预览），`artifacts` 只列真实交付文件或 `result.adapt_report` 字段路径。
- `task_md`：`{file: "task.md"|null, inferred: {...}}`，记录 `task.md` 推断出的约束键值；无推断为空对象。

## 4. output_contract 适配

- 读取 `output_contract`：`load_case` 调用 `se_plan.normalize_output_contract`，接受列表、逗号/分号/换行分隔字符串、对象字段清单键（`required_fields/requiredFields/required_keys/requiredKeys/fields/output_fields/outputFields/required_outputs/requiredOutputs/required/must_include/mustInclude/must_output/include/outputs/keys`）以及字段映射对象（`required: false` 的项跳过），统一写为 `required_fields` 数组；`output_contract` 为列表时等价于 `{"required_fields": ...}`。
- 解析顺序：`result` 精确匹配 → 别名 `CONTRACT_ALIASES`（同时尝试 `_contract_snake` 归一后的 snake_case 键）→ 派生字段 `_derived_field`/`_derived_lookup`（含 camelCase 变体，如 `caseId`、`speakerNotes`、`finalDeckPath`、`renderedPreviewFiles`、`verificationOk`、`verificationErrors`、`versionCount`、`currentVersion`、`renderMode`、`templateUsed`、`nativeEditable`、`naiveCompare`）→ 保守令牌模糊映射 `_fuzzy_contract_field`（按 snake 化后的词元识别已知产物；含 `unknown/unmapped/todo/test/xyz/foo/bar` 等占位词或无法明确归类时拒绝猜测）→ `null` + `uncertainty.contract_field_unmapped`。别名包括：`outline/slide_outline/deck_outline` → `slide_outline`；`plan/edit_plan` → `edit_plan`；`evidence/citations` → `evidence_map`；`versions/revision/history` → `revision`；`diff/changelog` → `changes`；`render` → `render_record`；`uncertainties` → `uncertainty`；`limits` → `limitations`；`deliverables/outputs/artifacts/files` → `deliverables`；`verification/checks/self_check` → `verification`；`page_standard/gold_standard/page_gold` → `page_standard`；`figure_audit/figure_report` → `figure_audit`；`run_log/log/logs/execution_log` → `run_log`；`template_report/adapt_report` → `adapt_report`；`source/source_info` → `source`；以及 `caseId/constraints/plan_source/template_applied/case_id/status` 等。
- 派生字段（只读视图，不改变原结果）：`slide_titles/titles`、`slide_count/num_slides/page_count`、`slide_notes/speaker_notes/notes`、`slides/slide_list/pages`、`evidence/evidence_items/citations`、`evidence_count/citation_count`、`source_files/sources/source_meta`、`source_sha256/source_hash`、`metadata/meta/summary`、`verification_ok/checks_ok/verification_passed`、`verification_errors/check_errors`、`verification_warnings/check_warnings`、`checks_count/checks_total`、`render_mode/preview_mode`、`deck_path/output_deck/final_deck/edited_deck/pptx_path/presentation/deck_file`、`preview/preview_path/render_preview/primary_preview`、`previews/render_previews/preview_files`、`preview_images/rendered_images/png_previews`、`slide_layouts/layouts`、`roles/slide_roles`、`transitions/slide_transitions`、`claims/key_messages/takeaways`、`version_count/revision_count`、`current_version/latest_version/current_revision`、`native_editable/deck_editable/editable`、`template_used/used_template`、`artifacts/output_files`、`report/final_report`、`template_report`。
- 无法映射的字段写为 `null`，并向 `uncertainty` 追加 `contract_field_unmapped`（说明字段名），绝不编造内容；验证完成后会刷新派生字段（如 `verification_ok` 由等待态 `null` 变为最终布尔值），并在字段成功解析后从 `contract_field_unmapped` 与对应 uncertainty 中移除。
- 原有键全部保留，映射关系记录在 `contract_field_map`（刷新时保留首次解析的别名/派生映射名，如 `outline → slide_outline`、`verification_ok → derived:verification_ok`）。
- 被阻塞（`_blocked_result`）或参数异常时同样应用上述契约适配并写 `result.json`。

## 5. 运行时 Python API

- `scripts/se_pptx.py`：`Deck`（from_file/from_bytes/copy/put/drop/to_bytes/write）、`parse_slide/slide_content/slide_notes/summary/resolve_boxes`、`set_slot_text/set_notes/add_slide/delete_slide/build_slide_xml/sync_footer/strip_explicit_style`、`template_meta/class_hashes/adapt_to_template/quick_slide/diff_decks`、`build_deck_from_spec/build_sample_decks`、`sha`。
- `scripts/se_plan.py`：`load_case/read_source`（单文件/列表/HTML/PDF 回退链）、`normalize_output_contract`、`sanitize_constraints`、`norm_ws/norm_quote`、`split_sentences/parse_source_sections/tokens/_is_low_value/_safe_cut_index/compress_text/extract_fig_table/make_notes(context=...)`、`_slide_context/_with_context_evidence`、`infer_narrative_role/ROLE_PATTERNS`、`normalize_plan/complete_plan/validate_plan/build_auto_plan`、`trace_numbers`、`fig_keys`（图表引用键，`se_check._fig_keys` 委托于此）、`parse_task_constraints/_provided_constraint_keys`（task.md 约束推断）；PDF 内部辅助 `_read_pdf/_pdf_external/_pdf_lib_extract/_pdf_builtin_extract/_pdf_ocr/_pdf_stream_text/_pdf_decode_string/_parse_cmap`（`_pdf_ocr` 用 poppler 栅格化 + tesseract，先默认语言再试 `chi_sim+eng`）。
- `scripts/se_pptx.py`：`Deck`、`parse_slide/slide_content/slide_notes/summary/resolve_boxes`（含 `charts` 统计）、`set_slot_text/set_notes/add_slide/delete_slide/build_slide_xml/sync_footer/strip_explicit_style`、`template_meta/class_hashes/adapt_to_template/quick_slide/diff_decks`、`build_deck_from_spec/build_sample_decks`、`sha`。
- `scripts/se_check.py`：`slide_density/slide_records/basic_metrics/page_standard_sha/figure_audit/check_package/check_template/check_images/_image_info/_tiff_size/check_numeric/check_evidence/check_notes/check_fonts/check_privacy/probe_installed_fonts/_find_office_binary/_run_office_convert/_render_pngs/render_deck/write_preview_html/_preview_file_ok/naive_compare/make_naive_deck/verify_dir`（V01–V17；`render_deck` 输出 `office_png`/`office_pdf`/`html_fallback` 并校验 PDF/PNG 魔数）。
- `scripts/slides_edit.py`：CLI 入口（inspect/check-plan/run/verify/rollback/build-sample-decks/demo/version），内部 `_apply_contract/_derived_field/_derived_lookup/_resolve_derived_contract/_contract_snake/_fuzzy_contract_field/_blocked_result/_default_blank_spec/_write_run_log/_finalize_outputs`。

## 6. CLI 退出码

- `run`：0=ok，1=partial，2=blocked（缺少 source、自动计划失败或构建失败；也会写出 `blocked` 的 `result.json`）。默认 `--case /input --out /app/output`。
- `verify`：0=全部通过，1=有 error（检查 V01–V17）。
- `check-plan`：0=计划合法（外部计划先归一化/补全），1=有 error，2=缺少来源或 plan 输出失败。
- `rollback`：0=恢复完成（输出包含 `verification_ok` 与实际 errors，并重算全部派生交付物），2=版本/页号不存在、`versions.json` 缺失或快照损坏。
- `inspect`/`build-sample-decks`/`demo`：0=成功，2=输入不可读。
- 顶层参数/运行时异常：参数解析错误不打印本机路径（`_safe_msg` 脱敏），若已知输出目录则写出诚实 `blocked`/`runtime_error` 的 `result.json`，退出码 2。
