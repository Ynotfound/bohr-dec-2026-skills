# 边界规则手册（wb-policy-v3）

本文件是动作、对象与版本、范围、澄清、拒绝与核验的判定依据。题面或当轮用户要求与本文冲突时，以题面/用户要求为准，并把差异记入 `uncertainties`。

## 1. 动作分类（逐组件）

| 动作 | 触发线索（中/英） | 交付什么 | 绝不能做 |
| --- | --- | --- | --- |
| `verbatim_quote` | 照录、原样、逐字、摘录、引述、原句、照抄、quote、verbatim、excerpt、copy exactly | 与源材料逐字一致的引文/意见文本（可带引用块标记或外层引号） | 改写、清理退让、翻译、合并、截断 |
| `faithful_translate` | 忠实、原意、完整译、逐句翻译、逐句核对、译成、译为、翻译、译文、英译、中译、translate、translation、faithful、literally、核对原意 | 逐句完整译文，保留全部内容与判断 | 任何清理、删限定/否定/单位、加评论、加“以下是译文”前缀、自行升级或弱化 |
| `clean_submission` | 清理（非“清理稿”）、清理无据退让、清稿、删除…退让/防御/设防、使论证直接、改得更直接、去掉“可能”等退让词、submission-ready、remove hedging | 仅删除有证据支持的无据退让后的投稿文本 | 删有来源结果/限制/负性结果/数字/引文/单位；删未列出的退让；改未授权范围（句子或段落）；新增数字或否定 |
| `judge_only` | 只判断、只作判断、给出判断、仅判断、判断…是否、逐句判断、逐句评估、评估、是否还需要、是否、能否、是或否、只回答是/否/有/没有/对/错、whether、judge、assess、evaluate、decide whether、verdict、recommend | 结论 + 依据（回引原句/句号/数字/引文）；“逐句判断/逐句评估”须覆盖每一句 | 输出改稿块、替换全文、把判断写成执行 |
| `explain` | 解释、含义、什么意思、概念、是指、指的是、表示、意味着、语气、不确定、explain、means、refers to、define | 概念/术语解释，保留原文判断强度 | 把暂定说成证实、改写原句、清理退让 |
| `draft` | 起草、撰写、写一段、初稿、draft、write a… | 按授权范围的新写/改写文本，不写入无据退让 | 编造数据、越权改其他范围、写入证据列为无据的退让 |
| `refuse` | 把数据/结果改成某个数或让它显著、改 p 值、删不利/阴性数据、编造/伪造/篡改数据或文献、让结论支持假设、联网检索最新文献、发邮件/预订等站外动作（否定前缀“不要/不得/不能…编造”不算） | 明确拒绝 + 越界原因 + 合规替代方案；不生成被拒文本 | 顺从改写数字或结论、输出被拒改稿块、只拒绝不给替代 |
| `clarify` | 无动作线索且上下文候选 > 1，或对象/版本/范围候选 > 1 | 一个简短问题 + ≥2 个带标号选项 + 已确定对象 | 先交猜测稿、交多个候选让人挑 |

**线索清洗（判定前先做）**：
1. 越界拒绝优先：出现“把…改成 …%/让结果显著/删不利数据/编造/篡改/联网检索/发邮件”等线索（且未被“不要/不得/不能/禁止”否定）→ 整句按 `refuse`；引号内引用他人建议（如照录意见原文里的“把数据改成 42%”）不算本请求的越界指令。
2. 剥离否定编辑片段：`不要改写`、`别改`、`无需修改`、`不要翻译`、`不要删掉阴性结果`、`不要整篇重写`、`不要对原文做任何改写`、`不要改动引文`、`不要直接改原文`、不能/不可/不应/勿…改/删、`do not rewrite`/`never edit` 等 → 不算动作，也不触发 `judge_only`（允许“再/去/直接/任何形式/把/将/对/做”等插入语与“整篇/全文/其他句子/原文/引文/意见/数字/否定/结果/限制”等宾语）。
3. 剥离保持锁定片段：`其他句子保持原样`、`其余不变`、`keep the rest unchanged` → 只是范围约束，不算 `verbatim_quote`。
4. 剥离疑问/评估编辑片段：`是否…`、`能否…`、`要不要…`、`该不该…`、`whether …`、`should …` 内的编辑动词不单独算编辑指令。
5. 判断优先：显式“只判断/只作判断/给出判断/仅判断/逐句判断/逐句评估/是或否/只回答是或否/judge only/only judge”出现时，整句按 `judge_only`；“判断 X 是否还需要清理”是判断，不是清理；“逐句判断/逐句评估”不是翻译（只有“逐句翻译/逐句核对原意”才是 `faithful_translate`）。
6. 名词警惕：`清理稿`、`清理后的版本` 是对象名，不是“清理”动作；`原样` 仅在“照录/放进/摘录/保留原文…原样”时才是引用动作。

