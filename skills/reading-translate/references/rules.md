# 规则表 · reading-translate

本文件说明 `scripts/rt_lib.py` 与 `scripts/rt_cli.py` 的全部判定规则。规则面向英文原文到中文译文的双语对照；其他语言方向可复用切分、对齐、术语与标记保护，但否定/模糊语启发性需人工复核。

## 1. 原文切分

| 现象 | 规则 |
| --- | --- |
| 页码标记 | 行匹配 `=== PAGE 3 ===`、`[[page 3]]` 或 `[page 3]`（不区分大小写）时切换当前页码；行本身不进入段落。 |
| Markdown 标题 | `#` 到 `######` 开头的行单独成段，`kind=heading`，并更新后续段落的 `section`。 |
| 编号标题 | 段落起始位置匹配 `^\d+(\.\d+)*\.\s+[A-Z]`，长度 ≤ 84 且不含句末标点，视为 heading。 |
| 题注 | 以 `Figure`/`Fig.`/`Table`/`Tab.`/`Scheme`/`Box`/`Algorithm` 加编号加 `.` `:` `|` 开头的行为 caption，可跨多行直到空行。 |
| 页眉页脚 | 同一条规范化短行（≤120 字符、无句末标点、不以 `#` 开头）出现在 ≥2 个不同页码，判为 boilerplate 删除并列入 `boilerplate_removed`；若该行同时是编号标题或题注（避免把跨页重复的章节标题当页眉删掉），只保留首次出现，之后重复行删除并记入 `boilerplate_removed`。 |
| 断词连字符 | 行尾 `-` 且下一行小写开头：若连字符前的词干在全文（排除行尾断词）出现过，保留连字符连接（`membrane-` + `based` → `membrane-based`）；否则去连字符合并（`contami-` + `nation` → `contamination`）并计入 `dehyphenated`。 |
| 跨页段落 | 翻页不强制分段；空行或标题才分段，段落的 `pages` 记录首末页。 |
| 无空行硬换行 | 正文块 ≥4 行且最长行 ≥30 字符时，若某行长度 ≥8 且 < 最长行的 65%、以 `.!?。！？` 结尾、下一行以可选引号/括号后的大写字母开头，则在该行后拆段；各段 `page`/`pages` 取拆出行首末页码。 |
| 跨栏 | PDF 文字层中的栏间空行会自然分段；若两栏文字粘连，先用环境工具按栏重排再切分。 |
| 段号 | 段落按阅读顺序编号 `P001`、`P002`…，`id` 只由顺序决定，重跑稳定。 |

原文为 PDF 时不要直接把二进制交给 `segment`/`check`（`read_text` 会报 `looks like a PDF`）。先运行 `extract`：PDF 按 `/Catalog → /Pages → /Kids` 顺序取页面内容流（支持 FlateDecode、ASCIIHexDecode、ASCII85Decode、`/ObjStm` 对象流与 ToUnicode CMap），并沿页面 `/Parent` 解析 `/Resources /Font` 建立按字体映射；按 `Td/TD/Tm/T*/TL` 还原换行的同时记录竖直间距（`Tm` 绝对纵坐标差成组，相对 `Td` 位移与 `TL` 行距含 `'`/`"` 成组，逐行 `BT…ET` 块用 `BT` 后首个 `Tm`/`Td` 的绝对纵坐标续接基线），单组 ≥3 个间距时取“下中位数 × 1.25”为阈值，超阈值处插入额外换行形成段间空行（`_clean_page_text` 将 ≥3 连续换行压成一个空行）；输出带 `=== PAGE n ===` 的 UTF-8 文本；DOCX 取 `word/document.xml` 的 `<w:p>` 段落。无文字层、输出乱码（拉丁字母占比 < 0.35）或字母过少时返回退出码 2 的错误，不写假文本；部分页为空时列在 `unreadable_pages` 警告中，调用方只翻译可读页并登记不可读页码。

## 2. 译文块格式

- 块之间用空行分隔；块首可写 `[P001]` 声明对应原文段号。未写标记时自动编号 `D001`、`D002`…。
- 译文换行若两侧都是中日韩字符，直接拼接（不加空格）；否则加一个空格。
- 声明段号与锚点对齐结果不一致会报 `CLAIM_MISMATCH`（warn），提示检查是否漏段、串段或标记写错。

## 3. 术语表

```json
{
  "schema": "reading-translate.glossary/1",
  "terms": [
    {
      "source": "layered membrane sensor",
      "target": "层状膜传感器",
      "aliases": ["layered membrane sensors"],
      "forbidden": ["层叠膜传感器"],
      "case_sensitive": false,
      "note": "核心器件名"
    }
  ]
}
```

