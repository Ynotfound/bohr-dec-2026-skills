---
name: writing-hedging-prevent
description: 科研写作｜讨论起草中的冗余防御性表达预防。把研究记录、带证据状态的提纲与风格要求转成可直接交付的论文讨论正文与符合输出契约的 result.json；只保留有来源许可的科学限定，阻止把待核实或未报告信息写成研究缺陷，也阻止空泛的防御性套话与因果夸大，并附带确定性的 lint、构建自查与朴素基线对照。
keywords: scientific writing, discussion drafting, hedging prevention, evidence status, limitations, reproducibility, contract compliance
---

# 科研写作：讨论起草中的冗余防御性表达预防

## 适用场景

- 输入一份 case JSON（研究记录 + 带来源状态的提纲 + 风格/范围要求 + 输出契约），产出一篇完整的科研论文 Discussion 正文与 `result.json`。
- 典型误用：把“待核实的问题”或“记录未报告的信息”写成研究局限/缺陷；给已核实结果堆“可能/或许/存在一定局限性/尚需更多研究”等空泛防御句；在横断面等非因果设计中写因果动词；把提纲外的限制或未提供的数字写进正文。
- 本 Skill 以“许可（license）”为核心：只有提纲中标为设计边界/真实局限的条目与研究记录中的边界句，才授权对应的限定主题；待核实与未报告条目不提供任何许可。
- 不处理：已有定稿的纯润色/改写、摘要/方法/结果等非讨论章节、PDF/DOCX/图片解析、材料之外的文献检索或事实补充；遇到这类请求应如实说明范围，不编造内容。

## 输入与输出

- 输入：`/input/case.json`，也可能是 `/input/cases/C0X/input.json`（脚本既接受 case 文件，也接受其所在目录，会自动定位 `case.json`/`input.json`；同目录 `materials/` 与 case 中的相对文件引用会自动读入，`--input-dir` 可显式指定补充材料目录）；字段形态见 `references/workflow.md`。
- 输出：`/app/output/result.json` 与 `/app/output/discussion.md`（正文逐字一致）；工作记录写入 `/app/work/`（`ledger.json`、`plan.json`、`draft.md`、`lint_report.json`、`plan_used.json`、`ledger_used.json`、`run_summary.json`）。`result.json` 保留 `output_contract` 声明的全部字段（保持声明顺序）并在最前带 `case_id`，另含 `status`、`uncertainty`、`needs_human_review`；案例未声明契约但公共 `common/output-requirements.md` 给出字段表、字段清单或 JSON 示例时，会自动提取字段（支持 `result` 等嵌套对象、`evidence`、`uncertainties`）并填充。若公共说明列出中文状态词（成功/部分完成/无法判断/失败），`status` 会自动用对应中文词。
- 规则细节：七种条目状态、对冲许可、标记语法、检查编码见 `references/rules.md`；字段发现、契约映射、异常与限制见 `references/workflow.md`。

## 快速开始

```bash
S=/skills/weekly-skill
CASE=/input/case.json
mkdir -p /app/work /app/output
python3 -B "$S/scripts/hedging.py" inspect "$CASE"
python3 -B "$S/scripts/hedging.py" ledger "$CASE" --out /app/work/ledger.json
python3 -B "$S/scripts/hedging.py" plan "$CASE" --ledger /app/work/ledger.json --out /app/work/plan.json
# 按 /app/work/plan.json 起草带标记草稿 /app/work/draft.md，然后：
python3 -B "$S/scripts/hedging.py" lint "$CASE" --ledger /app/work/ledger.json --plan /app/work/plan.json --draft /app/work/draft.md --out /app/work/lint_report.json
python3 -B "$S/scripts/hedging.py" build "$CASE" --ledger /app/work/ledger.json --plan /app/work/plan.json --draft /app/work/draft.md --out /app/output --report-dir /app/work
python3 -B "$S/scripts/hedging.py" verify "$CASE" --ledger /app/work/ledger.json --plan /app/work/plan.json --draft /app/work/draft.md --out /app/output
python3 -B "$S/scripts/hedging.py" demo /app/work/demo   # 一键运行虚构样例（自检）
# 若实际路径不同：C=$(find /input -maxdepth 4 \( -name input.json -o -name case.json \) 2>/dev/null | head -1)，再令 CASE="$C"；也可直接把案例目录（如 /input/cases/C01）或 /input 传给脚本
```

