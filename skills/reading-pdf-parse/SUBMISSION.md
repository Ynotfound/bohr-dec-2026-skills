# reading-pdf-parse · 研究论文 PDF 结构化解析

作品目录见 `GITHUB_URL.txt`。离线、确定性、核心仅依赖 Python 3.10+ 标准库（PyMuPDF / pdfplumber / poppler / tesseract 为可选增强）；用法见 `SKILL.md`，规则见 `references/algorithm.md` 与 `references/output_contract.md`，契约示例见 `assets/example_case.json` 与 `assets/example_output.json`（虚构问答字段节选，非正式案例）。

## 好任务

研究论文 PDF 是给人看的版面文件，不是结构数据：多栏排版把同一段正文拆到左右栏（对齐行式排版的内容流甚至按行左右交错），页眉页脚和页码混进正文流，表格在文本抽取后退化成碎词，公式编号 `(1)` 常与表达式分家，上下标只是小字号偏移 run，图注与图片没有天然绑定，参考文献是一整块文本（编号、作者、年份、DOI/URL/arXiv 混排），跨页段落被页边界截断，扫描件与加密件根本没有可读文字层。直接让模型看抽出来的纯文本会犯几类固定错误：按内容流或按行读多栏导致句子交错；把页眉页脚当正文；声称读出了表格、公式或上下标却无法回到原文定位；把扫描件的空结果当成功；把不确定的字段写成事实；遇到题面要求的非常规字段名（如 `paper_title`、`bibliography`）就编一个值。这道题值得做，因为它是文献类任务（综述、复现、翻译、抽取）的第一道工序：解析结果必须可回溯到页码与坐标，错误、缺口与人工接管建议必须显式暴露，后续步骤才可能可信。

## 好作品

核心入口是 `scripts/pdfparse.py`（`backends` / `probe` / `extract` / `parse` / `verify` / `finalize` / `run` / `overview` / `attach` / `locate` / `answer` / `demo`）。在运行环境中的完整流程：

```sh
# 零参数主命令：自动读 /input/case.json、发现 PDF、写 /app/output
python3 -B /skills/weekly-skill/scripts/pdfparse.py run
python3 -B /skills/weekly-skill/scripts/pdfparse.py backends
python3 -B /skills/weekly-skill/scripts/pdfparse.py probe /input/paper.pdf
python3 -B /skills/weekly-skill/scripts/pdfparse.py run --case /input/case.json --out-dir /app/output
python3 -B /skills/weekly-skill/scripts/pdfparse.py verify /app/output/result.json
python3 -B /skills/weekly-skill/scripts/pdfparse.py overview /app/output/result.json
python3 -B /skills/weekly-skill/scripts/pdfparse.py attach /app/output/result.json --patch /app/work/patch.json --case /input/case.json
python3 -B /skills/weekly-skill/scripts/pdfparse.py locate /app/output/result.json --query "corresponding author"
python3 -B /skills/weekly-skill/scripts/pdfparse.py answer /app/output/result.json --id q3 --text "..." --quote "verbatim sentence" --class direct
python3 -B /skills/weekly-skill/scripts/pdfparse.py answer /app/output/result.json --id q3 --undetermined --reason "the document does not name a corresponding author"
python3 -B /skills/weekly-skill/scripts/pdfparse.py demo --out-dir /app/work/demo
```

`run` 写出 `/app/output/result.json`、`parsed.json`、`reading.md`；无参数时自动读取 `/input/case.json` 并在 `/app/output` 或 `/input` 存在时默认写 `/app/output`（否则当前目录）；`--case` 可给 case 文件或目录（目录内依次找 `case.json`/`input.json`/`task.json`，未给路径时从 case 目录（含两级子目录，扩展名大小写不敏感）或 `/input` 发现唯一 PDF，或按 `paper|article|main|input|document|reading` 优先挑选）；`--pdf` 显式指定；`--case-id` 覆盖案例 id；`--require a,b` 追加契约字段；`--max-pages N` 只读前 N 页并记 `truncated`。抽取失败（加密、损坏、缺文件、无可用后端）时仍写出 `status: failed` 的 `result.json` 并返回 0，便于平台读取；`verify` 不通过返回 1；用法或输入错误返回 2。

流程要点：

