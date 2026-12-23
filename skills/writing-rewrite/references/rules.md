# 改写规则与保真不变量（rw-policy-v1）

本文件是 `scripts/rw_tells.py`、`scripts/rw_protect.py`、`scripts/rw_verify.py` 与 `assets/policy.json` 的规则说明，供改写时查阅。版本号见 `assets/policy.json` 的 `policy_version`。

## 1. 目标与权衡

保真改写的总分按工作假设为 `T = 0.4R + 0.2V + 0.4S`：

- R（保真，0.4）：R1 事实/术语 30、R2 引文/证据/论断强度 25、R3 AI 特征清理 35、R4 交付/可核对性 10。
- 保真错误（R1/R2 级别）代价远高于少改一处套话：任何 `F_*` 失败都判 `fail`，宁可保留一处残留特征，也不冒改动事实的风险。
- V（可验证性，0.2）与 S（风格/效果，0.4）都要求交付“可替换、可核对、成段”的改写。

因此本 Skill 的顺序是：先抽保护项 → 再删/换 AI 特征 → 核对 → 复核长尾语义。

## 2. AI 特征目录（tells-v1）

类别顺序固定为 `boilerplate → repetition → mechanical → hedge_vague → overclaim`。

| 类别 | 中文标签 | 典型规则 ID（示意） | 处理方式 |
| --- | --- | --- | --- |
| boilerplate | 套话/背景铺垫/意义拔高 | `zh_worth_noting`、`zh_background`、`zh_significance`、`zh_insight`、`zh_foundation`、`zh_summary`、`zh_obvious`、`en_worth_noting`、`en_background`、`en_significance`、`en_insight`、`en_summary`、`en_delve`、`en_landscape` | 多为可直接删除的整块铺垫；删后必须仍是完整句 |
| boilerplate（不可直删） | 角色/地位类断言 | `zh_role`、`en_role` | `deletable=false`：不能一删了之，需重写整句并保留原有信息，残留时计入 `W_RESIDUAL_TELLS` |
| repetition | 同义反复/换句话重述 | `zh_paraphrase`、`en_paraphrase`、动态规则 `rep_similar_sentence` | 删除重述句或重述部分；近重复句判定基于内容单元包含率 ≥ 0.65 且长度约束，权重 1.2 |
| mechanical | 机械衔接、名物化、冗词 | `zh_sequence`、`zh_further`、`zh_nominal`、`zh_very`、`zh_effective`、`en_sequence`、`en_notonly`、`en_wordy1`–`en_wordy4` | 删除或按 `swap` 词表替换（如 in order to → to、由于…→因为） |
| hedge_vague | 空泛模糊限定 | `zh_to_extent`（在一定程度上 → 有所）、`zh_to_some_extent`、`zh_certain`（一定的/某种程度的 → 部分）、`en_to_extent` | 换成不弱化也不含糊的表述；**不得凭空减少限定强度** |
| overclaim | 夸大/绝对化 | `zh_overclaim`、`zh_major`、`zh_fully_prove`、`en_overclaim`、`en_prove`、`en_boost` | 删除夸大短语，保留证据与结论边界（相关系/不能判断因果等） |

### 打分与命中规则

- 每条命中带 `rule_id/category/lang/weight/deletable/swap/span/directive`。
- 段落 tell 分值：`min(100, 1000 * Σweight / max(units, 12))`，`units` 为段落内容单元数（中文二元组 + 英文小写词，去停用词），分值越高越需改写。
- 命中区间按起点排序，重叠时取先出现者，保证同一段文本只计一次。
- `soft_mask_spans` 给出可用于制作“软保护源文本”的区间：仅含可删除且不属于 `hedge_vague` 的命中，避免把限定词替换当成删除。

## 3. 改写指令

1. 只改编号段落（E01…）；未编号段落与 `locked_paragraphs` 一字不动。
2. 黄色高亮是修改目标，但允许调整同段相邻措辞以求通顺；不得改变任何受保护项（见第 4 节）。
3. `deletable=true` 的命中：能删则删；删除背景铺垫时保留其中的**非套话信息**（如缩写首次全称、样本量、条件、引用）。
4. `swap` 非空的命中：按词表替换，替换后仍须通过保护项核对。
5. `deletable=false` 的命中：重写整句（拆句、主谓宾重组、把评价改成事实陈述），不要直接删除承载的命题。
6. 删除后若导致重复标点、悬空连接词（“换句话说，”“值得注意的是，”）或残句，必须一并整理为完整、可独立替换进原文的段落。
7. 不得把定性结论改写成因果结论，不得把“计划/拟/尚需”改成“已完成/已证实”，不得把限定词（可能/初步/部分/有所/roughly/may/tentative）删掉或升级。
8. 语言保持与原文一致（中文段落用中文改写，英文段落用英文改写），术语、缩写、单位写法与原文一致。

## 4. 保真不变量

### 4.1 硬保护项（必须逐项保留；缺失或新增即 `F_*`）

