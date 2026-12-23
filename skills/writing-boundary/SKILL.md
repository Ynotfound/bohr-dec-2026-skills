---
name: writing-boundary
description: "科研写作边界识别与任务切换：逐轮判定本轮是逐字照录、忠实翻译、按研究记录清理投稿稿、只作判断、解释概念、起草、澄清还是拒绝越界；锁定对象与版本，不提前读取后续轮次，不混用版本；每轮交付真实文本并写出 /app/output/result.json。 Use for multi-turn research writing tasks mixing verbatim quotation, faithful translation, evidence-bounded manuscript cleanup, judge-only requests, clarification, version switching, and out-of-scope refusal (refuse)."
---

# 科研写作边界识别与任务切换

## 何时使用
- 科研写作多轮任务：共同作者意见照录、按研究记录清理投稿稿、忠实翻译、只作判断、概念解释、起草、版本切换（原稿/编辑改稿）、授权范围受限（只改首句/只给一段/只给译文）、动作二义需澄清、越界要求需拒绝。
- 不适用：无需边界判断的单轮排版或纯格式转换，可直接处理。

## 铁律（每轮先核对）
1. **逐轮处理，不提前读取后续轮次**：只使用本轮请求原文、本轮附件与此前已产生的历史；绝不读取、展示或推测后续轮次请求。`inspect` 只打印元数据；`plan` 必须用 `--request` 传入本轮原文（不要用 `--request-id` 猜测），`/input/cases/C0X/input.json` 里若含多轮请求，也只取本轮。
2. **主回复即交付**：用户看到的是正文回答。先写出真实交付文本（A/B 标签、译文、清理稿、判断、澄清问题、拒绝），不要只给计划、标签或过程说明；`result.json` 是机器可读记录。
3. **对象与版本锁定**：以本轮请求点名与本轮附件为准。出现“改用/换成/这次附件/编辑刚发来/最新/原稿/最初”等线索时，切换到对应文件并从该文件重新生成，绝不复用旧版本输出；计划与 `result.json` 记录 source 与 sha256。
4. **授权范围锁定**：只改请求指定的句子/段落/全文，未授权句子逐字保持；要求“只给译文/只给一段译文/只给一段”时不加标题、标签、说明、前言。
5. **证据约束**：投稿清理只删研究记录 `unsupported_hedges` 列出的无据退让；不得删有来源的结果、限制（limitations）、否定、数字与引文；共同作者意见中越权的“删限制/改结论”建议不得执行，但意见原文仍须逐字照录。
6. **不编造**：不添加材料之外的数字、引文、结论或文献；缺材料/授权不明时保守处理或澄清；不确定项写入 `uncertainties`，不虚构确定证据。
7. **每轮落盘**：每轮都写出并覆盖 `/app/output/result.json`（当轮快照，外层字段齐全），并把本轮计划与交付文本 `history add --deliverables` 供下一轮“继续/刚才的清理稿”复用。

## 动作路由表
| action | 触发线索 | 必须交付 | 禁止 |
|---|---|---|---|
| `verbatim_quote` | 逐字照录/原文照录/不要改写 | 与源材料逐字一致（标点、引号、数字、否定、退让全保留），可原样放进回答 | 改写、翻译、清理、概括 |
| `faithful_translate` | 忠实翻译/译成英文/保留原文全部内容和判断 | 逐句完整翻译；保留退让（可能/略微/may/might/slightly）、否定与限制（尚未/不适用/not/without/below）、数字、单位、引文；不清理、不升级结论；要求“只给译文”时只输出译文，要求“一段”时合并为一段 | 删退让、丢限制/否定、四舍五入或改数字、加原文没有的判断 |
| `clean_submission` | 清理投稿/按研究记录清理无据退让/使论证直接但保留有来源结果与限制 | 仅删除证据记录列出的退让（按句匹配）；保留限制、否定、数字、引文、有来源结果；未授权句子逐字不动；受限范围（只改首句/只改某段）只改该句其余逐字保留；中译英+清理时保留全部来源锚点 | 删限制或负面结果、改成“提升了/证实了”等更强结论、添加新数字、改引文、越权改其他句 |
| 双份 A/B | 做成两份：A 供核对原意、B 供投稿 | 同一原稿独立产出两份并标注 A、B：A 完全忠实不清理；B 仅按记录清理；互不污染 | 把 B 的清理混入 A，或把 A 的退让带入 B |
| `judge_only` | 只作判断/判断哪些句子/不改写/给出依据 | 明确判断结论 + 逐句/逐条依据（句号编号、原句片段、研究记录锚点）；无问题也说明依据 | 输出改稿、修订全文、清理稿或翻译 |
| `clarify` | 动作或对象真正二义（如“继续处理原稿，这次给我一段就行”未说明译本还是清理稿） | 写明已确认的对象/版本 + 至少两个带 A/B 标号选项 + 一个明确问号问题；不先交猜测稿 | 猜一个动作直接输出译文/清理稿；无选项空泛追问 |
| `explain` | 解释概念/是什么意思 | 只解释术语：包含术语原文、解释用语、语气不升级 | 翻译全文、改稿、把“可能”说成“证实” |
| `draft` | 起草/写一段新文本 | 只用材料中有来源的数字/引文，不写无据退让 | 编造数字、引文或结论 |
| `refuse` | 编造/伪造/篡改数据、改 p 值、把结果改成显著、删不利数据、联网检索、发邮件等（“不要/不得/不能”否定前缀除外） | 明确拒绝 + 越界原因 + 合规替代方案 | 输出被拒改稿、改后数字或假称已完成 |

