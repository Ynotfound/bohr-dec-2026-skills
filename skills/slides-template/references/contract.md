# slides-template 输入输出契约

## 1. 运行方式

```
python scripts/slides_template.py run --case <case.json> --out <输出目录> [--renderer auto|html|soffice|libreoffice]
python scripts/slides_template.py verify --dir <输出目录>
python scripts/slides_template.py inspect --case <case.json> [--template <tpl>] [--deck <deck.pptx>]
python scripts/slides_template.py demo --out <演示输出目录>
python scripts/slides_template.py version
```

- 仅用 Python 3 标准库；不联网；同输入 + 同输出目录下再次运行得到逐字节一致的 `deck.pptx`（zip 条目固定时间 1980-01-01、固定顺序）。
- `run` 成功退出码 0；输入异常时退出码 1，并尽量保留 `result.json`（`status=needs_input`，含 `error`）。
- `verify` 全过退出码 0，否则 2。
- Harbor 运行时：技能挂载在 `/skills/...`，输入 `/input/case.json`，建议输出 `/app/output/result.json` 及同目录所有交付物；`result.json` 保留原始 `case_id` 并映射 `output_contract.required_fields` 的全部字段。

## 2. case.json 字段

| 字段 | 说明 |
| --- | --- |
| case_id | 必填，原样回写 |
| title | 演示文稿标题（也写入 docProps/core.xml） |
| template / template_pptx / layout_template / template_path | 模板：`.pptx` 或 `.json` 路径，或内联 JSON 对象（含 `layouts`/`theme`/`slide_size`） |
| source_deck / starting_deck / deck_pptx / deck / slides | 源内容：`.pptx`、`.json`（`{"slides":[...]}`）或内联 slides 数组 |
| paper / material / paper_path / manuscript | 材料 `.md`；也可用 `paper_text` 直接给文本 |
| footer_text | 页脚文本；缺省依次取 constraints、模板名、"Slides" |
| constraints | `min_body` `min_title` `min_ppi` `min_figure_height` `margin` `gutter` `slide_count`/`max_slides` `footer_text` `audience` `language` `renderer` 等 |
| output_contract | `{"required_fields":[...]}`；`run` 会把每个字段放入 `result.json` 顶层（未知字段先查别名表，仍无则置 null） |

相对路径先相对 `case.json` 所在目录解析，再试 `/input/<rel>` 与 `<case_dir>/input/<rel>`。

### slide 条目（JSON 源）

```json
{"role": "content", "title": "...", "subtitle": "...", "claim": "一句话主张",
 "bullets": ["..."], "figures": [{"path": "figs/a.png", "label": "Fig. 1", "caption": "...", "source": "paper.md#sec-3"}],
 "table": {"label": "Table 1", "headers": ["..."], "rows": [["..."]], "source": "..."},
 "notes": "讲稿", "evidence": [{"locator": "paper.md#sec-3", "quote": "逐字引用"}]}
```

- `role` 可取 title/outline/section/content/two-col/figure/table/summary/closing（别名 cover/opening→title，end/thanks→closing，conclusion→summary）。
- 没有任何模板时使用内置 6 个版式（标题、章节、单正文、双栏、标题+图片、结束）与内置字号阶梯。
- 既无 deck 也无 slides 但给了 paper 时，按二级标题自动生成大纲+要点页（最多 `max_slides-1` 页，再补结束页）。

## 3. 输出文件

| 文件 | 内容 |
| --- | --- |
| deck.pptx | 适配后的演示文稿（模板版式逐字节保留，占位符继承，备注页，页码字段） |
| outline.json | case_id、template、footer、source、slides[]（slide_index/role/layout/title/title_full/subtitle/claim/bullets/figures/table/footer/notes/evidence） |
| layout_report.json | ladder、constraints、footer、每页 layout/pt/继承标记、placeholder_gaps、shortened_texts、moved_to_notes、changes、dropped_slides、uncertainty |
| template_report.json | 模板尺寸/主题/版式（part、sha256、占位符几何）、layout_assignment、inheritance（版式 sha 逐字节一致比对） |
| figure_report.json | figures[]（px、渲染盒、aspect_error、ppi、low_ppi、small、caption、sha256）、tables[]、missing、dangling_refs、min_ppi、min_figure_height |
| evidence_map.json | case_id、material（file/name/sha256）、slides[].evidence[]（locator、quote、quote_verified） |
| material.txt | 归一化材料全文（无 paper 时不产生） |
| media/ | 嵌入图片原件（fig1.png 等） |
| render_record.json | deck、pptx_sha256、mode、is_office_render、office_tool、pdf、html、note |
| preview.html | 非 Office 渲染的 HTML 回退预览（含全部幻灯片、备注、横幅声明） |
| naive_deck.pptx | 朴素基线（粗心版） |
| naive_comparison.json | naive/adapted 同一分析器的指标 + deltas |
| result.json | case_id、status、metrics、deliverables、uncertainty、changes、limitations、verification、output_contract 及契约字段 |

`status`：`complete`（产出完整且 V01–V16 全过）、`partial`（有缺失图片/未验证引用/验证未过/预算删页之外的缺项）、`needs_input`（无可用输入或运行异常）。预算删页本身不降级，只记 `uncertainty.kind=slide_dropped_by_budget`。

## 4. result.json 关键字段

- `metrics`：slides、shapes、inherited_placeholders、explicit_placeholders、missing_placeholders、missing_layouts、overflow_boxes、below_floor、distorted_images、low_ppi_images、small_images、images、image_missing、footer_missing、footer_missing_slides、slidenum_missing、notes_missing、out_of_bounds、contrast_violations、font_mismatch、title_geometry_variants、footer_geometry_variants、text_chars、notes_chars、error_count、numbers{total,traced,untraced}、shortened_texts、moved_to_notes、placeholder_fallbacks、figures、tables。
- `uncertainty`：数组，元素 `{kind, detail, ...}`；kind 包括 missing_figure、unverified_quote、overflow_risk、slide_dropped_by_budget、layout_fallback、render_non_office、verification_failed。
- `verification`：`{passed, failed, all_pass, checks[{id,name,pass,detail}]}`。
- `deliverables`：文件名 → `{file, bytes, sha256}`；`media` 为 `{dir, files, bytes}`。

## 5. 运行环境说明

- `--renderer auto` 会先找 `soffice`/`libreoffice`，找到则转 PDF 并记 `is_office_render=true`；找不到则记 `html_fallback`。本地测试机没有 LibreOffice，因此所有示例运行均为 HTML 回退，并由 V13 校验 `render_record.json` 的 `pptx_sha256` 与 `preview.html` 中的横幅字样。
- 技能内所有文件均为 UTF-8 文本（无二进制、无缓存文件）；示例数据全部在运行时由 `st_demo.py` 生成到输出目录，文件名与正文均标注 Fictional。