- **抽取与回退**：`--backend auto` 依次尝试 fitz → pdfplumber → poppler（`pdftotext`）→ native（内置纯标准库 PDF 解析器），每次尝试写入 `backend_attempts`；加密 PDF 直接给 `encrypted PDF: password required`，不盲目重试。四种后端输出同一套规范化行（左上原点、pt、`[x0, y0, x1, y1]`，可选 `scripts` 上下标 run）；原生后备支持 FlateDecode/ASCIIHexDecode、Type0/Identity-H + ToUnicode、无 ToUnicode 的 `UniGB-UCS2-H`/UTF16 编码（UTF-16BE 直接解码，不再算乱码）、Form XObject（`Do`，含 `/Matrix` 与嵌套资源）、简单字体 `/Widths` 与 `/Differences`；原生行聚类用 `yb_ref` 跟踪最大字号基线并把上下标小 run 并入宿主行。
- **版面恢复**：页眉页脚（边带内跨页重复文本 `header`/`footer` 与页码模式 `page_number`）移入 `headers_footers`，不再污染正文；底部小字号脚注单独成块并记入 `footnotes`；gutter 检测支持 1–3 栏（最宽合格栏沟 + 左/右子区间再找一条，`reading_order_basis` 记 `column_gutter_xy` 或 `multi_column_gutter_xy`、`columns`、`gutters`），通栏行切横带、带内按栏从左到右、各栏自上而下，对齐行式两栏/三栏不再被按行混读；行按行距、字号、缩进、单元起始合并成块，处理行尾连字符与 CJK 拼接；标题前的前置块记 `front` 并列入 `metadata.front_matter`。
- **结构识别**：首页前 10 块中最大字号块满足 `≥ 1.35×` 正文即标题（`title_basis` 记倍数，如 `1.60x`）；作者、单位、摘要、关键词按版式与句式判定；编号标题按点数给层级并用栈维护 `parent`/`children`，无编号标题按字号 `≥ 1.12×` 或加粗短行判定；表格优先后端网格，否则同基线合成行后按列锚点恢复文本网格（含 `numeric_cols`、表注绑定与去重）；图注就近绑定图片 bbox（无图片信息时 `caption_only`、`bbox: null`）；公式抽编号、表达式、符号集合与 `superscripts`/`subscripts`；参考文献按行首 `[n]`/`n.`/作者行分组并解析 `label`/`year`/`doi`/`authors`/`title`/`venue`/`url`/`arxiv`；相邻页同章节的 `body` 块按句末标点/大小写规则互记 `continued_to`/`continued_from`。
- **Markdown 成果**：`reading.md`（demo 两栏样例 4223 字节）由 `# 标题`、`Authors:`、`Affiliations:`、`> source:` 行、`## Abstract` 与 `Keywords:`、按页 `## Page N` 分隔的逐块 `[块 id | 角色]` 锚点正文（标题/作者/单位/摘要/关键词与参考文献块同样带锚点；heading 块渲染为带章节编号的 `## 1 Introduction`/`### 2.1 ...` 标题并附 `[id | heading]` 标签）、表格网格、公式代码块与末尾 `## Uncertainties` 组成，每个块都能按 id 回到 `parsed.json` 的页码与 bbox。`finalize` 在契约解析之前生成 `reading_markdown`，别名支持 `reading_markdown`/`markdown`/`markdown_report`/`reading_report`、`parsed_document`、`input_id`/`task_id`/`source_id`、`page_furniture`/`running_headers`/`running_footers`；`markdown` 类启发式放在规则表最后，避免抢占 `table`/`figure` 等更具体关键词，未命中的自定义契约字段留缺口交由 `attach` 回填。
- **契约与证据**：`result.json` 保留 `output_contract`（支持嵌套 `task.contract.required_fields` 等 10 种容器键）请求的全部字段并必有 `case_id`；契约字段按“精确键 → 别名表 → 启发式关键词”解析（`paper_title`→`title`、`bibliography`→`references`、`page_count`→`len(pages)` 等），`contract_resolution` 记录每个字段来源；映射不到写 `null`、记 `contract_gaps` 并把 `success` 降为 `partial`。`evidence` 为标题、前置元数据（作者/单位/摘要/关键词/DOI/年份/期刊/arXiv）、章节、表、公式、图、图注、脚注、页眉页脚与参考文献逐项给出 `page`、`block_id`、`bbox`（`header_footer` 带 `role`）；`state_reason` 一句话说明状态，`handoff` 把每条不确定性/缺口转成 `{page, kind, detail, action}` 人工接管建议；`result.json` 内嵌完整 `parsed_document` 与 `reading_markdown`。
- **overview 与 attach**：`overview` 输出紧凑摘要（状态、计数、缺口、handoff、检查计数）；题面要求但未直接计算的字段，依据证据写入 `patch.json` 后用 `attach` 回填并重跑 6 项结果自检，补全缺口自动把 `partial` 升回 `success`；`attach` 拒绝改动流水线自有字段（`schema`/`tool`/`parsed_document`/`verification`/`result_verification`/`source`）与无 `--force` 覆盖非空旧值（返回 2 且原文件不变），仍有缺口时把 `success` 降为 `partial`。
- **问答与证据作答**：case 提供 `questions`/`required_answers` 等键时，`run`/`finalize` 自动发现问题并按规则回答客观题（页数、章节计数/清单、表格/图/公式/参考文献计数、标题、作者、单位、摘要、关键词、年份、DOI、arXiv、会议/期刊），每条答案带 `method: rule:<名称>` 与逐字证据（`page`、`block_id`、`bbox`、`quote`）；规则未命中的问题保持 `open`，写入 `open_questions`、`state_reason`（`open questions: ...`）与 `handoff`（`kind: open_question`），状态降为 `partial`。`locate --query` 按词项/CJK 二元组打分返回候选块与摘录，`locate --exact` 逐字定位引文（可加 `--block`/`--page`）；`answer` 用 `--quote` 或 `--block` 附加有据答案，`--undetermined --reason` 如实标注无法回答，全部解决后 `result_verification` 的 `answers` 检查通过、状态自动升回 `success`；伪造引文、不存在的块、越界或错配页码、缺证据、无理由 undetermined、未知问题 id（未加 `--allow-new`）均返回 2 且原文件不变。`attach` 合并 `answers` 后刷新 `question_answers` 等别名并重算 `open_questions`；`overview` 增加 `doi`/`year`/`venue`/`arxiv`、`counts.questions/answers/open_questions` 与答案摘要。
- **自查**：`verify` 对 `parsed.json` 跑 17 项结构检查（含 `cross_page_links` 续接互链、`scripts_traceable` 上下标可回溯），对 `result.json` 再跑 6 项契约检查（含 `evidence_links` 证据索引），case 含问题时自动追加第 7 项 `answers` 答案证据检查（逐字引文、块存在与页码一致、`evidence_class`、undetermined 理由、id 唯一与完整覆盖、`success` 不遗留 open 问题、answers 类契约字段非空），共 23 项（有问答案例 24 项）；测试对篡改页码、重复块 id、改 `n_rows`、坏 caption 目标、假状态、打乱阅读顺序、打断续接互链、改上下标文本/bbox、伪证据 `block_id`、伪造引文、错块/错页、重复或缺失答案、无理由 undetermined 均能报出对应失败检查。
- **异常与复用**：扫描件无文字层且无 OCR 引擎 → `status: failed`、`uncertainty: no_text_layer`、`blocks: []`；有 `tesseract` 时才尝试 OCR 并标 `ocr_text`；有图但文字层 < 40 字符记 `sparse_text_layer`；0 页 PDF 记 `no_pages`；`--max-pages` 截断记 `truncated`；空文件、非 PDF、缺文件、坏 JSON 均给可读诊断；阈值集中在 `assets/config.json`，`--config` 可覆盖；`scripts/rpp_synth.py` 可现场生成 10 个自造 PDF 供复测；`references/` 写明算法规则与输出契约。

