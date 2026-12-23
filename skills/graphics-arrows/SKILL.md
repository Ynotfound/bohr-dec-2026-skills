---
name: graphics-arrows
description: "校正科研关系图（流程图、框架图、机制示意图）中连错对象、画反方向的箭头，并在横版/竖版重排时给出无遮挡的节点坐标、正交连线与生图提示词。适用于平台给出原图、节点与关系清单、正确箭头方向和目标版面的案例。Use when fixing wrong or reversed arrows in a scientific relation diagram and re-laying out nodes for a landscape or portrait canvas from an image plus a relation list."
---

# Graphics Arrows · 关系图箭头校正与版面重排

把"原图 + 权威关系清单 + 目标版面"变成一份可核对的重绘方案：先逐条比对箭头，列出必须修正的连线；再按目标横/竖版做分层布局、避让走线，输出生图提示词、文本参考图（SVG）和可直接写入 `/app/output/result.json` 的结果。关系清单是唯一权威，原图只提供"现状"，不得用原图覆盖清单，也不得发明新的科学关系。

## 1. 适用场景与边界

适合：节点、连线、箭头方向与含义已由输入直接给出的关系图改图；错误类型包括箭头画反、连错对象、漏画/多画箭头、双向漏一端、把无向线画成箭头、漏画关系；版面变化包括横版改竖版、竖版改横版或指定画布尺寸。

不处理：从图里推断新的机制或科学结论；没有关系清单时凭图猜关系；重绘真实实验照片、热图等位图内容。排版空间不足时不得靠删节点、删标签、删关系解决，只能换层、绕线、扩画布或等比缩放。

## 2. 读材料（先读再动手）

1. 读 `/input/task.md` 与 `/input/case.json`，并完整保留 `output_contract` 要求的全部字段和原始 `case_id`。在 `/app/work` 工作，交付写入 `/app/output`。
2. 用 `inspect` 打开输入，确认节点清单、按方向给出的关系清单、原图可读出的连线（若有）、目标版面（横版/竖版、宽高）与允许修改范围。字段名不标准时，脚本会按[字段映射](references/contract.md)兼容中英文常见键；仍缺字段时在 `/app/work` 写一份规范 `case.json` 再继续，不要静默丢弃信息。
3. 原图只用来转录"现状"：实际打开图片，逐条记下 `from`、`to`、箭头在终点/起点/两端/无，以及标注文字，写成 `observed_edges`。看不清的明确列入 `uncertainties`，不要照抄关系清单冒充现状。若输入已直接给出原图连线清单，则直接使用并在结果中说明来源。

规则细节与错误码见 [核对与排版规则](references/rules.md)，输入输出与退出码见 [契约与字段](references/contract.md)。

## 3. 映射到工具

脚本位于本目录 `scripts/`，只用 Python 3.10+ 标准库，离线、确定性、不读时钟不联网：

- `scripts/arrowlib.py`：宽容解析输入字段、归一化方向词、`audit` 比对、`verify_layout` 复核、SVG 渲染、生图提示词与 `result.json` 组装。
- `scripts/routing.py`：分层布局与正交走线（长边插虚拟路点、层间走廊走线、同层/回指边走外侧专用通道、必要时扩画布或等比缩放到目标尺寸）。
- `scripts/relgraph.py`：命令行 `inspect / audit / plan / verify / demo`。

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/relgraph.py" inspect /input/case.json
python3 -B "$S/scripts/relgraph.py" audit /input/case.json --observed /app/work/observed.json
python3 -B "$S/scripts/relgraph.py" plan /input/case.json /app/work/plan --observed /app/work/observed.json --result /app/output/result.json
python3 -B "$S/scripts/relgraph.py" verify /app/work/plan/layout.json /input/case.json
```

普通环境把 `S` 指向本目录；`--observed` 仅在原图连线单独存放时需要，输入内已含观测连线时省略。

## 4. 工作流

1. **核对方向语义**：关系清单每条关系先归一化为 `forward`（源→目标，箭头在目标端）、`both`（双向）、`none`（无箭头）；写了 `reverse` 的关系自动交换端点。中英文方向词（`正向/反向/双向/无`、`->`、`<-`、`<->`、`bidirectional` 等）均按 [规则表](references/rules.md)识别。
2. **审计箭头**：`audit` 逐条比对原图观测与清单，输出错误码和可直接执行的修复动作：`reversed_arrow`（翻转方向）、`wrong_target`（改接候选关系或人工核对）、`missing_relation`（补画）、`missing_arrowhead`（补箭头/补双向）、`extra_arrowhead` / `unexpected_arrowhead`（去掉多余箭头）、`self_loop`、`unreadable_edge`。每条 finding 都要进入修改说明。
3. **生成版面与物料**：`plan` 依次完成审计、分层布局、走线与渲染，写出 `layout.json`、`diagram.svg`、`prompt.txt`、`report.txt`、`result.json`。版面沿目标阅读轴分层（竖版从上到下、横版从左到右），长边在中间层加虚拟路点，回指或同层连线走外侧通道，节点框间距与画布边界由 `verify` 检查。
4. **必须复核通过**：`verify` 输出 `PASS`（退出码 0）才算完成；若退出码 3，按 `issues` 定位。先写一份如实的结果到 `/app/output/result.json`，再逐步完善。
5. **调用生图模型重绘**：把 `prompt.txt` 全文作为指令，附原图与 `diagram.svg`（作为版面与箭头位置的参考图），要求模型按清单逐条绘制，不新增/删除/改写节点和关系。若环境只能文本输出，交付 `diagram.svg` 或 HTML 版关系图作为实际图稿，并在结果中如实说明。
6. **目视复核**：对照 `corrected_relations` 逐条检查每个箭头的起点、终点、箭头端（单/双/无）与标注；核对节点数、标签文字、目标横竖版、无遮挡和无杂乱交叉。发现图稿与清单不符时，修正提示词后重生成或直接补注说明，不得谎称已通过。
7. **落盘结果**：`plan --result /app/output/result.json` 已写出含 `case_id`、修复清单、连线表、版面、可读性指标、产物路径与不确定性的结果；再按输入 `output_contract` 补齐案例特有字段（`contract_missing_fields` 会列出缺项），并确认图片/说明文件路径真实存在。

## 5. 硬约束与异常处置

- 节点、标签与关系必须完整保留；不得擅自删除或合并。
- 清单与观测冲突时以清单为准；清单自身引用不存在的节点时停止并报错（退出码 2），不要猜测对象。
- 未提供原图观测时，审计只重述清单并在 `uncertainties` 说明，提示人工确认。
- 内容超出给定画布时优先扩画布；若输入固定了宽高，则整体等比缩放并在结果中记录比例。
- 生图模型不可用、超时或图像无法读取时：交付 SVG/prompt/result.json 并把状态如实标为部分完成与原因，不伪造图片。

## 6. 合成示例（虚构）

随附样例为自造虚构通路，不是官方案例：

```sh
python3 -B "$S/scripts/relgraph.py" demo /tmp/arrows-demo
```

样例含 7 个节点、9 条关系、8 条原图连线，审计出 4 处错误（反向 1、双向缺箭头 1、连错对象 1、漏线 1），竖版 900x1600 重排后复核通过：朴素单列布局有 4 条连线穿过节点框，分层走线为 0，节点最小间距由 24 px 提升到 36 px。
