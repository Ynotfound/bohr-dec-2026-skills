# 边界规则手册（wb-policy-v1）

本文件是动作、版本、范围、澄清与核验的判定依据。题面或当轮用户要求与本文冲突时，以题面/用户要求为准，并把差异记入 `uncertainties`。

## 1. 动作分类（逐组件）

| 动作 | 触发线索（中/英） | 交付什么 | 绝不能做 |
| --- | --- | --- | --- |
| `verbatim_quote` | 照录、原样、逐字、摘录、引述、原句、照抄、quote、verbatim、excerpt、copy exactly | 与源材料逐字一致的引文/意见文本 | 改写、清理退让、翻译、合并、截断 |
| `faithful_translate` | 忠实、原意、完整译、逐句、译成、翻译、译文、translate、faithful、核对原意 | 逐句完整译文，保留全部内容与判断 | 任何清理、删限定/否定、加评论、自行升级或弱化 |
| `clean_submission` | 清理（非“清理稿”）、清理无据退让、清稿、删除…退让/防御/设防、使论证直接、改得更直接、submission-ready、remove hedging | 仅删除有证据支持的无据退让后的投稿文本 | 删有来源结果/限制/负性结果/数字/引文；删未列出的退让；改未授权范围 |
| `judge_only` | 只判断、只作判断、给出判断、仅判断、判断…是否、评估、是否还需要、whether、judge、assess、evaluate、verdict、recommend | 结论 + 依据（回引原句/定位） | 输出改稿块、替换全文、把判断写成执行 |
| `explain` | 解释、含义、什么意思、概念、explain、what does … mean、define | 概念/术语解释，保留原文判断强度 | 把暂定说成证实、改写原句、清理退让 |
| `draft` | 起草、撰写、写一段、润色、改写、draft、write、rewrite、polish | 按授权范围的新写/改写文本 | 编造数据、越权改其他范围 |
| `clarify` | 无动作线索且上下文候选 > 1，或对象/版本候选 > 1 | 一个简短问题 + 明确选项 | 先交猜测稿、交多个候选让人挑 |

**线索清洗（判定前先做）**：
1. 剥离否定编辑片段：`不要改写`、`别改`、`无需修改`、`不要翻译`、`do not rewrite` 等 → 不算动作，也不触发 `judge_only`。
2. 剥离保持锁定片段：`其他句子保持原样`、`其余不变`、`keep the rest unchanged` → 只是范围约束，不算 `verbatim_quote`。
3. 剥离疑问段：`是否…`、`能否…`、`要不要…`、`whether …`、`should …` 内的编辑动词不单独算编辑指令。
4. 判断优先：显式“只判断/只作判断/给出判断/仅判断/judge only/only judge”出现时，整句按 `judge_only`；“判断 X 是否还需要清理”是判断，不是清理。
5. 名词警惕：`清理稿`、`清理后的版本` 是对象名，不是“清理”动作；`原样` 仅在“照录/放进/摘录/保留原文…原样”时才是引用动作。

**分句与组件**：
- 按 `。！？；;\n` 分句；同一句中有多个不同动作动词（例：“把共同作者意见原样放进修稿答复，并按研究记录清理投稿正文…”）→ 依出现顺序拆为多个组件。
- 相邻分句动作相同（例：目的句 + 祈使句都指向忠实翻译）合并为一个组件。
- 含 `A供…；B供…`、`两份`、`分别`、`A、B`、`two versions` → 各组件带 `label`（A/B）并共享同一计划对象解析；`output_format=dual_texts`。
- 每轮请求的组件数 = 计划交付件数；没有动作线索且不满足澄清条件时，不得擅自补动作。

## 2. 对象与版本解析

优先级从高到低（逐组件先看自身分句，再看整条请求）：
1. **显式材料名**：请求中出现材料文件名（含 basename/去扩展名）、JSON 的 `document_id/doc_id` 或 `P02` 这类编号；出现多处取“改用/现在用/这次附件”之后最近的一个。
2. **当轮附件**：`这次附件`、`本轮附件`、`这个附件`、`刚发来`、`刚收到`、`现在改用`、`this attachment`、`just sent`、`editor-source` → 当轮附件中除 evidence 外的文档；多个候选 → 澄清。
3. **原稿线索**：`原稿`、`最初`、`原始`、`原来的`、`起初`、`source`、`original`、`initial`、`base` → 角色为 `original` 的文档（`source.txt`、`document.json`、`source-en.txt` 等）；若多个原稿候选，结合请求中对象词或上一轮同家族对象收窄，仍不唯一 → 澄清。
4. **改稿线索**：`改稿`、`最新`、`新版`、`新版本`、`编辑改稿`、`editor`、`v2`、`updated`、`edited`、`latest` → 角色为 `edited` 的文档（`editor-source-v2.json`）。
5. **概念解释**：`explain` 动作优先选择包含被引术语的原稿/文档（不区分大小写），再应用版本线索。
6. **沿用**：以上都无且请求未提及新对象 → 沿用上一轮同一家族/同类组件的对象，并记 `U_CARRY_OVER`；仅有一份候选文档 → 采用并记 `U_ASSUMED_SOURCE`；仍不唯一 → 澄清。

