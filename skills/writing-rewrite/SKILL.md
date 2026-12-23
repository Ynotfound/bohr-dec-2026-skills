---
name: writing-rewrite
description: >-
  科研写作保真改写 Skill：面向带编号段落（E01…）与黄色高亮的改写任务，识别中英文 AI 特征（套话、同义反复、机械衔接、空泛限定、过度断言），在不改动数字、引文、术语、研究状态、限定、否定、方向与范围量词的前提下给出可直接替换的改写稿与逐段保真核对清单，并输出符合统一契约的 result.json。English keywords: fidelity-preserving rewrite, AI-style detection, academic editing, claim strength, citation anchoring, deterministic verification, Chinese and English.
---

# 科研写作｜保真改写：AI 特征如何改得更好

## 何时使用

- 任务是“保真改写 / 去 AI 味 / 让科研段落更自然”，输入为编号段落（`E01`、`E02`…），段内有黄色高亮或编辑说明 `note`；
- 输入是 JSON、Markdown/TXT（`<mark>`、`==高亮==`、`[E01]` 编号）或 DOCX（黄色高亮 + `E01` 编号前缀）；
- 需要逐段交付“可直接替换的改写 + 保真核对清单”，并保留未编号/锁定段落不动；
- 允许部分目标原样保留（如原文已清楚且 `note` 说明可保留），但须给出理由。

## 不适用

- 论文代写、编造数据或引文、翻译整篇稿件；
- 需要联网检索、外部数据库或大模型 API 的任务（本 Skill 完全离线、仅标准库）；
- 输入没有任何编号目标、且无法整理出目标段落时（脚本会以 `E_NO_TARGET` 等错误提示）。

## 核心设计（一句话）

先抽“不能动的”再删“该去掉的”：用确定性的中英文 AI 特征目录打分定位套话、重复、机械表达、空泛限定与过度断言；同时把数字与单位、引文及其归属位置、引语、定位、缩写/术语、研究状态、限定、否定与例外、方向/作用、范围量词抽成硬/软保护项；改写只在保护项不丢失、不新增、不升级的前提下删除或替换 tell，最后由核对器逐段输出 `pass / needs_review / fail` 与五组保真核对清单，必要时回退到带保护的规则稿。

## 目录结构

```
writing-rewrite/
├── SKILL.md
├── SUBMISSION.md            # 任务说明（好任务/好作品/好效果）
├── GITHUB_URL.txt           # 仓库地址 + SKILL.md 标记
├── LICENSE.txt              # MIT
├── agents/openai.yaml       # 可选展示元数据
├── assets/
│   ├── policy.json          # 阈值与词表（rw-policy-v1）
│   ├── demo_case_zh.json    # 自造中文合成样例（虚构）
│   ├── demo_case_en.json    # 自造英文合成样例（虚构）
│   ├── demo_drafts.json     # 合成样例的合格改写稿
│   └── demo_drafts_flawed.json  # 植入缺陷的对照草稿
├── references/
│   ├── rules.md             # 特征目录、改写指令、F_*/W_* 不变量、保留规则
│   ├── contract.md          # 输入别名、草稿格式、result.json 契约、退出码
│   └── workflow.md          # 运行手册与异常处理
└── scripts/
    ├── rewrite.py           # CLI 入口（inspect/plan/draft/assemble/verify/contract/demo）
    ├── rw_io.py             # 输入读取（JSON/DOCX/MD/TXT）、别名规范化、草稿读取
    ├── rw_tells.py          # AI 特征目录与打分
    ├── rw_protect.py        # 保护项抽取与保真比对
    ├── rw_rewrite.py        # identity / naive / guarded 规则改写器
    ├── rw_verify.py         # 逐段核对、契约检查
    └── rw_result.py         # result.json 组装、核对清单、状态推导
```

## 工作流程

在 Harbor 环境中 Skill 位于 `/skills/weekly-skill`，输入在 `/input/`，输出写入 `/app/output/result.json`，中间文件放 `/app/work/`。以 `/input/task.md`（若存在）为准。

