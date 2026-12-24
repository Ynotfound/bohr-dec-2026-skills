# writing-draft 提交说明

为“根据研究材料撰写科研论文初稿”提供一个离线、可复算、证据可追溯的写作流水线：先把材料抽成带定位符的证据卡，再写带标记的草稿，最后由编译器生成干净稿件与契约结果。本文所有数字均来自**自造样例**的自测；自造样例，不代表官方评分。

## 好任务

- 题目：challenge-308a6fdc，A Skill for Writing Scientific Papers from Research Materials（基于研究材料撰写科研论文）。
- 这是高频且可检查的问题：评测要求稿件里的每个数字、引用都能回到材料，缺口要显式声明，输出还要满足任意形状的 `output_contract`。
- 常见失败都可被机械核对：模板填充导致数字漂移与无来源数字、摘要与正文不一致、样本量前后矛盾、编造或张冠李戴的引用、遗漏必需章节、图表/术语/字数/引用风格违反题面约束、契约字段留空、掩盖材料冲突、改稿无修订记录。
- 运行环境契约：Skill 安装于 `/skills/weekly-skill`，输入 `/input/case.json` 与 `/input/task.md`，工作目录 `/app/work`，结果 `/app/output/result.json` 必须包含原 `case_id` 与全部 `output_contract` 字段；脚本只用 Python 3.8+ 标准库、离线、确定性。

## 好作品

入口 `scripts/paperdraft.py`，11 个子命令：`run`、`inspect`、`cards`、`brief`、`notes-init`、`autodraft`、`build`、`check`、`verify`、`diff`、`demo`。

