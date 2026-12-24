---
name: writing-rewrite
description: >-
  科研写作保真改写 Skill：面向带编号段落（E01…）与黄色高亮/编辑说明的改写任务，用中英文 AI 特征目录 tells-v3（套话、空泛过渡、机械衔接、同义反复、空泛限定、过度断言）定位问题表达；在不动数字与单位、中文数词、公式与等式、行内代码、链接/DOI、引文及其归属位置、引语、术语、研究状态、限定、否定及其类型、方向、因果/结果/转折连接、适用边界、条件、比较基准、定义、示例状态、序次、范围量词与锁定片段的前提下，结合 rhythm_profile 与 highlight_goals 逐段改写，给出可直接替换的改写稿（replacements）、逐处可定位的 edit_map 与五组保真核对清单，输出符合 rw-policy-v3 统一契约的 result.json。提供 identity/naive/guarded/polish 规则改写与一键 run（自动发现输入/备注/草稿并落盘 plan、drafts_used、run_record），polish 仅为保真下限；附自造样例与 P01 公开开发材料复跑记录。English keywords: fidelity-preserving rewrite, AI-style detection, academic editing, claim strength, citation anchoring, edit map, deterministic verification, Chinese and English.
---

# 科研写作｜保真改写：AI 特征如何改得更好

## 必做流程（先看这里）

