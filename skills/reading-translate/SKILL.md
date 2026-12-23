---
name: reading-translate
description: "科研文献英译中的术语锁定、段落对齐与译文核验。用于把论文原文翻译成中文双语对照结果：切分跨页与跨栏段落、按锚点对齐原译段号、强制执行术语表、核对数字/单位/文献引用/公式/图表编号/否定与模糊语，并产出可复核的 result.json。Use for glossary-locked bilingual translation of research papers, paragraph alignment across pages, and verification of numbers, citations, equations, figure/table references, negation and hedging against the source."
---

# Reading Translate · 文献翻译与双语核验

交付一份**段号一一对应、术语统一、关键标记可回查**的双语对照结果。脚本位于本文件旁的 `scripts/`，只依赖 Python 3.10+ 标准库，离线、确定性、UTF-8。

## 1. 先读实际材料

1. 读 `/input/task.md` 与 `/input/case.json`，通读完 `output_contract`，记下要求的字段、语言方向、案例编号（`case_id`）、要翻译的范围和材料路径。题面与契约优先于本文件。
2. 打开材料目录里的原文、术语表、模板。若原文是 PDF 且环境有解析工具，先提取文字层并标注页码；没有文字层、扫描模糊或公式为图片时，不猜测内容，按第 5 节处理。
3. 确认术语来源：案例自带术语表 > 原文标题/摘要/缩略语表/图注中可核实的术语。每个术语只锁定一个译名，写进 `glossary.json`，登记 `aliases`（复数、大小写变体）与 `forbidden`（要避免的旧译名，可留空）。
4. 在 `/app/work` 工作，用 `/app/output` 存放最终交付；先尽快写一份诚实的结果，再逐步完善。

## 2. 流程：切分 → 锁定术语 → 翻译 → 核验 → 回填

设 `S=/skills/weekly-skill`（普通环境指向本目录）。

```sh
python3 -B "$S/scripts/rt_cli.py" segment source.txt work/segments.json
python3 -B "$S/scripts/rt_cli.py" check source.txt draft.txt glossary.json work/report.json --case-id CASE
python3 -B "$S/scripts/rt_cli.py" verify work/report.json source.txt draft.txt glossary.json
python3 -B "$S/scripts/rt_cli.py" build-result case.json work/report.json /app/output/result.json
```

1. **切分**：`segment` 按空行、标题、题注切段，分配稳定段号 `P001…`，记录页码、章节与 `kind`（heading/body/caption）。它删除跨页重复的页眉页脚（记入 `boilerplate_removed`），并按“连字符前缀是否是全文出现过的完整单词”判断断词：`contami-` 换行接 `nation` 合并，`membrane-` 换行接 `based` 保留连字符。该启发式需人工抽查。
2. **锁定术语**：按 [术语表格式](references/rules.md#术语表) 建立 `glossary.json`。`check` 会报告 `GLOSSARY_ERROR`（缺 source/target、重复 source）。同一术语在标题、摘要、正文、图注、结论中必须一致。
3. **翻译**：按 `segments.json` 的段号逐段翻译；每段一个块、块间空行，块首写 `[P001]` 这样的原段号（脚本也接受无标记的连续块，但有标记能核对 `CLAIM_MISMATCH`）。携带上一段与本章已定术语；跨页段落不得拆成两段。必须原样保留：数字与单位、`[1, 2]` 类引用、`$...$` 公式、`Fig. 2`/`Table 1`/`Eq. 1`（中文写 `图 2`/`表 1`/`式 1`）、缩写（首次出现保留原文缩写）。否定（not/without/fail to）与模糊限定（may/suggest/likely）的强度必须保留，不能译成确定结论。译不准或有歧义时，在译文中保留 `【待核：…】` 并在结果 `uncertainty` 中登记，不要含混改写。
4. **核验**：`check` 做锚点对齐（数字/引用/公式/图表编号/缩写/术语目标词）、上下文补位与逐段规则检查，输出 `report.json`。对每个 `error` 修正译文后重跑；`warn`/`info` 中的 `NEG_*`、`HEDGE_*`、`ACRONYM_*`、`LANG_SUSPECT` 是启发式，必须人工回读原句确认；确认无误可在 `uncertainty.notes` 说明依据。原文本身矛盾或无法判断时保留两种读法并列入 `human_review`。
5. **复查与回填**：`verify` 从原文、译文、术语表重算 `report.json`，逐字段比对并核对计数恒等式（对齐+未译=原文段数，对齐+多余=译文块数，errors+warnings+infos=issues 总数）。通过后用 `build-result` 把报告并入 `case.json` 的副本：保留全部原字段，写入 `case_id`、`status`、`translation`、`issues`、`evidence`、`uncertainty`、`sources`、`change_log`。若 `output_contract` 还要求额外字段，把这些字段写进 `extra.json` 并以 `--extra extra.json` 合并。最后读回 `/app/output/result.json` 核对字段与 `case_id`。

## 3. 结果契约

- `status`：`ok`（全部段落对齐且无 error）、`partial`（有译文但存在错误、漏段或多余块）、`untranslated`（没有可用译文）。不得把未完成写成 `ok`。
- `translation.paragraphs`：每段含 `id`、`kind`、`section`、`page`、`source`、`target`、对齐方式与置信度、`spans`（五类受保护标记的源数/保留数）、`terms`、`issues`。
- `issues`：`id`、`paragraph`、`code`、`severity`、`category`、`detail`、`evidence.{source,target}`（原文/译文片段）。漏译段与多余译文块也有对应 issue。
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

- **PDF 无文字层、扫描件、公式表格为图片**：不要编造文字。记录不可读页码，只翻译可读部分；`status` 用 `partial`，在 `uncertainty` 写出缺失范围与人工接管位置。
- **原文残缺、语言混杂**：逐段判断语言，无法判断的段落写入 `human_review`；整篇源文非英文时脚本仍可切分与对齐，但否定/模糊语启发式按中文线索计数，必须人工复核。
- **术语冲突**：案例术语表与原文惯例冲突时以题面/案例为准，把另一译名写入 `forbidden` 并说明；原文自身前后不一致时保留两种译名并登记，不擅自统一。
- **超长文献**：一次处理一节或题面指定区间，分别产出报告后按段号合并；不要把整本书塞进一次调用。
- **参考文献列表无法解析**：只核对正文引用标记，参考文献表原样保留，不做编造补全。

## 6. 合成示例（虚构）

```sh
python3 -B "$S/scripts/rt_cli.py" demo /tmp/rt-demo
```

示例材料全部为自造虚构内容：12 个原文段、12 个译文块（漏 1 段、重复 1 段）、8 条术语。审计得到 14 个问题：`P003` 用了禁用译名且模糊/否定减弱，`P005` 丢了数字/引用/公式，`P007` 漏译，`P010` 图号写错，`D012` 为重复块；11 段对齐（10 段锚点、1 段上下文补位）。`baseline.json` 给出朴素基线与本方法的对照，`bilingual.md` 是双语预览。这些数字只描述随附虚构样例。