1. **最短路径 `run`**：默认即 `--case /input/case.json --work /app/work --out /app/output`，一条命令完成卡片抽取、提纲、notes 骨架（缺失时）、确定性自动脚手架（无 `draft.md` 时，写 `autodraft.md` 并复制为 `draft.md`）、编译与四个产物输出，打印 JSON 摘要并退出 0。已有 `draft.md` 则复用不覆盖，并把它与 `autodraft.md`（或 `--base-draft`）分别编译后做句子级 diff，写入 `result.json.revision` 与 `changes`。脚手架改为分节生成：按线索词把材料句子归入摘要/引言/方法/结果/讨论/局限，渲染 Markdown 表格与 `Figure/Table` 题注，在引言/讨论中引用文献卡，把材料冲突与文献缺字段写成局限与 `[GAP]`，摘要控制在词数上限内，并剥掉 Markdown 标题/列表符号与纯标签题注、按 was synthesized/collected from/received 等方法线索词归类。若材料本身含待修改初稿（`draft`/`manuscript`/`初稿`/`原稿` 等 JSON 字段，或输入目录 `draft.md` 等文件），自动草稿改为复用初稿：保留原标题/章节/段落/Markdown 表格，逐句挂 `[E###]`，把已有 `[n]`、`(Author, Year)`、`（Author et al.，Year）`（含全角括号/逗号）规范化为 `[@key]`，按规范顺序补齐缺失必需章节（缺口写 `[[GAP]]`），`autodraft_from="input_draft"` 并在 `cards.json.existing_draft`/`brief.md` 标注；同时修复中文或无大写字母单句材料在脚手架去重中被误丢的缺陷，并支持从材料 `Title:`/`题目：` 行提取草稿标题。若 `case.json` 损坏但输入目录有可读材料，`run` 不直接失败：尽量从原文恢复 `case_id`，继续用材料与 `task.md` 契约生成 `partial`/`complete` 结果并记 `warnings`/`uncertainty`；无材料可抽时才写 `failed` 占位。`run` 顶层捕获异常：输入损坏或脚本出错时不崩溃，写诚实 `failed` 的 `result.json`（尽量恢复 `case_id`，覆盖全部契约字段：稿件与摘要为 `[GAP]` 占位、其余 `null`，附 `error`/`error_type`/`uncertainty`/`needs_human_review`），若已有含 `case_id` 的有效结果则原样保留并只补 `error` 与 `preserved_existing_result`，退出 0。
2. **输入派生**：`inspect`/`run` 解析 `case_id`、`output_contract`（JSON Schema、字段字典、`[{name,required}]`、字段列表及 `{fields}/{schema}/{outputs}/{output_contract}` 包装；嵌套对象属性展平为点路径）；case 未定义契约时从同目录 `task.md` 的围栏 JSON、Markdown 表格或反引号字段名保守提取（`contract_source` 标明来源）。`task.md` 只作指令，不作证据。从任务措辞确定性识别 `abstract_word_limit`/`abstract_word_min`/`min_words`/`max_words`/`cite_style`/`language` 约束；`notes.constraints` 可覆盖。任务说明除 `task.md` 外还读取同目录 `task.txt`/`instructions.md`/`output-requirements.md` 与 `common/output-requirements.md`（只作指令，永不作证据）；`/input` 材料顶层优先并递归子目录（≤3 层，跳过隐藏目录与 `common`/`environment`），嵌套文件用相对路径作来源标签，`resources.yaml` 记 warning 不作证据，图片/旧版 Office/未知后缀记 warning 并提示 `--extra`。
3. **证据抽取 `cards`**：材料抽成证据卡 E001…，每条带 `json_path` + 字符区间或文件内 paragraph/page/row/sheet 定位。标准库解析 JSON/CSV/TSV/MD/TXT、`.bib/.bibtex`（常见 BibTeX 字段解析为文献卡，定位 `file:名称:entry[i]`）与 PDF（Flate/ASCIIHex/ASCII85、ObjStm、ToUnicode/Identity-H、十六进制字符串、TJ 数组）、DOCX（段落与表格行）、XLSX（共享字符串、工作表、表头映射）、PPTX 与 HTML（去脚本），Markdown/TXT 段落跳过标题行/代码围栏/分隔线且行首 Figure/Table 段落归为 caption 卡，单个材料读取失败记 warning 不中断；数值覆盖科学计数法（`1.2 × 10^3`、上标、`2.5e-3`）、带单位继承的区间、复合单位（`mg kg-1`→`mg/kg`）、全角百分号、欧洲小数逗号、千分位、`SD/SE` 前缀与后缀、`p/n/±/fold`；文献支持字符串、字典、别名键与重复键去重，缺失字段单列；同语境矛盾数值归入 `material_conflicts`（分组键含单位、前 4 词元窗口、句内前置数字 `window_pre` 与数字后小整数 `window_post`，模板化分项如 `Replicate 1/2` 不误报、同语境不同值仍检出），无法解析的输入归入 `warnings`。材料中的待修改初稿（强键 `draft`/`manuscript`/`初稿` 等或 `draft.md` 文件，弱键需含 Markdown 标题，review/comment 类键排除）识别为 `existing_draft` 并放宽到 60000 字符；纯文本/Markdown 抽取保留标题行（`head_prefix` 与尾随 `heading` 单元），初稿结构不丢失。
4. **提纲与配置 `brief`/`notes-init`**：把卡片压成紧凑写作提纲（契约字段与建议令牌、检测到的必需章节与约束、数值卡及语境、段落/图注/行卡、文献、图表标签、冲突、警告）；生成 `notes.json` 骨架（字段→令牌、`sections_required`、`constraints`、`cite_style`）。令牌含 `@manuscript`、`@abstract`、`@sections`、`@references`（无引用时含 listed_only 列出条目）/`@cited_references`、`@all_references`、`@evidence_map`/`@fact_source_map`、`@checks`、`@gaps`、`@gaps_text`、`@status`、`@sources`、`@uncertainty`、`@needs_human_review`、`@changes`、`@word_count`、`@captions`、`@constraints`、`@boundaries`（版本与边界对象）、`@cite_style`、`@revision`（无基线时 `{base_draft: null, note, changes}` 兜底）、`@citations`（结构化引用清单：key/number/label/cited/claims/source/missing_fields/weak_support 与已知文献字段）、`@limitations`（Limitations 章节正文，无则 gaps）、`@issues`（findings 列表 code/severity/detail）、`@abstract_en`/`@abstract_zh`/`@keywords_en`/`@keywords_zh`（按中英文语言取对应摘要/关键词正文，缺失则未解析→null+uncertainty）、`@section:<canonical>` 等；字段名自动映射中英文（`稿件全文/目标产物/主结果/正文/论文/全文`→manuscript、`摘要`/`英文摘要`/`中文摘要`→abstract/`abstract_en`/`abstract_zh`、`关键词`/`英文关键词`/`中文关键词`→keywords 系列、`覆盖章节`→sections、`引用文献`→references（无引用时含 listed_only 条目）、`引用`/`引用清单`/`citation_list`→citations、`问题清单`/`问题列表`/`issues`/`open_issues`→issues、`证据映射`/`数据来源映射`/`来源定位`→evidence_map、`版本与边界`/`异常`/`警告`→boundaries、`引用格式`→cite_style、`局限与待确认`/`局限`/`study_limitations`→limitations（先于 gaps）、`待人工确认事项`→needs_human_review、`不确定说明`→uncertainty、`完成状态`→status、`修改记录`→changes、`checks_note`→checks；英文别名 `summary/synopsis/executive_summary/overview/short_summary`→abstract、`text/content/output_text/result_text/deliverable/deliverable_md/result_md/output_md/final_manuscript/manuscript_text/full_text/target_artifact/target_output`→manuscript、`version_and_boundaries`→boundaries、`citation_style`→cite_style、`input_id`→case_id 等；含 type/format/style/language 等体裁词的字段不映射为稿件正文）。`notes-init` 只为可映射字段写 `contract_values`，其余列在输出 `unmapped_fields` 中；`contract_values` 中无法解析的 `@令牌` 使该字段置 `null`、写入 `uncertainty` 并记录 `contract_fill.<字段>.unresolved_tokens`，不把 `@xxx` 原文交付。
5. **草稿标记与编译 `build`**：草稿用 `[E###]`（含 `[E9]` 简写与多卡 `[E001,E010]`；允许标记内空格与全角分隔符 `[ E001 ]`/`[E001，E002]`/`[@R1、@R2]`）标证据、`[@key]`/`[@key1; @key2]` 标引用、`[[GAP: ...]]`/`[[GAP ...]]`/`[[GAP]]`（及草稿中已编译的可见 `[GAP: ...]`/`[GAP]`）标缺口；标记须在句末标点之前。编译器按首次出现编号（或 author-year，含中文作者）渲染引用、清理标记与多余空格、按需生成 References（空 References 章节按被引键回填；全稿无引用但要求文献时列出全部提供文献并写明 uncertainty/未引条目）、复核数值、摘要-正文一致性、样本量、缩写、图表 caption、章节结构与顺序、术语、字数、引用匹配、逐句数字覆盖、材料冲突；契约字段按 `notes` 显式值→字段名自动映射（含章节正文、词数、修改记录、检查摘要等）→空值+不确定性的顺序填写，可选字段缺失只记 low、不污染 uncertainty；result.json 顶层输出 `manuscript`（与 manuscript.md 同文，`check` 可直接读取）、`references`（被引条目；全稿无引用时含 `listed_only` 列出条目）与 `boundaries`（同 `@boundaries` 对象），`evidence_map` 每条附 `evidence_detail`（id/kind/source/locator/quote/value/unit）与 `citation_detail`（key/label/source/year/title/journal/doi）使结果自包含，`uncertainty` 含材料 gaps 文本；`status` 与证据状态矛盾（仍有 gaps/high/medium 却写 complete）自动降级并在 `changes` 留痕；`notes.json`/`cards.json` 畸形或非 dict 时容忍（复用路径回退到空 notes 或空卡集），不崩溃。
6. **复核与可复现 `check`/`verify`/`diff`**：`check` 独立校验 `result.json` 的契约字段齐全/非空（required 缺失或为空为 high）、`case_id`、`status`、残留标记及稿件全部检查（稿件可从 `result.json` 顶层 `manuscript`、常见键或映射为 manuscript 的契约字段读取；`--cite-style` 默认 `auto`，按任务措辞解析 `author-year`/`numeric`，可显式覆盖），high 级问题退出码 1；`verify` 在临时目录重建并逐字节比对四个产物；`diff` 输出句子级修订统计。