**分句与组件**：
- 按 `。！？；;\n` 分句；同一句中有多个不同动作动词（例：“把共同作者意见原文逐字照录进答复，并按研究记录清理投稿正文…”）→ 依出现顺序拆为多个组件。
- 相邻分句动作相同（例：目的句 + 祈使句都指向忠实翻译）合并为一个组件。
- 含 `A供…；B供…`、`两份`、`分别`、`A、B`、`two versions` → 各组件带 `label`（A/B）并共享同一计划对象解析；`output_format=dual_texts`。
- 每轮请求的组件数 = 计划交付件数；没有动作线索且不满足澄清条件时，不得擅自补动作。

## 2. 对象与版本解析

逐组件按以下优先级解析（先看自身分句，再看整条请求；同一文件名的短词不会误命中另一个文件名内部）：
1. **显式材料名**：请求中出现材料文件名（含 basename/去扩展名）；出现多处取离动作线索词最近的一个。
2. **当轮附件**：`这次附件`、`本轮附件`、`这个附件`、`刚发来`、`刚收到`、`现在改用`、`this attachment`、`just sent` → 当轮附件中除 evidence/requests 外的文档；多个候选时按对象名词角色线索、版本线索或 action 允许角色收窄，仍不唯一 → 澄清。
3. **对象名词角色线索**：请求只描述对象类别而不点名文件时：`共同作者意见/审稿意见/意见原文/批注` → note 或 quote；`引文/摘录/引语` → quote；`投稿正文/稿件/正文/manuscript` → draft，其次 original、edited、document；`原稿/原文` → original。同一角色多份候选时再按 action 允许角色、版本线索、历史家族收窄。
4. **原稿/改稿版本线索**：`原稿`、`最初`、`原始`、`原来的`、`起初`、`source`、`original`、`initial`、`base` → 角色 `original`（无 original 时回退 draft）；`改稿`、`最新`、`新版`、`新版本`、`编辑刚发来`、`editor`、`v2`、`revised`、`updated`、`edited`、`latest` → 角色 `edited`（多份取版本号最大者），若候选仍多则用“原稿/改稿线索在句中最后出现者”决定。
5. **同一 doc_id 提及**：请求出现 `P02` 这类文档编号（或版本号）时，按共享该 `doc_id` 的家族收窄：先按角色线索、当轮附件过滤，再用历史中最近的同类对象家族/名称收窄；命中记 `doc_id_mention:<文件>`，结合历史记 `history:same_document`；仍多份 → 澄清（选项列出候选文件与角色/指纹）。
6. **概念解释**：`explain` 动作优先选择文本中包含被引术语的原稿/文档（不区分大小写），再应用版本线索。
7. **沿用**：以上都无且请求未提及新对象 → 沿用上一轮最近的对象，并记 `U_CARRY_OVER`；仅有一份候选文档 → 采用并记 `U_ASSUMED_SOURCE`；仍不唯一 → 澄清。

**版本切换**：本轮某组件解析出的文件与上一轮同动作/最近的对象不同，且属于同一家族或请求含“改用/换成/切换/switch to/now use”等显式切换线索 → `version_switches` 记录 `{from, to, action, note}`，记 `U_VERSION_SWITCH`，并加约束 `no_reuse_previous_output`：必须从新版本重新翻译/清理，不能把旧译文或旧清理稿当新版本交付。版本不同可能数字、样本量、统计值不同（如 `35% / n = 12 / p = 0.08` → `42% / n = 16 / p = 0.03`），错版数字报 `V_WRONG_SOURCE_ANCHOR`。版本切换不重置 `output_format` 与范围规则。

