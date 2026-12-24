# 检查项、算法与边界

## 1. finding 码表

| 码 | 级别 | 触发条件 | 处理 |
| --- | --- | --- | --- |
| `UNSOURCED_NUMBER` | high | 稿件数值令牌找不到数值相等的证据卡 | 改回卡片原值或删去；确需该值则写 `[[GAP]]` |
| `UNIT_MISMATCH` | medium | 数值匹配到卡片但单位归一化后不同 | 改成材料单位或核对换算 |
| `EVIDENCE_UNRESOLVED` | high | `[E###]` 不在 cards 中 | 用 `cards --list` 修正卡号 |
| `CITATION_UNRESOLVED` | high | `[@key]` 不在文献卡中 | 修正键或删除；不得虚构文献 |
| `CLAIM_EVIDENCE_MISMATCH` | medium | 含数值句子的证据标记未覆盖句中**全部**数值令牌（纯数值卡只算自身值；stat 卡算自身及原文子数值；段落/笔记/图注/行卡算原文所有数值与 `col=value`；行卡字典值亦计入） | 补标覆盖该数值的卡（如整段笔记卡）或删去无源值 |
| `CLAIM_UNMARKED` | low | 含数值句子没有 `[E###]` 标记 | 补标记（数字仍需被某卡覆盖） |
| `SECTION_MISSING` | high | required 章节未出现 | 补写该节或调整 `sections_required` |
| `EMPTY_SECTION` | medium | 章节标题存在但正文为空（preamble 除外） | 补内容或删除空节 |
| `DUPLICATE_SECTION` | low | 同一 canonical 章节出现两次 | 合并章节 |
| `SECTION_ORDER` | low | 章节顺序偏离常规（如 Methods 在 Introduction 前） | 按常规/模板重排 |
| `ABSTRACT_NUMBER_UNSUPPORTED` | medium | 摘要数值在方法/结果/讨论/结论中找不到同值 | 摘要只用正文出现的数值 |
| `SAMPLE_SIZE_VARIANTS` | medium | 稿件出现多个不同 `n = X` | 核对分组/汇总口径，必要时在 GAP 说明 |
| `MATERIAL_CONFLICT` | medium | 材料同语境数值互相矛盾（分组键 = 单位 + 前 4 词元窗口 + 句内前置数字 `window_pre` + 数字后小整数 `window_post`；自动并入 gaps） | 草稿保留分歧并写 `[[GAP: 请确认]]` |
| `REFERENCE_FIELD_MISSING` | low | 文献卡缺 authors/year/title/journal/doi | 照实渲染缺项，不补造 |
| `REFERENCE_UNCITED` | low | 提供了文献却从未被 `[@key]` 引用（含全稿无引用而列出文献清单的情形） | 引用或说明；必要时写 `[[GAP]]`/删除虚构条目 |
| `DUPLICATE_REFERENCE` | medium | 两条文献 DOI 相同，或标题（≥12 字符）+ 年份相同 | 去重或核对材料 |
| `CITATION_TEXT_UNMATCHED` | low | 正文手写 `(Author, Year)` 与文献卡不符 | 改用 `[@key]` 或核对文献 |
| `CITATION_INDEX_OUT_OF_RANGE` | high | 数字引用 `[n]` 超出文献条目数 | 修正编号 |
| `CITATION_WEAK_MATCH` | low | 引用句与文献标题/期刊/作者无共同关键词（启发式；`ignore_citation_support` 可关） | 核对引用是否张冠李戴 |
| `CAPTION_UNDEFINED` | medium | 正文引用了未定义的 `Figure/Table/图/表 N` | 补定义句 `Table 1. ...` 或修正编号 |
| `CAPTION_DUPLICATE` | medium | 同一图表编号被定义多次 | 保留唯一 caption |
| `CAPTION_UNCITED` | low | 定义了 caption 但正文从未引用 | 正文加 `Table 1 reports ...` 或删 caption |
| `CAPTION_SEQUENCE_GAP` | low | 图表编号不连续（缺号） | 顺序编号或说明 |
| `ABBR_UNDEFINED` | low | 全大写缩写未在稿内定义（忽略常用词表及统计/化学/方法常见缩写） | 首次出现处写全称（缩写） |
| `ABBR_USED_BEFORE_DEFINITION` | low | 缩写在全称定义前已使用 | 首次出现处定义 |
| `TERM_INCONSISTENT` | low | `notes.terms` 中偏好词的变体出现在正文（报告次数） | 统一为偏好词或调整术语表 |
| `WORD_LIMIT_EXCEEDED` | medium | 摘要超 `abstract_word_limit` 或正文超 `max_words` | 精简文本或更新 `notes.constraints` |
| `WORD_LIMIT_BELOW` | low | 摘要低于 `abstract_word_min` 或正文低于 `min_words` | 补足内容（不得灌水/编造） |
| `CONTRACT_FIELD_MISSING` | high/low | result.json 缺 output_contract 字段（required 为 high，可选为 low） | 补字段 |
| `CONTRACT_FIELD_EMPTY` | high/low | 字段为 null/空串/空列表/空字典（required 为 high，可选为 low） | 用 notes 显式填充或说明 |
| `CASE_ID_MISMATCH` / `CASE_ID_MISSING` | high/medium | case_id 与 case.json 不一致或缺失 | 保留原 case_id |
| `STATUS_INVALID` | medium | status 不在 complete/partial/needs_review/failed | 修正 |
| `MARKER_RESIDUAL` | high | 稿件残留 `[E###]`（含 `[ E001 ]` 间隔写法）、`[@...]`、`[[GAP` | 用 `build`/`run` 输出替换 |
| `MANUSCRIPT_UNAVAILABLE` | high | `check` 找不到稿件文本 | 检查契约的稿件字段或传 `--manuscript`；`result.json` 顶层 `manuscript` 可直接读取 |