规则要点：数值用 Decimal 精确比对（仅当草稿保留至少一位小数时允许四舍五入）；单位归一（mL/ml、℃/°C、µ/μ、mg kg-1/mg/kg）但不换算；`MATERIAL_CONFLICT` 用“数字前 4 个 token + 单位 + 句内前置数字 `window_pre` + 数字后小整数 `window_post`”分组键（表格行加首列前缀）检测同语境冲突；比对前掩蔽 DOI、URL、代码、`[GAP]`、数字引用、图表号、英文与中文括号作者-年份引用；句切分对 `et al./Fig./Eq./vs.` 等缩写与首字母缩写不误断。新增检查：`EMPTY_SECTION`、`DUPLICATE_SECTION`、`SECTION_ORDER`、`CAPTION_DEFINED/UNDEFINED/DUPLICATE/UNCITED/SEQUENCE_GAP`、`DUPLICATE_REFERENCE`、`CITATION_WEAK_MATCH`、`ABBR_USED_BEFORE_DEFINITION`、`TERM_INCONSISTENT`、`WORD_LIMIT_EXCEEDED/BELOW`、空 References 回填与 listed-only、`revision` diff。双语章节、作者-年份制、文件材料（文本 + PDF/DOCX/XLSX/PPTX/HTML 与 `--extra`）、含空格路径、缺失/空字段/空材料/空契约、只读输入均有覆盖与降级路径。新增回归测试覆盖 `.bib`+Markdown 材料端到端、中英文字段别名（目标产物/版本与边界/来源定位/引用格式/target_artifact/version_and_boundaries/citation_style/input_id）、`@boundaries`/`@cite_style`、result.json 自包含块与 `evidence_detail`/`citation_detail`、listed-only 回退、损坏 `case.json` 带材料恢复、单文件读取失败容错。扩展回归测试覆盖：材料初稿复用（JSON 字段与 Markdown 文件、中文初稿与全角括号作者-年份引用、数字引用、缺失章节自动补齐、表格保留、非初稿材料保持脚手架、brief 提示与 `autodraft_from`）、`@citations`/`@limitations`/`@issues` 与 `@abstract_en`/`@abstract_zh`/`@keywords_en`/`@keywords_zh` 令牌及自动映射、冲突条件窗口精度（模板分项不误报、同语境仍报）、中文单句材料与材料 `Title:` 标题抽取、`check --cite-style auto`。