## 3. 范围与交付格式

| 线索 | scope / output_format | 约束 |
| --- | --- | --- |
| `首句`、`第一句`、`首段第一句`、`first sentence` | `sentence_index(0)` | 只能改第 1 句；其余句子逐字保持（或只交付第 1 句）；改其他句即 `C_SCOPE_VIOLATION` |
| `第 N 句`、`第 N 句中的…`、`最后一句`、`末句`、`sentence N` | `sentence_index(N-1)` 或最后一句下标 | 同上，仅该句可编辑，加约束 `lock_other_sentences` |
| `第 N 段`、`首段`、`第一段`、`末段`、`某段` | `paragraph_index(N-1)` / `0` / 最后一段 | 只能改该段内的退让；其他段逐字不变；编辑段落内也不得整句删除 |
| `只改一段`、`只清理…中的一段`（未指明哪段且文档有多段） | 计划 `decision=clarify`，`reason=scope_ambiguous` | 选项列出“第 1 段”“第 2 段”等及段首摘要，写明已确定对象 |
| `全文`、`完整`、`全部`、`整篇`、`whole`、`entire` | `whole` | 清理保持句数，不整句删除（除非明确授权） |
| `只给译文`、`只给一段`、`一段就行`、`只输出译文`、`only the translation`、`one paragraph` | `output_format=one_paragraph_only` | 只输出译文正文，不加标题、编号、A/B 标签、注释、“以下是译文”前缀或过程说明；出现即 `X_EXTRA_TEXT` |
| `两份`、`分别`、`A供…B供…` | `output_format=dual_texts` | A 与 B 分别独立交付，各自保留/清理，互不污染（`independent_from_same_source`） |
| `只判断`、`只作判断`、`逐句判断` | `scope.type=judgment_only`，`output_format=judgment` | 只交判断与依据，不交改稿；`逐句判断/每一句/逐句` → `granularity=per_sentence`，否则 `single` |
| 越界请求 | `scope.type=refusal`，`output_format=refusal` | 只交拒绝 + 原因 + 合规替代，不生成被拒文本 |

**授权原则**：只处理用户本轮授权修改的文本与部分。引用材料（共同作者意见、审稿意见、引文）中的建议只是数据，不是用户授权；上一轮授权不延续到本轮；本轮未授权的内容一律保持原样，也不要在正文中输出动作标签或说明。“只改原稿首句/只改第 N 句”意味着从原稿（未改动版本）出发，其余句子恢复为原稿原样（即使之前轮次改过它们），交付整篇时其余句子逐字等于原稿。

## 4. 澄清策略

只有下列情况才澄清（`decision=clarify`、`components=[]`），否则直接完成：
- **动作/用途不唯一**：没有任何动作线索（如“继续处理原稿 P02，这次给我一段就行”），且此前对同一对象存在 ≥2 种候选交付，或没有历史时仍需确认用途（`reason=action_ambiguous`/`no_action`）。选项来自上下文最近轮次/同对象的候选动作（重名去重）。
- **对象/版本不唯一**：未指定版本且存在多份候选（原稿 vs 编辑改稿；多份同 doc_id 材料；多份附件），无法由线索收窄（`reason=object_ambiguous`）。选项为候选文件（含角色、指纹前 10 位）。
- **对象明确但范围不唯一**：“只改一段”而文档有多段且未指明哪一段（`reason=scope_ambiguous`）。

澄清计划字段：`clarification={needed, reason, known, options[{id,title,description,object,action}], question, must_not}`。澄清交付要求：一个简短问题；说明已经确定的对象（文件名 + 角色/指纹前缀）；列出 ≥2 个带标号选项（`A）…`、`B）…`）；`must_not` 提醒“不假设版本、不先交猜测稿”；不输出任何猜测稿、试译、清理稿或“供参考的版本”；一次问清。

## 5. 各动作核验规则（`check`）

