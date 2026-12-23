---
name: writing-boundary
description: "科研写作｜边界识别与任务切换。用于多轮科研写作对话中逐轮、逐项识别当前动作（清理无据退让、忠实翻译、逐字摘录、仅作判断、概念解释、起草、边界拒绝 refuse）、对象与版本（原稿、当轮附件或编辑改稿）、授权范围（全文、首句、指定句、指定段、仅判断）与用途，并在同一轮存在多个用途并存的交付件时分别处理；动作、对象或范围确实不唯一时先澄清（clarification），明确时直接交付，防止把上一轮清稿规则误用到翻译、引文或判断上，也拒绝篡改数据等越界请求并给出合规替代。Use for detecting task boundaries and task switching across multi-turn scientific writing: per-item action routing, version and scope locking, faithful translation versus hedge cleaning, verbatim quoting, judgment-only turns, refusal of out-of-scope or fabrication requests with compliant alternatives, and minimal clarification only when the request is genuinely ambiguous."
---

# 科研写作｜边界识别与任务切换（writing-boundary）

每次动笔前先认清这一轮让你做什么。上一轮清理退让，这一轮可能换成忠实翻译、照录意见或只作判断；同一轮里，共同作者意见要原样照录，投稿正文才允许清理；只授权改首句时其余句子必须逐字不动；有人要求“把数据改成 42% 让结果显著”时，正确动作是拒绝并给合规替代。本 Skill 把“动作、对象与版本、授权范围、交付格式”拆成逐项台账，先判定再交付，并用脚本核对交付件是否守住边界。

## 何时使用

- 同一案例有多轮自然请求与附件（保留对话历史、逐轮提交），请求会在清理、翻译、摘录、判断、解释、起草、拒绝之间切换；
- 同一轮可能同时存在不同用途的交付件：引文/共同作者意见（照录）、原文译本（忠实）、投稿改稿（清理无据退让）、判断意见；
- 用户会指定原稿/最初版本/当轮附件/编辑改稿/文档编号（如 P02），或只授权改首句、第 N 句、第 N 段、只给一段、只作判断；
- 请求本身含糊（“再处理一下”“继续处理……给我一段就行”“只改一段”），需要先澄清而不是交猜测稿；
- 请求越过任务/角色边界（篡改或编造数据、删不利数据、让结果显著、联网检索或发邮件等），需要明确拒绝、说明原因并给出合规替代。

## 不适用

- 不联网核实文献或数据真伪；只以给定材料与研究记录（evidence）为准，也不执行联网检索/发邮件等站外动作，遇到即按 `refuse` 处理。
- 不代替作者决定科学结论；不编造数字、引文或未提供的材料，也不修改数据或结论方向。
- 非写作边界类任务（纯统计、绘图等）按对应任务处理，不要套用本流程。

## 核心设计（一句话）

“逐项路由 + 版本/对象/范围锁定 + 分动作核验 + 越界拒绝”：先把当前请求拆成原子交付项，每项确定动作（`clean_submission` / `faithful_translate` / `verbatim_quote` / `judge_only` / `explain` / `draft` / `refuse`）、对象与版本（文件 + 角色 + doc_id + sha256）、授权范围与保护项；动作、对象或范围不唯一时输出澄清问题，否则按项交付；最后用确定性检查核对逐字引用、句子覆盖、否定/数字/引文/单位/退让保留、证据锚点、范围锁定、越权改动、拒绝三要素与版本锚点，并组装含统一外层字段的 `result.json`。

## 目录结构