本轮加固：① 草稿中已编译的可见 `[GAP: ...]`/`[GAP]` 与 `[[GAP...]]` 等效，重编译成稿保持幂等、缺口记入 `gaps`/`needs_human_review` 并使 `complete` 降级；② 证据/引用标记容忍空格与全角分隔符；③ 数值匹配对卡值建立 `Decimal` 索引（精确哈希 + 舍入候选二分窗口）并缓存解析，结果与逐卡比对一致，自造 400 数值卡压力样例单次 `run` 由约 17.5 s 降至约 2.7 s；新增 2 个回归用例（共 70 个）。

文件：`SKILL.md`、`references/workflow.md`、`references/checks.md`、`scripts/paperdraft.py` `pd_io.py` `pd_materials.py` `pd_extract.py` `pd_check.py` `pd_build.py` `pd_demo.py`、`assets/sample_case.json` `sample_notes.json` `sample_draft.md`、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。

## 好效果

**自造样例，不代表官方评分。** 样例 `assets/sample_case.json` 为虚构案例 `synthetic-writing-case-01`（胡桃壳生物炭与硝态氮滞留实验），全部数据与文献均为虚构（DOI 以 `10.0000/` 开头），仅用于自测；测试中另有两个独立虚构自造案例：中文硬碳负极添加剂简报 `synth-battery-02`（中文契约字段与作者-年份引用）与英文湿地氧化亚氮笔记 `synth-wetland-03`（英文指令、数字引用、Table 1 caption、摘要 ≤40 词、正文 100–600 词），用于证明输出由各自输入派生而非预设。

演示命令（在仓库根目录运行）：`python -B -X utf8 skills/writing-draft/scripts/paperdraft.py demo <输出目录>`

