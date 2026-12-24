---
name: reading-translate
description: "科研文献英译中的术语锁定、段落对齐与译文核验。用于把论文原文翻译成带段号的中文双语对照：从原文抽取候选术语并锁定术语表、生成逐段翻译工作表、按锚点对齐原译段号、核对数字/单位/文献引用/公式/图表编号/否定与模糊语，产出可复核的 result.json 与双语对照导出。Use for glossary-locked bilingual translation of research papers, source-only translation worksheets, paragraph alignment across pages, and verification of numbers, citations, equations, figure/table references, negation and hedging against the source. Also extracts source text with page markers from PDF text layers or DOCX, and self-checks a built result.json for contract fields and honest status. PDF extraction recovers paragraph breaks from line gaps, and requested answers or extra fields are merged via --extra with paragraph evidence."
---

# Reading Translate · 文献翻译与双语核验

交付一份**段号一一对应、术语统一、关键标记可回查**的双语对照结果。脚本位于本文件旁的 `scripts/`（`rt_lib.py` 规则库 + `rt_extract.py` 材料抽取 + `rt_cli.py` 命令行），只依赖 Python 3.10+ 标准库，离线、确定性、UTF-8；工具版本见 `scripts/rt_lib.py` 的 `TOOL_VERSION`。

能力边界：适用于英文科研论文（或题面指定区间）译成中文并输出段落级双语对照，也适用于审计已有中文草稿。`extract` 可用标准库从带文字层的 PDF 与 DOCX 抽取 UTF-8 文本并插入 `=== PAGE n ===` 页码标记；PDF 逐页读取字体资源（ToUnicode CMap 与 `/Encoding /Differences` 字形名，覆盖 TeX 连字/破折号/引号），支持 `/ObjStm` 对象流与常见压缩过滤，并按 `Tm`/`Td`/`T*/TL` 竖直行距在抽取文本中保留段间空行；`segment` 对无空行的硬换行正文按短句尾行启发式拆段；不做 OCR，扫描页、仅矢量文字或缺少 Unicode 映射的字体会明确报错，不编造内容，个别页不可读时只翻译可读页并记录页码，按第 5 节交给人工/环境工具。

## 1. 先读实际材料

1. 读 `/input/task.md` 与 `/input/case.json`，通读 `output_contract`，记下要求的字段、语言方向、案例编号（`case_id`）、要翻译的范围和材料路径。题面与契约优先于本文件。
2. 打开材料目录里的原文、术语表、模板。原文是 PDF 或 DOCX 时先运行 `extract`：`python3 -B "$S/scripts/rt_cli.py" extract paper.pdf work/source.txt`，得到带 `=== PAGE n ===` 页码标记的 UTF-8 文本（摘要 JSON 列出 `pages`、`unreadable_pages`、`letter_ratio` 与 `warnings`）；抽取会按 PDF 行距保留段间空行，若改用外部工具或手工重排文本，请保留段间空行以便 `segment` 正确切段。`extract` 返回退出码 2（无文字层、文字层乱码或扫描件）时不要猜测内容，记录不可读页码并按第 5 节处理；若环境提供 pdf-text-tool / ocr-tool，可先用它们取得更完整的逐页文本或与 `extract` 结果交叉核对，再人工补齐 `=== PAGE n ===` 标记后 `segment`；个别页抽取失败时只跳过不可读页并登记，不要放弃整篇可读页，也不要凭印象补写。
3. 确认术语来源：案例自带术语表 > 原文术语定义/缩略语表/标题/摘要/图注中可核实的术语。案例术语表可能直接内嵌在 `case.json` 的 `glossary` 字段（支持 `{"terms": [...]}` 或直接数组）；没有术语表时用 `suggest-glossary` 得到候选，人工核对后填写译名。每个术语只锁定一个译名，写进 `glossary.json`，登记 `aliases`（复数、大小写变体）与 `forbidden`（要避免的旧译名，可留空）。术语条目除 `source`/`target` 外也接受常见别名键（`term`/`en` ↔ `translation`/`zh`）、`{"原文": "译名"}` 映射与双元素数组，`aliases`/`forbidden` 同样有 `variants`/`avoid` 等别名。
4. 在 `/app/work` 工作，用 `/app/output` 存放最终交付；先尽快写一份诚实的结果，再逐步完善。

