# Graphics Arrows · 科研关系图的箭头校正与版面重排

[作品目录](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-arrows) · [SKILL.md](SKILL.md) · [核对与排版规则](references/rules.md) · [契约与字段](references/contract.md)

## 好任务

论文里的流程图、框架图和机制示意图常要改图：箭头连错对象或画反方向，横版改竖版后节点、连线和文字互相挤压。平台给出原图、节点与关系清单、正确的箭头方向与含义、目标版面和允许修改范围，要求交付实际修改后的图稿、修改说明与符合契约的 `result.json`。

本 Skill 面对其中"按权威关系清单校正箭头并重排版面"这一具体环节：输入为图片、节点/关系清单（关系可带 `forward/reverse/both/none` 或中文方向词）、从原图读出的连线清单与目标横竖版/画布尺寸；输出为逐条修复清单、修正后的连线表、无遮挡的分层版面坐标与正交走线、给生图模型的中文重绘提示词、可查看的 SVG 文本参考图，以及含 `case_id` 的 `result.json`。

明确不处理：推断新的机制或科学结论；没有关系清单时凭图猜关系；重绘照片、热图等位图内容。关系清单与图稿冲突时以清单为准；空间不足时不靠删节点、标签或关系解决。

这个任务值得做，是因为改图错误集中在少数可判定类型（画反、连错、漏画、多画箭头、双向漏一端、漏线），而排版遮挡又是横竖转换时的高频失败点；把核对与布局写成可复算脚本，能让人工和生图模型都逐条对照，而不是凭感觉重画。

## 好作品

**分工。** 入口 `SKILL.md` 规定先读 `/input/case.json`、`task.md` 和 `output_contract`，按"读材料 → 下载/转录原图连线 → 审计 → 布局 → 复核 → 生图 → 目视复核 → 写 `/app/output/result.json`"执行。`references/rules.md` 列出方向语义、别名匹配、错误码与修复动作、边界与走线规则；`references/contract.md` 给出宽容字段映射、产物说明、`result.json` 字段和退出码。`scripts/arrowlib.py` 负责解析、方向归一化、审计、复核指标、SVG、提示词与结果组装；`scripts/routing.py` 负责分层布局与走线；`scripts/relgraph.py` 提供 `inspect / audit / plan / verify / demo` 五个子命令。全部 Python 3.10+ 标准库、离线、确定性。

**主要步骤与判断规则。** 关系先归一化为 `forward/both/none`（写 `reverse` 自动交换端点）。审计把原图连线的对象对与清单配对后判定：对象对正确但语义方向相反 → `reversed_arrow`；对象对不在清单 → `wrong_target`（能由 `ref` 或唯一共享端点关系对齐时给候选与 `rewire_endpoint`）；清单关系未被匹配 → `missing_relation`；单向无箭头/双向缺一端 → `missing_arrowhead`；单向画成双向、无向画了箭头 → `extra_arrowhead` / `unexpected_arrowhead`。重绘目标永远等于清单本身，原图只用于定位修改。版面沿目标阅读轴分层（竖版从上到下、横版从左到右），最长路径分层加 3 轮重心排序；跨层长边在中间层插虚拟路点；相邻层连线走层间自由走廊，回指和同层连线走外侧预留通道，因此连线不穿过任何节点框；超出画布先扩容，给定宽高则整体等比缩放。`verify` 复核节点集合/标签、关系集合/方向/标注、目标方向与宽高、重叠、越界、穿框、箭头标记等全部通过才退出 0。

**调用与复用。** 新案例直接运行 `plan`（需要时加 `--observed` 与 `--result /app/output/result.json`），输入字段名不标准时脚本按候选键兼容；仍不匹配时在 `/app/work` 写一份规范 `case.json`。图片像素无法读取，原图连线由执行 Agent 目视转录为 `observed_edges`（看不清的列入 `uncertainties`），或使用输入已给的观测清单。随附 `assets/` 是标注"虚构"的自造样例。

## 好效果

以下数字全部来自本机实际运行自造样例（**自造样例，不代表官方评分**；未使用官方案例或预写答案）：

1. 审计：虚构通路样例 7 节点、9 条关系、8 条原图连线，脚本报出 4 处错误（反向 1、双向缺箭头 1、连错对象 1、漏线 1），与样例预设的 4 处标注一致（4 / 4），`arrow_fixes` 逐条给出修复动作。
2. 排版对照（同一输入，朴素做法 = 按输入顺序单列/单行、24 px 间距、框心直连；本方法 = 分层 + 走廊走线 + 外侧通道）：

| 样例 | 指标 | 朴素做法 | 本方法 |
| --- | --- | ---: | ---: |
| 虚构通路，竖版 900x1600 | 连线穿过节点框条数 | 4 | 0 |
| 虚构通路，竖版 900x1600 | 节点最小间距 px | 24.0 | 36.0 |
| 虚构通路，横版 1600x900 | 连线穿过节点框条数 | 4 | 0 |
| 虚构通路，横版 1600x900 | 节点最小间距 px | 24.0 | 36.0 |
| 10 节点链 + 3 条长边/回指，竖版 | 连线穿过节点框条数 | 3 | 0 |
| 10 节点链 + 3 条长边/回指，竖版 | 节点最小间距 px | 24.0 | 106.6 |

三组布局的节点重叠、越界、连线交叉均为 0，复核 `PASS`。

3. 回归测试：`python -B -m unittest discover -s tests -p test_graphics_arrows_skill.py -v` 共 24 项全部通过，覆盖解析兼容、方向归一化、6 类错误码、循环与孤立节点、长边虚拟路点、小画布扩容、固定尺寸等比缩放、SVG 转义与确定性、提示词内容、契约缺项、篡改检出、CLI 往返与错误退出码、`demo`。同一输入两次 `plan` 生成的 `layout.json`、`diagram.svg`、`prompt.txt` 逐字节一致。

复现命令：

```sh
python3 -B scripts/relgraph.py demo /tmp/arrows-demo
python3 -B scripts/relgraph.py inspect /input/case.json
python3 -B scripts/relgraph.py plan /input/case.json /app/work/plan --observed /app/work/observed.json --result /app/output/result.json
python3 -B scripts/relgraph.py verify /app/work/plan/layout.json /input/case.json
```

**仍会失败或有限制的情况**：原图连线依赖执行 Agent 目视转录，像素内容本身不参与计算；布局不追求最小交叉数，极稠密的双向多对多关系可能仍有交叉并在指标中如实报告；字体宽度按字符估算，不等同于真实排版引擎；本包不调用生图模型，生成了 `prompt.txt` 与 `diagram.svg` 供模型/人工重绘，最终图稿质量仍取决于生图步骤与目视复核；输入 `output_contract` 若有本工具未自动生成的字段，会在 `contract_missing_fields` 中列出，需要按案例契约补齐。以上验证只反映自造样例，没有据此推断在平台隐藏案例上的得分。
