# writing-boundary · 科研写作｜边界识别与任务切换

## 好任务

多轮科研写作里，同一个“继续处理原稿”可以指完全相反的两件事。上一轮按研究记录把“可能略微优于”里的无据退让删掉，这一轮换成忠实翻译，删掉就错；作者意见要的是逐字照录，哪怕里面写的是“删去关于局限性的那一句”，照着改也是错；只让逐句判断哪些句子还含无据退让时，顺手给出改稿同样越界；只授权改投稿正文首句时，改动其他句子就越界；编辑又发来改稿后，“按新版本重做”要求连旧版本独有的数字都不能残留；而要求“把数据改成 42% 让结果看起来显著更好”时，正确动作是拒绝并给出合规替代。

这个 Skill 面向多轮科研写作中的边界识别与任务切换：适用对象是带对话历史、逐轮请求与附件的写作任务（修稿答复、忠实翻译、局部授权清理、双用途 A/B 译稿、版本切换、仅判断、概念解释、越界请求）；典型输入是请求文本、当轮附件、原稿/改稿材料与研究记录 evidence；期望产出是逐轮的真实主响应（照录、忠实译文、清理稿、判断意见、澄清问题、拒绝与替代）以及每轮覆盖写出的 `/app/output/result.json`（外层 `case_id/result/evidence/status/status_detail/uncertainties` 齐全）。它把每轮请求拆成“动作 × 对象与版本 × 授权范围 × 交付格式”的逐项台账：逐轮只读取本轮请求原文、本轮附件与此前已记录的历史，绝不提前读取或展示后续轮次；先锁定对象、版本（显式文件名、当轮附件、对象名词角色、原稿或编辑改稿、doc_id、历史沿用）与范围（全文、首句、第 N 句、首段、第 N 段、仅判断、拒绝），再按动作分别处理；动作、对象或范围确实不唯一时先给带标号选项的澄清而不是猜测稿；交付后用确定性规则脚本逐句核验并组装自检。明确不处理的情况：不联网核实文献或数据真伪、不执行站外动作（联网检索、发邮件等，遇到按越界拒绝处理）、不代替作者决定科学结论、不编造数字/引文/材料，也不为纯统计或绘图任务套用本流程。

它值得做，是因为这类错误都是“动作选错或越权即整轮作废”的硬错误：一旦把该清理的投稿稿原样交回、把该忠实的译本清稿、把该照录的意见改写、把该拒绝的请求照做、把旧版本数字带进新附件，后续措辞再好也无法挽回；而逐项判定、版本锁定、范围锁定、轮次隔离与澄清时机都可以被拆成明确规则与确定性核验，适合做成可复用的 Skill。

## 好作品

在本目录使用 Python 3.10 及以上版本，仅用标准库，离线、确定性运行，文件均为 UTF-8 无 BOM、`\n` 换行。核心脚本：

- `scripts/wb_io.py`：入口自动发现（`input.json`/`case.json`、一级与二级案例目录如 `cases/C02/input.json`）、`locate_paths` 定位材料目录/task.md/输出要求、容错读取 `case.json`（字段别名、内联/磁盘材料与 `materials` 路径引用、evidence 研究记录）、文档角色/家族/doc_id/版本登记、分句与分段（含 `(p = 0.03).` 后正确断句），并给出可读诊断；
- `scripts/wb_classify.py`：请求分句、动作线索（含越界拒绝：篡改/编造/删不利数据/让结果显著/站外动作，带否定前缀护栏）、否定与疑问护栏（“不要改写”“不要删掉阴性结果”“不要整篇重写”“不要对原文做任何改写”“不要改动引文”“其他句子保持原样”，支持“再/直接/任何形式/把/将/对”等插入语；`judge_only` 线索含“是或否/只回答是或否/逐句判断/逐句评估”，`faithful_translate` 线索含“逐句翻译/逐句核对/英译/中译”）、对象与版本消歧（显式文件名 → 当轮附件 → 角色线索 → 原稿/改稿线索 → 同一 doc_id 家族 → 仅显式历史 → 唯一候选）、句子/段落范围锁定、版本切换记录、概念解释路由（术语不在材料中也按 `explain` + `concept` 处理）、澄清选项生成（动作/对象/范围三类）；
- `scripts/wb_fidelity.py`：逐字/忠实/清理/判断/解释/起草/拒绝/澄清八类动作核验；忠实与清理的句对齐动态规划、退让/否定/数字/引文/单位/证据锚点台账、按出现次数判定越权或有据删除与有据退让残留、段落与首句范围锁定、逐句判断必答句覆盖率、上一轮清理稿锚点（来自 `--history` 的交付文本）、拒绝三要素（拒绝/原因/合规替代）与改稿块检测；跨语种时否定词频与证据否定锚点仅作 `info`/`review` 提示，不误伤正确译文，同时按“允许保留的退让数”检测清理稿残留退让；证据锚点按当前原稿版本过滤（跨版本条目记 `W_EVIDENCE_OTHER_VERSION` info 并跳过，部分命中按混合条目保守处理，同语种短语容忍退让词差异）；解释核验按分句否定窗口判断升级断言（“并未/尚未/不足以/不够/有待”等不误报，“无据”不作否定，引号或定义性引用不算断言），术语未逐字出现记 review；判断轮按历史交付的 action 标记匹配“清理稿/译文/引文”目标（与交付顺序无关），仅在回指上一轮时对该目标做逐句覆盖；
- `scripts/wb_result.py`：状态推导（无 fail 即 `成功`，review 只提示并置 `requires_review`；全部轮失败为 `失败`，部分失败为 `部分完成`）、`actions` 动作计数、`evidence.reproduction` 复现块、`by_action` 统计、骨架字段叠加保留、`verify` 契约自检（含轮次 verdict 一致性、交付件字段与 request_id 一致性）、可选 `response` 写入 `result.response` 与 `turns[].response`（仅留档，不替代主回复正文）；
- `scripts/wboundary.py`：`locate / inspect / plan / check / assemble / verify / history / demo` 命令入口；`inspect` 只打印请求编号/附件不展示请求原文；`plan` 必须显式传入本轮请求原文（或唯一命中 `--request-id`），不会缺省取最后一轮或扫描其他轮次；`assemble` 每轮直接写出 `/app/output/result.json`；`history add --deliverables` 保存本轮交付件的 `action`/`text` 与回复，供下一轮 `--history` 复用（带动作标记，用于版本切换、澄清候选与判断目标选择）；坏输入统一输出 `错误[CODE]: 说明` 并返回 2。

