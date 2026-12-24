---
name: writing-draft
description: "从研究材料撰写可逐条回溯的科研论文初稿：读取 /input/case.json 与 /input/task.md，抽取带定位的证据卡，用标记写稿并编译成干净稿件与满足 output_contract 的 result.json；确定性检查数值、单位、样本量、引用、图表、术语、字数、章节约束与契约字段，显式保留缺口、不确定性与修订记录，不编造材料外事实。Use for evidence-traceable manuscript drafting from provided research materials with claim-to-source mapping, citation/number/style checks, explicit gap markers, revision tracking and a contract-valid result.json."
---

# writing-draft · 从研究材料写可追溯论文稿

把 `/input` 的真实材料写成可编辑、可逐条回溯的论文稿，并产出满足 `output_contract` 的 `/app/output/result.json`。铁律：**材料里没有的不写，每句事实能回到证据卡，缺口显式标注，状态诚实**。脚本离线运行，仅用 Python 3.8+ 标准库，相同输入逐字节可复现。

## 0. 最短路径（默认路径）

```sh
python3 -B /skills/weekly-skill/scripts/paperdraft.py run
```

默认 `--case /input/case.json --work /app/work --out /app/output`。`run`：读 `case.json` + 同目录说明文件（`task.md`/`task.txt`/`instructions.md`/`output-requirements.md` 及 `common/output-requirements.md`，是任务指令，不是证据）解析 `case_id`/`output_contract`/章节/约束 → 抽卡写 `work/cards.json`、提纲 `work/brief.md` → 无 `notes.json` 则生成骨架 → 无 `draft.md` 则从证据卡合成确定性脚手架 `autodraft.md` 并复制为 `draft.md`（**只是起点，不是成稿**；若材料本身含待修改初稿——`draft`/`manuscript`/`初稿`/`原稿`/`待修改` 等字段或输入目录的 `draft.md` 等文件——则复用该初稿：保留标题/章节/段落/表格，给句子挂 `[E###]`，把已有 `[n]`/`(Author, Year)`/`（作者，年份）` 引用规范化为 `[@key]`，按规范顺序补齐缺失的必需章节（缺内容处写 `[[GAP]]`），`autodraft_from` 记为 `input_draft`；`cards.json.existing_draft` 与 `brief.md` 标注来源与卡号）→ 编译写四个输出并打印 JSON 摘要（状态、findings、gaps、契约来源、约束、修订统计），退出码 0。脚手架已按章节归类句子（摘要/引言/方法/结果/讨论/局限，含 was synthesized/collected from/received/每个小区 等方法线索词）、输出 Markdown 表格与 `Figure/Table` 题注、在引言/讨论中带引用、把材料冲突与文献缺字段写成局限、摘要控制在词数上限内，并剥掉 Markdown 标题/列表符号与纯标签图注，但仍是机械拼句：**交付前必须改写成连贯学术散文**。`case.json` 损坏但输入目录有可读材料时，`run` 不直接失败：尽量从原文恢复 `case_id`，继续用材料与 `task.md` 契约生成 `partial`/`complete` 结果并记 warning；无材料可抽时才写诚实 `failed` 占位，见第 6 节。

**随后把 `/app/work/draft.md` 改写成规范学术散文、解决 `[GAP]`，再运行同一条 `run`**：已有 `draft.md` 不覆盖；脚本按 `autodraft.md`（或 `--base-draft`）编译基线并与当前稿做句子级 diff，写入 `result.json.revision` 与 `changes`。重复「改稿 → `run` → 看 findings」直至通过第 5 节自检。需显式路径或分步调试见第 4 节。

## 1. 输入与契约（先读再写）