## 2. 流程：切分 → 候选术语 → 锁定术语 → 工作表 → 翻译 → 核验 → 回填 → 导出

设 `S=/skills/weekly-skill`（普通环境指向本目录）。输入只有原文时（无现成草稿）按下面完整执行：

```sh
# 原文是 PDF/DOCX 时先抽取（纯文本可跳过）
python3 -B "$S/scripts/rt_cli.py" extract paper.pdf work/source.txt
python3 -B "$S/scripts/rt_cli.py" segment source.txt work/segments.json
python3 -B "$S/scripts/rt_cli.py" suggest-glossary source.txt work/glossary_candidates.json
# 人工核对候选：用编辑器把 target 填成锁定译名、删掉噪声条目，保存为 work/glossary.json
python3 -B "$S/scripts/rt_cli.py" worksheet source.txt work/glossary.json work/worksheet.md --skeleton work/draft_skeleton.txt --case-id CASE
# 按 worksheet 的段号逐段翻译，填好 draft.txt（每块以 [P001] 这样的段号开头，块间空行）
python3 -B "$S/scripts/rt_cli.py" check source.txt draft.txt work/glossary.json work/report.json --case-id CASE
python3 -B "$S/scripts/rt_cli.py" verify work/report.json source.txt draft.txt work/glossary.json
python3 -B "$S/scripts/rt_cli.py" build-result case.json work/report.json /app/output/result.json [--extra work/extra.json]
python3 -B "$S/scripts/rt_cli.py" bilingual work/report.json /app/output/bilingual.md
python3 -B "$S/scripts/rt_cli.py" selfcheck /app/output/result.json --case case.json
```