**最终交付必须是逐段撰写的改写稿，不能是规则占位稿。** 唯一主命令（零参数即 `/input` → `/app/output/result.json`、`/app/work`；也支持 `run <案例文件路径>`）：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py run
```

默认读取 `/input`（目录或文件），写出 `/app/output/result.json`、`/app/work/plan.json`、`/app/work/drafts_used.json`、`/app/work/run_record.json`。失败目标默认自动回退 `guarded`/`polish` 规则稿，输入声明 `output_contract` 时自动回填契约字段。**未写草稿时 `run` 只会产出 `polish` 规则占位稿（`drafts_used.json` 中 `source=polish_generated`），它只是保真下限，不得直接交付；必须按下述 4 步闭环撰写 `/app/work/drafts.json` 并重跑。**

必须完成的 4 步闭环（缺一不可；64 请求 / 900 秒预算内足够按题面指定案例逐个跑完 C01/C02/C03）：

```bash
# 0) 可选：定位输入（列出候选材料、辅助 docx、输出契约与推荐文件；多案例目录会列出候选并提示逐个指定）
python3 -B /skills/weekly-skill/scripts/rewrite.py locate /input
# 1) 首跑：自动发现输入（默认 /input，递归 4 层）、notes 与 drafts，写出 /app/work/plan.json 与阶段 result.json（多案例请显式传路径）
python3 -B /skills/weekly-skill/scripts/rewrite.py run
# 2) 必做：读 /app/work/plan.json（quality_bar、targets[].directives/highlight_goals/protections/rhythm/rewrite_steps），
#    按 references/rules.md 逐段撰写 /app/work/drafts.json（{"E01": "...", ...}），每个 highlight 都要消解
# 3) 重跑同一条 run（自动采用 work/drafts.json；不得交付 polish_generated 占位稿），再跑 contract 自检后交付
python3 -B /skills/weekly-skill/scripts/rewrite.py run
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json   # 输入路径按实际（/input/case.json 或题面指定案例文件）
```

- **硬性要求与交付前自检**：最终 `/app/work/drafts_used.json` 的 `source` 必须是 `auto`/`explicit`，不能是 `polish_generated`——`guarded`/`polish` 规则稿只用于保真下限与失败回退，不能替代撰写草稿。交付前逐项确认：① 已写 `/app/work/drafts.json` 并重跑 `run`；② `verify` 报告 `F_*`=0、`W_*` 已复核或改写；③ 每个目标的 `highlight_resolution.unresolved` 为空（或命中保留提示并写明理由）；④ `contract` 自检通过，`status` 与 `uncertainties` 如实；⑤ 未编号/锁定段落原文未动（`locked_paragraphs[].changed=false`）。
- **多案例选择**：`/input` 下有多个同名候选（`W_MULTI_CASE`）或 `locate` 列出多个案例时，零参数默认只处理排序首个（通常是 C01）；必须按题面指定的案例路径显式运行 `run <input.json 路径>`，逐个案例分别运行，不要混跑。
- **输入布局自适应**：`/input/case.json`、`/input/cases/C0X/input.json`、`/input/environment/cases/C0X/input.json`、包装 JSON（`{"docx": "xxx.docx"}`：含 `materials/` 相对路径、子目录按名查找、base64 内嵌 docx、按顺序尝试并跳过损坏引用、同目录唯一材料兜底）以及 docx/md/txt 均可；目录递归最多 4 层；多候选记 `W_MULTI_INPUT`/`W_MULTI_CASE`，`locate` 会列全。
- **语言/体裁/作者要求**：policy JSON 可写 `language`/`target_language`、`genre`/`register`/`locked_scope`/`author_requirements`；`run --policy policy.json` 语言不同则覆盖（`W_POLICY_LANGUAGE`），作者要求并入 `instructions` 并派生保留备注（`W_POLICY_REQUIREMENTS`）。
- **输出契约回填**：输入声明 `output_contract`（或附近 `output-requirements.md`）时，自动补齐契约字段（顶层与嵌套对象）并记录 `evidence.output_contract`（`mapped/filled/defaulted/coerced/unmapped`），默认值记 `U_CONTRACT_DEFAULT`；`check_contract` 同步校验字段与类型。
- **诚实兜底**：输入缺失、损坏或无法解析时，`run` 仍写出 `result.json` 与 `run_record.json`：`status=无法判断`（文件缺失/空目录）或 `失败`（解析失败），`result.deliverables=[]`、`result.error` 记错误码、`uncertainties` 记 `U_INPUT_*`/`U_NO_DELIVERABLES`，绝不编造内容，同时打印 `错误[...]` 并返回退出码 2；这类输出只保证诚实报告，不能当作改写交付。
- **顶层兜底与确定性**：`main` 捕获一切意外异常（`E_INTERNAL`）并写诚实兜底结果；纯标准库、离线、无随机、无时间戳，可从任意 cwd 运行。

## 何时使用

- 任务是“保真改写 / 去 AI 味 / 让科研段落更自然”，输入为编号段落（`E01`、`E02`…），段内有黄色高亮或编辑说明 `note`；
- 输入是 JSON（含嵌套 `task.payload`、`id→文本` 映射、段内 `<mark>`/`==…==` 标记）、Markdown/TXT（`<mark>`、`==高亮==`、`[E01]` 编号）或 DOCX（黄色高亮/底纹 + `E01` 编号前缀）；也支持“包装 JSON”（如 `brief.json` 只写 `{"docx": "manuscript.docx", "instructions": "..."}`，引用可为嵌套对象/列表），脚本按相对路径→同目录同名→子目录同名逐级解析材料，并从 `instructions` 为点名目标派生保留提示备注；
- 需要逐段交付“可直接替换的改写 + 逐处改动对照 + 保真核对清单”，保留未编号/锁定段落不动；
- 允许部分目标原样保留（如原文已清楚且 `note` 说明可保留），但须给出理由。

## 不适用

- 论文代写、编造数据或引文、翻译整篇稿件；
- 需要联网检索、外部数据库或大模型 API 的任务（本 Skill 完全离线、仅标准库）；
- 输入没有任何编号目标、且无法整理出目标段落时（脚本会以 `E_NO_TARGET` 等错误提示）。

## 核心设计（一句话）

先抽“不能动的”，再删“该去掉的”，最后逐处定位并核对：用确定性的中英文 AI 特征目录（`tells-v3`）打分定位套话、空泛过渡、机械表达、空泛限定与过度断言；同时把数字与单位、中文数词、公式与等式、行内代码、链接/DOI、引文及其归属位置、引语、定位、缩写/术语、研究状态、限定、否定及其类型（统计不显著/例外排除/不能无法/未发现缺乏）、方向/作用、因果/结果/转折连接、适用边界、条件/前提、比较基准、定义/命名、示例状态、序次、范围量词与锁定片段抽成硬/软保护项；改写只在保护项不丢失、不新增、不升级、语言不切换的前提下删除或替换 tell，并逐项消解 `highlights` 高亮表达、参考 `rhythm_profile` 调整句长与句首；核对器逐段输出 `pass / needs_review / fail`、五组保真核对清单与可定位的 `edit_map`（原/改区间、规则、保护项、理由、句子对齐与统计），逐段给出 `highlight_resolution`，必要时回退到 `guarded`/`polish` 规则下限稿。

## 目录结构

```
writing-rewrite/
├── SKILL.md
├── SUBMISSION.md            # 提交说明（好任务/好作品/好效果）
├── GITHUB_URL.txt           # 仓库地址 + SKILL.md 标记
├── LICENSE.txt              # MIT
├── agents/openai.yaml       # 可选展示元数据
├── assets/
│   ├── policy.json          # 阈值与版本（rw-policy-v3）
│   ├── demo_case_zh.json    # 自造中文合成样例（虚构，8 目标 + 2 锁定段）
│   ├── demo_case_en.json    # 自造英文合成样例（虚构，3 目标 + 2 锁定段）
│   ├── demo_case_adv.json   # 自造英文进阶样例（虚构，条件/示例/比较/引文锚点/序次）
│   ├── demo_case_stress.json# 自造中文压力样例（虚构，公式单位/中文数词/引语/定义）
│   ├── demo_drafts.json     # 四个样例的合格改写稿（curated）
│   ├── demo_drafts_flawed.json       # 中文样例植入缺陷草稿
│   ├── demo_drafts_flawed_more.json  # 进阶/压力样例植入缺陷草稿
│   ├── p01_dev_case.json    # P01 复跑样例（自造虚构教育学刊稿，9 目标 + 2 锁定段）
│   ├── p01_dev_drafts.json  # P01 样例的确定性草稿（E01 原样保留）
│   └── p01_dev_run_record.json # P01 样例 run 产出的运行记录原件
├── references/
│   ├── rules.md             # 特征目录、改写指令、F_*/W_* 不变量、polish 规则、保留规则、edit_map 说明
│   ├── contract.md          # 输入别名/嵌套与包装 JSON、run、草稿格式、result.json 契约、退出码
│   ├── workflow.md          # 运行手册、P01 复跑与异常处理
│   ├── p01_dev_run.md       # P01 复跑记录（M02：input/config/process/output/evidence/missing/status）
│   └── examples.md          # 中英文逐步改写示例（自造虚构）
└── scripts/
    ├── rewrite.py           # CLI 入口（run/locate/inspect/plan/draft/assemble/verify/contract/demo；零参数默认 run /input）
    ├── rw_io.py             # 输入读取（JSON/嵌套/包装 JSON/DOCX/MD/TXT）、别名、备注派生与草稿
    ├── rw_tells.py          # AI 特征目录 tells-v3、打分与 rhythm_profile
    ├── rw_protect.py        # 保护项抽取与保真比对（含公式/代码/链接、否定类型、因果/结果/转折、边界等）
    ├── rw_rewrite.py        # identity / naive / guarded / polish 规则改写器（_cue_ok、_sentence_case）
    ├── rw_verify.py         # 逐段核对、高亮消解、信息保持率、语言检查、契约检查
    ├── rw_diff.py           # edit_map：句子对齐、逐处改动定位与理由
    └── rw_result.py         # result.json 组装（replacements/locked_paragraphs/pending_review）、清单、状态推导