- 通读 `/input/task.md` 与 `/input/case.json`：`task.md`（及同目录 `task.txt`/`instructions.md`/`output-requirements.md`、`common/output-requirements.md`）只给任务要求，**不提供证据**，别把其中示例数字/字段值抄进稿件；材料是 `case.json` 与 `/input` 其他文件（pdf/docx/csv/xlsx/md/txt/json/bib 等）。
- 输入发现：`/input` 顶层文件优先，再递归子目录（最多 3 层，跳过隐藏目录与 `common`/`environment`）；嵌套文件以相对路径作来源标签。`resources.yaml` 是资源索引不作证据（顶层或 `environment/` 下出现时记 warning）；图片、旧版 Office、未知后缀记 warning，转文本后用 `--extra` 纳入。文本文件依次按 UTF-8（含 BOM）、GB18030、Latin-1 解码，坏文件（含单个文件读取失败）记 warning 不中断抽卡。
- `output_contract` 支持 JSON Schema（`properties`+`required`，嵌套对象展平为点路径）、字段字典、`[{name, required}]` 列表、字段列表及 `{fields}/{schema}/{outputs}/{output_contract}` 包装；case 中找不到时从 `task.md` 的围栏 JSON、Markdown 表格或反引号字段名保守提取（`inspect` 显示 `contract_source`）。
- `constraints` 从任务措辞确定性识别并在 `inspect`/`brief`/`result.json` 报告：`abstract_word_limit`、`abstract_word_min`、`min_words`、`max_words`、`cite_style`（`numeric`/`author-year`）、`language`（`zh`/`en`）；`notes.constraints` 可覆盖，未识别不臆测。
- **保留 `case_id`**；`result.json` 必须含全部 `output_contract` 字段：必填非空；无法填充写 `null` 并在 `uncertainty` 说明；不写模板答案或编造内容。

## 2. 证据卡与提纲

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/paperdraft.py" inspect /input/case.json
python3 -B "$S/scripts/paperdraft.py" cards /input/case.json --out /app/work/cards.json --list
python3 -B "$S/scripts/paperdraft.py" brief --case /input/case.json --cards /app/work/cards.json --out /app/work/brief.md
python3 -B "$S/scripts/paperdraft.py" notes-init /input/case.json --out /app/work/notes.json
```

- 卡片含 `id`（E001…）、`kind`（number/stat/passage/note/caption/row/reference）、`raw`、`value`、`unit`、`context`、`source` 与 `locator`（JSON 路径 + 字符区间，或文件内 paragraph/page/row/sheet 定位）；`--list` 紧凑清单，`cards.json` 完整卡。
- 标准库解析 JSON/CSV/TSV/MD/TXT、`.bib/.bibtex`（BibTeX 条目→文献卡，定位 `file:名称:entry[i]`）与 `.pdf`（Flate/ASCIIHex/ASCII85/ObjStm/ToUnicode/Identity-H/TJ）、`.docx`（段落+表格行）、`.xlsx`、`.pptx`、`.html`；Markdown/TXT 段落抽取跳过标题行/代码围栏/分隔线，行首 `Figure/Table` 段落归为 `caption` 卡。同目录材料自动纳入（排除 `case.json`、`task.md`、`result.json`、隐藏文件），其他文件用 `--extra FILE`。扫描 PDF、图片、旧版 Office、坏文件见 `summary.warnings`：先转文本再用 `--extra`，转换不了写 `[[GAP: ...]]`，不猜内容。
- `summary.material_conflicts` 是同语境矛盾数值：两值都保留并写 `[[GAP: 请确认]]`，不静默选边；文献卡 `missing_fields` 照实渲染，不补造 year/doi。冲突分组键 = 单位 + 数字前 4 个词元（数字归一为 `#`）+ 句内前置数字（`window_pre`）+ 数字后的小整数（`window_post`），因此 `Replicate 1: 41.8%` 与 `Replicate 2: 42.3%` 这类模板化分项不会误报，而同语境（`At 2% biochar ... 41.8%` vs `44.1%`）仍报 `MATERIAL_CONFLICT`；数值卡保留 `window`/`window_pre`/`window_post` 字段便于核查。
- `brief` 压缩为省上下文的提纲（契约字段与令牌、必需章节、数值卡及语境、段落/图注/行卡、文献、冲突、warnings、约束）。非整篇论文任务（改稿、引用核对、双语等）仍共用证据抽取、编译与检查，产物按题面组织。

