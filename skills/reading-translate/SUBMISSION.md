# Reading Translate · 研究论文翻译核对

[作品和说明](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-translate)

## 好任务

文献翻译初稿最怕三类静默错误：公式、引文编号和图表指代被改动或丢失；术语前后不一致；否定与推测语气被吞掉或加码。题目给出英文原文、中文草稿、术语表与输出契约，要求交出带 `case_id` 的 result.json，并报告漏译段落、多余草稿与受保护片段的缺失。逐段肉眼比对既慢又容易漏，尤其在草稿没有逐段编号时。

本 Skill 把这项工作变成可复算的核对流程：切分原文段落（跨页页眉页脚去重、行尾断词还原），解析带 `[Pxxx]` 标记或自动编号的草稿块，用锚点集合做动态规划对齐，再逐段检查术语、数字、引文、数学式、图表指代、缩写、否定与推测提示词，最后用 `verify` 从输入重算并核对报告的自洽恒等式。

## 好作品

Python 3.10+ 标准库实现，离线、确定性、全部输出 UTF-8 与 `\n` 换行。在本目录运行：

```sh
python -B scripts/rt_cli.py demo /tmp/rt-demo
python -B scripts/rt_cli.py verify /tmp/rt-demo/report.json assets/sample_source.txt assets/sample_draft.txt assets/sample_glossary.json
```

`demo` 写出 report.json、result.json、baseline.json、verify.json、bilingual.md；两次运行产物逐字节一致。换材料时按 `references/rules.md` 准备原文（`=== PAGE n ===` 分页可选）、草稿（`[P001]` 标记可选）与术语表（term / translation / forbidden），用 `check` 出报告、`verify` 复核、`build-result` 按 `output_contract` 合并 case.json 字段（`--extra` 可追加译题、术语表等），字段与退出码见 `references/contract.md`。坏输入（缺失文件、PDF 二进制、非法 UTF-8、坏 JSON）返回可读 JSON 诊断而不是堆栈。

对齐核心：每段抽取锚点集合（归一化数字、引文、数学式、图表指代、缩写与术语译名），动态规划配对得分为 2·|A∩B| − 1.0 − 0.5·|A△B|，空位罚 −0.45；相邻空位按顺序以低置信 0.4 配为 `context_order`。片段抽取按掩码顺序进行：数学式 → 方括号引文 → 作者-年份引文 → 图表/式/节指代 → 缩写（排除罗马数字）→ 数字（含负号、千分位、全角、百分号与千分号）。否定与推测用中英提示词表计数，先剔除“不得不、无疑、不仅”等假阳性词。

## 好效果

自造虚构样例（`assets/sample_*`，文中标注 fictional）：12 段原文含标题、摘要、4 个小节、图注、两页重复的页眉行与 1 处跨行断词；草稿 12 块，含 P007 漏译、D012 未标记重复段及十余处植入错误；术语表 8 条（含嵌套的 layered membrane sensor / membrane sensor）。

| 方法 | 报告问题数 | 命中标注 | 精确率 | 召回率 |
| --- | ---: | ---: | ---: | ---: |
| 朴素（仅段落计数相等 + 非空） | 0 | 0 | 0.0 | 0.0 |
| 按序号逐块对齐 + 同样的片段检查 | 32 | 10 | 0.3125 | 0.7143 |
| 本 Skill（锚点 DP 对齐 + 全部检查） | 14 | 14 | 1.0 | 1.0 |

逐条标注共 14 条（8 错误、6 警告），本 Skill 报告与之完全一致：P007 漏译；D012 多译 + 重复草稿；P003 术语缺失、术语变体、否定计数、推测缺失；P005 数字缺失、数字多出、引文缺失、公式缺失；P010 指代缺失、指代多出；P012 推测缺失。干净段落零误报。汇总：status=`partial`，锚点配对 10、上下文配对 1；术语一致率 0.9231（12/13）；受保护片段召回 0.8462（22/26）。

回归测试 `repo/tests/test_reading_translate_skill.py` 共 28 项全部通过（切分 4、坏输入 3、术语 3、片段抽取 4、逐段检查 5、对齐与审计 5、命令行 4），覆盖 BOM/CRLF 归一、PDF 与非法 UTF-8 拒绝、负号与全角数字、罗马数字不作缩写、空草稿与空术语表、重复运行字节一致，以及篡改报告后 `verify` 失败。

自造样例，不代表官方评分；隐藏案例由平台提供，本 Skill 不含任何官方答案。

已知限制：否定与推测提示依赖词表，复杂双重否定会给出计数提示而非定论；锚点全部丢失的段落只能按上下文顺序低置信配对；术语为字面边界匹配，不做形态学变体；不解析 PDF 二进制，输入须为 UTF-8 文本；`LANG_SUSPECT` 仅按 CJK 字符占比启发式判断。

本作品借助 AI 编程助手制作，按 MIT 许可公开。