## 工作流程

1. `inspect`：确认 case_id、提纲条数、字数范围、语言、契约字段。
2. `ledger`：生成材料台账——条目状态与角色、记录边界句 RLxx、记录阴性句 RNxx、设计判断 `causal_allowed`、许可主题 `licensed_topics`。
3. `plan`：生成计划——必需项、可选补充项、省略项、角色与语气提示；可按需修改（例如显式 `contract_values`）。
4. 起草 `/app/work/draft.md`：先读 `plan.json` 的 `items[]`（`role`、`must_include`、`omit`、`note`、`allowed_modality`），按下方「成稿铁律」逐条落句，每句一个标记（写在句末标点前，如 `……[O01:F]。`）：
   - `[O01:F]` 事实(finding)、`[O01:N]` 阴性(negative)、`[O05:B]` 边界(boundary)、`[O03:Q]` 待核实问题(open_question)、`[O06:R]` 未来建议(future)，`[C]` 为背景/衔接句。
   - 必须项（`must_include` 且未 `omit`：已核实事实、阴性结果、设计边界）每条至少一句并带标记；`omit` 的条目（未报告/状态不明）绝不写入。
5. `lint`：读取 `findings` 的 `code/severity/sentence/detail`，按 high -> medium -> low 改草稿（改正文，不删必需项、不改小 plan）；high 未清零不进入交付，尽量让 medium 也为 0。
6. `build` + `verify`：`build` 写到 `/app/output` 与 `/app/work`，`verify` 在临时目录重建并逐字节核对；不一致必须排查（通常是 build 后又改了草稿），重新 `build` 再 `verify`。
7. 交付与回复：确认 `/app/output/result.json` 与 `/app/output/discussion.md` 已落盘且正文一致；**最终回复先逐字粘贴成品正文（与 result.json 的 discussion 完全一致、无任何 `[...]` 标记），正文内不附来源表、自评表或 lint 计数**；正文后另起一段用 2–3 行客观列出运行记录：case_id、status、字数/要求区间、必需条目覆盖（如 4/4）、high/medium/low 计数、verify 是否一致、已写文件与两输出 sha256 前 16 位（见 `/app/work/run_summary.json`）、主要 uncertainty；过程明细留在 `/app/work/` 供执行器回查。

## 成稿铁律（按此写讨论正文）

- 结构与边界：开门见山，用连贯段落按计划顺序组织（发现/阴性 -> 设计边界 -> 待核实问题 -> 具体未来建议）。可用一句 `[C]` 总起，但只写材料中的事实（如研究设计、样本量）；不写提纲外的背景意义、机制解释或文献对比。禁止小标题、列表、表格、来源表/自评表。
- 已核实发现与阴性结果：直陈结论，保留材料中的数字、区间、效应量与限定语。观察性/横断面设计用“与…相关/呈正相关/关联”，禁用“导致/改善/提高/降低/证明/使得”。禁止在发现句加“可能/或许/似乎/一定程度上/提示/存在局限/应谨慎解读/尚需更多研究”。
  - 正例：“绿地暴露最高三分位组平均睡眠时长为 7.1 小时（95% CI 6.8–7.4）。”“未观察到绿地暴露与入睡困难之间的显著关联（OR 1.04，95% CI 0.86–1.26）。”
  - 反例：“绿地暴露可能有助于改善睡眠时长，但尚需更多研究。”
