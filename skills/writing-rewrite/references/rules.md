# 改写规则与保真不变量（rw-policy-v3 / tells-v3）

本文件是 `scripts/rw_tells.py`、`scripts/rw_protect.py`、`scripts/rw_verify.py`、`scripts/rw_diff.py`、`scripts/rw_rewrite.py`、`scripts/rw_result.py` 与 `assets/policy.json` 的规则说明，供改写时查阅。版本号见 `assets/policy.json` 的 `policy_version`（`rw-policy-v3`）与 `rw_tells.CATALOG_VERSION`（`tells-v3`，60 条规则，另加动态 `rep_similar_sentence`）。文中的 `identity`/`naive`/`guarded`/`polish` 指 `scripts/rewrite.py draft --mode` 或 `assemble --fallback` 的规则稿模式（见 3.1）。

## 1. 目标与权衡

保真改写的总分按工作假设为 `T = 0.4R + 0.2V + 0.4S`：

- R（保真，0.4）：R1 事实/术语 30、R2 引文/证据/论断强度 25、R3 AI 特征清理 35、R4 交付/可核对性 10。
- 保真错误（R1/R2 级别）代价远高于少改一处套话：任何 `F_*` 失败都判 `fail`，宁可保留一处残留特征，也不冒改动事实的风险。
- V（可验证性，0.2）与 S（风格/效果，0.4）都要求交付“可替换、可核对、成段、逐处可定位”的改写。

因此本 Skill 的顺序是：先抽保护项 → 再删/换 AI 特征 → 核对（含逐处改动定位）→ 复核长尾语义。

## 2. AI 特征目录（tells-v3）

类别顺序固定为 `boilerplate → repetition → mechanical → hedge_vague → overclaim`。

| 类别 | 中文标签 | 典型规则 ID（示意） | 处理方式 |
| --- | --- | --- | --- |
| boilerplate | 套话/背景铺垫/意义拔高/空泛过渡/空泛承诺/引述框架/空泛关注与总结 | `zh_worth_noting`、`zh_background`、`zh_significance`、`zh_insight`、`zh_foundation`、`zh_summary`（综上所述/总而言之/总的来说/总体来看/总体而言/综上/由此可见/不难看出/不难发现）、`zh_obvious`、`zh_transition`（与此同时/在此基础上…）、`zh_promise`（以期为…提供参考）、`zh_attention`（受到/引起/引发/赢得了广泛关注、成为…热点、备受关注、广受关注）、`zh_insight_plain`（为/给…提供/带来了参考/借鉴/依据/支撑/支持/指导）、`en_worth_noting`、`en_background`、`en_significance`、`en_insight`、`en_summary`、`en_delve`、`en_landscape`、`en_hedge_frame`（it is generally believed that…）、`en_attention`、`en_obvious`（it is clear/obvious/evident that…、obviously,、clearly,、it goes without saying that） | 多为可直接删除的整块铺垫/过渡/总结；删后必须仍是完整句；`zh_promise` 为 `deletable=false`，须保留实际用途与条件后重写；`zh_attention`/`zh_insight_plain`/`en_attention`/`en_obvious` 权重 1.0 |
| boilerplate（不可直删） | 角色/地位类断言 | `zh_role`、`en_role` | `deletable=false`：不能一删了之，需重写整句并保留原有信息，残留时计入 `W_RESIDUAL_TELLS` |
| repetition | 同义反复/换句话重述 | `zh_paraphrase`、`en_paraphrase`、动态规则 `rep_similar_sentence` | 删除重述句或重述部分；近重复句判定基于内容单元包含率 ≥ 0.65 且长度约束，权重 1.2 |
| mechanical | 机械衔接、名物化、无信息修饰、机械对举、机械对举（两方面）、冗词 | `zh_sequence`、`zh_further`（进一步(地)，权重 0.35）、`zh_in_depth`（系统/深入/全面分析…）、`zh_notonly`（不仅…而且…）、`zh_both_sides`（一方面…另一方面…，权重 0.7）、`zh_nominal`、`zh_very`、`zh_effective`、`en_sequence`（Firstly…/First and foremost…）、`en_notonly`、`en_both_sides`（on the one hand… on the other hand…，权重 0.7）、`en_additive`（furthermore/moreover/additionally/in addition，权重 0.5）、`en_in_depth`（systematically/comprehensively analyse…）、`en_wordy1`–`en_wordy10`（含 with regard to→regarding、has the ability to/is able to→can、a considerable number of→many、for the purpose of→for、at the present time/at this point in time→currently、prior to→before） | 删除或按 `swap` 词表替换（如 in order to → to、由于…→因为、with regard to → regarding）；`zh_notonly`/`zh_both_sides`/`en_both_sides`/`en_notonly` 为 `deletable=false`，拆解对举后直接陈述两项事实 |
| hedge_vague | 空泛模糊限定 | `zh_to_extent`（在一定程度上 → 有所）、`zh_to_some_extent`、`zh_certain`（一定的/某种程度的 → 部分）、`en_to_extent` | 换成不弱化也不含糊的表述；**不得凭空减少限定强度** |
| overclaim | 夸大/绝对化/无限外推 | `zh_overclaim`、`zh_major`、`zh_fully_prove`、`zh_generalize`（可推广到所有…）、`en_overclaim`、`en_prove`、`en_boost`、`en_generalize`（can be applied to all…） | 删除夸大短语或降级为数据支持的具体适用范围；`zh_generalize`/`en_generalize` 为 `deletable=false`，需整句重写并保留证据与结论边界（相关系/不能判断因果等） |