- 也可直接写术语对象数组。`source` 与 `target` 必填且非空（`source` 也接受 `term`/`en`/`source_term`/`src` 等键，`target` 接受 `translation`/`zh`/`target_term`/`tgt` 等键，`aliases` 接受 `variants`/`alternatives`，`forbidden` 接受 `avoid`/`banned`/`deprecated`）；也接受 `{"原文": "译名"}` 或 `{"原文": {"target": "译名", ...}}` 映射、`["原文", "译名"]` 双元素数组；`source` 重复、缺字段记 `GLOSSARY_ERROR`，该条目跳过。
- 也接受 `{"glossary": [...]}`、`{"glossary": {"terms": [...]}}` 以及内嵌术语表的 `case.json`（读取其 `glossary` 字段）；`aliases`/`forbidden` 可写单个字符串或字符串数组；`case_sensitive` 接受布尔或 `"true"/"false"` 字符串。命令行术语表参数写 `none`、`-` 或 `empty` 表示空术语表（不做术语锁定，仍报 `GLOSSARY_EMPTY`）。
- 匹配规则：英文数字开头的术语加词边界（`(?<![A-Za-z0-9])…(?![A-Za-z0-9])`），默认忽略大小写；中文术语为子串匹配。
- 重叠消解：条目按 `source` 长度降序排列后依次匹配，已被更长术语占用的跨度不再计入短术语（`layered membrane sensor` 内的 `membrane sensor` 不重复计数，标题中独立的 `Membrane Sensor` 仍计入）。
- 别名（复数、连字符变体）应与 `source` 写在同一 `aliases` 列表；`forbidden` 用于登记要避免的旧译名/误译，命中即报 `TERM_VARIANT`。
- 段落级要求：源段出现术语（任一别名）时，译文该段必须包含 `target` 原文子串，否则 `TERM_MISSING`。仅在已对齐段落上统计；漏译段中的术语列入 `untranslated_paragraphs`。
- 术语一致率 `term_consistency = term_ok / term_requirements`；`term_requirements` 按“段 × 术语”计一次。
- 术语统计条目（报告 `glossary.terms`，即结果 `translation.glossary[]`）在计数之外回显 `aliases`、`forbidden`、`note`，便于人工核对锁定口径。

## 3.1 候选术语抽取（suggest-glossary）

| 规则 | 说明 |
| --- | --- |
| 短语候选 | 1–4 个英文/连字符/斜杠词元（长度 >1）的连续片段；首尾词元不得为停用词；内部只允许停用词表中的连接词（of/for/in/on/and/or/to/by/with/from/at/as/the/a/an）；含数字的单词词元跳过。 |
| 频率阈值 | 多词短语出现 ≥ `--min-count`（默认 2）；单词候选需出现 ≥ min_count+1，或带内部大写/连字符/斜杠（如 `LMS-7`）；缩写不设频率门槛。 |
| 缩写与定义 | 复用受保护片段抽取（排除罗马数字），抽取前剔除 `=== PAGE n ===` 等页码标记行（不会把 `PAGE` 当候选）；`Full Name (ACRONYM)` 定义对按缩写字母是否为全称首字母的子序列匹配，命中时写入 `note: source expansion: ...`。 |
| 输出 | `reading-translate.glossary-suggestions/1`：`terms[]` 含 `source`、空 `target`、`aliases`、`forbidden`、`occurrences`、`paragraphs`、`kind`（phrase/word/acronym）、`note`；按加权分 `occurrences × (1 + 0.4 × (词数 − 1))` 降序、词数降序、字母序稳定排序（多词短语优先），上限 `--max-terms`（默认 60）。`--existing glossary.json` 去重已锁定术语。 |
| 边界 | 候选是提示而非结论：停用词表只覆盖常见功能词，专有名词与低频术语可能漏提，必须人工确认、补译名并删噪声。 |

## 3.2 工作表与双语导出（worksheet / bilingual）