```

## 工作流程（run 落盘 → 读 plan → 写 drafts → 重跑核对 → 交付）

环境：Skill 位于 `/skills/weekly-skill`，输入在 `/input/`，输出 `/app/output/result.json`，中间文件 `/app/work/`；以 `/input/task.md`（若存在）为准。

```bash
mkdir -p /app/work /app/output
# 0) 可选：先列出 /input 下的候选材料、辅助 docx 与输出契约（多案例目录会提示逐个指定）
python3 -B /skills/weekly-skill/scripts/rewrite.py locate /input
# 1) 零参数主命令：自动发现输入（/input，递归 4 层）、notes 与 drafts，写出 plan/result/run_record
python3 -B /skills/weekly-skill/scripts/rewrite.py run
#   或指定具体案例文件/目录（位置参数等价于 --input，其余默认值不变）
python3 -B /skills/weekly-skill/scripts/rewrite.py run /input/environment/cases/C01/input.json
# 2) 必做：阅读 /app/work/plan.json（quality_bar、目标、protections、tell 命中、highlight_goals、rhythm、rewrite_steps）
# 3) 必做：按 references/rules.md 逐段撰写 /app/work/drafts.json（{"E01": "...", ...}），每个 highlight 都要消解；不得照抄 polish 占位稿交付
# 4) 重跑 run（自动采用 work/drafts.json；失败目标默认自动回退 polish 规则稿），核对 verify 报告（F_* 必须为 0）与 drafts_used.source 后再交付
python3 -B /skills/weekly-skill/scripts/rewrite.py run
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