## 3. 写带标记的草稿 `/app/work/draft.md`

Markdown：首行 `# 标题`，每节 `## 章节`；正文只用证据卡中的数值、单位、样本量、统计量与结论。三类标记：

| 标记 | 含义 | 编译结果 |
| --- | --- | --- |
| `[E012]`、`[E012,E015]`（`[E9]` ≡ `[E009]`） | 本句由这些卡支撑 | 从正文移除，写入 `evidence_map` |
| `[@R1]`、`[@R1; @R3]` | 引用这些文献卡 | 数字制 `[1,3]` 或作者-年份制 `(Zhang & Patel, 2021)` |
| `[[GAP: 原因]]`、`[[GAP 原因]]`、`[[GAP]]`（草稿中已编译的可见 `[GAP: 原因]`/`[GAP]` 亦识别） | 材料缺证据或需确认 | 保留 `[GAP: 原因]`（空为 `to be confirmed`）并记入 `gaps`（重复编译幂等） |

需要你判断并写好的规则：
1. **标记放在句末标点之前**：`Retention was 41.8% [E009] [@R1].`；多卡写 `[E009,E045]`；标记内允许空格与全角分隔符（`[ E009 ]`、`[E009，E045]`、`[@R1、@R2]`）。含数值/单位/样本量/统计量的句子必须带证据标记，且**句中每个数字都被所标卡之一覆盖**（纯数值/stat 卡只用自身值；段落/笔记/图注/行卡用原文全部数字），否则 `CLAIM_EVIDENCE_MISMATCH`；错卡号/文献键为 high 级 `EVIDENCE_UNRESOLVED`/`CITATION_UNRESOLVED`。
2. 材料没有的数值、p 值、误差、文献、DOI、年份一律不编，缺就 `[[GAP: ...]]` 或省略；改述不得引入未支持的数字或强结论。结果段只陈述观察，因果措辞仅在材料有对照/机制证据时用，否则写 "is consistent with / may"。
3. 章节按题面与模板（Abstract/Introduction/Methods/Results/Discussion/Conclusion/Limitations/References 或中文对应如 `## 摘要`、`## 参考文献`）；缺必需章节是 high 级 `SECTION_MISSING`。
4. 图表：定义句独占一段写 `Table 1. ...` / `Figure 1. ...`（带分隔符），别处再引用 `Table 1 reports ...`；否则触发 `CAPTION_UNDEFINED`/`CAPTION_UNCITED`/`CAPTION_SEQUENCE_GAP` 等。
5. 参考文献由 `build` 按被引 `[@key]` 自动生成；空 `## References`/`## 参考文献` 会按被引键回填；全稿无引用但题面要求 References 时列出全部提供文献、写 `uncertainty` 并报 `REFERENCE_UNCITED`。**不要手写编造条目**。
6. `notes.terms` 写偏好词表（如 `{"nitrous oxide": ["N2O"]}`），`build` 报 `TERM_INCONSISTENT`（low）；摘要/正文用词一致、时态语态稳定、避免空话。
7. 改稿留痕：`changes` 自动记录标记/引用/缺口/状态校正/References 回填/与基线 diff 统计；可在 `notes.changes` 追加真实修改说明，不得伪造或清空记录。

## 4. 编译、输出与复核

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/paperdraft.py" autodraft --case /input/case.json \
  --cards /app/work/cards.json --notes /app/work/notes.json --out /app/work/autodraft.md
python3 -B "$S/scripts/paperdraft.py" build --case /input/case.json \
  --cards /app/work/cards.json --draft /app/work/draft.md --notes /app/work/notes.json \
  --out /app/output --task /input/task.md --base-draft /app/work/autodraft.md
python3 -B "$S/scripts/paperdraft.py" check --case /input/case.json \
  --cards /app/work/cards.json --result /app/output/result.json --task /input/task.md