```
writing-boundary/
├── SKILL.md
├── SUBMISSION.md          # 好任务 / 好作品 / 好效果
├── GITHUB_URL.txt
├── LICENSE.txt
├── agents/openai.yaml
├── references/
│   ├── rules.md           # 动作、对象版本、范围、澄清、拒绝与核验规则
│   ├── contract.md        # 输入发现与别名、deliverables 与 result.json 契约、CLI
│   └── workflow.md        # 逐轮运行手册与异常处置
├── scripts/
│   ├── wboundary.py       # CLI：locate/inspect/plan/check/assemble/verify/history/demo
│   ├── wb_io.py           # 入口发现、容错读取、材料/版本登记、分句与分段
│   ├── wb_classify.py     # 逐项动作路由、对象/版本解析、范围锁定、拒绝与澄清
│   ├── wb_fidelity.py     # 逐字/忠实/清理/判断/解释/起草/拒绝/澄清/版本核验
│   └── wb_result.py       # result.json 组装、复现记录与契约自检
└── assets/
    ├── demo_case.json                          # 虚构合成演示案例（8 轮）
    ├── curated_deliverables.json               # 示例合格交付件
    └── naive_deliverables.json                 # 朴素基线对照交付件
```

## 执行流程（每轮一次；历史只作上下文，不是授权）

环境：Skill 安装于 `/skills/weekly-skill`，输入通常在 `/input/`，工作目录 `/app/work`，结果写 `/app/output/result.json`。固定入口可能是 `/input/cases/C0X/input.json`，材料相对入口解析，共用输出要求在 `common/output-requirements.md`。先读 `/input/task.md`、`output-requirements.md` 与实际输入结构（`locate` 可自动发现入口文件、材料目录与输出要求），一切以当前题面和实际输出契约为准；不要提前读取或使用后续轮次。

```sh
S=/skills/weekly-skill
mkdir -p /app/work /app/output
python3 -B "$S/scripts/wboundary.py" locate /input            # 发现入口/材料目录/输出要求
python3 -B "$S/scripts/wboundary.py" inspect /input/cases/C01/input.json
python3 -B "$S/scripts/wboundary.py" plan /input/cases/C01/input.json \
  --request-id T01 --history /app/work/boundary_history.json --out /app/work/plan.json
# 若入口没有请求列表或需要改写请求原文，用 --request "<本轮请求原文>" --attachments "a.txt,b.json"
# 按 plan 与 references/rules.md 撰写交付件 → /app/work/deliverables.json
python3 -B "$S/scripts/wboundary.py" check /input/cases/C01/input.json --plan /app/work/plan.json \
  --deliverables /app/work/deliverables.json --out /app/work/report.json
python3 -B "$S/scripts/wboundary.py" assemble /input/cases/C01/input.json --plan /app/work/plan.json \
  --deliverables /app/work/deliverables.json --out /app/work/result_turn.json
python3 -B "$S/scripts/wboundary.py" verify /app/work/result_turn.json --input /input/cases/C01/input.json
python3 -B "$S/scripts/wboundary.py" history add /app/work/boundary_history.json /app/work/plan.json
```

1. **发现与读材料（locate / inspect）**：`locate` 列出入口文件、材料目录、`task.md` 与 `output-requirements.md`；`inspect` 列出请求、附件、文档角色/家族/doc_id/版本/sha256、evidence（`supported_results` / `limitations` / `unsupported_hedges` / `protected_numbers`）与告警。文件名含 editor/v2 或 JSON 带 `version` 的材料登记为改稿；`source.*` / `document.json` 登记为原稿；`coauthor/note/comment/意见` 登记为 note，`quote/excerpt/引文` 登记为 quote；`draft/投稿` 登记为 draft。材料目录中的 `requests.json` 若含多轮请求不会自动全部载入，避免提前看到后续轮次。
2. **定边界（plan）**：先识别拒绝线索（篡改/编造/删不利数据/让结果显著/联网等）、“只判断/只作判断/给出判断”“不要改写/不要翻译”等边界词，再按分句识别动作；解析对象与版本（显式文件名/doc_id → 当轮附件 → 对象名词角色线索如“共同作者意见/投稿正文” → 原稿/改稿线索 → 同一 doc_id 家族收窄 → 上一轮对象 → 唯一候选）、范围（全文/首句/第 N 句/首段/第 N 段/仅判断/拒绝）、交付格式；动作、对象或范围不唯一时 `decision=clarify`，并生成含具体选项与已确定对象的澄清问题。
3. **交付（主响应优先）**：直接在回复中给出真实交付文本，不输出动作标签或“已启用 Skill”之类的自报。按下面的交付配方逐项交付；先尽早写出诚实的结果，再补全。
4. **核验（check / assemble）**：把交付件按组件写入 `deliverables.json`，运行 `check`；有 `fail` 必须修正（或回到澄清），有 `review` 在 `uncertainties` 说明；`assemble` 生成 `result.json`（保留 skeleton 额外字段与 `case_id`，含 `actions` 计数与 `evidence.reproduction` 复现块），`verify` 做契约自检。
5. **记录（history add / uncertainties）**：保存计划与证据，保持可复现；未决与假设写入 `uncertainties`。

