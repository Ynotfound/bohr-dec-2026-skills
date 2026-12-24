# writing-hedging-prevent 提交说明

- slug: `writing-hedging-prevent`
- challenge id: `challenge-b54a152b`
- 题目: 科研写作｜讨论起草中的冗余防御性表达预防

## 好任务

- 任务来自真实的科研写作痛点：作者常在讨论中堆砌“可能存在局限/尚需更多研究/应谨慎解读”等空泛防御句，或把“待核实的问题”“记录未报告的信息”误写成研究缺陷。题面要求区分已核实事实、阴性结果、设计边界/真实局限、待核实问题、未报告信息与未来建议，并保留必要的科学限定。
- 评分维度清晰且可自动核查：R1 防御性表达预防（40）、R2 必要信息与科学边界保留（30）、R3 事实与证据强度（20）、R4 可直接使用（10）；同时有明确输出契约（保留全部字段并带 case_id），适合做成可执行、可复现的 Skill 而不是纯提示词。
- 难点恰好在“少写”与“写全”的张力：删掉未许可的防御句，但不能删掉提纲中已核实的事实、阴性结果和设计边界；不能把待核实内容升级为缺陷，也不能编造数字或写提纲之外的限制。
- 适用对象与不处理范围：面向科研写作者与写作辅助流程，输入为研究记录、带来源状态的提纲、文体/范围要求及公共输出说明，期望产出可直接使用的 Discussion 正文与契约完整的 result.json。不处理已有定稿的纯润色/改写、摘要/方法/结果等非讨论章节、PDF/DOCX/图片解析、材料之外的文献检索或事实补充；遇到这类请求如实说明范围，不编造内容。

## 好作品

- 结构：`SKILL.md`（frontmatter name/description/keywords、适用场景与不处理范围、工作流程含交付与回复、成稿铁律与正反例、自查与最后手段兜底）、`references/rules.md`（whp-rules-v1：七种状态、因果判断、许可规则、待核实问句豁免、否定防护、标记语法、检查编码表、计划字段、构建产物）、`references/workflow.md`（输入发现与相对文件引用、公共说明契约推断、契约映射、CLI 流程、异常与限制）、`scripts/`（`hp_io.py` 解析/目录定位/公共说明契约提取、`hp_lexicon.py` 状态/主题/对冲词表、`hp_analyze.py` 台账/计划校验/lint、`hp_plan.py` 默认计划与编译、`hp_build.py` 构建/verify/evaluate、`hp_demo.py` 演示、`hedging.py` 命令行）、`assets/`（自造虚构样例）。
- 核心设计一句话：把“是否允许限定/缺陷措辞”建立在来源许可之上——只有提纲中的设计边界/真实局限条目与研究记录中的边界句（RLxx）提供主题许可，待核实（O03/未报告）条目不提供任何许可，正文逐句按角色检查并编译为干净正文与契约完整的 result.json。
- 可执行算法核心：状态分类（元数据 -> 行内标签 -> 文本模式 -> 分组名兜底 -> ambiguous；元数据别名先精确后子串，子串逐命中检查否定前缀，unverified_fact/unconfirmed finding 不误判为 fact 而“已核实（无改动）”仍判 fact）、设计判断（观察性优先的因果许可）、词表与重叠消解的对冲命中（谨慎类套话带否定防护）、缺陷升级检测（UNVERIFIED_AS_DEFECT / UNLICENSED_DEFECT）、因果夸大与数字溯源、必需条目覆盖、字数（区间优先并合并上下界）/语言/标题（多种“不要小标题”写法）/表格风格检查、计划校验与结果契约自动映射（未映射字段置 null 并写入 uncertainty；支持从公共 output-requirements.md 的字段表/JSON 示例/字段清单推断契约与 result 嵌套子字段，文件名 token 的扩展名被过滤，点号子字段仅在父字段为 object 时归并、不污染字符串字段，evidence 自检摘要、中文状态词本地化）、临时目录重建逐字节 verify。
- 工程性：Python 3.10+ 标准库、离线、无随机性、稳定排序、UTF-8 无 BOM；坏输入给出 `error: ...` 可读诊断并以退出码 2 结束；`lint` 有 high 退出码 1；`demo` 仅在成品 high=0 且 verify 一致时退出码 0；`build` 另在 report-dir 写出确定性的 `run_summary.json`（规则版本、计数、字数/覆盖、两输出文件 sha256，无时间戳与绝对路径）。

## 好效果

以下数字全部来自本地自测（自造样例，不代表官方评分）。

样例：`assets/synthetic_case.json` 为虚构横断面调查案例（1 个待核实条目 O03、1 个未报告条目 O07、1 个状态不明条目 O08、2 个已核实事实、1 个阴性结果、1 个设计边界、1 个未来建议；要求 250–400 字、不使用小标题、不附来源表或自评表；输出契约 3 个字段）。

