# SUBMISSION：review-citations（论文引文与事实主张核查）

> 说明：本文中的全部数字均来自本作品自带**虚构合成样例**与本地自测，**自造样例，不代表官方评分**。正式案例由平台提供并在 `/input` 运行，本仓库不包含任何官方测试案例、白板或预生成答案。

## 好任务

科研论文审查里最常见、也最难稳定复现的一环，是判断“引用是否真的支持结论、事实与数字是否自洽、证据能否落回原文”。实际审稿与 AI 辅助审稿中常见的问题包括：

- 正文写了 `[3]` 而参考文献没有第 3 条，或作者-年份引用年份与文献表不一致；
- 参考文献元数据本身不一致：卷/期/页码/年份与所给来源记录矛盾，DOI 指向另一篇标题明显不同的文章，标识符仍是占位符，或同姓氏同年份引用无法唯一确定对应条目；
- 引文确实存在，但来源只是小鼠/相关性/单一人群研究，正文却写成“证明对所有患者有效”（引用存在 ≠ 引用支持结论）；
- 来源已撤稿、有更正、仅有预印本/正式版两版且数字不同，或只给了标题元数据却被当作已验证；
- 摘要、方法、结果、表格、结论之间的样本量、百分比、p 值、置信区间和效应量互相矛盾；
- 方法明确写“无对照组”却作疗效归因，主要结局在方法里定义却在结果里消失，缺少局限性、伦理、利益冲突等规范声明；
- 更根本的：很多审查输出只有笼统评价或漂亮但无法回查的条目，定位不到原句，换一个人按记录复核得不到同一批结论。

这道题把问题收窄为可交付、可复核的“引文与事实主张核查”：输出条目化问题清单（位置、原文摘录、判定、严重度、修改建议），同时诚实区分事实错误、证据不足、规范问题和建议，并将无法确认的条目标为待复核或未检查。这对真实科研流程有直接价值：审稿人/编辑/作者可以用同一份结构化结果逐条回查，而不是依赖不可追溯的总体判断。

## 好作品

### 是什么

`review-citations` 是一个可被 Agent 加载的离线 Skill：入口 `SKILL.md` 指导执行 Agent 读取真实 `/input/case.json` 与 `task.md`，运行纯 Python 标准库脚本，产出符合 `output_contract` 的 `/app/output/result.json`（并生成 `report.md`、`report.html`、`verification.json`、`audit.json`）。脚本共 10 个 Python 文件（约 420 KB 源码），无第三方依赖、无网络、无时间戳、输出 UTF-8 无 BOM 与 `\n` 换行，同一输入两次运行字节一致。

### 核心流程