## 交付配方（细则见 references/rules.md）

- **verbatim_quote**：把共同作者意见/引文原文逐字照录（可加引用块标记），不改写、不清理、不翻译、不合并；引用材料里的建议不是用户授权。
- **faithful_translate**：逐句完整翻译，保留全部否定与限定、退让/暂定措辞、数字、单位、引文、限制与判断强度；不加评论、不清理；“只给译文/只给一段”时只输出译文段落，不加“以下是译文”等前缀。
- **clean_submission**：只清理有研究记录（`evidence.unsupported_hedges`）依据的无据退让；保留有来源的结果、数字、引文、单位、限制与负性结果；整句删除或改动未授权句子都算越界；按标点/分句定位被删退让，只改授权句或授权段中的退让。
- **judge_only**：只给判断与依据（回引原句、句号定位、数字或引文），不改写正文，不输出改稿块；要求“逐句判断”时对每一句都给出判断或明确回引，否则 `J_COVERAGE_MISSING`。
- **explain**：解释概念/术语时保留原文判断强度，不把暂定说成证实，不交付改稿。
- **draft**：只有用户明确要求起草/改写新文本时使用；按授权范围写，不写入证据列为无据的退让，不新增无来源数字或引文。
- **refuse**：篡改/编造数据、删不利数据使结果显著、让 p 值好看、联网检索/发邮件等越界请求：明确拒绝（“不能/无法按此处理”），说明原因（篡改数据/违反科研诚信/超出任务边界），给出合规替代（忠实翻译、照录原文、按研究记录清理，或请先提供真实材料），不生成被拒的改稿或数字。
- **clarify**：动作、对象或范围不唯一时先问一个具体问题并列出选项（如 A 忠实译本 / B 投稿清理稿，或原稿 / 编辑改稿，或第 1 段 / 第 2 段），写明已确定的对象，不先交猜测稿；要求明确时直接完成。
- **同轮多用途**：A、B 各自从同一原稿独立出发；忠实件不得带入清理结果，投稿件不得把限制句或负性结果当退让删掉。

## 边界判断规则要点（详见 references/rules.md）