python3 -B "$S/scripts/paperdraft.py" verify --case /input/case.json --cards /app/work/cards.json \
  --draft /app/work/draft.md --notes /app/work/notes.json --out /app/output \
  --task /input/task.md --base-draft /app/work/autodraft.md
python3 -B "$S/scripts/paperdraft.py" diff --base old.md --revised new.md --out /app/work/revision.json
```

- `notes.json`（`notes-init` 生成，虚构示例见 `assets/sample_notes.json`；只为能映射到已知令牌的契约字段写 `contract_values`，映射不了的字段列在 `notes-init` 输出的 `unmapped_fields` 里，由你在 `contract_values` 手工补值）字段：`contract_values`（字段→值/令牌，支持嵌套；非契约键作额外字段写入 `result.json`；令牌无法解析时该字段置 `null`、在 `uncertainty` 说明并记入 `contract_fill.<字段>.unresolved_tokens`，不会把 `@xxx` 原文写进交付）、`sections_required`、`cite_style`（`numeric`/`author-year`/`auto`）、`constraints`、`terms`/`terminology`、`gaps`、`uncertainty`、`needs_human_review`、`changes`、`ignore_abbreviations`、`ignore_citation_support`、`title`、`keywords`、`translation`、`review_notes`、`status`。
- 令牌：`@manuscript`、`@abstract`、`@sections`、`@references`（被引条目，全稿无引用时含 `listed_only` 列出条目）/`@cited_references`（仅被引条目）、`@all_references`、`@evidence_map`/`@fact_source_map`、`@checks`、`@gaps`/`@open_questions`、`@gaps_text`、`@status`、`@sources`、`@uncertainty`、`@needs_human_review`、`@changes`、`@title`、`@case_id`、`@keywords`、`@translation`、`@review_notes`、`@word_count`、`@captions`、`@constraints`、`@boundaries`（版本与边界对象）、`@cite_style`、`@revision`（无基线时返回 `{base_draft: null, note, changes}` 兜底）、`@citations`（结构化引用清单：每条含 `key`/`number`/`label`/`cited`/`claims`/`source`/`missing_fields`/`weak_support` 及已知的 `authors`/`year`/`title`/`journal`/`doi`）、`@limitations`（Limitations 章节正文，无则 `gaps`）、`@issues`（检查 findings 列表：`code`/`severity`/`detail`）、`@abstract_en`/`@abstract_zh`/`@keywords_en`/`@keywords_zh`（从同语言摘要/关键词章节选取；缺失则该令牌不解析→字段置 `null` + `uncertainty`）、`@section:<canonical>`。字段自动映射支持中英文（`稿件全文/目标产物/主结果/正文/论文/全文`→manuscript、`摘要`→abstract、`英文摘要/中文摘要`→`abstract_en`/`abstract_zh`、`英文关键词/中文关键词`→`keywords_en`/`keywords_zh`、`覆盖章节`→sections、`引用文献`→references（全稿无引用时含 listed_only 列出条目）、`引用/引用清单/citation_list`→citations、`证据映射`/`数据来源映射`/`来源定位`→evidence_map、`版本与边界`/`异常`/`警告`→boundaries、`引用格式`→cite_style、`局限与待确认`/`局限`/`study_limitations`→limitations（先于 gaps）、`问题清单`/`问题列表`/`issues`/`open_issues`→issues、`待人工确认事项`→needs_human_review、`不确定说明`→uncertainty、`完成状态`→status、`修改记录`→changes、`checks_note`→checks；英文别名如 `summary/synopsis/executive_summary/overview/short_summary`→abstract，`abstract_en/abstract_zh/keywords_en/keywords_zh` 按语言取对应摘要/关键词（缺失则 missing），`text/content/output_text/result_text/deliverable/deliverable_md/result_md/output_md/final_manuscript/manuscript_text/full_text/target_artifact/target_output`→manuscript，`version_and_boundaries`→boundaries、`citation_style`→cite_style、`input_id`→case_id 等；含 type/format/style/language 等体裁词的字段不映射为稿件正文；完整规则见 `references/workflow.md` 第 4 节）；不合适时在 `contract_values` 显式覆盖，来源记入 `contract_fill`。
- 输出：`manuscript.md`（干净稿，无 `[E###]`/`[@]` 残留，保留 `[GAP: ...]`）；`result.json`（`case_id`、`status`、`title`、`word_count`、`deliverables`、`sections`、顶层 `manuscript`（与 manuscript.md 同文，`check` 可直接读取）、`references`（被引条目 + 无引用时的 `listed_only` 条目）、`evidence_map`（每条含 `evidence_detail`/`citation_detail`：来源/定位/原文摘录/值/单位与文献字段，使结果自包含可核查）、`sources`、`checks`、`gaps`、`uncertainty`（含材料 gaps 文本）、`needs_human_review`、`changes`、`boundaries`（与 `@boundaries` 同结构：status/changes/gaps/uncertainty/needs_human_review/material_conflicts/warnings/check_summary）、`constraints`、`captions`、`contract_fill`、有基线时的 `revision` 及全部契约字段）；`evidence_map.json`（逐句 claims 含 `section`/`claim`/`evidence`/`citations`/`locators`(来源#卡号=值)/`numbers`(数字→卡 ID)，卡片原文与引用对照）；`check_report.json`（findings、章节覆盖、数值匹配、追溯率）。
- 状态诚实：`complete` 仅在无 gaps、无 medium/high findings 且无待人工确认事项时成立，否则用 `partial`/`needs_review`；`notes.status=complete` 与 high/medium 或 gaps 冲突时自动降级并写 `changes`，有稿件却写 `failed` 校正为 `partial`。不要手改状态掩盖问题。
- `check` 独立复核 `result.json`（契约字段齐全/非空、`case_id`、`status`、残留标记及稿件检查），`--cite-style` 默认 `auto`（按任务措辞解析 `author-year`/`numeric`，可显式覆盖），high finding 时退出码 1；`verify` 在临时目录重建并逐字节比对四个产物（`--base-draft` 与 `build` 一致）；`diff` 只做句子级修订统计。

| 交给确定性脚本（别手算/手改） | 需要你判断并写入草稿/notes |
| --- | --- |
| 卡片与 locator、数值/单位/冲突抽检、引用编号、References 生成、契约映射、词数、findings、diff/修订统计、状态降级、可复现校验 | 读懂材料与任务、选择每句论断的证据与引用、写规范学术散文与章节结构、处理矛盾/局限并写清 GAP 原因、术语偏好与必要译文/审稿说明、判断何时只能 `partial` |

## 5. 收尾自检（交付前逐条确认）

- [ ] `/app/output/result.json` 可解析，含原 `case_id` 与原 `output_contract` 全部字段；必填非空；无法填写的为 `null` 且写入 `uncertainty`。
- [ ] `run`/`build` 成功；`check` 退出码 0（high 0）；medium 问题逐条解决或解释（如 `WORD_LIMIT_EXCEEDED`、`CAPTION_UNDEFINED`、`MATERIAL_CONFLICT`）。
- [ ] `manuscript.md` 无 `[E###]`/`[@key]`/`[[GAP` 残留；`[GAP: ...]`、`gaps`、`needs_human_review` 一致；有 gaps/medium 时 `status` 不为 `complete`；摘要数字都能在正文找到，数字回到证据卡，`[@key]` 来自提供文献。
- [ ] 字数/摘要/引用风格/语言/必需章节符合 `constraints`；图表定义与引用成对且连续；术语遵循 `terms`。
- [ ] 改稿有真实 `changes`/`revision`；`verify`（如运行）退出码 0；`/app/output/result.json` 不含虚构演示数据。

## 6. 异常与降级

| 情况 | 处置 |
| --- | --- |
| `output_contract` 特殊/未找到 | 看 `contract_source`；按 `task.md` 在 `contract_values` 显式映射；`check` 仍校验 `case_id`、残留标记与稿件 |
| 材料为空/极少 | 0 卡诊断；只写结构模板与 `[[GAP: ...]]`，`status=partial/needs_review`，不编造 |
| 材料矛盾 | `MATERIAL_CONFLICT` 自动入 `gaps`；草稿保留两值并写 `[[GAP: 请确认]]` |
| 文献缺 DOI/年份 | `REFERENCE_FIELD_MISSING`（low）；照实渲染（`(n.d.)`），不补造 |
| 标记打错/缺失 | 按 `--list` 修 `EVIDENCE_UNRESOLVED`/`CITATION_UNRESOLVED`；`CLAIM_UNMARKED`/`CLAIM_EVIDENCE_MISMATCH` 补标或删无源数字 |
| 字数/章节/图表/术语告警 | 按 finding 调文本或更新 `notes.constraints`/`sections_required`/`terms`，不静默忽略 medium |
| 扫描 PDF/图片/旧版 Office | 看 `summary.warnings`；转文本后 `--extra` 纳入；无法转换写 `[[GAP: ...]]` |
| 输入损坏/脚本异常 | `case.json` 损坏但目录有可读材料：尽力从原文恢复 `case_id`，继续用材料与 `task.md` 契约生成 `partial`/`complete` 结果并在 `warnings`/`uncertainty` 记 `case.json could not be parsed (...)`；无材料可抽时 `run` 顶层捕获异常不崩溃：写诚实 `failed` 的 `result.json`——尽量从坏文件恢复 `case_id`，覆盖全部契约字段（稿件为带 `[GAP]` 的不可用占位、摘要占位、其余 `null`），附 `error`/`error_type`/`uncertainty`/`needs_human_review`，退出码 0；若已有含 `case_id` 的有效 `result.json` 则原样保留、只补 `error` 与 `preserved_existing_result`。占位结果不是成稿，修好输入后必须重跑 |
| 时间/预算不足 | 先落盘覆盖全部契约字段的 `partial` 结果（未知 `null`+`uncertainty`），再增量补全；不删缺口凑 `complete` |

## 7. 文件与演示

- `scripts/paperdraft.py`：入口（`run`/`inspect`/`cards`/`brief`/`notes-init`/`autodraft`/`build`/`check`/`verify`/`diff`/`demo`）；`pd_io.py`（输入/契约/约束/词数/章节）、`pd_materials.py`（PDF/DOCX/XLSX/PPTX/HTML 抽取）、`pd_extract.py`（证据卡）、`pd_check.py`（检查与渲染）、`pd_build.py`（自动草稿/编译/契约填充/diff）、`pd_demo.py`（虚构演示）。
- `references/workflow.md`：输入发现、notes 字段与令牌、标记细则、自动映射、约束/修订/图表说明；`references/checks.md`：finding 码、数值/引用/字数/术语算法与边界。
- `assets/` 与 `demo` 全部是**虚构**自造样例，不代表任何官方案例或评分。运行 `python3 -B "$S/scripts/paperdraft.py" demo /app/work/demo` 输出朴素基线 vs 证据映射流水线 vs 自动脚手架对照及 29 项边界自检；详见 `SUBMISSION.md`。仓库 `tests/` 提供 70 个离线用例（含损坏输入/异常降级、嵌套材料发现、未解析令牌、畸形 notes、非 dict 卡片的容错，以及中英文字段别名/边界对象、result.json 自包含与 listed-only 回退、.bib+Markdown 端到端、损坏 case.json 带材料恢复、单文件读取失败容错、材料初稿复用（JSON 字段与 Markdown 文件、中文初稿与全角括号作者-年份引用、数字引用、缺失章节补齐、表格保留、非初稿材料不触发）、`@citations`/`@limitations`/`@issues` 与语言特定摘要/关键词令牌、冲突条件窗口精度、中文单句材料与材料标题抽取、可见 `[GAP: ...]`/`[GAP]` 识别与重编译幂等、间隔/全角分隔标记、数值索引匹配与逐卡比对等价）。