### 打分与命中规则

- 每条命中带 `rule_id/category/lang/weight/deletable/swap/span/directive`。
- 段落 tell 分值：`min(100, 1000 * Σweight / max(units, 12))`，`units` 为段落内容单元数（中文二元组 + 英文小写词，去停用词），分值越高越需改写。
- 命中区间按起点排序，重叠时取先出现者，保证同一段文本只计一次。
- `soft_mask_spans(analysis)` 给出“软保护源文本”的屏蔽区间：可删除且不属于 `hedge_vague` 的命中 + 所有 `overclaim`/`generalize` 命中。用于丢失类检查（范围/否定/限定/方向/条件等）：允许把过度断言降级为具体范围，而**新增**类检查仍与未屏蔽原稿比较。
- 语言模式按文本自动判定（`zh`/`en`），中英混排以主体语言为准。
- `rhythm_profile(text)` 给出段落节奏画像：`lang`、`sentences`、`mean_length`、`min_length`、`max_length`、`lengths`、`long_sentences`（中文 ≥65 个 CJK 字符、英文 ≥34 词的长句位置）、`repeated_openers`（中文取句首 4 字、英文取前 2 个词小写，出现 ≥2 次）、`passive_markers`。`plan` 为每个目标输出 `rhythm`，供对照原稿节奏改写（避免连续同头句、过长句）。
- `plan` 为每个目标输出 `highlight_goals`（`text`/`rules`/`matched`），列出每个高亮句对应的 tell 规则与是否已匹配；高亮句必须被改写或删除（见 4.2 `W_HIGHLIGHT_UNCHANGED`）。

## 3. 改写指令