- 设计边界：只写提纲或研究记录明确写出的边界，写成具体限定句，沿用记录中的范围与数字。
  - 正例：“横断面设计只能反映同一时点的关联，不能确立因果方向；样本仅来自单一城市的两个社区，年龄范围为 18–65 岁。”
  - 反例：“本研究存在一定的局限性，结果应谨慎解读。”
  - 记录没提的主题（混杂、样本量、外推、测量误差、随访时长等）一律不添加。
- 待核实问题：写成明确的未知/问句，如“其他因素（如工作压力）是否会混杂这一关联，现有记录尚无法回答。”绝不写成“未测量…是一项局限/存在偏倚/可能影响结果”。句式拿不准时宁可省略该句（非必需项）。
- 未报告与状态不明：不写入正文；确需作者确认的事项写入 `uncertainty`，不要为凑字数添加限制。
- 未来建议：写提纲给出的具体方向（如“后续研究可采用纵向追踪设计，并结合客观睡眠测量验证时间顺序”），不用“值得进一步研究/尚需更多研究”等泛泛呼吁。
- 数字与范围：只使用材料中出现的数字，不改写数值与单位；字数瞄准要求区间中部（要求 250–400 字就写 300–350 字）；只有下限时写到下限以上约 10%–20%，只有上限时写到上限的 85%–95%，避免压在边界上被不同计数口径判越界；以 lint 报告的 `word_count` 为准；遵守语言、无小标题、无来源表等约束。
- 标记与编译：标记写在句末标点之前（`……[O01:F]。`）；写在句号之后（`……。[O01:F]`）虽能把标记归并到前一句并去掉多余标点，但容易错位，不要依赖；`build` 会剥离全部标记，成品正文不得残留 `[...]`。
- 自查清单：`lint` 的 high=0、medium 尽量=0；`coverage.missing` 为空；`word_count` 在区间内；语言/标题/表格检查通过；`verify` 一致；`discussion.md` 与 `result.json` 正文一致。`status` 由检查结果自动推导（complete/partial/needs_review），不要手工改成 complete 掩盖 high/medium；确有未决事项写入 `uncertainty`。
- 最后手段（兜底）：只有脚本确实无法运行（缺少 Python 或输入损坏到无法解析）时，才直接从材料起草并手写 `/app/output/result.json`（保留 `case_id` 与全部契约字段，正文纯净无标记）和 `/app/output/discussion.md`，并在 `uncertainty` 写明脚本未运行的原因；不要因为省事跳过脚本流程，不要编造材料或检查结果。

## 资源、版本与复用

- 版本与来源：规则版本 `whp-rules-v1`（与 `references/` 同步）；本 Skill 依据公开题面 v0.10.10 与案例包 v0.10.5 自建，全部规则、词表与样例为本包原创，无外部数据、无个人凭据、无网络依赖。
- 依赖：Python 3.10+ 标准库；模块分工见 `SUBMISSION.md`；`scripts/hedging.py` 为唯一入口，可从任意 cwd 调用；输出 UTF-8 无 BOM、确定性（无时间戳/随机）。
- 复用新案例：`load_case` 自动做字段发现与别名归一（提纲、研究记录、文体范围要求、输出契约的常见形态与相对文件引用），并向上查找 `common/output-requirements.md`；也可把案例文件所在目录直接传给 CLI。若状态判定或许可主题与材料不符，在 `plan.json` 中修正 `items[].role/must_include/omit`、`licensed_topics`、`causal_allowed`、`word_range` 后重跑 `lint/build/verify`；`contract_values` 可显式覆盖契约字段；`evaluate` 可对照朴素草稿与成品；`demo` 用虚构样例自检。

## 主要检查（摘要）