## 2. 数值抽取与匹配

- 数值清洗：统一 `−/–/—` 为 `-`、全角 `％` 为 `%`、`NBSP` 为空格；带千分位的整数（`1,250`）去逗号，欧洲小数逗号（`41,8`）转小数点；科学计数 `1.2 × 10^3`、`4.2 × 10⁴`、`2.5e-3` 规范化为普通十进制字符串（指数绝对值 ≤30）。`p` 值、`n`、SD 等统计量保留原始写法。
- 单元模式优先于通用数字：`x ± s`、`SD 4.7`/`SE`/`SEM`（独立 `stat` 卡，单位 `sd`）、`p < / = / > 0.05`（可带 `-values`）、`n = 12`、`12-fold`、科学计数（带单位时）、区间 `10-20%`/`5 to 10 mg/kg`（仅当区间后带单位时拆成两端同单位数值；无单位区间留给通用规则）、固定 `NUM` 组合；最后通用数字须带单位、带小数点或整数位 ≥3 才收录（避免章节号、纯小整数噪声）。
- 单位表覆盖常见 SI、浓度、时间、温度、计数、`%`（含全角）、`mg kg-1` 复合单位与 `w/w` 等；抽取时把 `％→%`、`℃→°C`、`µ→μ` 规范显示，`norm_unit` 进一步小写、去空格并把 `mg kg-1`/`mg kg−1`/`mg·kg-1` 归为 `mg/kg`；不做换算（mg/L 与 g/L 不同并报 `UNIT_MISMATCH`）。
- 句切分：句末 `.!?。！？` 后断句，但 `et al.`、`Fig.`、`Eq.`、`vs.`、`No.`、`Tab.`、`Ref.`、`ca.`、`e.g.`、`i.e.`、`Dr.`、`St.` 等缩写与首字母缩写（`J. Smith`）处不断句；小数点（`41.8%`）不断句。断句用于 evidence_map 与 `CLAIM_EVIDENCE_MISMATCH`。
- 匹配：`Decimal` 相等，或卡片值按稿件的小数位数四舍五入（HALF_UP/HALF_EVEN/DOWN）后相等且稿件至少保留 1 位小数；整数舍入（41.8→42）不算匹配。匹配对卡片值建立 `Decimal` 索引（精确值哈希表 + 舍入候选 `[a−q, a+q]` 二分窗口，数值文本解析 `lru_cache` 复用），与逐卡线性比对结果一致且保持原卡片顺序；数百数值卡的案例仍保持近线性耗时。
- 稿件扫描前屏蔽（等长空格替换）：DOI、URL、行内代码、`[GAP: ...]`、`[n,m]` 数字引用、`Figure/Table/Fig./表/图 N` 标签编号、`(Author, Year)` 与 `Author et al. (Year)` 年份（含中文 `(陈明 & 李华, 2022)` 等括号年份）。参考文献章节整体跳过。
- 摘要-正文核对：摘要每个数值令牌须在 Methods/Results/Discussion/Conclusion 找到相等或可舍入对齐的值。

## 3. 材料矛盾窗口（MATERIAL_CONFLICT）