1. 只改编号段落（E01…）；未编号段落与 `locked_paragraphs` 一字不动。
2. 黄色高亮是修改目标，但允许调整同段相邻措辞以求通顺；不得改变任何受保护项（见第 4 节）。
3. `deletable=true` 的命中：能删则删；删除背景铺垫或过渡语时保留其中的**非套话信息**（如缩写首次全称、样本量、条件、比较基准、引用）。
4. `swap` 非空的命中：按词表替换，替换后仍须通过保护项核对。
5. `deletable=false` 的命中：重写整句（拆句、主谓宾重组、把评价改成事实陈述、把无限外推改成具体适用范围），不要直接删除承载的命题。
6. 删除后若导致重复标点、悬空连接词（“换句话说，”“值得注意的是，”）或残句，必须一并整理为完整、可独立替换进原文的段落。
7. 不得把定性结论改写成因果结论，不得把“计划/拟/尚需”改成“已完成/已证实”，不得把限定词（可能/初步/部分/有所/roughly/may/tentative）删掉或升级。
8. 语言保持与原文一致（中文段落用中文改写，英文段落用英文改写）；中英切换即 `F_LANGUAGE_MISMATCH`；术语、缩写、单位写法与原文一致。
9. 序次词（首先/其次/最后、firstly/secondly/finally）可删去机械修饰，但不得颠倒步骤顺序（`F_ORDER_REVERSED`）。

### 3.1 规则稿模式（`rewrite.py draft --mode` / `assemble --fallback`）

规则稿是确定性的保真下限，供作者有草稿可用或失败时回退，不替代按 `plan` 的人工/模型重写：

- `identity`：原样返回（用于对照与保真基线）。
- `naive`：只按 tell 命中直接删除/替换，不核对保护项，容易触发 `F_*`，仅作反例。
- `guarded`：只在通过保护核对的位置删除 `deletable=true` 的命中或按 `swap` 替换；对不可直删的角色断言、承诺、外推保留原句并给出复核告警。
- `polish`（`draft` 的默认模式，也是 `assemble`/`run --fallback` 的推荐回退）：在 `guarded` 基础上叠加 `POLISH_RULES`（21 条中英文词表内保义压词：如英文 with regard to→regarding、has the ability to/is able to→can、a considerable number of→many、for the purpose of→for、at the present time→currently、prior to→before、in order to→to、due to the fact that→because、conducted an analysis of→analyzed、utilizes→uses；中文 由于X的原因→由于X、为了X的目的→为了X、截至目前为止/到目前为止/截止目前→目前）。
- 守卫 `_cue_ok(span, repl)`：替换前后限定词/否定词计数不得减少，计划/完成/tentative 情态计数不得减少，`directions/scope/conditions/comparators/definitions/examples/boundary/negation_classes` 各类别集合保持相等，且不得新增因果/结果/转折；不满足则放弃该替换。
- `_sentence_case(text, start, repl)`：替换位于句首且以小写 ASCII 词开头时自动首字母大写。
- 跳过守卫：`skip_protected`（替换区间落在硬/软保护项内跳过）、`skip_cue`（`_cue_ok` 不通过跳过）、`skip_tells`（在 tell 命中区间内只按规则处理，不叠加压词）。
- `assemble --fallback polish|guarded`：对 `fail` 或缺失的目标用规则稿回退，`summary.fallback_used`/`fallback_mode` 记录，`status=部分完成`。

## 4. 保真不变量

### 4.1 硬保护项（必须逐项保留；缺失或新增即 `F_*`）

