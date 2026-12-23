# reading-pdf-parse · 研究论文 PDF 结构化解析

作品目录见 `GITHUB_URL.txt`。离线、确定性、核心仅依赖 Python 3.10+ 标准库（PyMuPDF / pdfplumber / poppler / tesseract 为可选增强）；用法见 `SKILL.md`，规则见 `references/algorithm.md` 与 `references/output_contract.md`，契约示例见 `assets/example_case.json`。

## 好任务

研究论文 PDF 是给人看的版面文件，不是结构数据：双栏排版把同一段正文拆到左右两栏，页眉页脚和页码混进正文流，表格在文本抽取后退化成一行行碎词，公式编号 `(1)` 常与表达式分家，图注与图片没有天然绑定，参考文献是一整块文本，扫描件与加密件则根本没有可读文字层。直接让模型看抽出来的纯文本会犯几类固定错误：按内容流顺序读双栏（左一行右一行混读）；把页眉页脚当正文；声称读出了表格、图或公式编号却无法回到原文定位；把扫描件的空结果当作成功；把不确定的内容写成事实。这道题值得做，因为它是所有文献类任务（综述、复现、翻译、抽取）的第一道工序：解析结果必须可回溯到页码与坐标，错误与缺口必须显式暴露，后续步骤才可能可信。

## 好作品

核心入口是 `scripts/pdfparse.py`（`backends` / `probe` / `extract` / `parse` / `verify` / `finalize` / `run` / `demo`）。在运行环境中的完整流程：

```sh
python3 -B /skills/weekly-skill/scripts/pdfparse.py backends
python3 -B /skills/weekly-skill/scripts/pdfparse.py probe /input/paper.pdf
python3 -B /skills/weekly-skill/scripts/pdfparse.py run --case /input/case.json --out-dir /app/output
python3 -B /skills/weekly-skill/scripts/pdfparse.py verify /app/output/result.json
python3 -B /skills/weekly-skill/scripts/pdfparse.py demo --out-dir /app/work/demo
```

`run` 写出 `/app/output/result.json`、`parsed.json`、`reading.md`；`--pdf` 显式指定 PDF，或由 `--case` 自动发现；`--case-id` 覆盖案例 id；`--require a,b` 追加契约字段。抽取失败（加密、损坏、缺文件、无可用后端）时仍写出 `status: failed` 的 `result.json` 并返回 0，便于平台读取；`verify` 不通过返回 1；用法或输入错误返回 2。

流程要点：

- **抽取与回退**：`--backend auto` 依次尝试 fitz → pdfplumber → poppler（`pdftotext`）→ native（内置纯标准库 PDF 解析器），每次尝试写入 `backend_attempts`；加密 PDF 直接给 `encrypted PDF: password required`，不盲目重试。四种后端输出同一套规范化行（左上原点、pt、`[x0, y0, x1, y1]`），结构化阶段与后端解耦。
- **版面恢复**：页眉页脚（边带内跨页重复文本与页码模式）移入 `headers_footers`，不再污染正文；底部小字号脚注单独成块并记入 `footnotes`；用「两侧各 ≥ 3 行、行长足够、同基线配对受控」的 gutter 判定区分单双栏，通栏行切带、带内先左后右；行按行距、字号、缩进合并成块，处理行尾连字符与 CJK 拼接。
- **结构识别**：首页最大字号块为标题；作者、单位、摘要、关键词按版式与句式判定；编号标题按点数给层级并用栈维护 `parent`/`children`；表格优先用后端网格，否则把同基线行合成合成行后按列锚点对齐恢复文本网格，两种来源按重叠率去重；图注就近绑定图片 bbox（无图片信息时 `caption_only`、`bbox: null`）；公式抽取编号、表达式文本与符号集合；参考文献按 `[n]` 拆分并抽年份与 DOI。
- **契约与证据**：`result.json` 保留 `output_contract` 请求的全部字段并必有 `case_id`；`evidence` 为标题、章节、表、公式、图、图注、参考文献逐项给出 `page`、`block_id`、`bbox`；`uncertainty`、`limits`、`diagnostics`、`change_log` 如实记录；映射不到的契约字段写 `null`、记 `contract_gaps` 并把 `success` 降为 `partial`，绝不编造；`result.json` 内嵌完整 `parsed_document` 与 `reading_markdown`。
- **自查**：`verify` 对 `parsed.json` 跑 15 项结构检查，对 `result.json` 再跑 5 项契约检查（共 20 项）；测试中对篡改页码、重复块 id、改 `n_rows`、坏 caption 目标、假状态、打乱阅读顺序均能报出对应失败检查。
- **异常与复用**：扫描件无文字层且无 OCR 引擎 → `status: failed`、`uncertainty: no_text_layer`、`blocks: []`；有 `tesseract` 时才尝试 OCR 并标 `ocr_text`；空文件、非 PDF、缺文件、坏 JSON 均给可读诊断；阈值集中在 `assets/config.json`，`--config` 可覆盖；`scripts/rpp_synth.py` 可现场生成自造 PDF 供复测；`references/` 写明算法规则与输出契约。