- `worksheet` 依 `segment` 的段号逐段列出：段号、`kind`、页码、章节、原文、该段命中的锁定术语（`source -> target`）与受保护片段（numbers/citations/math/refs/acronyms 的归一化值）。
- `--skeleton out.txt` 另写仅含 `[P001]`… 空块的草稿骨架：`parse_draft` 把空块视为无译文，填入目标语即可直接参与 `check`，保证不漏段、不重段。
- `bilingual` 从 `report.json` 渲染双语预览：`.tsv` 输出制表符表格（`id/kind/section/page/draft_id/alignment/confidence/source/target/issue_codes`），其他后缀输出 Markdown（逐段原文/译文/对齐方式/`Basis` 判定依据/问题码 + issues 表 + glossary 表）。导出中的问题码与计数与报告一致，不含时间戳。
- 每段 `basis` 是确定性字符串：未对齐段写明 `no aligned draft block: target left empty and no content fabricated; listed in uncertainty.human_review`；已对齐段依次写 `<alignment> alignment with N shared anchor(s) (confidence c)`、`locked terms k/n rendered`（含 `applied`/`missing` 术语对）、`protected spans p/t preserved (类别分项)`，以及 `issue codes: ...` 或 `no rule violations detected`。`verify` 重算并逐字段比对 `basis`。

## 3.3 材料抽取（extract）

- `extract 输入 输出`：输入为带文字层的 PDF（`%PDF` 头）、DOCX（ZIP 含 `word/document.xml`）或普通 UTF-8 文本；输出统一为 UTF-8、`\n` 换行的文本，PDF 每页前插入 `=== PAGE n ===` 并与 `segment` 的页码标记兼容。
- PDF 只用标准库解析间接对象、常见压缩过滤、`/ObjStm` 对象流与 ToUnicode CMap；按页解析 `/Resources /Font`（沿 `/Parent` 继承）并以 `Tf` 跟踪当前字体，依次用该字体的 ToUnicode CMap、`/Encoding /Differences` 字形名表（`/ff` `/fi` `/fl` `/ffi` `/ffl`、破折号/引号/重音名等）与 cp1252 回退解码 `Tj`、`TJ`、`'`、`"`；按 `Td/TD/Tm/T*` 还原换行。无 `/Resources` 的简单 PDF 回退到全局 CMap。
- 段落空行：`_content_text` 记录 `BT`/`Td`/`TD`/`Tm`/`T*`/`'`/`"` 触发的换行与竖直间距，`BT` 的起始换行可由同块首个 `Tm`/`Td` 的绝对纵坐标差升级为带间距断行；`Tm` 绝对差与相对 `Td`/行距分组，各 ≥3 个间距时以“下中位数 × 1.25”为阈值，超阈值插入额外 `\n`。单行 `BT…ET` 且无坐标变化、或文字位于 Form XObject 内时可能识别不到段距。
- 诚实降级：无文字层（扫描/纯图/纯矢量）、字符数过少或字母占比 < 0.35 时抛 `RTError`（退出码 2），不输出假文本；部分页面无文字时在 `unreadable_pages` 与 `warnings` 中列出，由调用方写入 `uncertainty`。旧版 `.doc` 二进制提示先转换。

## 4. 锚点对齐

原文段与译文块各抽取锚点集合：

- `numbers:<归一化数字>`、`citations:<归一化引用>`、`math:<去空格公式>`、`refs:<类型:编号>`、`acronyms:<缩写>`。
- 原文侧 `term:<小写 source>`（命中术语）；译文侧当 `target` 子串出现时加入同一 token。

匹配得分：`score(i,j) = 2·|A∩B| − 1.0 − 0.5·|A△B|`（`A△B` 为对称差）。动态规划在匹配（得分）与跳段（每题 `−0.45`）间取最大；因无锚点匹配得分为 `−1.0` 低于双向跳段 `−0.9`，零锚点段落不会被硬配。回溯在并列时优先舍弃尾部译文块，使重复块落到 `EXTRA_DRAFT`。

对齐后，两段已被锚点匹配之间的“原文空档”和“译文空档”按顺序一一配对，`method=context_order`（置信度 0.4），用于标题等无锚点短段；多出的原文段记 `UNTRANSLATED`，多出的译文块记 `EXTRA_DRAFT`。锚点对置信度 `min(0.99, 0.5 + 0.1·shared_anchors)`。

## 5. 受保护标记

按以下顺序抽取并将已匹配跨度遮蔽为空格，避免重复计数（例如 `Fig. 2` 的 2 不再计入数字，`LMS-7` 的 7 不再计入数字）：