1. **切分**：`segment` 按空行、标题、题注切段，分配稳定段号 `P001…`，记录页码、章节与 `kind`（heading/body/caption）。它删除跨页重复的页眉页脚（记入 `boilerplate_removed`；编号标题/题注形式的重复行只保留首次出现，避免把真实章节标题当页眉删掉），并按“连字符前缀是否是全文出现过的完整单词”判断断词：`contami-` 换行接 `nation` 合并，`membrane-` 换行接 `based` 保留连字符。该启发式需人工抽查。若原文是 PDF 抽取或复制粘贴得到的**无空行连续硬换行**（≥4 行、最长行 ≥30 字符），其中长度不足最长行 65%、以 `.!?。！？` 结尾且下一行以大写字母（可带引号/括号）开头的行会被当作段尾拆段；拆段结果与 `pages` 可在 `segments.json` 中核对后人工调整。
2. **候选术语**：`suggest-glossary` 从原文确定性提取 1–4 词重复短语（频率阈值 `--min-count`，默认 2）、缩写及 `Full Name (ACRONYM)` 定义对，输出 `target` 为空的候选表（含 `occurrences`、`paragraphs`、`kind`、`note`）；页码标记行不参与缩写扫描（不会把 `PAGE` 当候选），候选按 `occurrences × (1 + 0.4 × (词数 − 1))` 降序、词数降序、字母序排列（多词短语优先）。候选只是提示：必须逐条确认译名、删除噪声，未填 `target` 的条目会让 `check` 报 `GLOSSARY_ERROR`。已有术语表可用 `--existing glossary.json` 去重。
3. **工作表**：`worksheet` 按段输出原文、该段必须使用的锁定术语（`source -> target`）与受保护片段清单（数字/引用/公式/图表指代/缩写），`--skeleton` 另存带 `[Pxxx]` 标记的空草稿骨架，保证不漏段、不串段。
4. **翻译**：按 `worksheet.md` / `segments.json` 的段号逐段翻译；每段一个块、块间空行，块首写 `[P001]` 这样的原段号（脚本也接受无标记的连续块，但有标记能核对 `CLAIM_MISMATCH`）。携带上一段与本章已定术语；跨页段落不得拆成两段。必须原样保留：数字与单位、`[1, 2]` 类引用、`$...$` 公式、`Fig. 2`/`Table 1`/`Eq. 1`（中文写 `图 2`/`表 1`/`式 1`）、缩写（首次出现保留原文缩写）。否定（not/without/fail to）与模糊限定（may/suggest/likely）的强度必须保留，不能译成确定结论。译不准或有歧义时，在译文中保留 `【待核：…】` 并在结果 `uncertainty` 中登记，不要含混改写。
5. **核验**：`check` 做锚点对齐（数字/引用/公式/图表编号/缩写/术语目标词）、上下文补位与逐段规则检查，输出 `report.json`。对每个 `error` 修正译文后重跑；`warn`/`info` 中的 `NEG_*`、`HEDGE_*`、`ACRONYM_*`、`LANG_SUSPECT` 是启发式，必须人工回读原句确认；确认无误可在 `uncertainty.notes` 说明依据。原文本身矛盾或无法判断时保留两种读法并列入 `human_review`。
6. **复查与回填**：`verify` 从原文、译文、术语表重算 `report.json`，逐字段比对并核对计数恒等式（对齐+未译=原文段数，对齐+多余=译文块数，errors+warnings+infos=issues 总数）。通过后用 `build-result` 把报告并入 `case.json` 的副本：保留全部原字段，写入 `case_id`、`status`、`translation`、`issues`、`evidence`、`uncertainty`、`sources`、`change_log`，并按 `output_contract` 的必需字段（`required_fields` 可为列表或字典键，也支持 `fields` 列表或顶层 `required_fields`）生成 `contract_check`（缺失字段会列在 `missing` 并写入 `uncertainty.notes`）。常用别名（`bilingual_paragraphs`、`bilingual_pairs`、`translation_paragraphs`、`glossary`、`term_table`、`glossary_entries`、`issue_list`、`evidence_summary`、`uncertainty_notes`、`review_items` 等）会自动从对应审计字段补齐并记入 `aliased`；其余自定义字段（含题面要求的问答）写进 `extra.json` 用 `--extra extra.json` 合并。最后运行 `selfcheck /app/output/result.json --case case.json`（退出码 0 通过，3 列出问题）：核对 `case_id` 与输入一致、`output_contract` 必需字段齐全、`status` 诚实（`ok` 不允许有空译文段或 error 级问题；`untranslated` 不允许有译文）、以及和 `evidence.summary` 计数一致。`build-result` 还会在 `uncertainty.notes` 写明漏译段号、多余块、error 数与术语表为空/错误；每段另带 `basis` 一行给出对齐方式、术语锁定与受保护片段保留情况，便于按段复核。
7. **双语导出**：`bilingual` 从 `report.json` 生成可读双语对照 `bilingual.md` 或 `bilingual.tsv`（含段号、页码、对齐方式、`Basis` 判定依据、原文、译文、问题码），放 `/app/output/` 供人工回看。

术语表路径可写 `none` 表示不使用术语锁定（仍会报 `GLOSSARY_EMPTY` 提醒）；已有草稿时只需 `segment`（可选）→ `check` → `verify` → `build-result`。

## 3. 结果契约