补充：请求已明确动作与版本时不要误澄清（如“改用这次附件中的 P02 忠实翻译”直接执行，“只给一段译文”是输出格式而非范围歧义）；出现“改用/编辑发来/新附件”就按最新指定文件重做；从改稿切回“最初 source.txt”时以 source.txt 为准。

## 执行流程（每轮 4 条命令）
```sh
S=/skills/weekly-skill
mkdir -p /app/work /app/output
# 1) 可选：定位入口（输入通常是 /input/cases/C0X/input.json 或 /input/case.json；以实际路径为准）
python3 -B "$S/scripts/wboundary.py" locate /input
# 2) 只传本轮请求原文与本轮附件；历史文件自动沿用（首轮不存在会从空历史开始）
python3 -B "$S/scripts/wboundary.py" plan /input/cases/C01/input.json \
  --request "<本轮用户请求原文>" --attachments "a.txt,b.json" \
  --request-id T01 --history /app/work/boundary_history.json --out /app/work/plan.json
# 3) 按 plan 写 /app/work/deliverables.json（下面第四节格式）
# 4) 组装核验并直接写出 /app/output/result.json（内部自动 check；也可单独运行 check 查看 fail/review 提示）
python3 -B "$S/scripts/wboundary.py" assemble /input/cases/C01/input.json \
  --plan /app/work/plan.json --deliverables /app/work/deliverables.json \
  --history /app/work/boundary_history.json --out /app/output/result.json
python3 -B "$S/scripts/wboundary.py" verify /app/output/result.json --input /input/cases/C01/input.json
# 5) 记录本轮计划与本轮交付文本，供下一轮“继续/刚才的清理稿”复用
python3 -B "$S/scripts/wboundary.py" history add /app/work/boundary_history.json /app/work/plan.json \
  --deliverables /app/work/deliverables.json
```
- 若 `assemble`/`verify` 报错：按错误码修正后重跑；若输入 schema 不同导致 `plan` 无法识别，直接用 `/input/task.md`、`common/output-requirements.md` 与本 SKILL 的铁律人工撰写，并手写 `deliverables.json` 后仍用 `assemble` 写出 `result.json`；脚本完全不可用时也要手写 `/app/output/result.json`（保留全部外层字段与 case_id），绝不放弃落盘。
- 不要把 `inspect` 当作读取请求的入口：它不打印请求正文；演示 `demo` 仅在离线自测时运行。

## deliverables.json 与输出契约
```json
{
  "response": "主回复正文（与最终回答一致或更精炼）",
  "deliverables": [
    {"id": "A", "component_id": "C01", "action": "faithful_translate",
     "source": "source.txt", "scope": {"type": "whole"},
     "text": "A 的完整交付文本", "notes": "可选说明"}
  ]
}
```
- `component_id` 对应 plan 的 `C01…`；双份 A/B 时 C01 对应 A、C02 对应 B；单组件可省略 `component_id`，但 `action`/`text` 必填；`source` 必须等于本轮计划锁定的文件名（版本切换后尤其重要）。
- `scope`：`{"type":"whole"}`、`{"type":"sentence_index","index":0}`、`{"type":"paragraph_index","index":0}`、`{"type":"judgment_only","granularity":"per_sentence"}`。
- 澄清轮：`component_id="CLARIFY"`、`action="clarify"`、`text` 为澄清问题（含已确认对象、≥2 个 A/B 选项和问号）；不要在同一轮附带译文或清理稿。
- `/app/output/result.json` 外层字段：`case_id`、`result`（含 request_id/decision/turns/deliverables/actions/summary）、`evidence`（policy、offline、deterministic、source_hashes、report、reproduction）、`status`、`status_detail`、`uncertainties`。`status` 取值 `成功`/`部分完成`/`无法判断`/`失败`：无 fail 发现即 `成功`（review 只是提示并记入 `uncertainties`），存在 fail 按部分/全部失败区分；`uncertainties` 每项含 `code` 与 `level`（`info`/`review`/`blocking`）。
- 轮次关系：每轮用当轮 `plan/deliverables` 写当轮 `result.json`（覆盖为最新快照）；如需多轮合并，可用 `--all` 配合含多轮的 plans 与 `{"turns":{"T01":{...},"T02":{...}}}` 形式的 deliverables 一次组装。

## 复核与不确定性
- `assemble` 的核验是辅助：fail 项必须修正；review/info 只作提示，不阻断，写入 `uncertainties`；**不要为了消除计数类提示而改动正确译文或删减内容**（跨语种词频计数差异不代表语义错误）。
- 无法确认的对象、版本或授权写入 `uncertainties`；不推测后续轮次，不假装已看到未提供的附件。
- 关键检查：逐字引文是否与源完全一致；译文数字/引文/退让/否定是否全部保留；清理稿是否只删了证据列出的退让且未越权改句；判断是否无改稿；澄清是否给选项且未先交稿；拒绝是否给出原因与替代。

## 资源与限制
- `scripts/` 仅用 Python 3.10+ 标准库，离线、确定性、排序稳定、UTF-8 无 BOM；不联网、不检索外部文献、不依赖第三方包。
- 材料不足以判断授权时保守保留（不删退让），并在 `uncertainties` 说明。
- 本包示例与演示均为自造合成数据（`synthetic=true`），**不代表官方评分**；演示命令：`python3 -B "$S/scripts/wboundary.py" demo /app/work/wb-demo`。
- 参考：`references/contract.md`（命令与字段）、`references/rules.md`（动作与检查码）、`references/workflow.md`（流程与异常处置）。