1. `inspect`：读取并汇报真实输入（文档角色、编码、字符数、来源及其文本类型、结构化/原始参考文献、契约字段、rubric 请求的 facet、PDF 抽取结果、告警与输入级 `not_checked`）。不根据域名或文件名猜内容。
2. `harvest`/`segment`：支持字符串/对象/多文档稿件、`sources` 多版本展开、PDF 文本抽取（`pdftotext` 或 `pypdf`/`PyPDF2`/`fitz`/`pdfminer`）、UTF-8/UTF-16/GB18030 解码；按章节/段落/句子切分并生成 `doc §Section ¶para Ssent Lline [start-end]` 定位串与原文偏移。
3. `references`/`citations`：解析数字编号（`[n]`、`[1,2]`、`[1-3]`、`^n`、`n)` 等）与作者-年份引用（含叙述式 `Smith et al. 2024`、中文 `王伟等（2021）`、括号内多引用 `(A & B, 2019; C, 2020)`、年份后缀 `2019a/2019b`，并对拉丁字母做重音折叠如 Müller→Muller）；解析参考文献条目（英文/中文、`[n]` 前缀、作者/年份/标题/出处/DOI/arXiv/PMID）及卷/期/页码/年份后缀/标识符问题，也接受 `case.json` 中的结构化参考文献记录；构建 occurrence → link 的编号/作者-年份对齐，识别缺号、重复条目/编号、未引用条目、作者-年份年份不一致、作者-年份歧义（`D10`，列出候选 `ref_ids`）、占位符/非法标识符（`D09`）、近重复标题条目（`D11`，排除精确重复与版本对）与无法解析引用。
4. `claims`：拆解正文句子（排除纯参考文献、标题等），标注摘要/方法/结果/讨论/结论与主张类型，提取强度、范围、因果、hedge、人群、临床前、设计、疗效、归因、共识线索与数字/p 值/显著性表述；输入自带 `claims` 也会并入并核对。
5. `support verification`：把引文链接到来源（强标识符优先、标题相似度、强标识符冲突强制不匹配、预印本/正式版本分组与权威版本选择），判定 `R01` 撤稿、`R02` 更正、`R03` 预印本、`R04` 版本差异、`E01`–`E03` 来源文本不足，以及 `S01`–`S08` 主题无关/部分覆盖/方向矛盾/数字矛盾/过度推断/范围过度推广/数字缺失/显著性矛盾；无引用主张检查 `U01`/`U02`。每条 link 附带逐字来源证据（`verified: true`）、覆盖率与中文 `verdict_label`。同时 `reference_checks` 对每条有来源记录的参考文献逐字段核对标题、年份、DOI、卷、期、页码（只比较双方都提供的字段），不一致触发 `D07`，强标识符指向标题明显不同的作品触发 `D08`，并附来源元数据证据（`verified: false`）。
6. `numeric checks`：`T01`–`T20` 与 `A02` 检查跨章节样本量、百分比、p 值、置信区间、效应量、分数/占比、表格行列合计与单元格一致性，全部检查（含通过项）保留在 `numeric_checks`。
7. `rules & norms`：`A01`/`A03`/`A05`/`A07` 论证链、`M01`/`M02` 方法设计、`N01`–`N06` 学术规范；短摘录不硬报规范缺失，而是列入 `not_checked`。`--extra` 支持 Agent 人工补充带逐字证据的 finding、排除误报、设置自定义契约字段，全部变更进入 `change_records`。
8. `verify`：独立重读输入，校验 `case_id`、`status`、默认字段与 `output_contract` 字段齐全非空、`summary` 重算一致（含 `reference_checks_total`/`reference_checks_mismatched`）、ID 唯一/枚举合法、每个 finding/claim/link 的逐字摘录与 `quote_sha256`/偏移一致、`reference_checks` 每行结构与枚举合法且 `ref_id`/`source_id` 存在于对应列表、契约字段全部非空且 `contract_mapping` 记录每个字段的来源（`already_present`/`aliased`/`derived:*`），输出 `verification: OK` 才可交付。

### 输入输出与适用条件

- 输入：`/input/case.json`、`/input/task.md`，以及 `case.json` 内嵌或同目录/`--with-dir` 提供的稿件与来源材料（文本、Markdown、JSON、PDF）。无需训练、无需联网。
- 输出：`/app/output/result.json` 包含 `case_id`、`status`（`pass`/`issues_found`/`needs_review`/`partial`）、`summary`、`findings`、`claims`、`citation_links`、`support_table`、`references`、`sources`、`version_groups`、`numeric_checks`、`norm_checks`、`reference_checks`、`uncertainties`、`not_checked`、`method`、`run_log`、`change_records`，并自动补齐 `output_contract` 的别名/自定义字段：别名复制等价字段，其余按名字从结果派生（逐条证据行、修改建议行、facet 汇总、按问题类型分组、同名标准字段或诚实占位对象），映射记 `already_present`/`aliased`/`derived:*`，`--extra` 的 `set_fields` 可覆盖。
- 适用：中英文科研论文全文或摘录的引用核查、事实/统计一致性检查、规范与方法审查、审稿前初筛；不适用：论文润色、综述写作、统计建模、替代作者对科学结论的判断，以及需要外部数据库/世界知识核验且输入未提供证据的断言。