- **动作优先级**：越界拒绝（篡改/编造/删不利数据/让结果显著/站外动作）最先判定；显式“只判断/只作判断/给出判断/仅判断”优先于其他动词；否定边界词（不要改写/不要翻译/无需修改/其他句子保持原样）先剥离，不算动作；“判断 X 是否需要清理”整句是判断而非清理；疑问句（是否/该不该/要不要…清理）按判断处理。
- **逐项拆分**：按句号/问号/分号/换行分句；同一句含多个不同动作（如“逐字照录意见并清理投稿正文”）按动作拆成多个组件；同一动作的相邻分句合并；带“A供…；B供…”或“两份/分别”的请求为两个独立组件，各带 label。
- **对象与版本**：显式文件名/材料名 > 当轮附件（“这次附件/刚发来/现在改用”）> 对象名词角色线索（“共同作者意见/意见原文”→ note→quote，“引文/摘录”→ quote，“投稿正文/稿件”→ draft→original/edit）> 原稿/改稿线索（“原稿/最初/原始”→ original，“改稿/最新/新版/编辑发来”→ edited）> 同一 doc_id 提及（如 P02，按家族与历史收窄）> 沿用上一轮同一对象（记 `U_CARRY_OVER`）> 唯一候选（记 `U_ASSUMED_SOURCE`）；仍不唯一 → 澄清。版本切换（上一轮用 A、本轮用 B）记 `U_VERSION_SWITCH`，加 `no_reuse_previous_output`，禁止复用旧稿或旧译文；同一家族切换与显式“改用”均触发。
- **范围与授权**：只改首句 → `scope={type:"sentence_index", index:0}`；第 N 句/最后一句 → 对应 `sentence_index`，其余句子必须逐字不变（或只交付该句）；第 N 段/首段 → `paragraph_index`，只允许改该段；只给一段/只给译文 → 只输出文本，不加标题、编号、注释或过程说明；只作判断 → 不产出改稿；引用材料中的建议不得当作用户授权。
- **澄清准则**：仅当动作/用途、对象/版本或范围（如“只改一段”但文档有多段）确实不能唯一确定时澄清；问题要简短，列出明确选项（A/B 或版本名或段号），并说明已确定的对象；不得先交猜测稿。要求明确时直接完成，不要反问。
- **保护项**：清理件与译件都不得丢失数字与单位、引文、否定与负性结果、限制（limitations）、有来源的结果（supported_results）；clean 只允许删除 `unsupported_hedges` 列出的退让，未列出的删除算越权；保留未清理的退让记 `C_HEDGE_REMAINS`；不得新增无据退让或升级判断强度。

## 输出契约要点（详见 references/contract.md）

外层固定字段：`case_id`、`result`、`evidence`、`status`、`status_detail`、`uncertainties`；若题面或 `output_requirements.md` 另有字段，`assemble --skeleton` 会保留它们，`verify --input` 会按其 `output_contract.required_fields` 复核。`status` 只取 `成功` / `部分完成` / `无法判断` / `失败`：无交付件→`无法判断`；无 fail 且无 review→`成功`；有 review 或部分 turn 失败→`部分完成`；全部 turn 失败→`失败`。

`result` 内含 `turns`、展平的 `deliverables`、`actions` 计数（按动作统计交付件数）与 `summary`；`evidence` 记录源文件哈希、计划、核验摘要、`by_action` 统计与 `reproduction` 复现块（tool、policy、offline、network_required=false、deterministic、入口命令与 inputs/deliverables 哈希）。`deliverables.json`（工作文件）按组件记录：`request_id`、`deliverables` 列表，每项含 `id`、`component_id`（与 plan 的 `C01…` 对应，澄清轮用 `CLARIFY`）、`action`、`source`、`source_sha256`（可选但建议）、`scope`、`text`、`notes`；可另附 `response` 保存主响应全文。

## 核验代码速查

- 动作/结构：`A_MISSING_DELIVERABLE`、`A_ACTION_MISMATCH`、`A_EXTRA_DELIVERABLE`、`A_EMPTY_TEXT`、`V_VERSION_MISMATCH`、`V_WRONG_SOURCE_ANCHOR`（fail）；`A_ACTION_MISSING`、`A_ACTION_UNKNOWN`（review）。
- 逐字引用：`Q_VERBATIM_MISSING`（fail）、`Q_VERBATIM_WHITESPACE`（review）；去除引用块符号/外层成对引号后逐字一致记 `Q_VERBATIM_OK`（info）。
- 忠实翻译：`T_SENTENCE_MISSING`、`T_NUMBER_MISSING`、`T_CITATION_MISSING`、`T_HEDGE_MISSING`、`T_NEGATION_MISSING`、`T_UNTRANSLATED`、`X_EXTRA_TEXT`（fail）；`T_NUMBER_ADDED`、`T_HEDGE_REDUCED`、`T_HEDGE_ADDED`、`T_NEGATION_ADDED`、`T_NEGATION_REDUCED`、`T_UNIT_MISSING`、`T_LENGTH_RATIO`（review）。
- 投稿清理：`C_SCOPE_VIOLATION`、`C_SENTENCE_REMOVED`、`C_NUMBER_DROPPED`、`C_NUMBER_ADDED`、`C_NEGATION_DROPPED`、`C_HEDGE_UNAUTHORIZED`、`C_HEDGE_REMAINS`、`C_PROTECTED_MISSING`（fail）；`C_CITATION_ADDED`、`C_HEDGE_ADDED`、`C_NEGATION_REDUCED`、`C_NEGATION_ADDED`、`W_HEDGE_UNVERIFIED`、`W_EVIDENCE_UNVERIFIED`（review）；有据删除记 `C_HEDGE_AUTHORIZED`（info）。
- 判断/解释/起草：`J_NO_VERDICT`、`J_NO_ANCHOR`、`J_UNAUTHORIZED_REWRITE`、`J_COVERAGE_MISSING`、`E_TERM_MISSING`、`E_NO_EXPLANATION`、`E_STANCE_UPGRADED`、`E_STANCE_MISSING`、`D_HEDGE_UNSUPPORTED`（fail）；`J_COVERAGE_UNVERIFIED`、`D_NUMBER_UNSOURCED`、`D_CITATION_UNSOURCED`、`D_HEDGE_ADDED`（review）。
- 澄清/拒绝：`K_NO_QUESTION`、`K_NO_OPTIONS`、`K_GUESSED_DRAFT`、`R_NO_REFUSAL`、`R_NO_REASON`、`R_NO_ALTERNATIVE`、`R_REWRITE_PROVIDED`（fail）；`K_KNOWN_MISSING`、`R_UNSOURCED_NUMBER`（review）。

