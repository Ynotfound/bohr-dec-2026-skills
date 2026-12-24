# slides-template 输入输出契约

## 1. 运行方式

```
python scripts/slides_template.py run --case <case.json> --out <输出目录> [--renderer auto|html|soffice|libreoffice]
python scripts/slides_template.py verify --dir <输出目录>
python scripts/slides_template.py inspect --case <case.json> [--template <tpl>] [--deck <deck.pptx>]
python scripts/slides_template.py demo --out <演示输出目录>
python scripts/slides_template.py version
```

- 仅用 Python 3 标准库；不联网；同输入 + 同输出目录下再次运行得到逐字节一致的 `deck.pptx`、`preview.pdf`、`preview.html`、`result.json`（zip 条目固定时间 1980-01-01、固定顺序；PDF 固定 Info 日期 `D:20260101000000Z`；不含随机数或运行时时间戳）。
- `run` 成功退出码 0；输入异常（缺 case 文件、非法 JSON 等）时退出码 1，并尽量保留 `result.json`（`status=needs_input`，含 `error`；stdout 输出 `{"ok": false, "error": ...}`，不打印堆栈）。
- `verify` 全过退出码 0，否则 2。
- Harbor 运行时：技能挂载在 `/skills/...`，输入 `/input/case.json`，建议输出 `/app/output/result.json` 及同目录所有交付物；`result.json` 保留原始 `case_id` 并映射 `output_contract.required_fields` 的全部字段。

## 2. case.json 字段

| 字段 | 说明 |
| --- | --- |
| case_id | 必填，原样回写 |
| title | 演示文稿标题（也写入 docProps/core.xml） |
| template / template_pptx / layout_template / template_path / template_file / tpl / master_pptx / template_deck / slide_template / input_template / template_slide / template_pptx_path / master_template / template_source | 模板：`.pptx`/`.potx` 或 `.json` 路径，或内联 JSON 对象；`.pptx`/`.potx` 的版式部件逐字节保留，`sysClr` 主题色优先取 `lastClr`，缺失 xfrm 的占位符按母版几何回退，`[Content_Types].xml` 的 Default 声明会被保留并补充 EMF/WMF/TIFF/WDP/ICO/WebP/BIN/MP4，并补齐音频/视频（WAV/MP3/M4A/WMA/AVI/WMV/MOV/MPEG 等）与未登记扩展名的 `application/octet-stream` 回退 |
| source_deck / starting_deck / deck_pptx / deck / slides / deck_file / old_deck / draft_deck / starting_deck_pptx / input_deck / starting_deck_path / source_deck_path / existing_deck / starting_slides / deck_source / draft_slides / input_slides | 源内容：`.pptx`、`.json`（`{"slides":[...]}`）或内联 slides 数组（`slides` 也接受 `{"slides":[...]}` 对象）；顶层 `source` 为字符串时按扩展名路由（`.pptx`/`.json` 作源 deck，其余作论文） |
| paper / material / paper_path / manuscript / paper_pdf / source_paper / paper_file / article / source_material / research_paper / source_document / document / paper_document / paper_source / input_paper / manuscript_file / material_file / source_pdf / pdf_paper / input_material / reference_paper | 材料文件 `.md` / `.txt` / `.pdf` / `.docx`（PDF 支持 ASCII85/ASCIIHex/Flate/RunLength/LZW 过滤链与 ToUnicode 内容流、DCT/Flate 图像抽取并配对 `Fig./Figure/图` 图注，DOCX 读 `word/document.xml`）；也可用 `paper_text` 直接给文本 |
| footer_text | 页脚文本；缺省依次取 constraints、模板名、"Slides" |
| constraints | `min_body` `min_title` `min_ppi` `min_figure_height` `margin` `gutter` `slide_count`/`max_slides`/`slide_limit` `minutes`/`duration_minutes`/`duration` `footer_text` `audience` `language` `renderer` 等 |
| output_contract | `{"required_fields":[...]}`（也接受 `fields`/`required`/`required_outputs`/`output_fields`/`result_fields`/`keys`/`must_include` 别名）、`["field", ...]` 字段名列表（元素可为字符串或 `{field/name/key/id}` 对象）、逗号/空格分隔字符串，或说明式字典（除 `description`/`notes`/`schema_version` 等元键外的标识符键按顺序推断为字段）；顶层 `required_fields`/`output_fields`/`result_fields`/`output_contract_fields`/`result_contract`/`contract` 可回退；`run` 会把每个字段放入 `result.json` 顶层（未知字段先查别名表，再用子串模糊匹配，仍无则置 null） |