```bash
mkdir -p /app/work /app/output
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
# 按 plan 与 references/rules.md 逐段撰写 /app/work/drafts.json（{"E01": "...", ...}）
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback guarded
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

1. **读懂材料**：`inspect` 规范化输入，打印 `case_id`、目标编号、高亮、`note`、锁定段落与警告；DOCX 的黄色高亮与 `E01` 前缀自动识别。
2. **定位 AI 特征与保护项**：`plan` 输出每段 tell 分值/命中（规则 ID、类别、可否删除、替换词）与硬/软保护项快照；`deletable=false` 的角色类断言需整句重写。
3. **撰写改写稿**：只改编号段落；删除套话时保留同句中的缩写全称、样本量、条件与引用；不升级论断强度（计划→已完成、相关→因果、删限定均禁止）；每段是可独立替换的完整段落。
4. **核对并迭代**：`verify` / `assemble` 给出 `fail`（`F_*` 保真破坏，必须修）与 `needs_review`（`W_*` 复核项），按明细改稿后重跑。
5. **交付**：`assemble --fallback guarded` 生成含全部契约字段的 `result.json`；若个别目标草稿失败，自动改用通过核对的 guarded 规则稿（`action=rule_fallback`）并记入 `U_FALLBACK_USED`。

详细步骤、常见异常与路径约定见 `references/workflow.md`。

## 规则要点（详见 references/rules.md）

- **AI 特征五类**：套话/背景拔高（`zh_worth_noting`、`en_landscape`…）、同义反复（`zh_paraphrase`、近重复句 `rep_similar_sentence`）、机械表达（`zh_nominal`、`en_wordy*`…）、空泛限定（`zh_to_extent`、`en_to_extent`…）、过度断言（`zh_fully_prove`、`en_overclaim`…）。分值 `min(100, 1000*Σweight/max(units,12))`。
- **硬保护（违反即 `F_*`）**：数字与单位、引文（含归属位置锚定，挪位即 `F_CITATION_MOVED`）、引语、定位、缩写/术语、研究状态（计划标记被抹或升级为已完成）、限定词、否定与例外（除…外）、方向/作用、范围量词、锁定片段。
- **软告警（`W_*`）**：证据弱化、限定新增、残留/新增 tell、无改进、长度超界、内容保持率低、未改动但仍有 tell。
- **原样保留**：tell < 8.0，或 `note` 明示可保留且 tell < 18.0；仍须写 `reason_if_kept`。

## 输出契约要点（详见 references/contract.md）

外层固定字段：`case_id`、`result`、`evidence`、`status`、`status_detail`、`uncertainties`。`status` 取 `成功` / `部分完成` / `无法判断` / `失败`：无草稿→`无法判断`；全部通过→`成功`；有复核项或部分失败→`部分完成`；全部失败→`失败`。`result.deliverables` 按编号给出 `rewrite`、`replace_ready`、`action`（`keep`/`rewrite`/`rule_fallback`）、`verdict`、五组 `fidelity_checklist`（事实与术语、引文与归属、证据与论断、AI 特征清理、范围与长度）、`unresolved`、`metrics`。

## 合成示例（自造样例，不代表官方评分）

`assets/demo_case_zh.json`（8 段中文学术段落，主题为人工湿地除磷中试）与 `assets/demo_case_en.json`（3 段英文学术段落，主题为课堂语码转换）均为自造虚构文本，不对应任何真实课题或官方题目。运行：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

`demo` 在这两个样例上对比 6 种方式：`identity`（原样不动）、`naive`（无条件删套话+近义词替换）、`guarded`（带保护检查的规则回退稿）、`curated`（按编辑目标撰写并核对的示例稿）、`flawed`（植入缺陷的草稿）与 `flawed+guarded回退`。自测结果：中文样例 curated 8/8 通过（tell 均值 29.1→0.0，状态 `成功`），flawed 有 6 个目标被抓出 7 项保真失败，naive 因把“提高”换成“提升”丢失方向词被判失败，guarded 7 通过 1 复核 0 失败；英文样例 curated 3/3 通过（tell 76.0→0.0）。退出码 0 表示上述断言全部成立。

## 确定性与限制

- 仅用 Python 3.10+ 标准库，离线运行，不联网、无随机、无时间戳写入结果主体；同一输入与草稿重复运行逐字节一致。
- 工具核对的是可精确比对的表层不变量；等义改写是否语义等价、引文是否真实、中文数词（“三座”“百分之十”）与未列入缩写/引用的领域术语需作者或评审复核，这些已写入 `uncertainties`（`U_SCOPE`、`U_NOT_CHECKED`）。
- `guarded` 规则稿是保守下限而非最优稿；对不可删除的角色类断言（如“扮演着至关重要的角色”）会保留原句并给出 `W_RESIDUAL_TELLS` 或 `W_UNCHANGED_TELLS`，此时应由模型/作者按 `references/rules.md` 重写整句。