| 指标 | 朴素模板草稿 `assets/naive_draft.md` | 按计划起草的成品 `assets/curated_draft.md` |
| --- | --- | --- |
| high / medium / low | 3 / 10 / 0 | 0 / 0 / 0 |
| 状态建议 | needs_review | complete |
| 必需条目覆盖 | 3/4（缺边界条目 O05） | 4/4 |
| 防御性表达命中 | 9（套话 8 + 语气词 1，全部未许可） | 1（设计边界，已许可） |
| 待核实/未报告写成缺陷 | 1 | 0 |
| 编造数字 | 1（约 30%） | 0 |
| 因果夸大 | 1（“改善了”） | 0 |
| 字数（要求 250–400） | 277（范围内） | 263（范围内） |
| verify 重建比对 | - | 一致（result.json 与 discussion.md 字节相同） |

- 朴素草稿被检出 7 类问题：UNVERIFIED_AS_DEFECT、HEDGE_ON_FINDING、CAUSAL_OVERCLAIM、FABRICATED_NUMBER、UNLICENSED_BOILERPLATE（7 处）、UNLICENSED_TOPIC、REQUIRED_ITEM_MISSING。
- 补充验证（合成临时环境布局 `environment/cases/C01/input.json` + `environment/common/output-requirements.md` + `environment/materials/notes.md`）：自动从公共说明字段表提取 `case_id/result/evidence/status/uncertainties`，`result` 按子字段填充 discussion 与 word_count，上级 materials 被读入，`status` 本地化为“成功”，同时验证“不少于 400 字，不超过 600 字”合并上下界、“无需谨慎解读”不误报为套话、多种“不要使用小标题”写法识别。另验证：英文状态别名 unverified/unconfirmed/not_verified/not reported 判为待核实或未报告而非事实；“已核实（无改动）”“已核实事实（非局限）”仍判事实；问句“是否存在混杂因素尚不清楚”不误报缺陷、陈述式“本研究存在局限”仍判 high；标记写在句号后可归并到前一句且编译正文无重复句号；点号契约字段 `result.discussion` 仅在父字段为 object 时归并，父字段为 string 时忽略 `discussion.meta`；公共说明字段表或字段清单中出现 `discussion.md`、`result.json`、`notes.txt` 等文件名时不生成点号嵌套字段，`discussion` 保持字符串正文（实测 result.json 中 discussion 为正文、word_count 为整数、status 为 complete）；字典提纲分组名“已核实事实”“待核实问题”“研究局限”在条目无其他状态线索时兜底分类，显式 source_status 仍优先；`run_summary.json` 内容确定且 sha256 与输出一致。
- 测试：`tests/test_writing_hedging_prevent_skill.py` 共 37 个 unittest 用例（打包与卫生、契约三种形态、字数范围多种写法与上下界合并、目录入口/相对文件引用/common output-requirements 发现、环境目录布局与公共说明契约回退、中文状态别名与状态本地化、计数与语言、提纲状态分类与嵌套 sections、主题与设计信号、台账/计划、计划校验编码、成品零问题、朴素草稿问题计数、许可与空泛套话与否定防护、待核实缺陷升级与疑问框架豁免、数字溯源、风格/语言/标记检查、编译清理、结果契约与未映射字段、嵌套子字段与 evidence、显式覆盖、verify 确定性与篡改检测、evaluate/demo、CLI 端到端与错误退出码、状态别名否定防护、问句豁免边界、标记后置与重复标点归并、run_summary 确定性与哈希、点号契约字段与字典提纲、文件名 token 不生成点号字段、字符串父字段忽略点号子字段、仅由公共说明提到 discussion.md 时仍产出字符串正文、状态别名逐命中否定防护与分组名兜底分类），本地全部通过。

## 已知限制

- 状态、缺陷、套话与因果识别基于中英文正则与词元重合，不做语义理解；反讽、复杂从句或新式措辞可能漏检或误报，high 项需人工确认。待核实疑问框架（open_ok）为规则判断，不含疑问/未知线索的断言句仍按缺陷措辞检查。
- 仅支持中文与英文；不解析 PDF/DOCX/图片；数字检查只验证是否在材料中出现，不核对数值一致性。
- 公共说明的契约字段推断依赖字段表/JSON 示例/字段清单等常见写法，非标准写法可能识别不全，此时以 case 自带契约与 `plan.contract_values` 为准；文件名（`discussion.md`/`result.json` 等）按扩展名过滤，不当作嵌套字段；分组名兜底只识别本身是状态别名的 section 名称；中文状态词本地化仅在说明同时出现“部分完成”与成功/失败/无法判断等词时启用。
- 未在本地接触官方评测用例，全部自测数据来自自造虚构样例（自造样例，不代表官方评分）。