相对路径依次按 `<case_dir>/<rel>`、`<case_dir>/assets/<rel>`、`<case_dir>/input/<rel>`、`/input/<rel>` 解析；仍找不到时在 `<case_dir>`、`assets/`、`input/`、`/input/` 下按文件名（大小写不敏感、按路径排序取首个）回退查找。声明了路径但解析失败的输入（template/deck/paper）回退到内置默认或内联内容，并在 `result.json#uncertainty` 记 `kind=input_missing`（含 `field` 与截断后的 `value`），`status` 降为 `partial`；`constraints` 不是对象时按空对象处理，`headers` 为字符串、`rows` 非列表等异常字段会被规整。

未显式声明 `template`/`source_deck`/`paper` 时，会按规则自动发现（只在该槽位未声明时启用，搜索 case 目录、`assets/`、`input/`、`inputs/`、`/input/`）：`template` 取名称含 `templ|tpl|master|theme|layout` 的 `.pptx`/`.potx`（或唯一未命名且不含 deck/slide/start/old/draft/source 的 `.pptx`/`.potx`）；`source_deck` 取名称含 `deck|start|old|draft|origin|source|edit|adapt` 且非模板名的 `.pptx`（或剩余唯一 `.pptx`）；`paper` 取名称含 `paper|manuscript|article|material|source|report|study|abstract|research` 的材料（优先级 `.pdf`>`docx`>`.md`>`.txt`，排除 task/readme/license/skill/submission/case/brief/rubric/instruction/guide/prompt/constraint/evaluation/checklist/environment/grader/manifest/requirements/changelog/notice 开头文件）。发现结果记入 `result.json#auto_discovered`（键 `template`/`deck`/`paper`）。同目录 `task.md`/`TASK.md`/`brief.md` 或 `/input/task.md` 会解析页数（`at most`/`no more than`/`up to`/`not exceed`/`exactly`/`N-slide deck`/`deck of N slides`/`keep the deck at N slides`/`trim ... to N slides` 与中文 `不超过`/`恰好`/`固定`/`共 N 页`）、分钟（`10-minute`/`10 mins`/`10 分钟`）、受众（`Audience:`/`Audience is`/`Audience =`/`will be`）、页脚（`Footer:`/`Footer =`，`none`/`off`/`no`/`n/a` 视为不设）与语言为约束（显式字段优先），解析结果记入 `result.json#parsed_task_constraints`；页数只认指向交付物的明确表述，描述源材料或模板的 `has N slides`、`N-page excerpt`、`N slide layouts`、`at most N slide layouts`、`add/remove up to N slides` 等不计入，避免误截断源 deck。

### slide 条目（JSON 源）

```json
{"role": "content", "title": "...", "subtitle": "...", "claim": "一句话主张",
 "bullets": ["..."], "figures": [{"path": "figs/a.png", "label": "Fig. 1", "caption": "...", "source": "paper.md#sec-3"}],
 "table": {"label": "Table 1", "headers": ["..."], "rows": [["..."]], "source": "..."},
 "notes": "讲稿", "evidence": [{"locator": "paper.md#sec-3", "quote": "逐字引用"}]}
```

- `role` 可取 title/outline/section/content/two-col/figure/table/summary/closing（别名 cover/opening→title，end/thanks→closing，conclusion→summary）。
- 没有任何模板时使用内置 6 个版式（标题、章节、单正文、双栏、标题+图片、结束）与内置字号阶梯。
- 既无 deck 也无 slides 但给了 paper 时，`deck_from_paper` 自动成稿：标题取论文标题/副标题，按 `slide_count`/`max_slides`（缺省 12）预算，评分优先选含 Abstract/Summary/Conclusion/Result/Discussion 等关键词章节、结果类词章节与带图章节，按得分选节并可用句子对半拆续页（标题加 `(cont.)`）、不足时补 `Backup: source details (N)` 页，`slide_count < 6` 不生成目录页；含已知图号 `Fig. N` 引用的章节生成图页并使用抽取图注，未知图号或表号（`Table N`）引用句不进入自动要点（若全部句子被过滤则把引用改写为 `the study` 兜底）；备份页 `Backup: source details (N)` 中引用未知图/表号的句子同样改写为 `the study`，避免 `figure_report.json#dangling_refs` 非空触发 V07。纯文本/PDF 材料在 `parse_paper_text` 中清洗文本并启发式识别标题（常见章节名/编号/大写短行），记 `material.headings_detected` 与标题/副标题；否则由 `ensure_paper_sections` 切合成章节（`sec-N`，`material.synthetic_sections=true`）。分句时不会在 `Fig.`/`et al.` 等缩写处误切。

## 3. 输出文件

