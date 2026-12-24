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

## 输入与输出

- 输入：`/input/case.json`，也可能是 `/input/cases/C0X/input.json`（脚本既接受 case 文件，也接受其所在目录，会自动定位 `case.json`/`input.json`；同目录 `materials/` 与 case 中的相对文件引用会自动读入，`--input-dir` 可显式指定补充材料目录）；字段形态见 `references/workflow.md`。
- 输出：`/app/output/result.json` 与 `/app/output/discussion.md`；`result.json` 保留 `output_contract` 声明的全部字段（保持声明顺序）并在最前带 `case_id`，另含 `status`、`uncertainty`、`needs_human_review`。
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
# 若实际路径不同：先定位 case，例如 C=/input/cases/C01/input.json；也可直接把目录 /input/cases/C01 传给脚本
```

## 工作流程

1. `inspect`：确认 case_id、提纲条数、字数范围、语言、契约字段。
2. `ledger`：生成材料台账——条目状态与角色、记录边界句 RLxx、记录阴性句 RNxx、设计判断 `causal_allowed`、许可主题 `licensed_topics`。
3. `plan`：生成计划——必需项、可选补充项、省略项、角色与语气提示；可按需修改（例如显式 `contract_values`）。
4. 起草 `draft.md`：按计划写讨论正文，每句用标记标明依据与角色：
   - `[O01:F]` 事实(finding)、`[O01:N]` 阴性(negative)、`[O05:B]` 边界(boundary)、`[O03:Q]` 待核实问题(open_question)、`[O06:R]` 未来建议(future)，`[C]` 为背景/衔接句。
   - 已核实事实直接陈述、不加防御；阴性结果如实写“未观察到显著关联”；边界只写许可主题；待核实内容以问题/未知形式呈现，绝不写成缺陷；未报告信息不进入正文。
5. `lint`：按 high -> medium -> low 修正；high 未清零不进入交付。
6. `build` + `verify`：写出契约完整的 `result.json` 与干净正文，并在临时目录重建逐字节核对一致性。

## 起草要点（决定成稿质量）

- 结构：先用一两句背景/总起（`[C]`），再写已核实的发现（`[ID:F]`）与阴性结果（`[ID:N]`），再写有来源的设计边界（`[ID:B]`），然后以待核实问题（`[ID:Q]`）呈现未决疑问，最后写具体的未来建议（`[ID:R]`）。段落连贯，不使用小标题、表格、来源表或自评表。
- 已核实发现与阴性结果：直接陈述结论与材料中的数字/区间/效应量，保持原句强度；不加“可能/或许/似乎/一定程度上/存在局限/应谨慎解读/尚需更多研究”，观察性设计用“关联/伴随/相关”而非“导致/改善/提高/降低/证明”。
- 设计边界：只写提纲或研究记录里确实存在的边界与主题，沿用记录中的限定词；记录没提的主题（如混杂、样本量、外推）不要自行添加；不要用“存在一定的局限性”这类空泛句代替具体边界。
- 待核实问题：写成明确的未知/待核实问题，例如“其他因素是否会…尚不清楚，现有记录无法回答”；绝不写成“未测量…是一项局限/存在偏倚”等缺陷断言；待核实条目不提供任何限定许可。
- 未报告与状态不明条目：不写入正文；确需作者确认的事项写入 `result.json` 的 `uncertainty`，不要为凑字数添加限制。
- 未来建议：写提纲给出的具体方向（如纵向追踪、客观测量），不用“尚需更多研究/值得进一步研究”等泛泛呼吁。
- 数字与范围：只使用材料中出现的数字；字数落在要求区间内；遵守语言、无小标题、无来源表等约束。
- 标记位置：标记写在句末标点之前（如 `……[O01:F]。`），编译后正文不得残留任何 `[...]` 标记。
- 自查清单：`lint` 的 high 必须清零；`coverage.missing` 为空（包含全部必需条目）；`word_count`/语言/标题/表格检查通过；`verify` 一致。仍有未决问题时，如实把 `status` 设为 `partial`/`needs_review` 并在 `uncertainty` 说明，不得谎报 `complete`。
- 兜底：脚本不可用或输入结构异常时，直接从材料起草并手写 `/app/output/result.json`（保留 `case_id` 与全部 `output_contract` 字段，正文纯净无标记）和 `/app/output/discussion.md`，再按上述要点人工核对；不要放弃落盘，不要编造材料或检查结果。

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

- `needs_human_review` 在以下情况为 true：状态不是 complete、存在 ambiguous 条目或计划显式设 `needs_human_review=True`。`status`：high>0 -> needs_review；仅 medium -> partial；全 0 -> complete。
- 输入不存在、JSON 损坏、JSON 顶层不是对象、计划或参数文件缺失等：CLI 在 stderr 打印 `error: <原因>` 并以退出码 2 结束，不产生半成品。
- `lint` 有 high 时退出码 1；`verify` 不一致退出码 1；`demo` 仅在成品 high=0 且 verify 一致时退出码 0。
- 传入目录且其中同时存在多个案例时，CLI 会报错并列出候选，请改为直接传具体 case 文件。

## 合成示例（虚构）

- `assets/synthetic_case.json`、`assets/naive_draft.md`、`assets/curated_draft.md` 全部为自造虚构样例（虚构城市与数据，仅用于演示，不代表真实研究或官方评分）。
- 自测对照（运行 `demo`）：朴素模板草稿 high=3 / medium=10、必需条目覆盖 3/4、套话 8 处、编造数字 1、因果夸大 1、待核实写成缺陷 1；按计划起草的成品 high=0 / medium=0 / low=0、必需条目覆盖 4/4、仅 1 处已许可限定、字数 263（要求 250–400）、verify 一致。

## 已知限制

- 规则基于中英文正则与词元重合，不做语义理解；反讽、复杂从句或高度改写可能漏检/误报，high 项应人工确认。疑问框架的待核实句可豁免缺陷/topic 判定，若句式不含疑问/未知线索仍会按缺陷措辞检查。
- 仅支持中文与英文文本；不解析 PDF、DOCX、图片；数字检查只验证“是否在材料中出现”，不核对数值一致性。
- 尚未接触官方评测用例；自测数据均来自自造样例。