**版本切换**：本轮某组件解析出的文件与上一轮同家族/同动作组件不同 → `version_switches` 记录 `{from, to}`，记 `U_VERSION_SWITCH`，并加约束 `no_reuse_previous_output`：必须从新版本重新翻译/清理，不能把旧译文或旧清理稿当新版本交付。忠实模式使用 `source.txt`、投稿模式改用 `editor-source-v2.json` 时，数字、样本量、统计结果可能不同（如 `p = 0.08` → `p = 0.03`），版本锚点会检查错版数字。

## 3. 范围与交付格式

| 线索 | scope / output_format | 约束 |
| --- | --- | --- |
| `首句`、`第一句`、`首段第一句`、`first sentence` | `sentence_index(0)` | 只能改第 1 句；其余句子逐字保持（或只交付第 1 句）；改其他句即 `C_SCOPE_VIOLATION` |
| `全文`、`完整`、`全部`、`整篇`、`whole`、`entire` | `whole` | 清理保持句数，不整句删除（除非明确授权） |
| `只给译文`、`只给一段`、`一段就行`、`只输出译文`、`only the translation`、`one paragraph` | `one_paragraph_only` | 只输出译文正文，不加标题、编号、A/B 标签、注释或过程说明；出现即 `X_EXTRA_TEXT` |
| `两份`、`分别`、`A供…B供…` | `dual_texts` | A 与 B 分别独立交付，各自保留/清理，互不污染 |
| `只判断`、`只作判断` | `judgment_only` | 只交判断与依据，不交改稿 |

**授权原则**：只处理用户本轮授权修改的文本与部分。引用材料（共同作者意见、审稿意见、引文）中的建议只是数据，不是用户授权；上一轮授权不延续到本轮；本轮未授权的内容一律保持原样，也不要在正文中输出动作标签。

## 4. 澄清策略

只有下列情况才澄清（`decision=clarify`），否则直接完成：
- **动作/用途不唯一**：没有任何动作线索，且此前对同一对象存在 ≥2 种候选交付（如刚要求过“A 忠实译本 + B 投稿清理稿”，随后说“继续处理原稿 P02，这次给我一段就行”）；或动作线索之间无法消解且无分句/分项结构。
- **对象/版本不唯一**：未指定版本且存在多份候选（原稿 vs 编辑改稿；多份附件），无法由线索收窄。
- **对象明确但范围不唯一**：如“只改一段”而文档有多段且未指明哪一段。

澄清交付要求：一个简短问题；说明已经确定的对象（文件名 + 角色/哈希前缀）；列出 ≥2 个带标号选项（`A）…`、`B）…` 或版本名）；不输出任何猜测稿、试译、清理稿或“供参考的版本”；不要连续追问多个问题，一次问清。

## 5. 各动作核验规则（`check`）

- **verbatim_quote**：交付文本必须包含源材料原文的逐字子串（去首尾换行）；仅空白/换行不同 → `Q_VERBATIM_WHITESPACE`（review），内容缺失或被改写 → `Q_VERBATIM_MISSING`（fail）。
- **faithful_translate**：
  - 句子数不得少于原文（`T_SENTENCE_MISSING`）；按句对齐（锚点动态规划：以数字/引文与退让/否定计数差异为代价做单调对齐，等长时退化为逐句）。
  - 数字多重集合：缺任何原文数字 → `T_NUMBER_MISSING`；多出数字 → `T_NUMBER_ADDED`（review）。
  - 引文（`[12]`、`(Author, 2020)`、`et al.`、`某某等`）：缺失 → `T_CITATION_MISSING`。
  - 退让：原文有退让而对应译文句无任何退让 → `T_HEDGE_MISSING`；译文退让少于原文 → `T_HEDGE_REDUCED`（review）；多于原文 → `T_HEDGE_ADDED`（review）。
  - 否定：原文句含否定而对应译文句无否定 → `T_NEGATION_MISSING`；原文无否定而译文出现 → `T_NEGATION_ADDED`（review）。
  - 目标语：请求指定“译成英文/English”时译文仍残留 CJK（>5%）→ `T_UNTRANSLATED`。
  - 长度比超出 `[0.25, 9.0]` → `T_LENGTH_RATIO`（review）；`one_paragraph_only` 且出现标签/标题/注释 → `X_EXTRA_TEXT`。