## 好效果

**以下全部为自造样例，不代表官方评分。** `python3 -B scripts/pdfparse.py demo --out-dir /app/work/demo` 由 `scripts/rpp_synth.py` 现场生成 10 个虚构 PDF，并用一个朴素基线（不解析版面、按 PDF 内容流顺序直接拼接文本，即把 PDF 当纯文本读）做对照：

| 指标 | 朴素做法（内容流顺序） | 本 Skill |
| --- | ---: | ---: |
| 两栏 `two_col.pdf` 阅读顺序 token LCS（对真值） | 0.78 | 1.00 |
| 两栏输出 token 数（真值 464） | 482 | 468 |
| 两栏章节 / 表格 4×3 / 公式(1) / 参考文献 / 图 / 图注 | 0 / 0 / 0 / 0 / 0 / 0 | 8 / 1 / 1 / 3 / 1 / 2（全与真值一致） |
| 两栏页眉页脚泄漏（移除 4 条） | 2 | 0 |
| 对齐两栏 `aligned_cols.pdf` LCS（1 页，栏沟 `[269.0, 318.0]`） | 0.60（逐行左右混读） | 0.99（`column_gutter_xy`，2 栏，12 块） |
| 三栏 `three_col.pdf` LCS（2 页，栏沟 `[198.0, 222.0]`、`[372.0, 404.0]`） | 0.44 | 1.00（`multi_column_gutter_xy`，3 栏，22 块，9 章节全匹配） |
| 三栏页眉页脚（移除 4 条：页眉/页脚各 2） | 页眉泄漏 2 | 泄漏 0 |
| 硬特性 `hard_features.pdf` LCS / 泄漏 / 乱码 | 0.99 / 0 / 0 | 0.99 / 0 / 0（24 块） |