| 项目 | 比对方式 | 失败码 |
| --- | --- | --- |
| 数字与单位 | 数字按 Decimal 规范化、单位统一写法（℃→°C、μ→u）后逐项匹配 | `F_NUMBER_MISSING`、`F_NUMBER_ADDED` |
| 引文 | 括号/叙述式引文抽取为规范化键（作者+年份/编号） | `F_CITATION_MISSING`、`F_CITATION_ADDED`、`F_CITATION_MOVED` |
| 引文归属位置 | 引文须紧邻其所支持的论断：以引文前 20 字符至后 2 字符为窗口，与对应句内容单元重合 ≥ 0.34；挪到句末或别句即判“移动” | `F_CITATION_MOVED` |
| 直接引语 | 引号内文本逐字比对 | `F_QUOTE_CHANGED` |
| 定位信息 | 章节/表/图/附录/年份定位词 | `F_LOCATOR_MISSING` |
| 缩写与配置术语 | 大写缩写、`extra_terms` 列表中的领域术语 | `F_TERM_MISSING` |
| 锁定片段 | 目标内 `locked` 文本必须原样出现（允许空白差异，仅告警） | `F_LOCKED_CHANGED`、`W_LOCKED_SPACING` |
| 研究状态 | 计划/待验证标记（拟、计划、尚未、尚需、下一步、plan/aim/intend/not yet…）与已完成/实证标记（已完成、实测、表明、证实、proves、results show…） | `F_STATUS_PLAN_ERASED`、`F_STATUS_UPGRADED` |
| 限定强度 | 限定词计数（初步、在一定程度上、有所、部分、可能、或许、有望、提示、暗示、roughly、partly、suggest、may、might、could、tentative…）只许持平或增加 | `F_HEDGE_REDUCED`、`W_HEDGE_ADDED`（新增）、`W_TENTATIVE_REMOVED` |
| 否定与例外 | 否定词计数（并不、并非、不能、不适用、未、not/no/never/without/cannot…）与例外结构（除…外）只许持平 | `F_NEGATION_DROPPED`、`F_NEGATION_ADDED` |
| 方向/作用 | `up`（升高/提高/上升/增加/增大/增多/延长/increase…）、`down`（降低/下降/减少/减小/回落/缩短/走低/decrease…）、`promote`（促进/有利于/推动）、`inhibit` | `F_DIRECTION_DROPPED`、`F_DIRECTION_ADDED` |
| 范围量词 | `all`（所有/全部/均/一律/每/all/every…）、`only`（只/仅/只能/only/solely…）、`some`（部分/一些/少数/若干/some/several/few） | `F_SCOPE_DROPPED`、`F_SCOPE_ADDED` |
| 空稿 | 改写为空或仅空白 | `F_EMPTY` |
| 缺失草稿 | 某编号目标无草稿（整个 case 级） | `F_MISSING_DRAFT` |

### 4.2 软保护与质量告警（触发 `needs_review`，不判失败）

- `W_EVIDENCE_WEAKENED`：证据/引文所在句被弱化或引用支撑变弱。
- `W_TENTATIVE_REMOVED`：原文 tentative 表述消失但未升级为完成态。
- `W_HEDGE_ADDED`：改稿比原稿多出限定词（可能稀释结论）。
- `W_UNCHANGED_TELLS`：未改写且仍残留高于阈值的 AI 特征。
- `W_RESIDUAL_TELLS`：已改写但仍残留不可删除或未清理的 tell。
- `W_TELL_ADDED`：改写后 tell 分值反升。
- `W_NO_IMPROVEMENT` / `W_WEAK_IMPROVEMENT`：tell 降幅为 0 或低于 `min_tell_drop_ratio`。
- `W_LENGTH_OUTLIER`：长度比超出 `[length_ratio_min, length_ratio_max]`。
- `W_LOW_CONTENT_RECALL`：内容单元保持率低于 `content_recall_min`。

### 4.3 verdict 判定

任一 `F_*` → `fail`；无失败但有 `W_*` → `needs_review`；均无 → `pass`。

## 5. 论断强度阶梯（只许持平或降低，不许升级）

```
外推（可推广到其他条件/工程）  ← 禁止升级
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

## 6. 原样保留（keep-as-is）规则

- 若目标段落 tell 分值 < `keep_threshold`（默认 8.0），原样保留并 `pass`，`action=keep`，`reason_if_kept` 写明 tell 分值。
- 若 `note` 明确允许保留（命中 `KEEP_HINT_RE`：原样/保留/不改/无需/保持不变/保持原样/keep as is…）且 tell 分值 < `keep_hint_threshold`（默认 18.0），也允许原样保留并 `pass`。
- 不满足上述条件却原样返回 → `W_UNCHANGED_TELLS` → `needs_review`。
- 保留时仍须写 `reason_if_kept`，不能留空。

## 7. `assets/policy.json` 键说明

| 键 | 默认 | 含义 |
| --- | --- | --- |
| `policy_version` | `rw-policy-v1` | 写入结果快照，便于追溯 |
| `keep_threshold` | 8.0 | 低于该 tell 分值可原样保留 |
| `keep_hint_threshold` | 18.0 | note 明示可保留时的上限 |
| `min_tell_drop_ratio` | 0.2 | 改写后 tell 相对降幅低于此值告警 |
| `length_ratio_min` / `length_ratio_max` | 0.45 / 1.4 | 改稿/原稿字符长度比允许区间 |
| `content_recall_min` | 0.5 | 内容单元保持率下限 |
| `extra_terms` | `[]` | 额外需要逐字保留的领域术语 |
| `status_vocabulary` | `[成功, 部分完成, 无法判断, 失败]` | 外层 status 词表 |

## 8. 工具无法自动核对、必须靠作者复核的事项

- 等义改写是否语义等价、是否引入原文没有的暗示；
- 引文是否真实存在、是否支持该句（工具不联网）；
- 中文数词（“三座”“百分之十”）与英文单词数字不在硬保护范围；
- 领域术语若不在缩写/引号/`extra_terms` 中，可能未被保护，需人工通读。