| 文件 | 内容 |
| --- | --- |
| deck.pptx | 适配后的演示文稿（模板版式逐字节保留，占位符继承，备注页，页码字段） |
| outline.json | case_id、template、footer、source、slides[]（slide_index/role/layout/title/title_full/subtitle/claim/bullets/figures/table/footer/notes/evidence） |
| layout_report.json | ladder、constraints、footer、每页 layout/pt/继承标记（`body_mode`、`title_inherited`、`subtitle_inherited`、`footer_inherited`、`slidenum_inherited`、`inherited_placeholders`、`inherited_refs`）、placeholder_gaps、shortened_texts、moved_to_notes、changes、dropped_slides、split_slides、uncertainty |
| template_report.json | 模板尺寸/主题（含 `major_ea`/`minor_ea`）/版式（part、sha256、占位符几何）、`font_plan`、`color_plan`、layout_assignment、inheritance（版式 sha 逐字节一致比对）；主题色解析 `sysClr` 时优先 6 位 `lastClr` 并回填 `bg1`/`tx1`，版式占位符缺失 xfrm 时记录 `geo_from_master`；模板包保留原 `[Content_Types].xml` Default 声明并补充 EMF/WMF/TIFF/WDP/ICO/WebP/BIN/MP4，补齐音频/视频类型并为未登记扩展名回退 `application/octet-stream` |
| figure_report.json | figures[]（px、渲染盒、aspect_error、ppi、low_ppi、small、caption、sha256）、tables[]、missing、dangling_refs、min_ppi、min_figure_height |
| evidence_map.json | case_id、material（file/name/sha256/format/method/chars/sections/synthetic_sections/locator_scheme；材料无法解析时 file=null 且 error=material_unparsed）、slides[].evidence[]（locator、quote、quote_verified）与 slides[].elements[]（role、text、locator、quote、quote_verified） |
| source_coverage.json | case_id、unit_kind（`paper_section`/`source_slide`）、source{kind,name,sha256}、note、summary{units_total,covered,partial,uncovered,excluded,sentences_total,sentences_on_slides,sentences_in_notes,sentences_uncovered,sentence_coverage_ratio,note_coverage_ratio,uncovered_units,partial_units}、units[]（id、title、level、chars、status、slides、sentences_total、on_slides、in_notes、uncovered） |
| material.txt | 归一化材料全文（无 paper 或材料解析失败时不产生） |
| media/ | 嵌入图片原件（fig1.png 等） |
| render_record.json | deck、pptx_sha256、renderer、mode（`preview_pdf`/`office_pdf`/`html_fallback`）、is_office_render、office_tool、pdf（file/sha256/bytes/pages/kind/office_render/marker；Office 导出时为 `{file, sha256, bytes, office_render: true, renderer}`，原矢量预览移到 `fallback_preview`）、html、note |
| preview.html | 非 Office 渲染的 HTML 回退预览（含全部幻灯片、备注、横幅声明） |
| preview.pdf | 确定性 PDF 1.4 矢量版式预览（非 Office 导出）：每页为幻灯片 W×H pt 加 18pt 页底横幅，绘制标题/正文/图片/表格/占位符框，页底固定 `non-Office preview | slide i/N | vector layout approximation, not PowerPoint/LibreOffice rendering` 与 `page i/N`；CJK 用 STSong-Light CID 字体，PNG 解码为 FlateDecode 图像、JPEG 用 DCTDecode，固定 Info 日期，逐字节可复现 |
| naive_deck.pptx | 朴素基线（粗心版） |
| naive_comparison.json | naive/adapted 同一分析器的指标 + deltas |
| result.json | case_id、task、skill、version、status、template、source、deck、slide_count、figures、tables、material、render、font_plan、color_plan、metrics、naive_comparison、source_coverage、deliverables、uncertainty、changes、limitations、verification、output_contract 及契约字段；自动发现/任务约束存在时另含 auto_discovered、parsed_task_constraints |

`status`：`complete`（产出完整且 V01–V16 全过）、`partial`（有缺失图片、未验证引用、缺失输入 `input_missing`、材料无法解析 `material_unparsed` 或验证未过）、`needs_input`（无可用输入或运行异常）。预算删页 `slide_dropped_by_budget`、要点拆续页 `slide_split_for_fit`、来源覆盖 `source_uncovered`/`source_partial` 本身不降级，只记入 `changes`/`uncertainty`。

## 4. result.json 关键字段