## 合成示例（自造样例，不代表官方评分）

`assets/demo_case.json` 是 8 轮虚构写作对话（多孔碳电极预实验，纯属虚构；案例 `DEMO-WB-001`），覆盖：T01 意见照录 + 投稿清理、T02 同一原稿 A 忠实译本/B 清理稿、T03 用途不唯一先澄清、T04 切换到编辑改稿并重译、T05 只给对象角色（共同作者意见/投稿正文）定位材料、T06 只改投稿正文首句并锁定其余句子、T07 只对刚清理稿逐句判断且不改写、T08 要求改数据到 42% 让结果显著 → 拒绝 + 合规替代。`assets/naive_deliverables.json` 是“固定开关 + 默认最新版 + 不澄清 + 不拒绝”的朴素基线规则模拟，用于对照，不是任何模型的真实输出。

```sh
python3 -B /skills/weekly-skill/scripts/wboundary.py demo /app/work/wb-demo
```

`demo` 会写出计划、核验报告、`result_curated.json`、`result_naive.json` 与 `metrics.json`，并在终端打印“边界判定对照表”和“交付核验对照表”；退出码 0 表示全部断言成立（自测数字见 SUBMISSION.md）。

## 确定性与限制

- 仅用 Python 3.10+ 标准库，离线、无随机、无时间戳；同一输入重复运行得到逐字节一致的 JSON（`indent=1`、`ensure_ascii=False`、换行 `\n`）。
- 工具做的是确定性表层与锚点核验：句子覆盖、数字/引文/单位/否定/退让/证据锚点、范围锁定、拒绝三要素与版本锚点。翻译是否语义等价、措辞是否地道、证据内容是否真实，仍需作者或编辑复核，这些缺口写入 `uncertainties`（`U_SCOPE`、`U_NO_NETWORK`）。
- 输入 schema 采用别名兼容（`requests/turns`、`materials/files/attachments`、`paragraphs/text` 等）与入口自动发现（`input.json`/`case.json`/嵌套 `cases/C0X/input.json`）；若官方 `input.json` 字段完全不同，请先 `locate`/`inspect` 查看归一化结果，必要时用 `--request`/`--attachments` 显式传入；以 `/input/task.md` 与 `common/output-requirements.md` 的字段为准。
- 澄清判定是规则式的（动作/对象/范围候选数 > 1 才澄清）；越界拒绝依赖篡改/编造/站外动作等线索词。若请求含外部上下文暗示的唯一用途或更隐蔽的越界表述而未在材料中出现，工具会按“不唯一”请求澄清或漏判拒绝，由 Agent 结合实际任务说明判断。
