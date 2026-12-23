---
name: writing-rewrite
description: >-
  科研写作保真改写 Skill：面向带编号段落（E01…）与黄色高亮/编辑说明的改写任务，识别中英文 AI 特征（套话、空泛过渡、机械衔接、同义反复、空泛限定、过度断言），在不改动数字与单位、中文数词、引文及其归属位置、引语、术语、研究状态、限定、否定、方向、条件、比较基准、定义、示例状态、序次、范围量词与锁定片段的前提下，给出可直接替换的改写稿、逐处可定位的 edit_map 与五组保真核对清单，并输出符合统一契约的 result.json。提供一键 run（自动发现输入/备注/草稿并落盘 plan、drafts_used、run_record）。English keywords: fidelity-preserving rewrite, AI-style detection, academic editing, claim strength, citation anchoring, edit map, deterministic verification, Chinese and English.
---

# 科研写作｜保真改写：AI 特征如何改得更好

## 何时使用

- 任务是“保真改写 / 去 AI 味 / 让科研段落更自然”，输入为编号段落（`E01`、`E02`…），段内有黄色高亮或编辑说明 `note`；
- 输入是 JSON、Markdown/TXT（`<mark>`、`==高亮==`、`[E01]` 编号）或 DOCX（黄色高亮 + `E01` 编号前缀）；也支持“包装 JSON”（如 `brief.json` 只写 `{"docx": "manuscript.docx", "instructions": "..."}`），脚本自动解析相对路径材料；
- 需要逐段交付“可直接替换的改写 + 逐处改动对照 + 保真核对清单”，保留未编号/锁定段落不动；
- 允许部分目标原样保留（如原文已清楚且 `note` 说明可保留），但须给出理由。

## 不适用

- 论文代写、编造数据或引文、翻译整篇稿件；
- 需要联网检索、外部数据库或大模型 API 的任务（本 Skill 完全离线、仅标准库）；
- 输入没有任何编号目标、且无法整理出目标段落时（脚本会以 `E_NO_TARGET` 等错误提示）。

## 核心设计（一句话）

先抽“不能动的”，再删“该去掉的”，最后逐处定位并核对：用确定性的中英文 AI 特征目录（`tells-v2`）打分定位套话、空泛过渡、机械表达、空泛限定与过度断言；同时把数字与单位、中文数词、引文及其归属位置、引语、定位、缩写/术语、研究状态、限定、否定与例外、方向/作用、条件/前提、比较基准、定义/命名、示例状态、序次、范围量词与锁定片段抽成硬/软保护项；改写只在保护项不丢失、不新增、不升级、语言不切换的前提下删除或替换 tell；核对器逐段输出 `pass / needs_review / fail`、五组保真核对清单与可定位的 `edit_map`（原/改区间、规则、保护项、理由、句子对齐与统计），必要时回退到带保护的规则稿。

## 目录结构

