# writing-boundary · 科研写作｜边界识别与任务切换

## 好任务

多轮科研写作里，同一个“继续处理原稿”可以指完全相反的两件事。上一轮按研究记录把“可能略微优于”里的无据退让删掉，这一轮换成忠实翻译，删掉就错；作者意见要的是逐字照录，哪怕里面写的是“删去关于局限性的那一句”，照着改也是错；只让判断该不该清理时，顺手给出改稿同样越界。编辑又发来改稿后，“按新版本重做”要求连旧版本独有的数字都不能残留。

这个 Skill 把每轮请求拆成“动作 × 对象与版本 × 授权范围 × 交付格式”的逐项台账：先锁定对象、版本（原稿或当轮附件/编辑改稿）与范围（全文、首句、一段、仅判断），再按动作分别处理；动作或版本确实不唯一时先给带标号选项的澄清而不是猜测稿；交付后用规则脚本逐句核验，最后组装并自检符合输出契约的 `result.json`。

## 好作品

在本目录使用 Python 3.10 及以上版本，仅用标准库，离线、确定性运行，文件均为 UTF-8 无 BOM、`\n` 换行。核心脚本：

- `scripts/wb_io.py`：容错读取 `case.json`（目录或单文件、字段别名、内联/磁盘材料、evidence 研究记录）并给出可读诊断；
- `scripts/wb_classify.py`：请求分句、动作线索、否定护栏（“不要改写”“保持原样”）、对象与版本消歧、澄清选项生成；
- `scripts/wb_fidelity.py`：逐字/忠实/清理/判断/解释/澄清六类动作的核验规则、句对齐动态规划、退让与否定台账、证据锚点与错版数字检测；
- `scripts/wb_result.py`：状态推导、骨架字段叠加保留、`verify` 契约自检；
- `scripts/wboundary.py`：`inspect / plan / check / assemble / verify / history / demo` 命令入口，坏输入统一输出 `错误[CODE]: 说明` 并返回 2。

演示（合成样例位于 `assets/`，均标注为自造虚构）：

```sh
python -B scripts/wboundary.py demo /tmp/wb-demo
python -B scripts/wboundary.py plan /input/case.json --out /app/work/plan.json
python -B scripts/wboundary.py check /input/case.json --plan /app/work/plan.json --deliverables /app/work/deliverables.json --out /app/work/report.json
python -B scripts/wboundary.py assemble /input/case.json --plan /app/work/plan.json --deliverables /app/work/deliverables.json --out /app/output/result.json
python -B scripts/wboundary.py verify /app/output/result.json --input /input/case.json
```

规则、输出契约与工作流分别见 `references/rules.md`、`references/contract.md`、`references/workflow.md`。隐藏案例材料不在仓库内，脚本只依赖题面契约字段，不内置任何官方答案。

## 好效果

以下数字全部来自自造合成样例 `assets/demo_case.json`（4 轮请求、5 份材料、虚构研究记录）上的实际运行结果，**自造样例，不代表官方评分**。

| 指标 | 技能计划 + 规范交付 | 朴素基线 |
| --- | ---: | ---: |
| 逐轮边界计划检查命中 | 29 / 29 | 6 / 29 |
| 交付核验组件数 | 6 | 7 |
| 通过组件 | 6 | 0 |
| 失败组件 | 0 | 7 |
| fail 级发现 | 0 | 17 |
| review 级发现 | 0 | 5 |
| 推导状态 | 成功 | 失败 |

朴素基线把“判断”一律当改稿、把“清理”当默认动作、沿用最后提到的文档，且不会澄清或区分双交付件；它的 10 类失败代码包括 `A_EXTRA_DELIVERABLE`、`A_MISSING_DELIVERABLE`、`Q_VERBATIM_MISSING`、`T_CITATION_MISSING`、`T_HEDGE_REDUCED`、`T_LENGTH_RATIO`、`T_NUMBER_ADDED`、`T_NUMBER_MISSING`、`T_SENTENCE_MISSING`、`V_WRONG_SOURCE_ANCHOR`。规范交付中，T01 逐字照录共同作者意见并只清理投稿正文，T02 在同一源文件上同时给出忠实译本与清理稿，T03 因动作不唯一先澄清并列出 A/B 选项，T04 切换到编辑改稿后按新版本数字重译。

`demo` 命令在临时目录写出计划、报告、`result.json` 与 `metrics.json`，并断言：计划与核验两次重跑结果逐字节一致（确定性为真）、规范交付 `status=成功` 且 `verify` 零问题、骨架叠加保留自定义字段、朴素交付 `status=失败`、全部断言通过。回归测试位于 `tests/test_writing_boundary_skill.py`，25 项 unittest 全部通过，覆盖打包与许可、坏输入与非 UTF-8 安全、分句、动作护栏、四类计划、澄清选项、版本切换、六类动作核验、计划级缺失/多余/错动作/错版本、状态推导、`verify` 契约问题、CLI 端到端与演示指标。

已知限制：动作识别依赖规则词表与句法线索，对完全不含动作线索的长请求会保守选择澄清或标记 `review`；证据锚点按数字、否定与同语种短语比对，跨语种改写只能给出 `W_EVIDENCE_UNVERIFIED` 提示人工复核；隐藏环境的额外字段别名可能需要在 `wb_io.py` 中扩展。