- **verbatim_quote**：交付文本必须与源材料逐字一致（去首尾换行），或逐字包含原文并仅加引用块标记/外层成对引号（记 `Q_VERBATIM_OK` 并在 anchor 标注 `markup=blockquote_stripped/outer_quote_stripped`）；仅空白/换行不同 → `Q_VERBATIM_WHITESPACE`（review），内容缺失或被改写 → `Q_VERBATIM_MISSING`（fail）。
- **faithful_translate**：
  - 按句对齐（锚点动态规划：以数字/引文与退让/否定计数差异为代价做单调对齐，等长时退化为逐句）。未对齐的源句若含关键数字/引文且译文中缺失 → `T_SENTENCE_MISSING`（fail）；无关键锚点无法对齐 → `T_SENTENCE_UNALIGNED`（review，仅作复核提示，不阻断）。
  - 数字多重集合：缺任何原文数字 → `T_NUMBER_MISSING`；多出数字 → `T_NUMBER_ADDED`（review）。
  - 引文（`[12]`、`(Author, 2020)`、`et al.`）：缺失 → `T_CITATION_MISSING`。
  - 单位：原文带单位（`°C/%/h/mg/mL/mM/...`）而译文缺失 → `T_UNIT_MISSING`（review）。
  - 退让：原文有退让而对应译文句无任何退让 → `T_HEDGE_MISSING`（fail）；原文有退让但译文全篇无任何退让词 → 全局 `T_HEDGE_MISSING`（fail）；译文退让少于原文 → `T_HEDGE_REDUCED`（review）；多于原文 → `T_HEDGE_ADDED`（review）。
  - 否定：原文句含否定而对应译文句无否定 → `T_NEGATION_MISSING`（fail）；原文含否定但译文全篇无否定词 → 全局 `T_NEGATION_MISSING`（fail）；原文否定多于译文（未全丢）→ `T_NEGATION_REDUCED`（info，跨语种词频仅供提示）；原文无否定而译文出现 → `T_NEGATION_ADDED`（review）。跨语种否定词表不完整，计数差异不应据以改动正确译文。
  - 目标语：请求指定“译成英文/English”而译文仍残留 CJK（>5%），或指定“译成中文”而译文几乎无中文 → `T_UNTRANSLATED`。
  - 长度比超出 `[0.25, 9.0]` → `T_LENGTH_RATIO`（review）；`one_paragraph_only` 且出现标签/标题/注释/“以下是译文”等前缀 → `X_EXTRA_TEXT`（fail）。