### 使用方式

```sh
SKILL=/skills/weekly-skill
python -B -X utf8 $SKILL/scripts/review_citations.py inspect /input/case.json --task /input/task.md
python -B -X utf8 $SKILL/scripts/review_citations.py run /input/case.json --task /input/task.md \
  --out /app/output --fresh
# 可选：人工复核后增补/去误报
python -B -X utf8 $SKILL/scripts/review_citations.py run /input/case.json --task /input/task.md \
  --extra /app/work/extra.json --out /app/output
python -B -X utf8 $SKILL/scripts/review_citations.py verify /app/output/result.json /input/case.json --task /input/task.md
```

演示命令（使用内置虚构合成样例，输出到任意可写目录）：

```sh
python -B -X utf8 $SKILL/scripts/review_citations.py demo /tmp/rc_demo
```

`assets/demo_case.json`、`assets/demo_labels.json`、`assets/demo_extra_example.json` 全部是**虚构示例**：论文中的化合物 ZX-17、综合征 Q、期刊/DOI 与数字均为演示编造，不对应任何真实论文或官方案例。文档结构与判定规范见 `SKILL.md`、`references/rules.md`、`references/evidence.md`、`references/output-contract.md`。

### 文档与资源清单

- `SKILL.md`：触发条件、标准流程、命令、输出契约、边界与异常处置；
- `references/rules.md`：62 条规则（`D01`–`D11` 等）、阈值、判定口径与限制；
- `references/evidence.md`：定位/证据/哈希格式与 `--extra` 规范；
- `references/output-contract.md`：字段、枚举、别名、状态语义与 `verify` 清单；
- `scripts/*.py`：10 个纯标准库脚本（`review_citations.py` 入口 + `rc_io`/`rc_citations`/`rc_text`/`rc_model`/`rc_numbers`/`rc_support`/`rc_rules`/`rc_contract`/`rc_audit`）；
- `assets/*.json`：3 个自造示例/标签/额外编辑文件；
- `SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`。

### 已知限制与失败处理

- 离线确定性规则基于词法、模式、数值和元数据比较，不做语义蕴含/世界知识推理；转述幅度大、隐喻、跨段落推理的主张可能漏报或误报（低置信度/不确定项会标 `needs_review`/`uncertainties`，但语义错误不可能 100% 覆盖）。
- 不联网解析 DOI、不查外部撤稿/版本数据库：撤稿、更正、预印本、版本差异只在输入显式提供元数据或文本时判定，输入没标注时不会猜测。
- 不 OCR 扫描件；PDF 在环境有 `pdftotext` 或 Python PDF 库时抽取，否则告警并写入 `not_checked`（`pdf_text_unavailable`），`SKILL.md` 说明了如何先转文本再用 `--with-dir` 重跑。
- 参考文献与引文解析采用常见数字/作者-年份启发式（含重音折叠、叙述式/中文作者-年份、年份后缀、结构化参考文献），特殊引用格式或严重歧义的作者-年份可能无法完全还原，会通过 `parse_quality`、`D03`/`D06`/`D10`、`uncertainties` 暴露；`D07`/`D08` 只把参考文献与输入 `sources` 提供的元数据（年份/DOI/卷/期/页码/标题）逐字段比较，不联网查出版社或 DOI 注册库，输入缺少字段时不猜测；`D09` 只识别占位符/明显非法标识符，不验证格式合法的标识符是否真实存在；参考文献解析另支持文末年份的 Nature 风格条目（常规模式未取到标题时按作者块/标题/出处句段解析）与 APA/Nature 卷期页尾注（`12(3), 345–356`、`555, 123–456`，仅在常规模式未命中且匹配紧邻条目结尾时补解析）。
- 输入缺失、空输入、坏 JSON、编码异常、摘录过短等都有可读诊断/降级结果，不崩溃、不编造数据；主流程若抛出未预期内部异常（`InputError` 输入校验错误仍按退出码 2 拒绝且不写结果），`run_audit` 会兜底写出 `status: partial` 的诚实 `result.json`（不编造 finding，六个 facet 列入 `not_checked`（`pipeline_exception`），异常类型与脱敏信息写入 `uncertainties`/`run_log.warnings`/`run_log.notes`，`method.mode: fallback_partial`，CLI 打印 `WARNING`，`verify` 仍通过），修复输入或环境后重跑即可恢复；`--draft` 可尽早落盘诚实部分结果并在 `change_records` 记录。