1. **公式**：`$$…$$`、`$…$`、`\(…\)`、`\[…\]`；去掉空白后逐字比较，缺失记 `MATH_MISSING`，多出记 `MATH_EXTRA`。
2. **方括号引用**：`[1, 2]`、`[1-3]`、全角括号与逗号同样识别；展开为 `cite:1,2` 形式（区间保留 `1-3`）。
3. **作者-年份引用**：`Lee et al. (2024)`、`Lee 等（2024）`、`Lee (2024)` → `etal:lee:2024`。
4. **图表/公式/章节引用**：`Fig. 2`、`Figure 1`、`Table 1`、`Eq. 1`、`Section 2`、`Appendix A` 与中文 `图 2`、`表 1`、`式 1`、`公式 1`、`方程 1`、`第 2 节`、`附录 1` 归一化为 `fig:2`、`table:1`、`eq:1`、`sec:2`、`app:1`。编号可带可选全角/半角括号与字母前缀：`式（1）` → `eq:1`、`表 S1` → `table:s1`、`附录 A` → `app:a`、`Appendix B` → `app:b`、`Fig. S2` → `fig:s2`。只取编号后的首项（`Figs. 2 and 3` 仅捕获 2，需人工核对 3）。中文单字指代用前一字排除构词字（`代表 3`、`列表 1`、`时间表 5`、`方式 2`、`正式 2`、`意图 3`、`试图 9`、`地图 10` 等不计为图表/公式引用）；`示意图 2` 例外保留为 `fig:2`，`如图 2`、`见表 1`、`采用式 (3)`、`表达式 4`、`公式 8` 仍正常识别。
5. **缩写**：连续 ≥2 个大写字母开头的词，可含数字、`-`、`/`（如 `LMS-7`、`UV/VIS`）；排除罗马数字 `II`、`III`、`IV` 等。
6. **数字**：可带前置正负号（仅当位于行首或空白、左括号、逗号、分号、冒号、破折号、波浪号、中文标点之后，避免把 `0.05-5` 的区间符号当负号），可带可选 `%`/`‰`；归一化：全角转半角、`−` 转 `-`、去前导 `+`、千分位逗号去除（`1,000` → `1000`）、其余逗号视为小数点、去内部空格（`50 %` → `50%`）。全角数字与符号（`１，０００` → `1000`、`０．５` → `0.5`、`５０％` → `50%`、`－４` → `-4`）同样识别并归一化。

比较按多重集：缺失为 `*_MISSING`（error），多出为 `*_EXTRA`（warn/info）。`protected_recall = Σ保留数 / Σ源跨度数`，按类别另给分项。

## 6. 否定与模糊语（启发式）

| 规则 | 说明 |
| --- | --- |
| 否定线索（英） | `not, no, never, neither, nor, without, cannot, can't, doesn't, don't, didn't, isn't, aren't, wasn't, weren't, unable, fail(s/ed) to, lack(s/ed), absent`；`not only` 不计。 |
| 否定线索（中） | `并未, 尚未, 并非, 无法, 不能, 不会, 不要, 不得, 不需, 无需, 无须, 未见, 没有, 缺乏, 缺失, 未, 无, 没, 不, 非, 否, 勿`；先剔除 `不得不, 无论, 无疑, 非常, 非但, 不同, 不仅, 不但, 不只, 不管, 不乏, 不亚于`。 |
| 否定判定 | 源有否定而译无 → `NEG_MISSING`（error）；源比译多 ≥1 → `NEG_COUNT`（warn）；译比源多 ≥2 → `NEG_EXTRA`（info）。 |
| 模糊线索（英） | `may, might, could, possibly, probably, likely, unlikely, suggest(s/ed), seem(s) to, appear(s/ed) to, potentially, presumably, tend(s/ed) to, approximately, roughly, partially, partly`。 |
| 模糊线索（中） | `可能, 或许, 也许, 大概, 大致, 大约, 约为, 左右, 提示, 表明, 似乎, 看似, 倾向, 有望, 潜在, 推测, 估计, 近似, 初步`。 |
| 模糊判定 | 源有而译无 → `HEDGE_MISSING`（warn）；源比译多 ≥2 → `HEDGE_COUNT`（info）。 |
| 语言检查 | 译文段落去空白后 ≥20 字符且中文字符比例 < 0.10 → `LANG_SUSPECT`（warn）。 |

以上线索为词面计数，会漏掉双重否定、跨句指代、`far from`、`by no means` 等结构；所有相关条目会进入 `human_review` 并标注 `heuristic: true`，必须回读原句确认。

## 7. 检查码总表