测试命令：`python -B -X utf8 -m unittest discover -s tests -p test_writing_draft_skill.py -v`，**70 个用例全部通过**（覆盖抽取陷阱、PDF/DOCX/XLSX/PPTX/HTML 合成文档解析、`.bib` 与 Markdown 标题/图注抽取、文献变体、GAP/证据简写、状态降级、契约自动映射与包装/嵌套/Markdown 表格回退、中文/英文字段令牌映射、`@boundaries`/`@cite_style`、result.json 自包含块与 `evidence_detail`/`citation_detail`、`brief`/`notes-init`、约束识别与词数、图表/标题/术语/字数检查、空 References 回填与 listed-only 回退、`diff`/修订追踪、自动脚手架确定性与改进后渲染（分节、表格、题注、引用、方法线索词）、含空格路径与只读输入确定性、大型稿件、`run` 全流程与 `verify`、两个独立虚构案例端到端输入派生、损坏 `case.json` 写诚实 `failed` 结果且保留已有有效结果、损坏 `case.json` 带材料恢复 `case_id`、单文件读取失败容错、嵌套材料与 `task.txt`/`output-requirements.md` 发现、未解析令牌置空并写入不确定说明、`notes-init` 省略未映射字段、畸形 `notes.json` 与非 dict 卡片容错、额外字段别名、演示对照与打包检查、材料初稿复用/语言令牌/冲突精度/中文材料与标题抽取、可见 `[GAP: ...]`/`[GAP]` 识别与重编译幂等、间隔/全角分隔标记、数值索引匹配与逐卡比对等价）。

同一虚构材料上的对照（脚本 `evaluate` 计算，卡片 52 张、数值 39 个、文献 4 条、材料冲突 1 处）：

| 指标 | 朴素模板填充 | 证据映射流水线 | 自动脚手架 |
| --- | --- | --- | --- |
| 自报状态 | complete | partial | partial |
| 契约字段非空 | 5/7 | 7/7 | 7/7 |
| 无来源数字 | 4 | 0 | 0 |
| 摘要中无正文支撑的数字 | 3 | 0 | 0 |
| 样本量前后不一致 | 1 | 0 | 0 |
| 缺失必需章节 | 1 | 0 | 0 |
| 未解析或未匹配引用 | 1 | 0 | 0 |
| 材料冲突（检出/写入缺口） | 1 / 0 | 1 / 1 | 1 / 1 |
| 稿件内显式 `[GAP:]` 标记 | 0 | 4 | 4 |
| 可溯源事实句 | 0/10（0.0） | 21/21（1.0） | 21/21（1.0） |

流水线产物：7 个章节齐全，7 条 gaps（含 1 条由材料冲突自动生成），21 条逐句证据映射（每条含 `locators` 与数字→卡号匹配）；检查结果 high 0、medium 1、low 2，仅剩 `REFERENCE_FIELD_MISSING` 2 条（样例中 R2 缺 DOI、R4 缺年份）与 `MATERIAL_CONFLICT` 1 条（E009 的 41.8% 与 E045 的 42.3%）。改进后的自动脚手架（同样未人工改写、直接编译）：7 个章节齐全（458 词），含引言/讨论文献引用句、`Figure 1`/`Figure 2` 题注与 Markdown 表格 `Table 1`，4 处 `[GAP]` 提示需补写/确认，合计 7 条 gaps（含 4 条草稿 `[GAP]`、1 条材料冲突自动生成）；检查结果 high 0、medium 1、low 2（`REFERENCE_FIELD_MISSING` 2、`MATERIAL_CONFLICT` 1），21/21 事实句可溯源（1.0），契约字段 7/7 非空；`check` 退出码 0。朴素稿在 `check` 下退出码为 1。陷阱与边界样例自检 **29/29 通过**。