对每个数值/统计卡，取其所在句子中该数值之前最多 4 个词元，数字替换为 `#`、小写、附归一化单位形成上下文键；要求至少 2 个含字母词元且有一个长度 ≥3（过滤 `n = #` 等泛化键）；表格行卡键额外加首列身份（`row:首列=值`）避免把不同处理行当冲突。在此之上，分组签名还包含 `window_pre`（同句数值前 8 个词元中的数字，最多取 3 个，如 `Replicate 1`、`At 2%`）与 `window_post`（数值后同句内最多 2 个裸小整数，如 `after 14 d`、`replicate 2`），使 `Replicate 1: retention was 41.8% after 14 d` 与 `Replicate 2: retention was 42.3% after 14 d` 分属不同条件组而不误报；条件相同而数值不同（`At 2% biochar ... 41.8%` vs `44.1%`）仍报 `MATERIAL_CONFLICT`。同一键下出现多个不同数值即矛盾。数值卡保留 `window`/`window_pre`/`window_post` 字段。保守启发式：能发现同句式同指标两种数值（如记录 41.8% 与图注 42.3%），不理解为语义矛盾，其余需人工阅读。

## 4. 论断追溯率

`evidence_map` 中每句一条 claim。`factual_sentences` = 带 evidence、带 citations 或含数值令牌的句子；`factual_traced` = 其中带 evidence 或 citations 的句子；`ratio` 为两者之比。`build` 的 `checks.summary.traceability` 与 `demo` 报告使用同一算法。`result.json.evidence_map` 每条额外带 `evidence_detail`（id/kind/source/locator/quote，有值时含 value/unit，缺卡为 `missing: true`）与 `citation_detail`（key/label/source/year/title/journal/doi，缺字段时含 `missing_fields`，未解析为 `unresolved: true`），可离线核对来源。

## 5. 章节、图表与结构

- 章节规范化：标题中英文同义词映射到 canonical（abstract/keywords/introduction/methods/results/discussion/conclusion/limitations/data_availability/funding/author_contributions/conflict_of_interest/ethics/acknowledgements/references/supplementary）；`Results and Discussion` 同时覆盖 results 与 discussion；方法类同义词含 `材料和方法/材料与方法/实验方法/研究方法`。`sections_required` 中非 canonical 词按标题子串匹配。
- 题面必需章节检测：把 task/instruction/description/契约描述拼成文本按句/分句切分；某同义词只有出现在带要求线索（包含/包括/含/需/须/要求/附/至少/写明/给出/补全/补充/补齐/完善/附上/with/include/includes/contain/requires/must/should/organize/structure/section/format/template/comprise/consist 等）的子句中才计入；英文同义词若在题面中首字母大写（如 `Results`）也直接计入。未命中时 `required_sections_source = none_detected` 且不强制章节，并在 `uncertainty` 说明。
- 图表（`check_captions`）：定义句须在行首（可带列表符/加粗）写成 `Figure|Fig.|Table|图|表 + 编号(S1 允许) + 分隔符(. : ： — – -) + 文字`；其余位置出现的同编号为正文引用。`CAPTION_DUPLICATE`（medium，重复定义）、`CAPTION_UNCITED`（low，定义未引用）、`CAPTION_SEQUENCE_GAP`（low，编号缺号）、`CAPTION_UNDEFINED`（medium，引用未定义）。参考文献章节跳过。
- 标题结构（`check_heading_structure`）：空章节 `EMPTY_SECTION`（medium）；同一 canonical 重复 `DUPLICATE_SECTION`（low）；按 `CANONICAL_ORDER` 检查顺序，首个逆序报 `SECTION_ORDER`（low）。

## 6. 引用与文献

- 数字制渲染按首次出现顺序编号 `[n]`，作者-年份制 `(First Author et al., Year)`（>2 位作者 `et al.`，缺年份 `n.d.`，中文作者保留原名）。
- `check_reference_uncited`：当 `cited_keys is not None` 时，列出未出现在 `cited_keys` 的文献卡为 `REFERENCE_UNCITED`（low）；因此「全稿无引用但列出文献清单」会逐条报未引，`uncertainty` 同步说明。
- `DUPLICATE_REFERENCE`（medium）：DOI 归一化相同，或标题去非字母数字后 ≥12 字符且年份相同。
- `CITATION_WEAK_MATCH`（low）：引用句支持词（英文长度 ≥4 的词去掉停用词，取前 6 字符前缀）与文献标题/期刊/作者/键的支持词无交集即提示；`flags["ignore_citation_support"]` 或 `notes.ignore_citation_support` 可关闭；无 ASCII 词的句子不触发。
- 作者-年份正文手写引用与数字引用越界分别报 `CITATION_TEXT_UNMATCHED`（low）与 `CITATION_INDEX_OUT_OF_RANGE`（high）。

## 7. 约束与词数

- `detect_constraints` 识别的约束写入 `result.json.constraints`，并在 `run_all` 的 `limits`/`cite_style` 生效：摘要上限/下限、正文上下限、引用风格；示例措辞见 `references/workflow.md` 第 1 节。`notes.constraints` 中显式值覆盖自动识别。
- 词数 `pd_io.count_words`：剥离 `[GAP: ...]` 标记后，统计 ASCII 字母数字词（支持内部 `'`/`-`/`’` 连接）数 + 每个 CJK 汉字计 1。摘要超限 `WORD_LIMIT_EXCEEDED`（medium，scope=abstract）；正文（不含 References 章节）超 `max_words` 为 medium（scope=total）；低于下限为 `WORD_LIMIT_BELOW`（low）。`result.json.word_count` 为整篇编译稿按同一函数计算的词数。