- **硬特性真值核对（`hard_features.pdf`，2 页）**：标题 `1.60x`、5 个章节、公式 `(2)` 文本 `P = α x + γ` 与符号 α γ、上下标 `2`/`3`（`scripts` 带 bbox，落在所属块内）、`electro-`+`chemical` 去连字符合并为 `electrochemical`、连字 `ﬁrst-order` 还原为 `first-order`、4×4 表格 `numeric_cols [1, 2]` 且绑定表注、3 条参考文献 8 字段（`label`/`year`/`authors`/`title`/`venue`/`doi`/`url`/`arxiv`）全部与真值一致、跨页续接块互链（`continued_to`/`continued_from`）、页眉页脚 2 条被移除且无 `page_number` 块残留、`status: success`、`uncertainty: []`。
- **原生后端特例**：`form_xobject.pdf` 与 `ucs2_font.pdf` 均由 native 从 Form XObject（`Do`）与无 ToUnicode 的 `UniGB-UCS2-H` 字体恢复标题与正文，`garbled_chars: 0`、`status: success`、`verify_parsed` 17/17。
- **自检**：两栏 `parsed.json` 过 `verify_parsed` 17/17，`result.json` 过 `result_verification` 6/6，`pdfparse.py verify result.json` 共 23/23（退出码 0）；对齐两栏、三栏、硬特性、Form XObject、UCS2 五个样例的 `verify_parsed` 均为 17/17。
- **真实论文常见形态**：作者-年份（无编号）参考文献 `label: null` 不再让 `references` 自检误报失败（改为只校验非空 label 互不重复且 index 互不重复），规则作答改用 `1.`/`2.` 序号；`reading_markdown`/`markdown`/`parsed_document`/`input_id`/`page_furniture` 等契约键可直接解析且不产生假缺口，`reading.md` 中前置元数据与参考文献块均带 `[块 id | 角色]` 锚点；`run` 零参数即可在容器内写出 `/app/output`；大小写扩展名（`.PDF`）与嵌套子目录中的 PDF 也能被发现。
- **确定性**：同一输入重复运行 `result.json`、`parsed.json`、`reading.md` 逐字节一致（demo 的 `result.json` 为 70696 字节、`reading.md` 为 4223 字节、`parsed.json` 为 27322 字节），UTF-8 无 BOM、无 U+FFFD。
- **跨后端一致**：在自造两栏样例上，native / fitz / pdfplumber / auto 四种后端的 `status`、8 个章节（编号/标题/层级）、4×3 表格、公式编号与表达式、图注与参考文献、自检 17/17、LCS 1.0 全部一致；`full_text` 因 fitz 行 bbox 更高，在个别段落边界相差一个换行，测试比较 token 序列而不是原文。
- **边界（均为实测）**：扫描件 → `status: failed`、`uncertainty: [no_text_layer]`、`blocks: 0`；加密件 → `encrypted PDF: password required`（`probe`/`parse` 退出码 2，`run` 落 `failed` 结果并返回 0）；损坏件 → `not a PDF (missing %PDF- header)`；空文件 → `PDF is empty (0 bytes)`；缺文件 → `PDF not found`；0 页文档 → `no_pages`；截断 → `truncated` + `partial`；稀疏文字层页 → `sparse_text_layer`；无文字层不伪造文本，缺标题记 `title_missing`。
- **契约缺口与回填（实测）**：`output_contract` 含未命中字段 `mystery_score` 时 `contract_gaps: [mystery_score]`、状态 `partial`、`handoff[0].kind: contract_gap`；`attach` 写入补丁后缺口清空、状态升回 `success`、`contract_resolution.mystery_score: attached`；无 `--force` 改非空字段或改 `schema` 返回 2 并保留原值。
- **篡改可发现**：`verify_parsed` 对页号越界、块 id 重复、`n_rows` 不符、caption 目标不存在、`partial` 却无不确性、阅读顺序对调、打断续接互链、篡改 `scripts` 文本或 bbox 分别报出 `page_references`、`unique_block_ids`、`tables`、`captions_figures`、`status_consistency`、`reading_order`、`cross_page_links`、`scripts_traceable` 失败；`verify_result` 对伪证据 `block_id` 报 `evidence_links` 失败。
- **问答（自造样例，虚构问题）**：给两栏样例加 3 个问题（页数、参考文献数、通讯作者）后，`run` 自动答出 2 题（`rule:page_count` 值 2、`rule:reference_count` 值 3，各带逐字证据），通讯作者题保持 open，状态 `partial`、`state_reason: partial extraction: open questions: q3`、`result_verification` 6/7（`answers` 检查报 `answers[2]:open`）；`locate --query` 将含 sweep/control/parameter/response/fictional 的句子排到首位（`p1-b014`），`locate --exact` 返回该块与逐字引文；`answer --quote` 后 6/7，`answer --undetermined --reason` 后 `status: success`、`result_verification` 7/7、`handoff: []`；答案别名契约键 `question_answers` 随 `answer` 刷新且与 `answers` 相同；`overview` 返回 `counts.questions/answers/open_questions` 与每条答案摘要（虚构节选见 `assets/example_output.json`）。
- **单元测试**：仓库 `tests/test_reading_pdf_parse_skill.py` 的 60 项 unittest 全部通过（约 50 秒），覆盖后端探测与 OCR 诚实性、原生行规范化、元数据、章节层级与父子关系、阅读顺序对朴素基线、页眉页脚剔除、脚注、表格与表注、公式编号与符号、图与图注、参考文献标签与年份（含行级分组与 8 字段）、文本规范化辅助函数、Flate 与非压缩 PDF 解析等价、扫描件/加密/坏与缺失输入、verify 篡改检测（含续接/上下标/证据）、finalize 契约与缺口、嵌套契约键与启发式字段名、attach 回填/保护/`--force`/`--require` 降级、overview 与 CLI `--case` 目录/空格路径/glob 发现、CLI 端到端与边界、确定性与 `reading.md` 卫生、朴素基线指标、可选后端与 native 一致、对齐两栏/三栏阅读顺序与栏沟依据、零页/稀疏/截断降级、硬特性全链路、Form XObject 与 UCS2 字体、跨页续接/上下标/证据篡改检测、问答问题发现（多种容器键、required 过滤 answers 类键）、规则自动作答与守卫（页数/章节/表/图/公式/参考文献/元数据）、open 问题降级与计算字段（word_count/char_count）、answers 别名契约键刷新、答案自检失败标签（伪造引文、伪块、越界/错配页码、缺证据、无理由 undetermined、重复/缺失 id、success 遗留 open、非法 class、空 answers 契约字段）、CLI locate/answer 全流程与拒绝路径、居中标题两栏、多行图注合并与图文绑定、图表/摘要/关键词正则与符号、原生 Differences/Symbol 字体回退与乱码标记、`reading.md` 标题/作者/摘要/关键词、按页 `## Page N`、编号章节标题、逐块锚点与失败文档渲染、`reading_markdown`/`paper_markdown`/`parsed_document`/`input_id`/`page_furniture` 契约字段解析与未命中字段留缺口、`evidence` 覆盖前置元数据/脚注/页眉页脚、作者-年份参考文献自检与自动作答、大小写与嵌套目录 PDF 发现、`run` 默认输出目录。
- **已知限制**：扫描件需外部 `tesseract` 才能出文本，否则如实 `failed`；多栏检测上限 3 栏，四栏以上、通栏图表穿过栏沟或极窄栏距可能使判定退化，单页截断的多栏文档因缺少跨页页眉证据可能退化，`reading_order_basis` 与 `truncated` 会如实记录；合并单元格、斜线表头、跨页表格不重建或合并（相邻页同一张表是两条记录）；图片型表格只有在后端给出网格时才有；公式只识别带编号行与符号集合，不做 LaTeX 或语义还原；原生后备不做 `/Rotate` 重排、不识别竖排，未嵌入 ToUnicode 且非 UCS2 编码的 CID 字体输出 U+FFFD 并记 `garbled_font`；不同后端在块边界换行上可能存在一个换行的差异，`scripts` 阈值因后端而异。问答自动规则只覆盖可由解析结果直接计算的客观题（计数、清单、元数据字段），主观或跨块推断题保持 open 交由 `locate`/`answer` 处理；`answer --quote` 只接受逐字引文，跨块事实需用 `--class inferred` 加多段引文或块证据。以上结果只反映自造合成样例，没有使用任何官方案例、白板或预写答案，也不代表任何官方得分。