## 好效果

以下均为自测实测结果；**全部基于自造合成样例（虚构论文，60 条人工标签 + 17 条 verdict 期望），不代表官方评分**。测试环境为纯标准库离线运行，运行命令即上文 `demo` 与 `run`/`verify`/`compare`。

### 1. 三档流程对照（自造样例，`compare` 计算）

同一合成案例、同一人工标签下比较三种逐步增强的检查器：

| 流程档位 | 说明 | 检出 / 标签（召回） | verdict 正确 / 总数（准确率） | 发出 findings 被标签匹配比例 |
|---|---|---|---|---|
| `naive_numbering` | 只查数字引用缺号与重复/未用条目 | 7 / 60（0.1167） | 0 / 17（0.0） | 1.0 |
| `numeric_only` | 增加数值/规范/论证/方法规则，但不做来源文本支持核验（发出 findings 40 条，匹配标签 39 条） | 39 / 60（0.65） | 0 / 17（0.0） | 1.0 |
| `full`（本作品默认） | 增加来源匹配、版本/撤稿/更正、`E01`–`E03`/`S01`–`S08`/`U01`–`U02`、`D07`–`D11` 元数据/歧义/近重复核对与 verdict 聚合 | 60 / 60（1.0000） | 17 / 17（1.0） | 1.0 |

解读：仅“引用存在性”检查只能发现约 12% 的问题，也无法给出任何一个 claim 的支持度判定；加入数值与规范检查后召回升到约 65%，但仍无法判断“引用是否支持结论”；完整流程在合成样例上达到全部标签与 verdict 命中，且发出条目均能匹配标签（没有无依据的额外噪声 finding）。这直接对应题目强调的“区分引用存在与引用支持结论”。

### 2. 默认 `run` 在合成案例上的实测（虚构，非官方）