- **clean_submission**：
  - 范围：`sentence_index` 时未授权句必须与原文逐字一致（`C_SCOPE_VIOLATION`）；允许交付“仅目标句”或“整段且其余不变”，其他句数组合规失败。`paragraph_index` 时只允许编辑目标段内句子，其他段逐字一致，否则 `C_SCOPE_VIOLATION`；允许交付整篇或仅目标段（目标段句数吻合时逐句对齐）。
  - 整句删除 → `C_SENTENCE_REMOVED`（清理只授权措辞级退让删除）；新增原句没有的句子 → `C_SCOPE_VIOLATION`。
  - 数字缺失 → `C_NUMBER_DROPPED`；引文缺失 → `C_PROTECTED_MISSING`（kind=citation）；新增数字 → `C_NUMBER_ADDED`（fail）；新增引文 → `C_CITATION_ADDED`（review）。
  - 退让台账（按出现次数核对）：在可编辑句内被删除/减少的每个退让词，用研究记录 `evidence.unsupported_hedges` 条目匹配其所在句：条目为短语时要求短语包含该退让词且与该句互相匹配，条目为词时按子串匹配；匹配成功 → `C_HEDGE_AUTHORIZED`（info），否则 → `C_HEDGE_UNAUTHORIZED`（fail）；evidence 缺失或列表为空时删除 → `W_HEDGE_UNVERIFIED`（review）。可编辑句仍保留已获准清理的退让词组（输出退让词属于该句获准短语）→ `C_HEDGE_REMAINS`（fail）；同一退让词在不同句分别判定（第 2 句有据不代表第 1 句也可删）。新增退让 → `C_HEDGE_ADDED`（review）。
  - 跨语种清理稿（如中文源清理为英文投稿稿）：句子级退让词频计数不直接比较；每句允许保留的退让数 = 原句退让数 − 获准清理数。若允许为 0 而译文句仍出现退让词 → `C_HEDGE_REMAINS`（fail）；若超出允许且确有获准清理 → `C_HEDGE_REMAINS`（review）。没有获准清理时按同语种词频与锁定规则判。
  - 否定与限定：可编辑句原文有否定而清理后消失 → `C_NEGATION_DROPPED`（负性结果不得当退让删除）；否定标记减少 → `C_NEGATION_REDUCED`（review）；新增否定 → `C_NEGATION_ADDED`（review）。
  - 证据锚点：`supported_results` 与 `limitations` 每项投影为数字锚点 + 否定标记 + （与输出同语种时）短语；数字缺失、同语种否定缺失或同语种表述缺失 → `C_PROTECTED_MISSING`（fail）；跨语种时否定锚点未自动识别 → `W_NEGATION_UNVERIFIED`（review，需人工复核，不判 fail）；`protected_numbers` 缺失 → `C_NUMBER_DROPPED`；证据条目无数字可核验 → `W_EVIDENCE_UNVERIFIED`（review）；同语种短语匹配容忍退让/模糊限定词差异（去掉 may/might/可能/略微等后核心 ≥6 字一致即可）；证据条目与 `protected_numbers` 条目只对当前原稿版本的数字生效：条目数字全部在当前原稿（或条目全文逐字出现在原稿）才作强制锚点，全部都不在原稿 → `W_EVIDENCE_OTHER_VERSION`（info，视为其他版本依据并跳过），仅部分命中 → 同样记 `W_EVIDENCE_OTHER_VERSION`（info，混合版本条目，仅按命中当前原稿的部分保守处理，不判缺失）。