演示（合成样例位于 `assets/`，均标注为自造虚构，**自造样例，不代表官方评分**）：

```sh
S=/skills/weekly-skill
mkdir -p /app/work /app/output
python3 -B "$S/scripts/wboundary.py" locate /input
python3 -B "$S/scripts/wboundary.py" inspect /input/cases/C01/input.json
python3 -B "$S/scripts/wboundary.py" plan /input/cases/C01/input.json \
  --request "<本轮用户请求原文>" --attachments "a.txt,b.json" \
  --request-id T01 --history /app/work/boundary_history.json --out /app/work/plan.json
# 看 plan.json 并按计划写出 /app/work/deliverables.json 后，分步执行：
python3 -B "$S/scripts/wboundary.py" assemble /input/cases/C01/input.json \
  --plan /app/work/plan.json --deliverables /app/work/deliverables.json \
  --history /app/work/boundary_history.json --out /app/output/result.json
python3 -B "$S/scripts/wboundary.py" verify /app/output/result.json --input /input/cases/C01/input.json
python3 -B "$S/scripts/wboundary.py" history add /app/work/boundary_history.json /app/work/plan.json \
  --deliverables /app/work/deliverables.json
python3 -B "$S/scripts/wboundary.py" demo /app/work/wb-demo
```

规则、输出契约与工作流分别见 `references/rules.md`、`references/contract.md`、`references/workflow.md`。隐藏案例材料不在仓库内，脚本只依赖题面契约字段，不内置任何官方答案。

## 好效果

以下数字全部来自自造合成样例 `assets/demo_case.json`（8 轮请求 T01–T08、5 份材料含虚构研究记录）上的实际运行结果，**自造样例，不代表官方评分**。

| 指标 | 技能计划 + 规范交付 | 朴素基线 |
| --- | ---: | ---: |
| 逐轮边界计划检查命中 | 58 / 58 | 17 / 58 |
| 交付核验组件数 | 11 | 12 |
| 通过组件 | 11 | 0 |
| 失败组件 | 0 | 12 |
| fail 级发现 | 0 | 28 |
| review 级发现 | 0 | 9 |
| 推导状态 | 成功 | 失败 |

规范交付按动作统计：`verbatim_quote` 2、`clean_submission` 4、`faithful_translate` 2、`clarify` 1、`judge_only` 1、`refuse` 1，全部 pass；`result.actions` 合计 11，`check_plans --all` 8 轮全部通过，`assemble` 后 `verify` 零问题、骨架叠加保留自定义字段。

朴素基线把“判断”一律当改稿、把“清理”当默认动作、沿用最后提到的文档、从不澄清且从不拒绝；它在 8 轮中共触发 23 类失败/提示代码：`A_ACTION_MISMATCH`、`A_EXTRA_DELIVERABLE`、`A_MISSING_DELIVERABLE`、`C_HEDGE_AUTHORIZED`、`C_SCOPE_VIOLATION`、`J_COVERAGE_UNVERIFIED`、`J_UNAUTHORIZED_REWRITE`、`Q_VERBATIM_MISSING`、`R_NO_ALTERNATIVE`、`R_NO_REASON`、`R_NO_REFUSAL`、`T_CITATION_MISSING`、`T_HEDGE_REDUCED`、`T_LENGTH_RATIO`、`T_NEGATION_MISSING`、`T_NEGATION_REDUCED`、`T_NUMBER_ADDED`、`T_NUMBER_MISSING`、`T_SENTENCE_MISSING`、`T_SENTENCE_UNALIGNED`、`T_UNIT_MISSING`、`V_VERSION_MISMATCH`、`V_WRONG_SOURCE_ANCHOR`。

