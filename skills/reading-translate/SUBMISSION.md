# Reading Translate · 研究论文翻译核对

[作品和说明](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-translate)

## 好任务

科研文献英译中里有四类静默错误：公式、引文编号和图表指代被改动或丢失；术语在标题、摘要、正文、图注与结论之间前后不一致；否定与推测语气被吞掉或加码；长文跨页/跨栏漏段、重段或串段。仅凭通读译文很难稳定发现这些问题，尤其在只有原文、没有现成中文草稿的固定案例上，译者还要同时完成术语抽取、逐段翻译和可回查的证据整理。

本 Skill 把这项工作变成可复算的流程：从原文抽取候选术语并由人锁定术语表，生成逐段翻译工作表与草稿骨架，切分原文段落（跨页页眉页脚去重、行尾断词还原、PDF 行距段空行恢复与无空行短行拆段），解析带 `[Pxxx]` 标记或自动编号的草稿块，用锚点集合做动态规划对齐，再逐段检查术语、数字、引文、数学式、图表指代、缩写、否定与推测提示词，最后用 `verify` 从输入重算并核对报告的自洽恒等式、用 `build-result` 生成带 `contract_check` 的 result.json。题面要求的问答或额外字段统一写入 `extra.json`，由 `build-result --extra` 原样并入并附段号或原文依据。

## 好作品

Python 3.10+ 标准库实现，离线、确定性、全部输出 UTF-8 与 `\n` 换行，工具版本 1.4.0。在本目录运行：

```sh
python -B scripts/rt_cli.py demo /tmp/rt-demo
python -B scripts/rt_cli.py verify /tmp/rt-demo/report.json assets/sample_source.txt assets/sample_draft.txt assets/sample_glossary.json
```

两条主流程（`S=/skills/weekly-skill`，工作目录 `/app/work`，交付 `/app/output`）：

- **只有原文的翻译案例**：原文为 PDF/DOCX 时先 `extract paper.pdf work/source.txt`（带 `=== PAGE n ===` 页码标记，并按行距恢复段间空行；逐页读取字体 ToUnicode 与 `/Encoding /Differences` 解码 TeX 连字/破折号/引号，支持 `/ObjStm` 对象流；无文字层或乱码时返回可读错误而不是编造文本，个别不可读页登记后只译可读页）→ `segment source.txt work/segments.json` → `suggest-glossary source.txt work/glossary_candidates.json`（候选术语含出现次数、段落、缩写全称提示，自动跳过页码标记行并按 `出现次数 × (1 + 0.4 × (词数 − 1))` 加权排序，人工填 `target` 并删噪声）→ `worksheet source.txt work/glossary.json work/worksheet.md --skeleton work/draft_skeleton.txt --case-id CASE` → 按工作表逐段翻译并填 `draft.txt` → `check` → `verify` → `build-result case.json work/report.json /app/output/result.json [--extra extra.json]`（问答/额外字段写 `extra.json`，每条回答附段号证据）→ `bilingual work/report.json /app/output/bilingual.md` → `selfcheck /app/output/result.json --case case.json`（核对 `case_id`、契约字段、`status` 诚实性与计数恒等式）。
- **已有草稿的核对案例**：`check` → `verify` → `build-result`（术语表可直接传 `case.json` 内嵌的 `glossary`，或传 `none` 表示不做术语锁定）。

最小调用示例（全部为自造虚构内容，示意输出见 `assets/example_result.json`，不是正式案例结果）：输入 `assets/sample_source.txt`、`assets/sample_draft.txt`、`assets/sample_glossary.json`、`assets/sample_case.json`；调用 `python -B scripts/rt_cli.py demo OUTDIR` 或在 `scripts/../` 下按上条命令运行 `check`/`verify`/`build-result`；示意输出中 `case_id=demo-fiction-001`、`status=partial`、12 段、14 个问题、`contract_check.missing=[]`。

换材料时按 `references/rules.md` 准备原文（`=== PAGE n ===` 分页可选）、草稿（`[P001]` 标记可选）与术语表（term / translation / aliases / forbidden），字段与退出码见 `references/contract.md`。坏输入（缺失文件、PDF 二进制、非法 UTF-8、坏 JSON、缺字段 report）返回可读 JSON 诊断而不是堆栈；结构损坏的报告交给 `verify` 返回 `ok:false` 而不崩溃。

对齐核心：每段抽取锚点集合（归一化数字、引文、数学式、图表指代、缩写与术语译名），动态规划配对得分为 2·|A∩B| − 1.0 − 0.5·|A△B|，空位罚 −0.45；相邻空位按顺序以低置信 0.4 配为 `context_order`。片段抽取按掩码顺序进行：数学式 → 方括号引文 → 作者-年份引文 → 图表/式/节指代（含全角括号与字母编号，如 `式（1）`、`表 S1`、`附录 A`、`Appendix B`）→ 缩写（排除罗马数字）→ 数字（含负号、千分位、全角数字/符号、百分号与千分号）。否定与推测用中英提示词表计数，先剔除“不得不、无疑、不仅”等假阳性词。`build-result` 保留 `case.json` 全部字段，按 `output_contract` 声明的必需字段（`required_fields` 支持列表或字典键，也支持 `fields`）生成 `contract_check`，对固定别名表（含 `bilingual_pairs`、`translation_paragraphs`、`glossary_entries`、`uncertainty_notes`、`evidence_summary`、`review_items` 等）自动补齐并记录 `aliased`，缺失字段写入 `uncertainty.notes` 与 `change_log`；题面要求的问答/额外字段用 `--extra` 合并，回答附段号证据。每段附带确定性 `basis` 一行（对齐方式/共享锚点数、锁定术语渲染与缺失、受保护片段保留数、问题码），`bilingual.md` 同步渲染 `- Basis:` 行，便于逐段复核。