`run` 的行为：默认参数即 `/input` → `/app/output/result.json`、`/app/work`，所以 `python3 -B /skills/weekly-skill/scripts/rewrite.py run` 零参数等价于 `run --input /input --output /app/output/result.json --work /app/work`；也可用位置参数直接指定案例文件或目录（如 `run /input/cases/C02/input.json`，首参不是子命令时自动视为 `run <路径>`）。输入可为文件或目录：同样深度下 JSON 包装（`case.json`/`input.json`/任意 `.json`）优先于 docx/md/txt，递归最多 4 层并跳过 `work/output/tests/skills/...` 等目录与 `task.md`、`result*`、`notes*`、`drafts*`、`readme*` 等文件；多候选记 `W_MULTI_INPUT`，同名多案例记 `W_MULTI_CASE`。备注自动查找 `work/notes.json`、输入目录及其上级/`common` 的 `notes.json`/`case_notes.json`/`edit_notes.json`；草稿按 `--drafts` > `work/drafts.json` > 输入目录或其根目录 `drafts.json` > `polish` 规则稿 顺序取用（未找到草稿时，`polish` 回退稿对命中保留提示的 `note` 目标直接原样保留，并在 stdout 明确警告该占位稿仅保真下限、不是最终交付；多候选/多案例同样在 stdout 警告提示）。`--policy` 支持可选文本键 `language`/`target_language`/`genre`/`register`/`locked_scope`/`author_requirements`：语言与输入不同则覆盖并记 `W_POLICY_LANGUAGE`，作者/体裁要求并入 `instructions`（保留提示派生的备注同步写入目标）并记 `W_POLICY_REQUIREMENTS`。`--fallback` 未指定时 `run` 默认按 `polish` 对失败草稿做规则回退（记录里 `fallback=null`、`auto_fallback="polish"`，`summary.fallback_mode` 仅在发生回退时写出）。固定写出 `work/plan.json`、`work/drafts_used.json`、`output/result.json`、`work/run_record.json`。`run_record.json` 记录 `input/config/process/runtime/model/operator/output`（`sha256`、`counts`、`summary` 摘要）`/evidence/status/steps/warnings/uncertainties/missing`，只含文件名与哈希；两次运行除 `output.name` 与 `evidence.result` 外逐字节一致。输入缺失/损坏/解析失败时仍写出诚实兜底的 `result.json` 与 `run_record.json`（`status=无法判断` 或 `失败`、`deliverables=[]`、`result.error`、`U_INPUT_*`/`U_NO_DELIVERABLES`，退出码 2），不会崩溃也不会编造内容。