| code | severity | category | 触发 | 处理 |
| --- | --- | --- | --- | --- |
| `UNTRANSLATED` | error | alignment | 原文段无对齐译文块 | 补译该段，保持段号 |
| `EXTRA_DRAFT` | error | alignment | 译文块无对应原文段 | 删除或并入正确段 |
| `DUPLICATE_DRAFT` | warn | alignment | 译文块与更早块完全相同 | 删除重复块 |
| `DUPLICATE_SOURCE` | info | alignment | 原文出现重复段 | 确认是否为排版重复 |
| `CLAIM_MISMATCH` | warn | alignment | 块首 `[Pxxx]` 与实际对齐不一致 | 核对段号 |
| `TERM_MISSING` | error | term | 源段术语在译段缺锁定译名 | 替换为 glossary 的 target |
| `TERM_VARIANT` | error | term | 译段出现 forbidden 变体 | 改为锁定译名 |
| `NUM_MISSING` / `NUM_EXTRA` | error / warn | numbers | 数字多重集缺/多 | 对照原文改数字或单位 |
| `CITE_MISSING` / `CITE_EXTRA` | error / warn | citations | 引用标记缺/多 | 恢复原编号 |
| `MATH_MISSING` / `MATH_EXTRA` | error / warn | math | `$…$` 公式缺/多 | 原样复制公式 |
| `REF_MISSING` / `REF_EXTRA` | error / warn | refs | 图/表/式/节编号缺/多 | 改编号 |
| `ACRONYM_MISSING` / `ACRONYM_EXTRA` | warn / info | acronyms | 缩写缺/多 | 首次出现保留原文缩写 |
| `NEG_MISSING` | error | negation | 源有否定、译无否定线索 | 补出否定（启发式，人工确认） |
| `NEG_COUNT` | warn | negation | 否定线索数源多于译 | 核对每处否定（启发式） |
| `NEG_EXTRA` | info | negation | 译比源多 ≥2 个否定线索 | 核对是否误加否定 |
| `HEDGE_MISSING` | warn | hedging | 源有模糊限定、译无 | 恢复可能/提示等语气（启发式） |
| `HEDGE_COUNT` | info | hedging | 模糊线索源比译多 ≥2 | 核对结论强度 |
| `LANG_SUSPECT` | warn | language | 译段中文比例 < 0.10 | 检查是否漏译或抄原文 |
| `GLOSSARY_ERROR` | error | glossary | 术语条目非法/重复 | 修正 glossary 后重跑 |
| `GLOSSARY_EMPTY` | warn | glossary | 术语表为空 | 补术语或说明不做术语锁定 |

## 8. 状态与恒等式

- `status=ok`：有译文、无 error、无漏段、无多余块（启发式 warn 不降级，但仍在 `human_review`）。
- `status=partial`：有译文但存在 error、漏段或多余块。
- `status=untranslated`：译文为空或没有可解析块。
- 恒等式（`verify` 检查）：`aligned + untranslated = source_paragraphs`；`aligned + extra_draft = draft_blocks`；`errors + warnings + infos = issues_total = len(issues)`；issue 的 `paragraph` 必须指向存在的 `P…`、`D…`、`G` 或多余块 id。

## 9. 已知局限

- 断词合并依赖“词干是否在全文出现”，专有名词或全文只出现一次的断词可能误判，需人工抽查 `dehyphenated` 计数对应段落。
- 页眉页脚识别只处理逐行重复；双栏混排的文字层若把左右栏同一行拼在一起，需要先按栏重排。
- 数字比对不判断数值语义（`5 → 10` 会同时报缺失与多出；`0.42 → 0.420` 归一化后视为相同）。化学式（如 `H2O` 写成文本而非公式）不会被完整保护，建议在原文中用 `$…$` 或保留原样。
- `Figs. 2 and 3`、`Eqs. (1)–(3)` 这类并列引用只捕获首项；`[1-3]` 不展开为 1、2、3。
- 否定与模糊语为词面启发式，必须人工确认；`may` 表示许可、`could` 表示过去能力等用法可能产生假阳性。
- 对齐假设译文块顺序与原文一致；大幅重排（如把 Methods 移到 Discussion 之后）会产生 `CLAIM_MISMATCH` 或错配，应先按原文顺序整理译文再审计。
- 候选术语抽取基于词元频率与停用词表，可能包含泛词（如单独出现的 `sensor`）或跨句片段，也可能漏提只出现一次的关键术语；必须人工裁剪后再锁定译名。
- PDF 段间距按行距中位数 × 1.25 启发式恢复：段落间距差异不明显、单行独立 `BT…ET` 且无坐标变化、或文字位于 Form XObject 内时可能漏判，请对照原 PDF 核对 `segments.json`。
- 无空行硬换行的短行拆段依据行长占比（<65%）、句末标点与下一行大写开头，诗行、列表项或小写续行可能误拆或漏拆，拆段后需人工抽查。