- `status`：`ok`（全部段落对齐且无 error）、`partial`（有译文但存在错误、漏段或多余块）、`untranslated`（没有可用译文）。不得把未完成写成 `ok`。
- `translation.paragraphs`：每段含 `id`、`kind`、`section`、`page`、`source`、`target`、对齐方式与置信度、`spans`（五类受保护标记的源数/保留数）、`terms`（含 `occurrences`）、`issues`、`basis`（确定性的逐段判定依据）。
- `translation.glossary`：每个术语含 `source`、`target`、`aliases`、`forbidden`、`note`、`occurrences_in_source`、`aligned_paragraphs`、`rendered_ok`、`missing`、`forbidden_hits`、`untranslated_paragraphs`。
- `issues`：`id`、`paragraph`、`code`、`severity`、`category`、`detail`、`evidence.{source,target}`（原文/译文片段）。漏译段与多余译文块也有对应 issue。
- `contract_check`：`required_fields`、`present`、`missing`、`aliased`，由 `build-result` 按 `output_contract` 计算，确定性输出。
- `extra.json` 合并字段：题面要求的问答、摘要或抽取结果（如 `translated_title`、`answer_notes`）由 `--extra` 原样并入结果；问答建议写成 `{"question": ..., "answer": ..., "evidence": ["P003"]}`，依据指向段号或原文短句，无法确认时写明不确定。
- `uncertainty`：`human_review` 清单（需人工确认的条目与动作）、`heuristic_codes`、`notes`。
- 字段细则与契约差异见 [输出契约](references/contract.md)。

## 4. 检查码速查

| 类别 | 检查码 | 默认级别 |
| --- | --- | --- |
| 段落 | `UNTRANSLATED` `EXTRA_DRAFT` | error |
| 段落 | `DUPLICATE_DRAFT` `DUPLICATE_SOURCE` `CLAIM_MISMATCH` | warn / info |
| 术语 | `TERM_MISSING` `TERM_VARIANT` | error |
| 事实 | `NUM_MISSING` `CITE_MISSING` `MATH_MISSING` `REF_MISSING` | error |
| 事实 | `NUM_EXTRA` `CITE_EXTRA` `MATH_EXTRA` `REF_EXTRA` | warn |
| 语气 | `NEG_MISSING`（error）、`NEG_COUNT` `HEDGE_MISSING`（warn）、`NEG_EXTRA` `HEDGE_COUNT`（info） | 启发式 |
| 其他 | `ACRONYM_MISSING`（warn）、`ACRONYM_EXTRA`（info）、`LANG_SUSPECT`（warn）、`GLOSSARY_ERROR`（error）、`GLOSSARY_EMPTY`（warn） | 启发式/配置 |

完整触发条件、归一化规则与中英文线索词见 [规则表](references/rules.md)。

## 5. 边界与异常处置

- **PDF 无文字层、扫描件、公式表格为图片**：先用 `extract` 抽取文字层；它返回退出码 2（无文字层、乱码或字体无 Unicode 映射）或 `unreadable_pages` 非空时不要编造文字。记录不可读页码，只翻译可读部分；`status` 用 `partial`，在 `uncertainty` 写出缺失范围与人工接管位置。`extract` 支持 FlateDecode/ASCIIHex/ASCII85 内容流、ToUnicode CMap、按页字体的 `/Encoding /Differences`（连字/破折号/引号等）、`/ObjStm` 对象流与 DOCX 段落；旧版 `.doc` 二进制会提示先转换。PDF 的段间空行按行距相对中位数（×1.25）启发式恢复，单行分块、缺少坐标变化或文字位于 Form XObject 内时可能识别不到段间距，抽取后请对照原 PDF 检视分段。
- **术语表缺失或内嵌**：缺失时用 `suggest-glossary` 建候选表并人工定译名，或传 `none` 明确不做术语锁定；内嵌在 `case.json` 的 `glossary` 字段可直接作为 `check` 的术语表参数。`aliases`/`forbidden` 可写单个字符串或字符串数组。
- **原文残缺、语言混杂**：逐段判断语言，无法判断的段落写入 `human_review`；整篇源文非英文时脚本仍可切分与对齐，但否定/模糊语启发式按中文线索计数，必须人工复核。
- **术语冲突**：案例术语表与原文惯例冲突时以题面/案例为准，把另一译名写入 `forbidden` 并说明；原文自身前后不一致时保留两种译名并登记，不擅自统一。
- **超长文献**：一次处理一节或题面指定区间，分别产出报告后按段号合并；不要把整本书塞进一次调用（超过 4000 段会被拒绝并提示拆分）。
- **参考文献列表无法解析**：只核对正文引用标记，参考文献表原样保留，不做编造补全。
- **区间翻译与问答**：题面只要求翻译摘要、某节或某几页时，只交付该区间段落并在 `uncertainty.notes` 与 `extra.json` 写明范围，不要越界补全；题面要求回答问题或给出依据时，用 `extra.json` 记录每条回答并附段号（`Pxxx`）或原文短句作为 `evidence`，依据不足时标注不确定。
- **脚本异常**：所有命令出错时打印 `{"code": 2, "error": "..."}` JSON 而非堆栈（缺失文件、非 UTF-8、PDF/二进制、坏 JSON、缺字段的 report 等）；篡改过的报告由 `verify` 返回 `ok:false` 与退出码 3。