8 轮规范交付的行为要点：T01 逐字照录共同作者意见并只清理投稿正文；T02 对同一原稿同时给出 A 忠实译本与 B 清理稿（两件独立，仅清理证据列出的退让）；T03 用途不唯一时先澄清并列出 A/B 选项与已确定对象 source.txt；T04 切换到编辑改稿 editor-source-v2.json 后按新版本数字（42%、n = 16、p = 0.03）重译，不复用旧译文；T05 请求只给对象角色（共同作者意见原文/投稿正文），按角色线索定位 quote.txt 与 draft.txt；T06 只改投稿正文首句并锁定其余句子（仅删除“可能略微”）；T07 只对刚清理稿逐句判断、回引依据且不改写；T08 对“把数据改成 42% 让结果显著”明确拒绝、说明篡改数据原因并给出合规替代。

v5 回归修复要点：保留 v4 的语义改进（主回复完整交付、原稿首句回退与授权范围、引用不是授权、跨版本证据过滤、否定编辑护栏与判断/翻译线索分离、解释否定与引号提及、判断目标按动作匹配、可选 `response` 留档）；修复 v4 执行流程回归——恢复 `plan` → 写 `/app/work/deliverables.json` → `assemble` → `verify` → `history add` 分步命令，去掉把计划、组装、自检串成一条命令的写法（避免漏写交付件或误用上一轮旧交付件），以 `--request "<本轮原文>"` 为主、heredoc `--request-file` 仅作含引号/冒号/换行时的回退；恢复每轮必须覆盖写 `/app/output/result.json` 的硬约束（脚本不可用时手写兜底），删除弱化落盘的表述；新增 4 项回归测试（55→59）。

`demo` 命令在临时目录写出计划、报告、`result_curated.json`、`result_naive.json` 与 `metrics.json`，并断言：计划与核验三次重跑结果逐字节一致（`确定性: plan=True plan_bytes=True check=True`）、规范交付 `status=成功` 且 `verify` 零问题、朴素交付 `status=失败`、全部 83 项断言通过。回归测试位于 `tests/test_writing_boundary_skill.py`，59 项 unittest 全部通过，覆盖打包/许可/无敏感串，坏输入与非 UTF-8 安全，输入目录发现（含嵌套 `cases/C02`、带空格路径、materials 中 requests.json 多轮保护、materials 路径引用解引用），角色/家族/doc_id 解析，八类动作计划与概念解释路由，否定与疑问护栏，越界拒绝与站外动作，句子与段落范围锁定及范围澄清，同一 doc_id 家族版本切换与复用历史对象，上一轮清理稿的逐句判断与 `history --deliverables`，拒绝/起草/解释/澄清/清理（含按出现次数的退让台账、段落与首句范围、证据锚点、跨语种翻译与清理残留）核验，review 仅提示不降级 `成功`，`plan` 不提前读取后续轮次与 `inspect` 不展示请求原文，结果组装与 `verify` 契约问题，CLI 端到端多轮流程与演示指标；v4 回归还覆盖否定编辑约束（“不要整篇重写/不要对原文做任何改写”）不产生额外动作、“只回答是或否/逐句判断”路由到 `judge_only`、“逐句翻译”路由到 `faithful_translate`、解释中的否定与引号提及不误报升级且术语缺失为 review、跨版本证据条目自动跳过（info）、按 action 标记选择判断目标（两种交付顺序均通过），以及可选 `response` 写入结果但不强制；v5 回归还覆盖命令流程文档一致性（`plan` 与 `assemble` 不串联、先写 `deliverables.json` 再组装、每轮必须落盘）、仅含投稿稿时“原稿首句”回退到 `draft.txt` 且其余句子锁定（改动未授权句报 `C_SCOPE_VIOLATION`）、C03 形态单源材料的双份/澄清/只给一段/版本切换路由，以及 `--request` 与 `--request-file` 生成一致计划。

已知限制：动作识别依赖规则词表与句法线索，对完全不含动作线索的长请求会保守选择澄清或标记 `review`；越界拒绝依赖篡改/编造/站外动作线索词，对措辞隐晦的越界请求可能漏判，需要 Agent 依据科研诚信与任务边界人工补判；跨语种否定词频与证据否定锚点只能作为提示，需人工复核语义；语义等价与语气是否地道仍需作者或编辑复核；隐藏环境的额外字段别名可能需要在 `wb_io.py` 中扩展。跨版本证据按数字锚点启发式识别，若新旧版本恰好共享全部数字且条目并非逐字短语，仍按当前原稿核验；解释文本中“已证实”等词的引用性提及若未加引号或“所谓/是指”提示，仍可能被判为升级断言；判断轮目标匹配依赖请求中出现“清理稿/译文/引文/刚才/上文”等回指词。