- `status: issues_found`；findings 60 条：critical 1、major 37、minor 20、info 2；按 facet：factual 8、citation_support 16、method_design 1、statistical_report 17、argument_chain 5、academic_norm 13；按问题类型：fact_error 25、insufficient_evidence 21、normative_issue 13、suggestion 1；按状态：issue 44、needs_review 16。
- 覆盖 50 个不同规则 ID（`A01`、`A02`、`A03`、`A05`、`A07`、`C01`、`D01`、`D02`、`D04`、`D07`、`D08`、`D09`、`D10`、`D11`、`E01`、`E02`、`M01`、`N01`–`N06`、`R01`–`R04`、`S01`、`S03`、`S05`、`S06`、`S07`、`T01`、`T02`、`T04`–`T16`、`T18`、`U01`、`U02`）；其中 `D02`×4、`R04`×2、`S03`×3、`S05`×3、`S06`×2、`T13`×2。
- 主张 43 条（17 条带引用）；引文 link 17 条；verdict：supported=4、partially_supported=5、unsupported=6、undetermined=2；参考文献 17 条（被引 13、未引 4）；来源 10 条（9 条有文本）；版本组 1 个。
- 数值检查 46 项（18 项失败），规范检查 6 项（6 项缺失），参考文献元数据核对 39 行（35 行 match、4 行 mismatch），`uncertainties` 4 条，`not_checked` 0 条（完整合成稿）；`verification: OK`（0 errors，0 warnings，43 条 `verified: true` 逐字证据）。
- 典型检出示例：摘要 `N = 120` 与方法 `N = 100` 矛盾（`T01`）；表格中“64 of 62 participants”分子大于分母（`T08`）、“38 of 100（42%）”不一致（`T09`）；p 值/置信区间/效应量错误（`T02`/`T04`/`T05`/`T06`/`T07`）；撤稿来源（`R01` critical）、更正（`R02`）、仅预印本（`R03`）、预印本被正式版取代（`R04`）；小鼠来源被写成“证明对所有患者有效”触发 `S05`+`S06` 并判 `partially_supported`；无引用外部数字触发 `U01`；观察性研究写因果/普遍化触发 `A01`/`A03`；明确无对照组仍声称疗效触发 `M01`；6 项规范声明缺失触发 `N01`–`N06`；参考文献 [12] 的卷/期/页码与来源 S12 不一致触发 `D07`；参考文献 [13] 与来源 S4 共享 DOI 但标题明显不同触发 `D08`；占位符 DOI 触发 `D09`；同姓氏同年份的 `(Twin & Study, 2022)` 匹配两条不同作品触发 `D10`；标题高度相似的 [8] 与 [14] 触发 `D11`；`(Muller & Oberg, 2021)` 经重音折叠匹配 [16]，叙述式 `Example et al. 2024` 与中文作者-年份格式也都被正确解析。

### 3. 人工复核与边界行为实测