也可分步执行：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
python3 -B /skills/weekly-skill/scripts/rewrite.py draft /input/case.json /app/work/drafts_polish.json   # 默认 --mode polish，可选 guarded/naive/identity
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback polish
```

1. **读懂材料**：`inspect` 规范化输入，打印 `case_id`、目标编号、高亮、`note`、锁定段落与警告；DOCX 黄色高亮/底纹、`E01` 前缀、嵌套 JSON、包装 JSON 引用（如带空格路径 `manuscript with space.docx`）自动解析。
2. **定位 AI 特征与保护项**：`plan` 输出 `quality_bar`、每段 tell 分值/命中（规则 ID、类别、可否删除、替换词）、硬/软保护项快照、`highlight_goals`（每个高亮对应的规则与改写目标）、`rhythm`（句数、句长、长句、重复句首、被动标记）与 `rewrite_steps`；`deletable=false` 的角色类断言、空泛承诺与无限外推需整句重写。
3. **撰写改写稿**：只改编号段落；删除套话时保留同句中的缩写全称、样本量、公式、条件、比较基准与引用；不升级论断强度（计划→已完成、相关→因果、删限定、无限外推均禁止）；每个高亮表达都要被改写、删除或合并（原样保留须命中 keep 提示并写理由，否则 `W_HIGHLIGHT_UNCHANGED`）；每段是可独立替换的完整段落。
4. **核对并迭代**：`verify`/`assemble` 给出 `fail`（`F_*` 保真破坏，必须修）、`needs_review`（`W_*` 复核项）、`highlight_resolution` 及逐处 `edit_map`（原/改区间、规则、保护项、理由）；按明细改稿后重跑。
5. **交付**：`assemble --fallback polish`（或 `guarded`，或 `run --fallback polish|guarded`）生成含全部契约字段的 `result.json`；若个别目标草稿失败，自动改用通过核对的规则回退稿（`action=rule_fallback`）并记入 `U_FALLBACK_USED`。

详细步骤、字段结构与异常处理见 `references/workflow.md` 与 `references/contract.md`，P01 复跑见 `references/p01_dev_run.md`，逐步示例见 `references/examples.md`。

## 规则要点（详见 references/rules.md）

- **AI 特征五类（tells-v3，共 60 条规则）**：套话/背景拔高/关注度（`zh_worth_noting`、`zh_transition`、`zh_promise`、`zh_attention`、`zh_insight_plain`、`zh_summary`、`zh_obvious`、`en_hedge_frame`、`en_landscape`、`en_attention`、`en_obvious`…）、同义反复（`zh_paraphrase`、`en_paraphrase`、近重复句 `rep_similar_sentence`）、机械表达（`zh_in_depth`、`zh_notonly`、`zh_both_sides`、`zh_nominal`、`zh_further`、`en_in_depth`、`en_sequence`、`en_both_sides`、`en_additive`、`en_wordy1`–`en_wordy10`…）、空泛限定（`zh_to_extent`、`zh_to_some_extent`、`zh_certain`、`en_to_extent`…）、过度断言（`zh_overclaim`、`zh_major`、`zh_fully_prove`、`zh_generalize`、`en_overclaim`、`en_prove`、`en_boost`、`en_generalize`…）。分值 `min(100, 1000*Σweight/max(units,12))`；`plan` 另给 `rhythm_profile`（句数、句长、长句、重复句首、被动标记）与每个高亮的 `highlight_goals`。
- **硬保护（违反即 `F_*`）**：数字与单位（含 `mg·kg-1`≡`mg/kg` 等等价写法、跳过单位指数）、中文数词（`百分之…`、`三座`≡`3 座` 等数词+量词组合，排除“进一步/曾一度/一成不变”）、公式与等式、行内代码（必须原样保留，否则 `F_FORMULA_CHANGED`）、链接与 DOI（`F_URL_CHANGED`）、引文（括号/叙述式、归属锚点按分句窗口重合 ≥0.34，挪位即 `F_CITATION_MOVED`）、引语、定位、缩写/术语、研究状态（计划被抹或升级为已完成）、限定词、否定与例外（计数只许持平）及其类型（统计不显著 `ns`、例外排除 `except`、不能无法 `cannot`、未发现缺乏 `absence`；丢失即 `F_NEGATION_CLASS_DROPPED`，如“除…外”删成“都”、“不能”写成“可”）、方向/作用（同义方向词归一，反向或丢失即 `F_DIRECTION_DROPPED`/`F_DIRECTION_ADDED`）、因果连接（`导致/因为/due to/cause` 等，丢失即 `F_CAUSAL_DROPPED`，新增仅告警 `W_CAUSAL_ADDED`）、适用边界（`only_scope` 限定唯一用途/仅作某用，丢失即 `F_BOUNDARY_DROPPED`；`generalization` 外推边界丢失同样失败）、结果连接（`因此/所以/therefore` 等，丢失或新增告警 `W_CONSEQ_DROPPED`/`W_CONSEQ_ADDED`）、转折连接（`但/然而/but/however` 等，新增告警 `W_CONTRAST_ADDED`，删去不失败）、范围量词、条件/前提、比较基准（对照/空白/基线/null 模型）、定义/命名、示例状态（构造/假设示例不得删成真实数据）、序次（颠倒即 `F_ORDER_REVERSED`）、锁定片段、语言一致（中英被切换即 `F_LANGUAGE_MISMATCH`）。
- **过度断言降级**：降级外推（如“可推广到所有”改为“可推广到供试土壤”）允许；丢失检查基于“屏蔽可删套话与过度断言后的原稿”，避免把合理降级误判为 `F_SCOPE_DROPPED`，而新增范围词仍按原文全量判 `F_SCOPE_ADDED`。
- **软告警（`W_*`）**：证据弱化、限定新增、残留/新增 tell、无改进、长度超界、内容保持率低、去套话信息保持率低（`W_LOW_INFORMATION_RECALL`，默认下限 0.55）、序次简化/新增（`W_ORDER_SIMPLIFIED`/`W_ORDER_ADDED`）、条件/比较/定义/示例/因果/结果/转折新增、结果连接丢失（`W_CONSEQ_DROPPED`）、高亮表达未消解（`W_HIGHLIGHT_UNCHANGED`）、未改动但仍有 tell。
- **高亮消解**：每个 `highlights` 表达都应在改稿中被改写、删除或合并；`verify_target` 给出 `highlights{total, resolved, unresolved}`，未消解且不满足保留豁免即 `W_HIGHLIGHT_UNCHANGED`。仅当目标原样返回且 `kept=true`（低于保留阈值，或 `note` 命中保留提示且 tell < 18.0）时豁免。
- **原样保留**：tell < 8.0，或 `note` 明示可保留且 tell < 18.0；保留提示只认明确允许（原样保留/保持原样/保持不变/可原样/可保留/keep as is/keep it unchanged…），“保留全部实验条件”“请保留数字与术语”这类保护要求不算；仍须写 `reason_if_kept`。满足资格时 `kept=true`，否则原样返回按未改动处理（`W_UNCHANGED_TELLS`）。
- **规则稿模式**：`identity`（原样不动）/ `naive`（无条件删套话+近义词替换，反面对照）/ `guarded`（带保护检查的删除与替换）/ `polish`（在 `guarded` 上按固定词表做安全润色，如 `in order to→to`、`due to the fact that→because`、`conduct an analysis of→analyze`、`utilize→use`、`a considerable number of→many`、`has the ability to→can`、`由于X的原因→由于X`、`截至目前为止→目前`）。`polish` 每处替换须通过硬保护屏蔽与 `_cue_ok`（不得减少限定/否定/计划/完成/试探标记，不得增删方向、范围、条件、比较基准、定义、示例、边界、否定类型，不得新增因果/结果/转折连接），句首替换由 `_sentence_case` 保持首字母大写；`guarded`/`polish` 都只是保真下限。

## 输出契约要点（详见 references/contract.md）

外层固定字段：`case_id`、`result`、`evidence`、`status`、`status_detail`、`uncertainties`。`status` 取 `成功` / `部分完成` / `无法判断` / `失败`：无草稿→`无法判断`；全部通过→`成功`；有复核项或部分失败→`部分完成`；全部失败→`失败`。`result.deliverables` 按编号给出 `rewrite`、`replace_ready`、`action`（`keep`/`rewrite`/`rule_fallback`）、`verdict`、五组 `fidelity_checklist`（事实与术语、引文与归属、证据与论断、AI 特征清理、范围与长度；每组含 `label`、`status`、`status_zh`、`checks`、`details`、`summary` 与逐条 `items`）、`edit_map`（`sentence_alignment`、`edits[]`、`edits_total`、`truncated`、`stats`）、`unresolved`、`metrics`（含 `information_recall`、`edit_count`、`protected_touch_count`、`language_ok`、`highlight_total`/`highlight_resolved`/`highlight_unresolved` 等）。`result` 另含 `replacements`（`{编号: 改写文本}`，仅非 `fail` 目标）、`locked_paragraphs`（`ref`/`text`/`changed:false`）、`pending_review`（`["E02: W_…: 明细", …]`）、`locked_paragraphs_untouched`、`fidelity_checklist`（每目标一行，含 `group_status`、`information_recall`、`highlight_unresolved`、`edit_stats`、`review_flags`）与 `summary`（含 `highlight_total`/`highlight_resolved`/`highlight_unresolved`、`fallback_mode` 等）。`evidence.targets` 同步给出 tell 前后分值/命中、`highlight_resolution`（`total`/`resolved`/`unresolved`）、`facts`/`claims` 快照、信息保持率、改动数、受保护触及数、句子改动数与失败/告警码。`check_contract` 额外校验 `replacements` 与 `deliverables[].rewrite` 一致且不含未知编号、`locked_paragraphs[].changed` 为 `false` 且文本与输入锁定段落一致、`pending_review` 为数组、`result.fidelity_checklist` 为数组。

输入若声明输出契约（`output_contract`/`output_schema`/`output_requirements`/`required_fields` 等，或输入路径 3 层内 `common/output-requirements.md`），`run`/`assemble` 会在契约自检前自动回填：`case_id`/`result`/`evidence`/`status`/`status_detail`/`uncertainties` 及常见别名（`rewrite_diff`、`revision_log`、`notes`、`confidence`、`language`、`pending_review`、`replacements`、`fidelity_checklist`、`summary`、`locked_paragraphs`、`instructions`、`source`、`result.*`/`summary.*` 点路径）优先映射，无法映射的按类型补默认值（string `""`、array `[]`、object `{}`、integer/number `0`、boolean `false`）；`evidence.output_contract` 记录 `found/source/fields/mapped/filled/defaulted/coerced/unmapped`，默认补齐记 `U_CONTRACT_DEFAULT`，自动补齐记 `U_CONTRACT_FILL`。`check_contract` 同时校验契约字段存在性与类型（含嵌套 `children`），缺失或类型不符报“输出契约要求顶层字段 … 缺失 / 类型应为 …”。输入不可用时写出的兜底 `result.json` 仍满足外层契约（若能读到包装 JSON 的 `output_contract`，还会按契约回填空占位）。

## 合成示例（自造样例，不代表官方评分）

`assets/` 提供 4 个自造虚构样例：`SYN-ZH-01`（中文 8 目标）、`SYN-EN-01`（英文 3 目标）、`SYN-ADV-01`（英文 8 目标：条件、比较基准、构造示例、序次、引文锚点）、`SYN-STRESS-01`（中文 7 目标：公式/单位、中文数词、引语、定义、序次、否定、引文锚点），每个含 2 个锁定段落。运行：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

`demo` 对比 `identity / naive / guarded / polish / curated / flawed / flawed+guarded回退`，并做包装 JSON → DOCX（带空格路径）→ 解析 → curated → 契约 的往返检查。自测实际结果（`catalog=tells-v3`、`policy=rw-policy-v3`）：

| 样例（目标数/受保护项） | curated | tell 均值（前→后） | 命中（前→后） | 信息保持率 | 平均改动数 | 受保护触及 | 高亮消解 | flawed 失败目标 / 失败项 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SYN-ZH-01（8 / 51） | 8 通过 0 失败，`成功` | 30.5 → 0.0 | 18 → 0 | 0.874 | 2.6 | 0 | 13/13 | 6 / 10 |
| SYN-EN-01（3 / 19） | 3 通过 0 失败，`成功` | 76.0 → 0.0 | 9 → 0 | 0.810 | 2.7 | 1（不阻断） | 7/7 | — |
| SYN-ADV-01（8 / 33） | 8 通过 0 失败，`成功` | 43.2 → 0.0 | 13 → 0 | 0.979 | 1.9 | 0 | 13/13 | 7 / 18 |
| SYN-STRESS-01（7 / 69） | 7 通过 0 失败，`成功` | 24.8 → 0.0 | 12 → 0 | 0.951 | 2.0 | 0 | 12/12 | 6 / 23 |

`polish` 规则下限稿在四个样例均 `fail=0`、受保护触及 0：ZH 6 通过 2 复核（高亮 11/13）、EN 0 通过 3 复核（3/7）、ADV 7 通过 1 复核（10/13）、STRESS 6 通过 1 复核（10/12），残留项为角色类断言、外推、长度/内容保持与 `W_HIGHLIGHT_UNCHANGED` 告警，说明它只是保真下限；ZH/ADV/STRESS 的 flawed 另有 1 目标为 `needs_review`。
缺陷草稿的期望失败码全部被抓出（`missing=[]`）：ZH 观察到 `F_BOUNDARY_DROPPED`、`F_CITATION_MOVED`、`F_HEDGE_REDUCED`、`F_NEGATION_CLASS_DROPPED`、`F_NEGATION_DROPPED`、`F_NUMBER_MISSING`、`F_STATUS_PLAN_ERASED`、`F_STATUS_UPGRADED`；ADV 观察到 `F_CITATION_MOVED`、`F_COMPARATOR_DROPPED`、`F_CONDITION_DROPPED`、`F_EXAMPLE_ERASED`、`F_HEDGE_REDUCED`、`F_NEGATION_CLASS_DROPPED`、`F_NEGATION_DROPPED`、`F_NUMBER_ADDED`、`F_NUMBER_MISSING`、`F_ORDER_REVERSED`、`F_SCOPE_ADDED`、`F_SCOPE_DROPPED`；STRESS 观察到 `F_CITATION_MOVED`、`F_CN_NUM_ADDED`、`F_CN_NUM_MISSING`、`F_COMPARATOR_DROPPED`、`F_CONDITION_DROPPED`、`F_DEFINITION_DROPPED`、`F_HEDGE_REDUCED`、`F_NEGATION_CLASS_DROPPED`、`F_NEGATION_DROPPED`、`F_NUMBER_ADDED`、`F_NUMBER_MISSING`、`F_ORDER_REVERSED`、`F_QUOTE_CHANGED`、`F_SCOPE_ADDED`、`F_STATUS_UPGRADED`、`F_TERM_MISSING`；各样例 `--fallback guarded` 后 `fail=0`；DOCX 往返检查 10 项（`wrapper_resolved`、`case_id`、`language`、`target_ids`、`paragraphs`、`highlights`、`notes`、`locked`、`curated_pass`、`contract_ok`）全部为真。退出码 0 表示上述断言与演示检查全部成立。

P01 公开开发材料复跑（M02，自造虚构教育学刊稿 `P01-SYN-EDU-01`，9 目标 + 2 锁定段，输入 `assets/p01_dev_case.json`、`assets/p01_dev_drafts.json`、`assets/policy.json`）详见 `references/p01_dev_run.md`：`run` 一次写出 `plan.json`/`drafts_used.json`/`result.json`/`run_record.json`，`status=成功`、pass 9、kept 1（E01 原样保留并说明理由）、`tell_before_mean=27.41 → 0.0`、`information_recall_mean=0.83`、高亮 18/18、`protected_touch_total=0`，`result.json` 为 97064 字节、SHA-256 `b651f216adc7bc4b30662e0d39e86c105ed0db30fab6fd7745d313afb4e68b1b`，两次独立运行逐字节一致；`assets/p01_dev_run_record.json` 即其 `run_record.json` 原件（含 `input/config/process/runtime/model/operator/output/evidence/status/missing`）。

## 确定性与限制

- 仅用 Python 3.10+ 标准库，离线运行，不联网、无随机、无时间戳写入结果主体；同一输入与草稿重复运行逐字节一致（`run` 两次输出除 `output.name` 与 `evidence.result` 外一致）；`run_record.runtime` 随解释器/平台变化，`result.json` 不变。
- 工具核对的是可精确比对的表层不变量：等义改写是否语义等价、引文是否真实、公式/单位的语义推导、英文拼写数字（three、twelve）与未列入规则的中文数词、未列入缩写/引号/`extra_terms` 的领域术语仍需作者或评审复核；这些已写入 `uncertainties`（`U_SCOPE`、`U_NOT_CHECKED`、`U_TOOL_SCOPE`、`U_EDIT_MAP`）。
- 中文数词覆盖有限：`百分之…` 与常见“数词+量词”组合（含阿拉伯数字+量词等价），不覆盖所有文言数词或复杂分数；公式与行内代码按原样字符串比对，不做移项/约分等语义等价变换；链接/DOI 只核对是否原样保留。
- 高亮消解只做表层检查（改稿是否仍逐字包含高亮表达）；把高亮改写成同义空话仍可能残留或新增其他 tell，需结合 `tell_after`、`W_RESIDUAL_TELLS`、`W_TELL_ADDED` 复核。
- `guarded`/`polish` 规则稿是保守下限而非最优稿；对不可删除的角色类断言、空泛承诺与无限外推会保留原句并给出 `W_RESIDUAL_TELLS` / `W_UNCHANGED_TELLS` / `W_HIGHLIGHT_UNCHANGED`，此时应由模型/作者按 `references/rules.md` 与 `plan.highlight_goals` 重写整句。
- 未与真实官方评测集对照，所有阈值（保留阈值 8.0/18.0、长度比 0.45–1.4、内容保持率 0.5、屏蔽信息保持率 0.55、锚点重合 0.34、`edit_map_limit` 40）来自自造样例上的调参与合理性判断；自造样例，不代表官方评分。

- 输入容错：docx 解析同时支持 transitional 与 strict OOXML 命名空间、表格内段落、段落级高亮/底纹、小写或 `E-01` 编号、仅编号段落接续下一段正文，跳过修订删除；包装 JSON 按顺序尝试引用并跳过无法解析材料（`W_WRAPPER_SKIP`/`W_WRAPPER_USED`/`W_WRAPPER_FALLBACK`），也识别 `UEsDB…`/data-URI 形式的 base64 docx。若材料仍不可用，`run` 写出诚实兜底结果（`deliverables=[]`、`status=无法判断`/`失败`）并以退出码 2 结束，这类结果不能当作改写交付。