## 好效果

**以下全部为自造样例，不代表官方评分。** `python3 -B scripts/pdfparse.py demo --out-dir /app/work/demo` 由 `scripts/rpp_synth.py` 现场生成一份虚构的两栏论文（2 页，`two_col.pdf`，含压缩与非压缩两份）、扫描件（`scanned.pdf`）、加密件（`encrypted.pdf`）与损坏件（`bad.pdf`），并用一个朴素基线（不解析版面、按 PDF 内容流顺序直接拼接文本，即把 PDF 当纯文本读）做对照：

| 指标 | 朴素做法（内容流顺序） | 本 Skill |
| --- | ---: | ---: |
| 阅读顺序 token LCS（对真值阅读顺序） | 0.78 | 1.00 |
| 输出 token 数（真值 464） | 482 | 468 |
| 章节（真值 8） | 0 | 8（编号、标题、层级全匹配） |
| 表格（真值 4×3） | 0 | 1（行列与真值一致，绑定表注） |
| 公式（编号 + 符号） | 0 | 1（编号 1，文本 `E = α h + β`，符号 α β） |
| 参考文献 | 0 | 3（`[1]`–`[3]`，年份 2024–2026） |
| 图 / 图注 | 0 / 0 | 1 / 2（Table 1、Figure 1 与目标互链） |
| 页眉页脚泄漏 | 2 | 0（移除 4 条：页眉 2、页脚 2） |
| 元数据（标题/作者/单位/摘要/关键词） | 无 | 全部与真值一致 |

- **自检**：本 Skill 的 `parsed.json` 过 `verify_parsed` 15/15，`result.json` 过 `result_verification` 5/5，`pdfparse.py verify result.json` 共 20/20（退出码 0）；朴素结果没有任何结构字段、证据或状态。
- **确定性**：同一输入重复运行 `result.json`、`parsed.json`、`reading.md` 逐字节一致（demo 的 `result.json` 为 64703 字节），UTF-8 无 BOM、无 U+FFFD。
- **跨后端一致**：在自造两栏样例上，native / fitz / pdfplumber / auto 四种后端的 `status`、8 个章节（编号/标题/层级）、4×3 表格、公式编号与表达式、图注与参考文献、15/15 自检、LCS 1.0 全部一致；`full_text` 因 fitz 行 bbox 更高，在个别段落边界相差一个换行，测试比较 token 序列而不是原文。
- **边界（均为实测）**：扫描件 → `status: failed`、`uncertainty: [no_text_layer]`、`blocks: 0`；加密件 → `encrypted PDF: password required`（`probe`/`parse` 退出码 2，`run` 落 `failed` 结果并返回 0）；损坏件 → `not a PDF (missing %PDF- header)`；空文件 → `PDF is empty (0 bytes)`；缺文件 → `PDF not found`；无文字层不伪造文本，缺标题记 `title_missing`。
- **篡改可发现**：`verify_parsed` 对页号越界、块 id 重复、`n_rows` 不符、caption 目标不存在、`partial` 却无不确性、阅读顺序对调分别报出 `page_references`、`unique_block_ids`、`tables`、`captions_figures`、`status_consistency`、`reading_order` 失败。
- **单元测试**：仓库 `tests/test_reading_pdf_parse_skill.py` 的 23 项 unittest 全部通过（约 24 秒），覆盖后端探测与 OCR 诚实性、原生行规范化、元数据、章节层级与父子关系、阅读顺序对朴素基线、页眉页脚剔除、脚注、表格与表注、公式编号与符号、图与图注、参考文献标签与年份、文本规范化辅助函数、Flate 与非压缩 PDF 解析等价、扫描件/加密/坏与缺失输入、verify 篡改检测、finalize 契约与缺口、CLI 端到端与边界、确定性与 `reading.md` 卫生、朴素基线指标、可选后端与 native 一致（后端缺失时自动跳过并验证 native 存在）。
- **已知限制**：扫描件需外部 `tesseract` 才能出文本，否则如实 `failed`；三栏以上、通栏图表穿过栏沟或极窄栏距可能使 gutter 判定退化回简单顺序；合并单元格、斜线表头、跨页表格不重建合并关系；图片型表格只有在后端给出网格时才有；公式只识别带编号行与符号集合，不做 LaTeX 或语义还原；原生后备不处理 `/Rotate` 旋转重排，未嵌入 ToUnicode 的 CID 字体输出 U+FFFD 并记 `garbled_font`；不同后端在块边界换行上可能存在一个换行的差异。以上结果只反映自造合成样例，没有使用任何官方案例、白板或预写答案，也不代表任何官方得分。