- **`--extra` 增补/排除**：在合成案例上运行 `--extra assets/demo_extra_example.json`，新增 1 条带逐字稿件证据的人工 `MANUAL` finding、排除 2 条（`N02` 代码可用性与 `A07` 局限性建议），并填写自定义字段 `reviewer_note`；结果 findings 59 条（60+1−2），`verification: OK`，`change_records` 记录 `extra_added=1`、`extra_excluded=2`，自定义字段已填入且 `contract_mapping` 无未填项。
- **草稿与重跑**：`--draft` 得 `status: partial`；随后完整运行替换为 `issues_found` 并追加 `revision: 2`；再次相同运行不追加修订。两次独立全新运行的 `result.json`/`report.md` 字节一致（SHA-256 相同）。
- **中文材料**：中文合成小案例（`摘`/`方法`/`结果`/`讨论`/`参考文献`，含 GB18030 编码文本、中文参考文献 `[1] 张三, 李四 (2020). 某药物治疗研究. 某医学杂志 12(3): 1-10.`）正确解析中文标题/出处、检出样本量与百分比矛盾、无对照组、缺号引用，并对来源与主张不匹配给出 `S01`；`verification: OK`。
- **短摘录/空输入/坏 PDF/坏 JSON**：仅摘要摘录输入不硬报 `N01`–`N06`，而是 `status: partial` 并在 `not_checked` 列出 9 项未检查（6 项规范 + 方法设计/统计报告/引用支持原因）；空输入 `{}` 得 `partial` + 可读警告/未检查项；无可用 PDF 解析器时给 `pdf_text_unavailable` 未检查项；坏 JSON 输入 CLI 退出码 2 并给出可读错误；GB18030 文本正确解码；带空格路径、含 `U+FFFD` 乱码的稿件、约 3 万字符长稿以及空 References 小节均不崩溃且通过 `verify`。所有可运行结果均通过 `verify`。
- **真实排版去噪（自造探针）**：在自造全英文结构稿探针上验证：`1. Author ...` Vancouver 文献条目正确解析且作者-年份引用解析成功（`D06` 0 条），`In 2020`/`March and June 2021` 等正文年份短语不产生引用；仅编号文献表、正文无 `[n]` 标记的探针 `D02` 0 条并在 `not_checked` 写 `citation_style_not_detected`；无来源全文的 3 条引用逐条产出 3 条 `E02` finding（各自带 `ref_id`/`claim_id` 与文献标题、期刊、DOI，`needs_review` + `requires_review`，3 条 link 均 `undetermined`）；摘要与匹配结果句 p 值不同但同章另一 Results 句已报告相同 p 值时不报 `T03`（去掉该句仍检出 1 条 `T03`）；摘要显著性在匹配结果句不可追溯时，无关结局的显著句不掩盖 `T19`，而相同 p 值或（摘要无数字 p 时）主题重叠的显著 Results 句视为可追溯；来源/参考文献上的布尔字段 `corrected: true`、`preprint: true`、`retracted: true` 分别触发 `R02`、`R03`、`R01`（未标注的对照条目不触发，`correction: false` 不误判）；`Data are available from the corresponding author on reasonable request.` 计为已声明数据可用性，删除后仍检出 `N01`。Nature/APA 文献探针：`Smith, J. A. & Doe, B. C. ... Nature 555, 123–456 (2020).` 与 `Lee, J., & Park, S. (2019). ... Journal of Clinical Medicine, 12(3), 345–356.` 正确解析作者/标题/年份/卷期页（R1 2020/555/123-456，R2 2019/12/3/345-356），两条作者-年份引用均匹配对应文献且 `reference_checks` 全为 match（无 `D03`/`D06`/`D07`）；未知契约字段探针（合成样例加入 `evidence`/`revision_requirements`/`facet_coverage`/`typed_findings`/`severity_breakdown`/`claim_support_table`/`review_summary`/`custom_note`）全部自动派生（`derived:*`）：evidence 90 行（60 finding + 30 manuscript/source/metadata/reference，逐行 `quote_sha256` 与 quote 一致）、revision_requirements 60 行、typed_findings 25/21/13/1、`custom_note` 含 case_id/status/summary，`set_fields` 覆盖后映射为 `already_present` 且 `verify` 通过；模拟主流程 `RuntimeError` 探针输出 `status: partial`、findings 0、六个 facet 均 `pipeline_exception`、路径脱敏为 `<path>`、`method.mode: fallback_partial`、`verify` 通过。以上均为自造样例，不代表官方评分。
- **自动化自测**：`repo/tests/test_review_citations_skill.py` 使用 `unittest` 与临时目录，共 28 个测试，覆盖输入/编码/PDF 降级、参考文献与引文中英文解析、作者-年份解析与不一致/歧义/重音折叠/多格式、结构化参考文献与来源元数据冲突、卷/期/页码/占位符/近重复标题检查、`reference_checks` 与 `verify` 篡改拒绝、带空格路径/乱码/长稿/空 References 边界、句子切分与定位/逐字摘录、各数值规则、支持度与版本规则、规范摘录 vs 全文、真实格式（Vancouver 编号前缀、正文年份短语过滤、无标记引文风格保护、逐条 `E02`、跨节 p 值可追溯、`T19` 可追溯性、元数据布尔字段 `corrected`/`preprint`/`retracted`、散文式声明）、`--extra`/`--suppress`/`--draft`、Nature/APA 参考文献解析与卷期页补解析、未知契约字段自动派生与 `set_fields` 覆盖、主流程异常兜底结果、确定性与 `demo` 端到端等；自测全部通过（见最终制作记录中的实际运行输出）。

### 4. 诚实声明

- 以上效果仅来自**自造合成样例**，标签由作者为测试对照而编写；它们不是官方案例、官方答案或官方白板，**不代表任何官方得分**。
- 平台将在隐藏的 3 个固定案例上以相同输入分别运行基础 Agent 与加载本 Skill 的 Agent，实际效果以平台记录为准；本作品不声称、不预测官方评分。
- 已知限制见 `SKILL.md` 与 `references/rules.md` 第 8 节；对离线规则无法判定的条目，本作品优先输出 `needs_review`/`undetermined`/`not_checked` 与可读解释，而不是编造结论。