- high：待核实/未报告写成缺陷（UNVERIFIED_AS_DEFECT）、未许可缺陷（UNLICENSED_DEFECT）、必需条目缺失（REQUIRED_ITEM_MISSING）、编造数字（FABRICATED_NUMBER）、标记未知/角色与状态不符（TAG_UNKNOWN / ROLE_STATUS_MISMATCH）、空正文或残留标记（EMPTY_BODY / RESIDUAL_MARKER），以及显式标记角色上的防御表达（HEDGE_ON_FINDING）、未许可主题限定（UNLICENSED_TOPIC）、空泛套话/语气词（UNLICENSED_BOILERPLATE）、因果夸大（CAUSAL_OVERCLAIM）。
- medium：字数越界（WORD_COUNT_OUT_OF_RANGE）、语言不符（LANGUAGE_MISMATCH）、出现小标题或来源/自评表（STYLE_HEADING_NOT_ALLOWED / BODY_CONTAINS_SOURCE_TABLE），以及未标记推断或 untagged/context 角色上的上述防御类编码（HEDGE_ON_FINDING / UNLICENSED_TOPIC / UNLICENSED_BOILERPLATE / CAUSAL_OVERCLAIM）。
- low：带标记草稿中的未标记句子（UNTAGGED_SENTENCE）。
- 完整编码、严重度与修正建议见 `references/rules.md` 第 5 节。

## 复核与异常

- `needs_human_review` 在以下情况为 true：状态不是 complete、存在 ambiguous 条目或计划显式设 `needs_human_review=True`。`status`：high>0 -> needs_review；仅 medium -> partial；全 0 -> complete。若公共说明给出中文状态词（成功/部分完成/无法判断/失败），`result.json` 的 `status` 会本地化为对应中文词，lint 报告内部仍用英文状态；契约含 `evidence` 字段时填入 lint/字数/覆盖/限定的自检摘要。
- 输入不存在、JSON 损坏、JSON 顶层不是对象、计划或参数文件缺失等：CLI 在 stderr 打印 `error: <原因>` 并以退出码 2 结束，不产生半成品。
- `lint` 有 high 时退出码 1；`verify` 不一致退出码 1；`demo` 仅在成品 high=0 且 verify 一致时退出码 0。
- 传入目录且其中同时存在多个案例时，CLI 会报错并列出候选，请改为直接传具体 case 文件。

## 合成示例（虚构）

- `assets/synthetic_case.json`、`assets/naive_draft.md`、`assets/curated_draft.md` 全部为自造虚构样例（虚构城市与数据，仅用于演示，不代表真实研究或官方评分）。
- 自测对照（运行 `demo`）：朴素模板草稿 high=3 / medium=10、必需条目覆盖 3/4、套话 8 处、编造数字 1、因果夸大 1、待核实写成缺陷 1；按计划起草的成品 high=0 / medium=0 / low=0、必需条目覆盖 4/4、仅 1 处已许可限定、字数 263（要求 250–400）、verify 一致。

## 已知限制

- 规则基于中英文正则与词元重合，不做语义理解；反讽、复杂从句或高度改写可能漏检/误报，high 项应人工确认。疑问框架的待核实句（含“是否/会不会/有没有”等问法）可豁免缺陷/topic 判定；写成陈述式缺陷断言（如“本研究存在…局限”）仍判 high。
- 仅支持中文与英文文本；不解析 PDF、DOCX、图片；数字检查只验证“是否在材料中出现”，不核对数值一致性。
- 从 `output-requirements.md` 推断契约字段依赖字段表、JSON 示例或字段清单等常见写法；非标准写法可能识别不全，此时以 case 的 `output_contract` 为准，必要时用 `plan.contract_values` 显式补值。文件名 token（如 `discussion.md`、`result.json`、`notes.txt`）因扩展名在过滤表内，不会被当作点号嵌套字段；`result.discussion` 这类点号字段仅在父字段类型为 `object` 时归并，不会污染字符串字段。
- 尚未接触官方评测用例；自测数据均来自自造样例。