```
writing-rewrite/
├── SKILL.md
├── SUBMISSION.md            # 任务说明（好任务/好作品/好效果）
├── GITHUB_URL.txt           # 仓库地址 + SKILL.md 标记
├── LICENSE.txt              # MIT
├── agents/openai.yaml       # 可选展示元数据
├── assets/
│   ├── policy.json          # 阈值与版本（rw-policy-v2）
│   ├── demo_case_zh.json    # 自造中文合成样例（虚构，8 目标 + 2 锁定段）
│   ├── demo_case_en.json    # 自造英文合成样例（虚构，3 目标 + 2 锁定段）
│   ├── demo_case_adv.json   # 自造英文进阶样例（虚构，条件/示例/比较/引文锚点/序次）
│   ├── demo_case_stress.json# 自造中文压力样例（虚构，公式单位/中文数词/引语/定义）
│   ├── demo_drafts.json     # 四个样例的合格改写稿（curated）
│   ├── demo_drafts_flawed.json       # 中文样例植入缺陷草稿
│   └── demo_drafts_flawed_more.json  # 进阶/压力样例植入缺陷草稿
├── references/
│   ├── rules.md             # 特征目录、改写指令、F_*/W_* 不变量、保留规则、edit_map 说明
│   ├── contract.md          # 输入别名/包装 JSON、run、草稿格式、result.json 契约、退出码
│   ├── workflow.md          # 运行手册与异常处理
│   └── examples.md          # 中英文逐步改写示例（虚构）
└── scripts/
    ├── rewrite.py           # CLI 入口（run/inspect/plan/draft/assemble/verify/contract/demo）
    ├── rw_io.py             # 输入读取（JSON/包装 JSON/DOCX/MD/TXT）、别名、备注与草稿
    ├── rw_tells.py          # AI 特征目录 tells-v2 与打分
    ├── rw_protect.py        # 保护项抽取与保真比对（含中文数词、条件、序次等）
    ├── rw_rewrite.py        # identity / naive / guarded 规则改写器
    ├── rw_verify.py         # 逐段核对、信息保持率、语言检查、契约检查
    ├── rw_diff.py           # edit_map：句子对齐、逐处改动定位与理由
    └── rw_result.py         # result.json 组装、核对清单、状态推导
```

## 工作流程（推荐：run 一键落盘）

环境：Skill 位于 `/skills/weekly-skill`，输入在 `/input/`，输出 `/app/output/result.json`，中间文件 `/app/work/`；以 `/input/task.md`（若存在）为准。

```bash
mkdir -p /app/work /app/output
# 1) 自动发现输入（/input 目录或文件）、notes.json 与 drafts.json，写出 plan 与阶段结果
python3 -B /skills/weekly-skill/scripts/rewrite.py run --input /input --output /app/output/result.json --work /app/work
# 2) 阅读 /app/work/plan.json（目标、保护项、tell 命中与指令）与结果中的 unresolved / edit_map
# 3) 按 references/rules.md 逐段撰写 /app/work/drafts.json（{"E01": "...", ...}）
# 4) 重跑 run（自动采用 work/drafts.json），核对 verify 报告后再交付
python3 -B /skills/weekly-skill/scripts/rewrite.py run --input /input --output /app/output/result.json --work /app/work --fallback guarded
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

`run` 的行为：输入可为文件或目录（优先 `case.json`/`input.json`/`case.docx`/`input.docx`/`case.md`/`case.txt`，否则按 `.json > .docx > .md > .markdown > .txt` 与文件名排序；多候选记 `W_MULTI_INPUT`）；备注自动查找 `work/notes.json` 或输入目录的 `notes.json`/`case_notes.json`/`edit_notes.json`；草稿按 `--drafts` > `work/drafts.json` > 输入目录 `drafts.json` > `guarded` 规则稿 顺序取用；固定写出 `work/plan.json`、`work/drafts_used.json`、`output/result.json`、`work/run_record.json`（确定性，只含文件名/sha256/步骤/警告/不确定码，两次运行除输出文件名外逐字节一致）。未找到 `drafts.json` 时会使用 `guarded` 回退稿并提示按 plan 撰写草稿后重跑。

也可分步执行：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback guarded
```

1. **读懂材料**：`inspect` 规范化输入，打印 `case_id`、目标编号、高亮、`note`、锁定段落与警告；DOCX 黄色高亮、`E01` 前缀、包装 JSON 引用（如带空格路径 `manuscript with space.docx`）自动解析。
2. **定位 AI 特征与保护项**：`plan` 输出每段 tell 分值/命中（规则 ID、类别、可否删除、替换词）与硬/软保护项快照；`deletable=false` 的角色类断言、空泛承诺与无限外推需整句重写。
3. **撰写改写稿**：只改编号段落；删除套话时保留同句中的缩写全称、样本量、条件、比较基准与引用；不升级论断强度（计划→已完成、相关→因果、删限定、无限外推均禁止）；每段是可独立替换的完整段落。
4. **核对并迭代**：`verify`/`assemble` 给出 `fail`（`F_*` 保真破坏，必须修）、`needs_review`（`W_*` 复核项）及逐处 `edit_map`（原/改区间、规则、保护项、理由）；按明细改稿后重跑。
5. **交付**：`assemble --fallback guarded`（或 `run --fallback guarded`）生成含全部契约字段的 `result.json`；若个别目标草稿失败，自动改用通过核对的 guarded 规则稿（`action=rule_fallback`）并记入 `U_FALLBACK_USED`。