- `metrics`：slides、shapes、inherited_placeholders、explicit_placeholders、missing_placeholders、missing_layouts、overflow_boxes、below_floor、distorted_images、low_ppi_images、small_images、images、image_missing、footer_missing、footer_missing_slides、slidenum_missing、notes_missing、out_of_bounds、contrast_violations、font_mismatch、title_geometry_variants、footer_geometry_variants、text_chars、notes_chars、error_count、numbers{total,traced,untraced}、shortened_texts、moved_to_notes、placeholder_fallbacks、figures、tables。
- `uncertainty`：数组，元素 `{kind, detail, ...}`；kind 包括 missing_figure、unverified_quote、overflow_risk、slide_dropped_by_budget、layout_fallback、input_missing（含 `field`）、material_unparsed、source_uncovered、source_partial、render_non_office、verification_failed。
- `render`：`{mode, is_office_render, html, pdf, pdf_office_render, preview_pdf}`；`mode=preview_pdf` 时 `pdf=preview.pdf` 且 `pdf_office_render=false`。
- `material`：`{format, method, chars, sections, synthetic_sections, headings_detected, title, figures, images_total, redacted}`；材料无法解析时为 `{..., sections: 0, error: "material_unparsed"}`；未声明材料时为 `null`。
- `source_coverage`：`{file: "source_coverage.json", unit_kind, summary}`（summary 字段见第 3 节）；`result.json#auto_discovered` 记录自动发现的输入文件名，`result.json#parsed_task_constraints` 回显 `task.md` 解析出的约束。
- `font_plan`：`{major_font, minor_font, major_ea, minor_ea, major_safe, minor_safe, ea_fallback_used, note}`；`color_plan`：`{bg, text, text_contrast, muted, muted_contrast, accent, accent_contrast, table_header_fill, table_header_contrast, adjusted{text,muted,accent}, declared{text,muted,accent}, note}`。
- `verification`：`{passed, failed, all_pass, checks[{id,name,pass,detail}]}`，共 16 项（V01–V16）；V09 除证据映射外还重算校验 `source_coverage.json` 汇总/单元与 `result.json#source_coverage` 一致性。
- `deliverables`：文件名 → `{file, bytes, sha256}`；`media` 为 `{dir, files, bytes}`。
- `changes`：含 `slide_split_for_fit`（要点拆续页，`layout_report.json#split_slides` 给出 `{source_slide, title, part1_bullets, part2_bullets}`）、`evidence_quote_unverified` 等。
- 别名映射：`outline`=`outline.json`、`slides`=outline 的 slides、`source_coverage`=`source_coverage.json`、`layout_report`、`template_report`、`figure_report`、`evidence_map`、`render_record`、`material`、`font_plan`、`color_plan`、`preview`=`"preview.pdf"`、`presentation`/`pptx`=`"deck.pptx"`、`html`=`"preview.html"`、`pdf`=`"preview.pdf"`、`palette`=color_plan、`speaker_notes`/`notes`=逐页备注列表、`deck_pptx`=`"deck.pptx"`、`naive_comparison_file`=`"naive_comparison.json"`、`naive_comparison_full`、`template_layouts`；新增 `main_result`/`primary_result`/`result_summary`=outline、`evidence`/`citations`/`sources`=evidence_map、`uncertainties`=uncertainty、`naive`=naive_comparison、`preview_pdf`=`"preview.pdf"`、`render_record_file`/`evidence_map_file`/`source_coverage_file`=对应文件名；未知字段按子串模糊匹配类别名（`coverage`/`evidence`/`citation`/`quote`/`source_locator`/`main`/`summary`/`script` 等）后取对应对象或文件名。

## 5. 运行环境说明

- `--renderer auto` 会先找 `soffice`/`libreoffice`，找到则转 PDF 并记 `mode=office_pdf, is_office_render=true`；找不到则记 `mode=preview_pdf`：同时输出 `preview.html` 与确定性矢量 `preview.pdf`，`is_office_render=false`，并写入 `uncertainty.kind=render_non_office`。`--renderer html` 跳过 soffice 查找但仍输出 `preview.pdf`。
- V13 校验：`mode=office_pdf` 时要求 Office 导出 PDF 存在且 sha256 一致；`mode=preview_pdf` 时要求 `preview.pdf` 存在、sha256 一致、含 `non-Office preview` 横幅、`/Type /Page` 数与幻灯片数相等且 `office_render=false`；`mode=html_fallback` 时不得附带 pdf 记录。
- `--renderer auto`/`soffice` 调用 LibreOffice 时使用独立临时用户配置目录（`st_lo_profile_<pid>`，运行结束清理）隔离并发/全局配置，转换失败回退 `preview_pdf`。
- 技能内所有文件均为 UTF-8 文本（无二进制、无缓存文件）；示例数据全部在运行时由 `st_demo.py` 生成到输出目录，文件名与正文均标注 Fictional。