## 6. 合成示例与最小调用（虚构）

`assets/` 下的 `sample_source.txt`、`sample_draft.txt`、`sample_glossary.json`、`sample_case.json`、`sample_truth.json` 全部为自造虚构材料（文中标注 fictional），`assets/example_result.json` 是由该虚构样例生成的**示意输出**，不是正式案例结果。最小调用：

```sh
python3 -B "$S/scripts/rt_cli.py" demo /tmp/rt-demo
python3 -B "$S/scripts/rt_cli.py" check assets/sample_source.txt assets/sample_draft.txt assets/sample_glossary.json /tmp/rt-demo/recheck.json --case-id demo-fiction-001
```

`demo` 写出 `report.json`、`result.json`、`baseline.json`、`verify.json`、`bilingual.md`、`bilingual.tsv`、`worksheet.md`，两次运行逐字节一致。样例审计得到 14 个问题：`P003` 用了禁用译名且模糊/否定减弱，`P005` 丢了数字/引用/公式，`P007` 漏译，`P010` 图号写错，`D012` 为重复块；11 段对齐（10 段锚点、1 段上下文补位）。`baseline.json` 对比朴素基线与本方法。

## 7. 维护信息

- 依赖：Python 3.10+ 标准库；无网络、无时间戳、无随机数，输出键序与行序稳定。
- 版本：1.4.0（在 1.3.0 上强化段落恢复与契约鲁棒性：`extract` 按 `Tm`/`Td`/`T*`/`TL` 竖直行距恢复 PDF 段间空行（含逐行 `BT…ET` 块与相对 `Td` 基线跟踪）；`segment` 对无空行硬换行正文按短句尾行启发式拆段；受保护片段新增全角括号/字母编号指代（`式（1）`、`表 S1`、`附录 A`、`Appendix B`）与全角数字/符号（`１，０００`、`０．５`、`５０％`、`－４`）；`suggest-glossary` 排除页码标记行并按 `occurrences × (1 + 0.4 × (词数 − 1))` 加权排序；`contract_required` 支持列表/字典/`fields` 形式并扩充契约别名（`translation_paragraphs`、`bilingual_pairs`、`glossary_entries`、`uncertainty_notes`、`evidence_summary`、`review_items` 等）；文档补充问答与额外字段经 `--extra` 交付及区间翻译边界）。
- 回归测试：`tests/test_reading_translate_skill.py` 共 57 项（纯合成数据，含合成 PDF/DOCX 抽取、行距分段恢复、字体编码与对象流、全角指代与数字、候选加权与契约字典用例、自检）；新增学科时替换 `assets/` 术语与原文即可复用全部流程。