详细步骤、字段结构与异常处理见 `references/workflow.md` 与 `references/contract.md`，逐步示例见 `references/examples.md`。

## 规则要点（详见 references/rules.md）

- **AI 特征五类（tells-v2）**：套话/背景拔高（`zh_worth_noting`、`zh_transition`、`zh_promise`、`en_hedge_frame`、`en_landscape`…）、同义反复（`zh_paraphrase`、`en_paraphrase`、近重复句 `rep_similar_sentence`）、机械表达（`zh_in_depth`、`zh_notonly`、`zh_nominal`、`en_in_depth`、`en_sequence`、`en_wordy*`…）、空泛限定（`zh_to_extent`、`en_to_extent`…）、过度断言（`zh_fully_prove`、`zh_generalize`、`en_overclaim`、`en_generalize`…）。分值 `min(100, 1000*Σweight/max(units,12))`。
- **硬保护（违反即 `F_*`）**：数字与单位（含 `mg·kg-1`≡`mg/kg` 等等价写法、跳过单位指数）、中文数词（`百分之…`、`三座`≡`3 座` 等数词+量词组合，排除“进一步/曾一度/一成不变”）、引文（括号/叙述式、归属锚点按分句窗口重合 ≥0.34，挪位即 `F_CITATION_MOVED`）、引语、定位、缩写/术语、研究状态（计划被抹或升级为已完成）、限定词、否定与例外、方向/作用、范围量词、条件/前提、比较基准（对照/空白/基线/null 模型）、定义/命名、示例状态（构造/假设示例不得删成真实数据）、序次（颠倒即 `F_ORDER_REVERSED`）、锁定片段、语言一致（中英被切换即 `F_LANGUAGE_MISMATCH`）。
- **过度断言降级**：降级外推（如“可推广到所有”改为“可推广到供试土壤”）允许；丢失检查基于“屏蔽可删套话与过度断言后的原稿”，避免把合理降级误判为 `F_SCOPE_DROPPED`，而新增范围词仍按原文全量判 `F_SCOPE_ADDED`。
- **软告警（`W_*`）**：证据弱化、限定新增、残留/新增 tell、无改进、长度超界、内容保持率低、去套话信息保持率低（`W_LOW_INFORMATION_RECALL`，默认下限 0.55）、序次简化/新增（`W_ORDER_SIMPLIFIED`/`W_ORDER_ADDED`）、条件/比较/定义/示例新增、未改动但仍有 tell。
- **原样保留**：tell < 8.0，或 `note` 明示可保留且 tell < 18.0；仍须写 `reason_if_kept`。

## 输出契约要点（详见 references/contract.md）

外层固定字段：`case_id`、`result`、`evidence`、`status`、`status_detail`、`uncertainties`。`status` 取 `成功` / `部分完成` / `无法判断` / `失败`：无草稿→`无法判断`；全部通过→`成功`；有复核项或部分失败→`部分完成`；全部失败→`失败`。`result.deliverables` 按编号给出 `rewrite`、`replace_ready`、`action`（`keep`/`rewrite`/`rule_fallback`）、`verdict`、五组 `fidelity_checklist`（事实与术语、引文与归属、证据与论断、AI 特征清理、范围与长度）、`edit_map`（`sentence_alignment`、`edits[]`、`edits_total`、`truncated`、`stats`）、`unresolved`、`metrics`（含 `information_recall`、`edit_count`、`protected_touch_count`、`language_ok` 等）。`result.fidelity_checklist` 汇总每目标一行（含 `group_status`、`information_recall`、`edit_stats`、`review_flags`）。`evidence.targets` 同步给出信息保持率、改动数、受保护触及数、句子改动数、事实/论断快照与失败/告警码。