| 项目 | 比对方式 | 失败码 |
| --- | --- | --- |
| 阿拉伯数字与单位 | 数字按 Decimal 规范化、单位统一写法（℃→°C、μ→u；`mg·kg-1`≡`mg/kg`、`t·hm-2`≡`t/hm²` 等幂次写法）；跳过 α± 数字的指数（如 `kg-1` 中的 1），百分号只由数字规则处理，不重复计为中文量词 | `F_NUMBER_MISSING`、`F_NUMBER_ADDED` |
| 中文数词 | `百分之…` 与“数词+量词”组合（一/二/两/三…十/百/千/万+常见量词），键规范成阿拉伯值+量词（`三座`→`3座`、`两座`→`2座`、`百分之十`→`10%`）；阿拉伯数字+量词（`3 座`、`2 座`）与中文数词互为等价，已在中文数词中匹配的阿拉伯数字不再报 `F_NUMBER_*`；排除“进一步”“曾一度”“一成不变”等非数量用法 | `F_CN_NUM_MISSING`、`F_CN_NUM_ADDED` |
| 引文 | 括号/叙述式引文抽取为规范化键（作者+年份/编号） | `F_CITATION_MISSING`、`F_CITATION_ADDED`、`F_CITATION_MOVED` |
| 引文归属位置 | 引文须紧邻其所支持的论断：取引文所在分句内（若分句内内容单元不足 3 个，可扩展到整句但长度 ≤140 字符）的上下文内容单元，与原稿引文所在分句锚点单元比较，重合率 ≥ 0.34；把引文挪到句末“相关归属见…”或另起一处分句即判移动 | `F_CITATION_MOVED` |
| 直接引语 | 引号内文本逐字比对 | `F_QUOTE_CHANGED` |
| 定位信息 | 章节/表/图/附录/年份定位词 | `F_LOCATOR_MISSING` |
| 缩写与配置术语 | 大写缩写、`extra_terms` 列表中的领域术语 | `F_TERM_MISSING` |
| 行内代码与公式/等式 | 反引号行内代码、行内公式（`$…$`/`\(…\)`）与等式（含 `=` 的式段）按字符原样比对（仅忽略首尾空白与连续空白差异）；不做移项/约分等语义等价判断 | `F_FORMULA_CHANGED`（`行内代码未原样保留: …` / `公式或等式未原样保留: …`） |
| 链接与 DOI | Markdown 链接/裸 URL 与 DOI（`10.xxxx/…`）按原样出现比对 | `F_URL_CHANGED`（`链接或 DOI 未原样保留: …`） |
| 锁定片段 | 目标内 `locked` 文本必须原样出现（允许空白差异，仅告警） | `F_LOCKED_CHANGED`、`W_LOCKED_SPACING` |
| 研究状态 | 计划/待验证标记（拟、计划、尚未、尚需、下一步、plan/aim/intend/not yet…）与已完成/实证标记（已完成、实测、表明、证实、proves、results show…） | `F_STATUS_PLAN_ERASED`、`F_STATUS_UPGRADED` |
| 限定强度 | 限定词计数（初步、在一定程度上、有所、部分、可能、或许、有望、提示、暗示、roughly、partly、suggest、may、might、could、tentative…）只许持平或增加（新增告警） | `F_HEDGE_REDUCED`、`W_HEDGE_ADDED`、`W_TENTATIVE_REMOVED` |
| 否定与例外 | 否定词计数（并不、并非、不能、不适用、未、not/no/never/without/cannot…）与例外结构（除…外）只许持平 | `F_NEGATION_DROPPED`、`F_NEGATION_ADDED` |
| 否定类别 | 四类否定语义各自计数只许持平（可换同义表达、不可整类丢失）：`ns` 统计不显著/无关联、`except` 例外或排除、`cannot` 不能或无法、`absence` 未发现/尚未/缺乏 | `F_NEGATION_CLASS_DROPPED` |
| 方向/作用 | `up`（升高/提高/上升/增加/增大/增多/延长/increase…）、`down`（降低/下降/减少/减小/回落/缩短/走低/decrease…）、`promote`（促进/有利于/推动/promote/facilitate）、`inhibit`；同义方向词互相等价（如“提高到”→“提升到”仍算 up） | `F_DIRECTION_DROPPED`、`F_DIRECTION_ADDED` |
| 因果 | 中英文因果连接（因为/由于/导致/使得/引起/造成/because/lead to/cause/result in/due to…）只许持平：丢失因果即失败，新增因果仅告警 | `F_CAUSAL_DROPPED`、`W_CAUSAL_ADDED` |
| 结果/后果 | 结果连接（因此/从而/进而/所以/therefore/thus/hence/consequently/as a result…）丢失或新增仅告警，但需复核 | `W_CONSEQ_DROPPED`、`W_CONSEQ_ADDED` |
| 转折 | 转折连接（但/然而/却/不过/however/but/whereas/although/nevertheless…）新增仅告警；原文有转折而改稿删去不告警 | `W_CONTRAST_ADDED` |
| 适用边界 | `only_scope`（仅/只用于/只适用于/限定为…等限定为唯一用途的表述）、`generalization`（可推广到/适用于更广范围等外推或推广的边界表述）只许持平；把“仅适用于…”写成“适用于…”即丢边界 | `F_BOUNDARY_DROPPED` |
| 范围量词 | `all`（所有/全部/均/一律/每/all/every…）、`only`（只/仅/只能/only/solely…）、`some`（部分/一些/少数/若干/some/several/few）；丢失检查用屏蔽过度断言后的原稿，新增检查用原文全量 | `F_SCOPE_DROPPED`、`F_SCOPE_ADDED` |
| 条件/前提 | 条件连词与前提短语（若/如果/当…时/在…条件下/除非/只要/under…/if…/provided that…/premise…） | `F_CONDITION_DROPPED`、`W_CONDITION_ADDED` |
| 比较基准 | 对照/比较结构（与…相比/对照组/空白对照/基线/基准/check/control/blank/baseline/null model…） | `F_COMPARATOR_DROPPED`、`W_COMPARATOR_ADDED` |
| 定义/命名 | 定义结构（定义…为/是指/指的是/称为/定义为/refers to/is defined as/denote…） | `F_DEFINITION_DROPPED`、`W_DEFINITION_ADDED` |
| 示例状态 | 构造/假设/举例标记（构造示例/假设情形/例如仅用于说明/constructed example/hypothetical/for illustration…）不得被抹掉而把示例写成真实观察；新增示例标记仅告警 | `F_EXAMPLE_ERASED`、`W_EXAMPLE_ADDED` |
| 序次 | 中英文序次词（首先/其次/再次/最后/第一…/firstly/secondly/finally…）按出现顺序记录序号；步骤顺序颠倒即失败；删去部分序次为简化告警，新增序次为告警 | `F_ORDER_REVERSED`、`W_ORDER_SIMPLIFIED`、`W_ORDER_ADDED` |
| 语言一致 | 改稿主体语言与原文不一致（中文段被改写成英文或反之） | `F_LANGUAGE_MISMATCH` |
| 空稿 | 改写为空或仅空白 | `F_EMPTY` |
| 缺失草稿 | 某编号目标无草稿（整个 case 级） | `F_MISSING_DRAFT` |