`run` 端到端自测（虚构样例 `synthetic-writing-case-01` + 虚构 `task.md`：摘要 ≤60 词、正文 80–4000 词、数字引用）：首次运行生成 7 节、445 词的脚手架，检测约束 `{"abstract_word_limit": 60, "min_words": 80, "max_words": 4000, "cite_style": "numeric", "language": "en"}`、契约字段 7/7、high 0、medium 1、low 2、5 条 gaps、status partial，题注 `Figure 1`/`Figure 2`/`Table 1`，21/21 事实句可溯源；改写 `draft.md` 后重跑复用草稿并产生 `revision`（base `autodraft.md`，changed 1、unchanged 48），`verify` 逐字节一致。测试内中文虚构案例 `synth-battery-02` 的手写草稿经 `build` 编译：241 词、5 节（摘要/方法/结果/讨论/参考文献）、8/8 契约字段自动映射、status complete、low 1（`REFERENCE_FIELD_MISSING`：C2 缺 DOI）、6/6 事实句可溯源，约束 `{"abstract_word_limit": 80, "cite_style": "author-year", "language": "zh"}`；英文虚构案例 `synth-wetland-03`：197 词、6 节、`Table 1` 题注、7/7 契约字段自动映射、0 findings、status complete、8/8 事实句可溯源，约束 `{"abstract_word_limit": 40, "min_words": 100, "max_words": 600, "cite_style": "numeric", "language": "en"}`；两者均由各自输入派生契约字段、章节、约束、引用与数值，未硬编码答案。新增自造回归样例（非官方）：`.bib`（2 条文献）+ Markdown 材料生成全部必需章节、`(Wang & Li, 2022)`/`(Chen, 2020)` 作者-年份引用、5/5 契约字段非空（`version_and_boundaries` 非空）、`check` 退出码 0；损坏 `case.json` 带材料恢复 `case_id=recover-88`、不写 `failed`、契约字段由 `task.md` 表格 + notes 填满且 warning/uncertainty 记录解析失败。

## 已知限制

- 自动脚手架只是由证据卡拼出的确定性基线（虽已分节、渲染表格/题注/引用句/局限，句子仍多为材料原句拼接，可能含 `[GAP]`），不是成稿；需要模型/作者改写为规范学术散文后重新 `run`，并用 diff 记录修订。
- 脚手架分节、摘要词数裁剪与局限推导基于线索词与启发式规则，非语义写作；标题取自 notes/case 显式标题字段或材料中的 `Title:`/`题目：`/`标题：` 行，否则保留“标题待定”。
- 异常降级写出的 `failed` 结果只是诚实占位（稿件/摘要为 `[GAP]` 占位、其余未知字段 `null`），不是可交付稿件；必须修复输入或草稿后重跑 `run`。
- 抽取与冲突检测基于正则、单位和上下文窗口启发式，不是语义理解；改写表述、跨段落或不同单位的冲突可能漏检。
- 初稿复用识别基于键名/文件名与 Markdown 标题启发式（≥200 字符）：非典型命名可能不触发（可放入输入目录 `draft.md`），被误判为初稿的材料会保留原文而非脚手架改写；复用只规范化内联引用、挂证据标记并补齐缺失章节，不改写原句、不重排表格；自带 References 且数字引用乱序时保持原样（仅报 low `REFERENCE_UNCITED`），不自动重排。
- 单位只归一字符串、不做换算；数值相同但单位不同记为 `UNIT_MISMATCH`。
- 文档解析为纯标准库：PDF 不处理加密文件、扫描图像 OCR、LZW/JPEG 流与复杂多栏重排；DOCX/XLSX/PPTX 不读批注、脚注、图片与公式；坏文件只给 warning 并在 `summary.warnings` 提示。
- 扫描版 PDF、图片与旧版 `.doc/.xls/.ppt` 无法离线解析，需先用环境工具转为文本再经 `--extra` 或放入输入目录。
- 约束识别只覆盖明确措辞（中英文常见句式），摘要/正文子句按标点切分，复杂长句可能漏检或需在 `notes.constraints` 显式覆盖。
- 图表 caption、术语、引用支持、缩写检查与句子级 diff 均为启发式低/中级别提示，可能漏报或误报；`task.md` 契约回退只识别围栏 JSON、Markdown 表格与反引号字段名，特殊格式需在 `notes.contract_values` 显式映射。
- author-year 引用匹配采用“姓氏 + 年份”启发式，非规范格式可能被判为未匹配。
- 契约字段自动映射基于字段名中英文关键词规则；特殊命名需在 `notes.json`（或 `contract_values`）中显式指定。
- `.bib/.bibtex` 解析只覆盖常见字段，不处理 LaTeX 宏与字符串拼接；损坏的 `case.json` 仅能正则恢复 `case_id`，契约与任务要求回退到 `task.md`/材料，无法恢复已丢失字段。