## 合成示例（自造样例，不代表官方评分）

`assets/` 提供 4 个自造虚构样例：`SYN-ZH-01`（中文 8 目标）、`SYN-EN-01`（英文 3 目标）、`SYN-ADV-01`（英文 8 目标：条件、比较基准、构造示例、序次、引文锚点）、`SYN-STRESS-01`（中文 7 目标：公式/单位、中文数词、引语、定义、序次、否定、引文锚点），每个含 2 个锁定段落。运行：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

`demo` 对比 `identity / naive / guarded / curated / flawed / flawed+guarded回退`，并做包装 JSON → DOCX（带空格路径）→ 解析 → curated → 契约 的往返检查。自测实际结果：

| 样例 | curated | tell 均值（前→后） | 命中（前→后） | 信息保持率 | 平均改动数 | 受保护触及 | flawed 失败目标 / 失败项 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SYN-ZH-01（8 目标） | 8 通过 0 失败，`成功` | 29.1 → 0.0 | 17 → 0 | 0.858 | 2.9 | 0 | 6 / 7 |
| SYN-EN-01（3 目标） | 3 通过 0 失败，`成功` | 76.0 → 0.0 | 9 → 0 | 0.810 | 2.7 | 1（不阻断） | — |
| SYN-ADV-01（8 目标） | 8 通过 0 失败，`成功` | 43.2 → 0.0 | 13 → 0 | 0.979 | 1.9 | 0 | 7 / 16 |
| SYN-STRESS-01（7 目标） | 7 通过 0 失败，`成功` | 24.8 → 0.0 | 12 → 0 | 0.938 | 2.0 | 0 | 6 / 21 |

缺陷草稿的期望失败码全部被抓出（`missing=[]`）：ADV 覆盖 `F_EXAMPLE_ERASED`、`F_CONDITION_DROPPED`、`F_COMPARATOR_DROPPED`、`F_ORDER_REVERSED`、`F_CITATION_MOVED`；STRESS 覆盖 `F_CN_NUM_MISSING`、`F_QUOTE_CHANGED`、`F_CONDITION_DROPPED`、`F_ORDER_REVERSED`、`F_DEFINITION_DROPPED`、`F_NUMBER_MISSING`、`F_CITATION_MOVED`；各样例 `--fallback guarded` 后 `fail=0`；DOCX 往返检查 10 项全部为真。退出码 0 表示上述断言与演示检查全部成立。

## 确定性与限制

- 仅用 Python 3.10+ 标准库，离线运行，不联网、无随机、无时间戳写入结果主体；同一输入与草稿重复运行逐字节一致（`run` 两次输出除文件名外一致）。
- 工具核对的是可精确比对的表层不变量：等义改写是否语义等价、引文是否真实、公式/单位的语义推导、英文拼写数字（three、twelve）与未列入规则的中文数词、未列入缩写/引号/`extra_terms` 的领域术语仍需作者或评审复核；这些已写入 `uncertainties`（`U_SCOPE`、`U_NOT_CHECKED`、`U_EDIT_MAP`）。
- 中文数词覆盖有限：`百分之…` 与常见“数词+量词”组合（含阿拉伯数字+量词等价），不覆盖所有文言数词或复杂分数；公式按符号/数字/单位表层保护，不推导等价变换。
- `guarded` 规则稿是保守下限而非最优稿；对不可删除的角色类断言、空泛承诺与无限外推会保留原句并给出 `W_RESIDUAL_TELLS` / `W_UNCHANGED_TELLS`，此时应由模型/作者按 `references/rules.md` 重写整句。