### 4.2 软保护与质量告警（触发 `needs_review`，不判失败）

- `W_EVIDENCE_WEAKENED`：证据/引文所在句被弱化或引用支撑变弱。
- `W_TENTATIVE_REMOVED`：原文 tentative 表述消失但未升级为完成态。
- `W_HEDGE_ADDED`：改稿比原稿多出限定词（可能稀释结论）。
- `W_LOW_INFORMATION_RECALL`：把原稿中可删除的 AI 套话屏蔽后，剩余信息单元在改稿中的保持率低于 `masked_recall_min`（默认 0.55）；比全量内容保持率更贴近“去套话后是否丢信息”。
- `W_ORDER_SIMPLIFIED` / `W_ORDER_ADDED`：序次词被部分删减（但仍保持相对顺序）或新增。
- `W_CONDITION_ADDED` / `W_COMPARATOR_ADDED` / `W_DEFINITION_ADDED` / `W_EXAMPLE_ADDED`：改稿新增原稿没有的条件、比较基准、定义或示例标记，需核对是否改变语义。
- `W_CAUSAL_ADDED` / `W_CONSEQ_DROPPED` / `W_CONSEQ_ADDED` / `W_CONTRAST_ADDED`：新增因果、丢失或新增结果连接、新增转折，需核对论断关系是否改变（原文转折被删不告警）。
- `W_HIGHLIGHT_UNCHANGED`：未解决的高亮句在改稿中仍逐字原样出现（`highlights.unresolved`/`pending_review` 列出）；`kept` 目标豁免。即使 tell 分已降，也应改写或删除高亮句本身。
- `W_UNCHANGED_TELLS`：未改写且仍残留高于阈值的 AI 特征。
- `W_RESIDUAL_TELLS`：已改写但仍残留不可删除或未清理的 tell。
- `W_TELL_ADDED`：改写后 tell 分值反升。
- `W_NO_IMPROVEMENT` / `W_WEAK_IMPROVEMENT`：tell 降幅为 0 或低于 `min_tell_drop_ratio`。
- `W_LENGTH_OUTLIER`：长度比超出 `[length_ratio_min, length_ratio_max]`。
- `W_LOW_CONTENT_RECALL`：内容单元保持率低于 `content_recall_min`。

