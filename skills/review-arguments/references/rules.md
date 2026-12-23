# 审查规则与判定表

本表是 `scripts/ra_core.py` 与 `scripts/ra_rules.py` 的实现依据。规则是确定性的文本启发式：先定位再判定，每条问题必须绑定原文句子摘录；无法从文本确认的条目不报“事实错误”，改列 `needs_review`。

## 1. 章节角色

| 角色 | 识别标题（大小写不敏感，中英文） | 用途 |
| --- | --- | --- |
| abstract | abstract, summary, 摘要 | 主张与数字对照 |
| introduction | introduction, background, 引言, 引言与背景 | 承诺与目标 |
| methods | methods, materials and methods, methodology, experimental, 方法, 材料与方法 | 设计与统计口径 |
| results | results, findings, 结果 | 证据与交付 |
| discussion | discussion, 讨论 | 推理、比较、机制 |
| conclusion | conclusion, conclusions, 结论 | 最终结论强度 |
| limitations | limitations, limitation, 局限 | 保护与披露 |

未识别标题时整篇归为 `body`；缺失章节记入 `unchecked`，不视为作者错误。

## 2. 句子分类与保护（降低误报）

先判定保护类别，保护句不进入 R1/R5/R6 缺陷规则，只记录在 `guards[]`：

- `hypothesis`：`we hypothesize`, `we hypothesised`, `assuming`, `we assume`, `假定`, `假设`, `若`, `if` 开头的条件句。
- `counterfactual`：`would`, `could have`, `had we`, `反事实`, `若能`。
- `control`：`control group`, `negative control`, `placebo`, `对照组`, `空白对照`。
- `cited_claim`：句中出现引用标记（`[12]`、`(Smith et al., 2020)`、`作者等`）且主语为他人/`it has been reported`、`has been shown`、`reported that`；只进入引用支持检查（R2），不当作作者主张。
- `limitation`：位于 limitations 章节或含 `limitation`, `caveat`, `局限` 的句子，视为作者已披露，不再报“未说明局限”。

## 3. 规则表

| 规则 | type | category | 触发条件 | 默认严重度 |
| --- | --- | --- | --- | --- |
| R1 design_overreach | evidence_gap | 证据不足 | 作者主张含因果/必然/确定词（`prove`, `demonstrate`, `causes`, `confirms`, `always`, `never`, `guarantees`, `证明`, `导致`, `必然`），但方法章节显示为观察/横断面/问卷/相关性设计，或无实验/干预证据 | critical 若位于摘要/结论且含主结论；否则 major |
| R2 citation_support | citation | 证据不足 | cited_claim 声称强结论；若提供引用文本且与转述句实词重叠过低则报 major；无引用文本则 `needs_review` | major / needs_review |
| R3 promise_not_delivered | consistency | 论证断裂 | 引言/摘要的目标句（`we aim`, `we investigate`, `this study examines`, `本文旨在`, `研究`）按 and/和/、分句后，关键词在 Methods/Results 覆盖率 < 0.75 且分句至少 2 个实词 | major |
| R4 cross_number_mismatch | consistency | 统计/事实口径 | 摘要、方法、结果、结论中同一指标（如 N、样本量、主要数值）字面不同；数字仅在摘要出现而正文完全未出现 | critical 若涉及主结论方向或样本量；否则 major |
| R5 direction_mismatch | consistency | 推理/事实 | 摘要或结论的方向词（increase/decrease/higher/lower/上升/下降）与结果章节报告的方向相反，且涉及同一术语 | critical |
| R6 causal_language_in_correlational_discussion | reasoning | 推理跳跃 | 讨论/结论用因果表述描述只能说明相关性的设计（且句中未含因果限定 `associated`, `correlated`, `可能`, `may`, `suggest`） | major |
| R7 unsupported_comparative | reasoning | 推理跳跃 | 比较级（`better`, `higher than`, `优于`, `显著高于`）没有出现对照/基线词，也不在方法描述对照 | minor |
| R8 stats_reporting | norm | 规范/统计报告 | 宣称 `significant`/`显著` 的句子缺少检验量、p 值、效应量或区间（`p <`, `p =`, `CI`, `d =`, `η²`, `置信区间`）；纯布尔合规检查，不重算 | minor |
| R9 limitation_missing | norm | 规范 | 存在因果或强主张但全文无 limitations 章节/披露句；仅作建议性意见 | minor |
| R10 numeric_abstract_only | consistency | 证据不足 | 摘要中的定量结果在结果章节找不到同一数字或同量级表达；需人工确认是否改写（`needs_review` 优先） | needs_review |

## 4. 主张强度与降级建议

| 原表述线索 | 强度 | 可执行替换（示例） |
| --- | --- | --- |
| prove, demonstrate, confirms, guarantees, 证明, 必然 | certain | `is consistent with`, `suggests`, `与…一致` |
| causes, leads to, due to, drives, 导致, 引起 | causal | `is associated with`, `may contribute to`, `与…相关` |
| significantly higher/better, 显著优于 | comparative | 补报效应量与区间，或写明比较对象与检验 |
| novel, first, 首次 | novelty | 补文献检索范围与日期，或改为 `in this dataset` |

每条建议必须包含：引用原句片段、具体改法（降级词/补何证据/改哪句）、验证方式（复核哪一节）。禁止只写“建议补充论证”。

## 5. 严重度判据（可在报告中解释）

- `critical`：直接动摇主结论或使结论方向/样本量与数据相反；需在修订前解决。
- `major`：影响核心主张的证据支撑或跨章节对应；可定位并修订。
- `minor`：报告规范、比较基线、建议性完善，不改变主结论。
- `needs_review`：文本证据不足以判定（引用原文不可得、数字需对照原表），必须由人工复核，不冒充结论。

## 6. 已知边界

- 只处理可打印文本；扫描版、空文本、非 UTF-8 进入异常处置。
- 数字/方向检查基于字面与词表，近义改写、单位换算和表格数值需人工确认（转 `needs_review`）。
- 本技能不重算统计、不做查重与文献真实性核验；引用支持以提供的引用文本或摘要为限。