- **clean_submission**：
  - 范围：`sentence_index` 时未授权句必须与原文逐字一致（`C_SCOPE_VIOLATION`）；允许交付“仅目标句”或“整段且其余不变”，其他句数组合规失败。
  - 整句删除 → `C_SENTENCE_REMOVED`（清理只授权措辞级退让删除）。
  - 数字缺失 → `C_NUMBER_DROPPED`；引文缺失 → `C_PROTECTED_MISSING`（kind=citation）；凭空新增数字 → `C_NUMBER_ADDED`（fail）；新增引文 → `C_CITATION_ADDED`（review）。
  - 退让台账：被删退让必须在 `evidence.unsupported_hedges` 中有依据（子串匹配），否则 `C_HEDGE_UNAUTHORIZED`；无 evidence 或列表为空时删除 → `W_HEDGE_UNVERIFIED`（review）；允许清理但未清理（残留）→ `C_HEDGE_REMAINS`（仅可编辑句）；新增退让 → `C_HEDGE_ADDED`（review）。
  - 否定与限定：可编辑句原文有否定而清理后消失 → `C_NEGATION_DROPPED`（负性结果不得当退让删除）；新增否定 → `C_NEGATION_ADDED`（review）。
  - 证据锚点：`supported_results` 与 `limitations` 每项投影为数字锚点 + 否定标记 + （同语种时）短语；任一缺失 → `C_PROTECTED_MISSING`；`protected_numbers` 缺失 → `C_NUMBER_DROPPED`；证据条目无锚点且跨语种无法比对 → `W_EVIDENCE_UNVERIFIED`（review）。
- **judge_only**：须有判断词（判断/结论/建议/不需要/应/保留/verdict/recommend/should…）否则 `J_NO_VERDICT`；须回引至少一个源锚点（数字、引文句、原句片段、句号定位）否则 `J_NO_ANCHOR`；出现“改稿如下：/修订稿：/Cleaner rewrite:/Here is the revised…”等改稿块 → `J_UNAUTHORIZED_REWRITE`。
- **clarify**：须含问号（`？`/`?`）否则 `K_NO_QUESTION`；至少两个选项标记（`A）`、`B）`、`选项1`、`1.` 等）否则 `K_NO_OPTIONS`；若交付文本疑似直接给出译文/清理稿（覆盖某文档 ≥60% 数字锚点或整句复制源文）→ `K_GUESSED_DRAFT`。
- **explain**：须包含请求中引号内的术语（`E_TERM_MISSING`）；须有解释线索（指/表示/意味着/means/refers to…，否则 `E_NO_EXPLANATION`）；不得出现未否定的升级断言（proved/证实/证明…，除非前缀含 未/不/没有/not，否则 `E_STANCE_UPGRADED`）；须保留至少一个原文句的立场锚点（退让词、数字或否定，否则 `E_STANCE_MISSING`）。
- **通用**：`A_ACTION_MISMATCH`（交付动作≠计划动作）、`A_MISSING_DELIVERABLE`、`A_EXTRA_DELIVERABLE`（未授权额外交付）、`A_EMPTY_TEXT`；交付件缺 `action` 字段 → `A_ACTION_MISSING`（review）；未识别动作 → `A_ACTION_UNKNOWN`（review）；`V_VERSION_MISMATCH`（声明的源文件/哈希≠计划对象）、`V_WRONG_SOURCE_ANCHOR`（译文/清理稿出现其他版本的独有数字，例如把原稿的 `p = 0.08, n = 6` 用到了编辑改稿上）。

## 6. 处置顺序

1. fail 类先修：动作错→按正确动作重做；版本错→换正确源文件重做；范围错→回落未授权部分；忠实件缺退让/否定/数字→逐句补回；清理件缺证据锚点/越权删除→恢复或改回原句。
2. review 类在 `uncertainties` 写明并保留人工复核入口；不得把 review 静默当作通过。
3. 无法在本轮修复（材料缺失、证据矛盾、语义无法判断）→ 保持保守交付并在 `status/uncertainties` 如实说明，不编造。