### 4.3 verdict 判定

任一 `F_*` → `fail`；无失败但有 `W_*` → `needs_review`；均无 → `pass`。原样保留且满足保留阈值时可直接 `pass`（但若 tell 高于保留阈值仍原样则 `W_UNCHANGED_TELLS`）。

## 5. 论断强度阶梯（只许持平或降低，不许升级）

```
外推（可推广到其他条件/工程）  ← 禁止升级；原稿无限外推应降级到数据支持范围
   ↑
因果（导致/决定/充分表明/clearly demonstrates）
   ↑
相关/描述（相关/伴随/呈现/descriptive）
   ↑
初步观察（初步监测显示/suggest/may/tentative）
   ↑
计划（拟/尚需/尚未开展/plan/not yet）
```

- 原稿处于“计划/初步/相关”，改稿不能落到更高层级。
- 删除套话时，保护“只能作为解释候选”“不能据此判断因果关系”“尚需后续检验”“可能不适用”等边界句。
- 原稿没有的“因果”“首次”“全部”等断言，不得新增。
- 过度断言降级（如“可推广到所有酸性土壤”→“可推广到供试酸性土壤”）是期望行为：丢失类检查屏蔽了原稿的过度断言区间，不会因此报 `F_SCOPE_DROPPED`；但不得引入新的范围词（`F_SCOPE_ADDED`）。

## 6. 原样保留（keep-as-is）规则

- 若目标段落 tell 分值 < `keep_threshold`（默认 8.0），原样保留并 `pass`，`action=keep`，`reason_if_kept` 写明 tell 分值。
- 若 `note` 明确允许保留且 tell 分值 < `keep_hint_threshold`（默认 18.0），也允许原样保留并 `pass`。`KEEP_HINT_RE` 只认明确的保留指令：原样保留/保持原样/保持不变/原封不动/无需改动/无需修改/不做改动/不做修改/可原样/可保留/保留原文/不改动/直接保留/keep as is/keep it as is/keep it unchanged/leave as is/leave unchanged/unchanged/no change/can be kept/retain as is；笼统的“请优化/可适当调整”不算保留指令。`rw_io` 把 `instructions` 按 `。；;` 与换行切分，仅将命中上述用法的片段归属到其中出现的 E 编号，写入 `note` 与 `plan.targets[].keep_hint_in_note`。
- 不满足上述条件却原样返回 → `W_UNCHANGED_TELLS` → `needs_review`。
- 保留时仍须写 `reason_if_kept`，不能留空；`kept` 目标豁免 `W_HIGHLIGHT_UNCHANGED`。

## 7. 逐处改动对照 `edit_map`（rw_diff）

`verify_target` 为每段生成 `edit_map`（组装结果写入 `deliverables[].edit_map`）：