## 好效果

自造虚构样例（`assets/sample_*`，文中标注 fictional；**自造样例，不代表官方评分**）：12 段原文含标题、摘要、4 个小节、图注、两页重复的页眉行与 1 处跨行断词；草稿 12 块，含 P007 漏译、D012 未标记重复段及十余处植入错误；术语表 8 条（含嵌套的 layered membrane sensor / membrane sensor）。同一样例、同一术语口径下与朴素基线的对照：

| 方法 | 报告问题数 | 命中标注 | 精确率 | 召回率 |
| --- | ---: | ---: | ---: | ---: |
| 朴素（仅段落计数相等 + 非空） | 0 | 0 | 0.0 | 0.0 |
| 按序号逐块对齐 + 同样的片段检查 | 32 | 10 | 0.3125 | 0.7143 |
| 本 Skill（锚点 DP 对齐 + 全部检查） | 14 | 14 | 1.0 | 1.0 |

逐条标注共 14 条（8 错误、6 警告），本 Skill 报告与之完全一致：P007 漏译；D012 多译 + 重复草稿；P003 术语缺失、术语变体、否定计数、推测缺失；P005 数字缺失、数字多出、引文缺失、公式缺失；P010 指代缺失、指代多出；P012 推测缺失。干净段落零误报。汇总：status=`partial`，锚点配对 10、上下文配对 1；术语一致率 0.9231（12/13）；受保护片段召回 0.8462（22/26）。相对按序号配对的对照，锚点对齐避免了草稿缺块导致的大面积错配（同一虚构样例上序号法预测 32 条问题，其中 22 条为误报）。report 与 result 每段附 `basis` 判定依据，与 `evidence.summary` 指标一致且重跑逐字相同。PDF 行距段空行恢复与无空行短行拆段由新增单元测试覆盖，不改变上述样例指标。

价值边界：本 Skill 的增益集中在“可机械核对的约束”——术语锁定、受保护标记、段落覆盖、契约字段与可复算报告；它不能替代译者判断语义质量，不解析 PDF/OCR 图片公式，否定与推测只是词面启发式（全部进入 `human_review`，需回读原文确认）。

回归测试 `repo/tests/test_reading_translate_skill.py` 共 57 项全部通过：切分 4、坏输入 3、术语 3+2、片段抽取 4、逐段检查 5、对齐与审计 5、命令行 4+2、候选术语与工作表 3、契约与坏报告鲁棒性 3、术语键别名/映射/数组与中文指代误报抑制 2、重复标题行只保留首次 1、合成 PDF 文字层与扫描件报错、DOCX 抽取与 CLI 错误 2、`selfcheck` 诚实状态与契约变体 3、字体编码与对象流抽取 2、中文指代构词例外与 `basis`/术语元数据 2、行距分段恢复/短行拆段/全角指代与数字/候选过滤加权/契约字典与别名 7；覆盖 BOM/CRLF 归一、PDF 与非法 UTF-8 拒绝、负号与全角数字、罗马数字不作缩写、空草稿与空术语表、`aliases` 字符串与嵌套术语表、候选术语确定性、工作表与草稿骨架、`contract_check` 别名与缺失字段、损坏报告返回 `ok:false`/可读 JSON 错误、重复运行字节一致，以及篡改报告后 `verify` 失败、`/Differences` 连字/破折号/引号与 `/ObjStm` 页和字体对象抽取、`示意图 N` 例外与 `basis` 确定性及 `- Basis:` 渲染，以及 PDF `Tm`/`Td`/`T*` 行距段空行恢复、无空行短句尾行拆段、`式（1）`/`表 S1`/`Appendix B` 与全角数字归一、`PAGE` 不作候选与短语加权排序、`required_fields` 字典形式与 `--extra` 补字段。

自造样例，不代表官方评分；隐藏案例由平台提供，本 Skill 不含任何官方答案。

已知限制：否定与推测提示依赖词表，复杂双重否定会给出计数提示而非定论；锚点全部丢失的段落只能按上下文顺序低置信配对；术语为字面边界匹配，不做形态学变体；候选术语抽取基于词频与停用词表，需人工裁剪与补译名；PDF 文字层为尽力而为的标准库解析（不支持加密 PDF，不做 OCR，CID 字体依赖 ToUnicode CMap，`/Differences` 仅覆盖常见字形名表与拉丁重音名），扫描件或乱码会明确失败并需人工/OCR 接管，个别页不可读时只翻译可读页；`LANG_SUSPECT` 仅按 CJK 字符占比启发式判断；PDF 段间距按行距中位数 × 1.25 启发式判断，单行分块或 Form XObject 嵌套文字可能漏判；无空行硬换行正文的短行拆段依赖行长占比与句末标点，诗行、列表或小写续行可能误拆或漏拆。

本作品借助 AI 编程助手制作，按 MIT 许可公开。