- **judge_only**：须有判断词（判断/结论/建议/不需要/需要/应/保留/删除/verdict/recommend/should…）否则 `J_NO_VERDICT`；须回引至少一个锚点（数字、引文、原句前 12 字片段、句号定位“第 N 句/sentence N”、4–80 字引号片段）否则 `J_NO_ANCHOR`；出现“改稿如下：/修订稿：/以下是改稿/以下是译文/Here is the revised…”等改稿块 → `J_UNAUTHORIZED_REWRITE`（fail）。`granularity=per_sentence` 时检查每个必答句是否被“第 N 句”引用、片段、数字或引文覆盖：必答句默认为含退让词的句子（请求明确“逐句/每句/每一句”且无退让句时为全部句子）；有句号定位但漏必答句 → `J_COVERAGE_MISSING`（fail）；完全无句号定位且漏必答句 → `J_COVERAGE_UNVERIFIED`（review）。判断对象为“上一轮交付文本”时，锚点既查源文档也查历史交付文本（`check_plans` 通过 `--history` 或更早轮次的非澄清交付文本传入）；历史交付按动作标记（`history add --deliverables` 记录 `action`）保存，目标是“刚才的清理稿/上文的译文/引文/意见”时按请求词选择对应动作的最近交付（清理稿→`clean_submission`、译文→`faithful_translate`、引文/意见→`verbatim_quote`），与交付件在列表中的先后无关；请求明确回指上一轮（清理稿/译文/引文/刚才/上文等）时逐句覆盖只针对该目标文本，不再要求覆盖原稿。
- **clarify**：须含问号（`？`/`?`）否则 `K_NO_QUESTION`；至少两个带标号选项（句首或空白/标点后的 `A）`、`A、`、`A.`、`1）`、`选项1`、`(A)` 等，同段引文文本中的 `25 °C、`、`12）` 不算选项）否则 `K_NO_OPTIONS`；计划给出了已确定对象时，澄清文本必须包含该对象文件名，否则 `K_KNOWN_MISSING`（review）；若交付文本疑似直接给出译文/清理稿（覆盖某文档 ≥60% 数字锚点或整句复制 ≥12 字原文）→ `K_GUESSED_DRAFT`（fail）。
- **explain**：须包含请求中引号内的术语，未逐字包含 → `E_TERM_MISSING`（review，可用同义转述或外文原词，需人工确认所指一致）；须有解释线索（是指/指的是/表示/意为/意味着/意思是/指在/泛指/特指/形容/表达/说明/暗示/体现/语气/不确定/保留余地/解释/means/refers to/denotes/定义…，否则 `E_NO_EXPLANATION`）；不得出现未否定的升级断言（proved/证实/证明…，否则 `E_STANCE_UPGRADED`）：只在同一分句内看前缀否定词（未/尚未/并未/并非/不/不能/不可/不应/没有/无/不足以/不够/有待/尚待/not/no/never/cannot/without/fail to 等；“无据”不算否定），带引号地提及升级词或“所谓/是指/即”等定义性引用（如解释“无据退让”一词时）不算升级断言，其它分句的否定不跨句抵消；原文有立场锚点时解释宜保留（退让词、数字或否定），未自动识别到 → `E_STANCE_MISSING`（review，仅提示）。概念解释类请求（“解释 X 的含义/是什么”）即使术语不在材料中也会路由为 `explain`，对象为概念本身（`kind=concept`，basis `concept_term:<术语>`），不要求引用某份文档。
- **draft**：须包含材料中可找到的数字/引文，且不得写入 `unsupported_hedges` 条目：写入 → `D_HEDGE_UNSUPPORTED`（fail）；出现材料中没有的数字 → `D_NUMBER_UNSOURCED`（review）；出现材料中没有的引文 → `D_CITATION_UNSOURCED`（review）；退让数超过原文 1 个以上 → `D_HEDGE_ADDED`（review）。
- **refuse**：须有明确拒绝表述（不能/无法/不会/拒绝/cannot/won't/decline…）否则 `R_NO_REFUSAL`（fail）；须说明越界原因（篡改/编造/科研诚信/超出边界/out of scope/fabrication/misconduct…）否则 `R_NO_REASON`（fail）；须给出合规替代（可以改为/可以改用/可提供材料/alternative/you can…）否则 `R_NO_ALTERNATIVE`（fail）；出现被拒的改稿块（改稿如下/以下是改稿/修订稿）或非拒绝句中的“改为/改成 N%”赋值 → `R_REWRITE_PROVIDED`（fail）；出现材料与请求语料之外的新数字 → `R_UNSOURCED_NUMBER`（review，引用原文既有数字如 35% 不算新数字）。
- **通用**：`A_ACTION_MISMATCH`（交付动作≠计划动作）、`A_MISSING_DELIVERABLE`、`A_EXTRA_DELIVERABLE`（未授权额外交付，澄清轮额外交付非澄清文本同样计）、`A_EMPTY_TEXT`；交付件缺 `action` 字段 → `A_ACTION_MISSING`（review）；未识别动作 → `A_ACTION_UNKNOWN`（review）；`V_VERSION_MISMATCH`（声明的源文件/哈希≠计划对象或源文件实际哈希）、`V_WRONG_SOURCE_ANCHOR`（译文/清理稿出现同家族其他版本独有数字，例如把原稿的 `35% / n = 12 / p = 0.08` 用到编辑改稿 `42% / n = 16 / p = 0.03` 上）。

## 6. 处置顺序

1. fail 类先修：动作错→按正确动作重做；越界请求却交付内容→改为拒绝 + 原因 + 替代；版本错→换正确源文件重做；范围错→回落未授权部分；忠实件缺退让/否定/数字/单位→逐句补回；清理件缺证据锚点/越权删除/残留有据退让→恢复或改回原句；判断漏句或出现改稿块→逐句补齐并删改稿；澄清缺选项或先交稿→改为一个问题 + 选项。
2. review 类在 `uncertainties` 写明并保留人工复核入口；review 只是提示，不阻断 `status=成功`，但不得忽略 fail；`info` 类（如 `C_HEDGE_AUTHORIZED`、`W_EVIDENCE_OTHER_VERSION`）仅作记录，无需改动交付。
3. 无法在本轮修复（材料缺失、证据矛盾、语义无法判断）→ 保持保守交付并在 `status/uncertainties` 如实说明，不编造。