- `sentence_alignment`：按句对齐原稿与改稿，每项含 `original_index`、`rewrite_index`、`status`（`same`/`modified`/`removed`/`added`）、`similarity`、原/改句文本。
- `edits[]`：基于字符级 diff 与合并相邻操作，每项含 `op`（`delete`/`insert`/`replace`）、`original_span`（`[i1,i2]` 半开区间）、`rewrite_span`（`[j1,j2]`）、`original`、`rewrite`、`rules`（该区间覆盖的原稿/改稿 tell 规则 ID）、`protected_kinds`（触及的保护项类型，如 `numbers`、`citation`、`terms`、`quote`、`locked`、`direction`、`negation` 等）、`reason`（中文理由；优先来自规则指令，其次说明保护项或通用编辑理由）。
- `edits_total`：合并后的改动总数；`truncated`：是否超过 `edit_map_limit`（默认 40）；`edits` 最多输出该上限条，`edits_total` 仍为真实总数。
- `stats`：`sentences_original`、`sentences_rewrite`、`sentences_modified`、`sentences_removed`、`sentences_added`、`edits_total`、`deleted_chars`、`inserted_chars`、`unchanged_ratio`、`protected_touch_count`。
- `protected_touch_count` 仅表示改动区间与某个保护项区间重叠（需对照 `protected_kinds` 与 `unresolved` 复核）；是否构成保真失败由 `F_*` 判定，二者不混用。

## 8. `assets/policy.json` 键说明

| 键 | 默认 | 含义 |
| --- | --- | --- |
| `policy_version` | `rw-policy-v3` | 写入结果快照与 `run_record.config`/`process`，便于追溯 |
| `keep_threshold` | 8.0 | 低于该 tell 分值可原样保留 |
| `keep_hint_threshold` | 18.0 | note 明示可保留时的上限 |
| `min_tell_drop_ratio` | 0.2 | 改写后 tell 相对降幅低于此值告警 |
| `length_ratio_min` / `length_ratio_max` | 0.45 / 1.4 | 改稿/原稿字符长度比允许区间 |
| `content_recall_min` | 0.5 | 全量内容单元保持率下限 |
| `masked_recall_min` | 0.55 | 屏蔽可删套话后的信息单元保持率下限（`W_LOW_INFORMATION_RECALL`） |
| `edit_map_limit` | 40 | 每个目标 `edit_map.edits` 的最大输出条数（超出时 `truncated=true`） |
| `extra_terms` | `[]` | 额外需要逐字保留的领域术语 |
| `status_vocabulary` | `[成功, 部分完成, 无法判断, 失败]` | 外层 status 词表 |
| `notes` | 说明文案 | 写入 `evidence.policy_snapshot.notes`；提示 `W_HIGHLIGHT_UNCHANGED`（高亮未消解，原样保留须命中 keep 提示并说明理由）与 v3 新增的公式/代码/链接、否定类型、因果/结果/转折连接与适用边界核对 |

## 9. 工具无法自动核对、必须靠作者复核的事项

- 等义改写是否语义等价、是否引入原文没有的暗示；
- 引文是否真实存在、是否支持该句（工具不联网）；
- 公式/行内代码/链接与 DOI 只做字符表层比对：不推导移项、约分、等价变换（`F_FORMULA_CHANGED`），链接只核对是否原样出现、不验证可访问性（`F_URL_CHANGED`）；未列出的单位写法同样按表层；
- 否定类别、因果、结果、转折与适用边界依赖中英文词表（如“不能/无法”、例外“除…外”、“未发现/尚未/缺乏”、仅/只用于/仅适用于…），词表外的迂回表达可能漏检；`W_HIGHLIGHT_UNCHANGED` 只检查未解决高亮句是否逐字残留，不判断改写是否到位；
- 英文拼写数字（three、twelve…）与规则未覆盖的中文数词/分数/约数；
- 领域术语若不在缩写/引号/`extra_terms` 中，可能未被保护，需人工通读；
- 屏蔽式信息保持率仍基于字符/词单元的表面重合，同义替换过多会提示 `W_LOW_INFORMATION_RECALL`，需人工判断是否真的丢失信息。