## 8. 术语、缩写与修订

- 术语（`check_terminology`）：`notes.terms` 为 `{偏好词: 变体}` 或 `[{preferred, variants}]`；ASCII 词按词边界、大小写不敏感计数，CJK 词按子串计数；任一非偏好变体出现即报 `TERM_INCONSISTENT`（low），附 `preferred`/`variant` 与出现次数。参考文献章节不参与统计。
- 缩写：全大写 2–6 字母缩写，排除常用词/统计/化学/方法缩写与 `notes.ignore_abbreviations`；未出现全称定义 `ABBR_UNDEFINED`（low），定义前已使用 `ABBR_USED_BEFORE_DEFINITION`（low）。
- 修订：`diff_texts`/`revision_track` 以章节块/句为单位（标题行单独成单元）用 `SequenceMatcher` 对齐；输出 added/removed/changed/unchanged 单元数、`changed_ratio`、`edits_total` 与 `edits`（最多 400 条）。`compile_draft` 在有 `base_text` 时先编译基线稿，再与当前编译稿 diff，写入 `result.json.revision`（含 `base_draft`）与 `changes` 摘要；`diff` 子命令输出同一结构。

## 9. 边界与限制

- 抽取是模式驱动的：回归系数、置信区间上限、p 值范围（如 `p < 0.001` 仅在卡片原样存在时匹配）、图中像素读数、公式推导不在范围内；需要时把推导结果作为文本材料提供或人工核对。
- 科学计数法只支持 `×/x/*/· 10^n`、上标指数与 `e` 记法且指数 ≤30；更复杂表达式按原样字符串处理。单位只做归一化比较，不换算。
- 作者-年份引用解析使用第一作者姓氏与年份；同名同姓同年不同文献需人工核对；其它自定义作者格式可能只取首段。
- 数值舍入只按小数位，不处理有效数字差异。材料矛盾检测是启发式窗口，可能漏检语义矛盾或把不同指标同句式误报为 medium（仍保留在 `gaps`，需人工确认）。
- 术语/引用支持/缩写检查是启发式，可能漏报或误报低级别提示；以 `notes` 配置修正，不应为消除 low 而编造内容。
- 约束识别只覆盖明确措辞（英文/中文常见句式），未命中时以任务原文为准人工在 `notes.constraints` 指定；摘要子句与正文子句按标点切分，复杂长句可能需显式覆盖。
- 文档解析是纯标准库：PDF 支持常见未加密文本 PDF（Flate/ASCIIHex/ASCII85、ObjStm、ToUnicode、Identity-H），不支持加密 PDF、扫描 OCR、LZW/JPEG 流与复杂排版重排；DOCX/XLSX/PPTX 只读正文/单元格/幻灯片文本，不读批注/脚注/图表/公式；HTML 只剥离标签。解析失败或无法提取时返回 warning，不中断流水线，也不编造内容。
- `.bib/.bibtex` 解析只覆盖常见 BibTeX 字段（作者/年份/标题/期刊/DOI/卷期页/URL），不处理 LaTeX 宏、字符串拼接与交叉引用；解析或读取失败的文件记 warning 不中断其余材料。
- `build`/`run` 不调用模型、不联网、不修改输入文件；相同输入逐字节重现（`verify`）。
- 草稿中已编译的可见 `[GAP: ...]`/`[GAP]` 与 `[[GAP...]]` 等效并记入 `gaps`（重编译幂等）；正文若要讨论 “GAP” 缩写，避免写成独立方括号 `[GAP]` 或 `[GAP: ...]`。
- 证据/引用标记允许内部空格与全角分隔符（`[ E001 ]`、`[E001，E002]`、`[@R1、@R2]`）。
- 初稿复用（`existing_draft`）基于键名/文件名与 Markdown 标题启发式，只改写内联引用形态与追加缺失章节，不改写原句文字、不重排表格；原稿已有的错误数值/引用仍按常规检查报出（如 `[n]` 乱序时不自动重排，原 References 章节保持原样）；单句/弱键材料可能不被识别为初稿，此时按常规脚手架生成。表格行与题注原样保留，不额外挂句内标记（题注行首加一个标记）。
- 自动脚手架跳过重复句时以「原文行」与「小写子句」两个集合分别去重，中文或无大写字母的单句材料不会被误当重复丢弃；材料中含 `Title:`/`题目：`/`标题：` 行时用作草稿标题（可由 `notes.title` 或 case 标题字段覆盖）。
