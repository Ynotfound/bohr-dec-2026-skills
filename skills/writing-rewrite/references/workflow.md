# 工作流程 runbook（Harbor 环境）

Skill 安装在 `/skills/weekly-skill`，使用 `python3 -B` 运行脚本（避免在 Skill 目录生成字节码缓存）。所有命令离线、确定性、仅用 Python 3.10+ 标准库。

## 0. 路径约定

| 用途 | 路径 |
| --- | --- |
| Skill 目录 | `/skills/weekly-skill`（内含 `SKILL.md`、`scripts/`、`references/`、`assets/`） |
| 任务说明 | `/input/task.md`（若存在），以它为准 |
| 输入材料 | `/input/case.json`，或 `/input/` 下的 `.json` / `.docx` / `.md` / `.txt` |
| 中间文件 | `/app/work/`（自行 `mkdir -p`） |
| 最终输出 | `/app/output/result.json` |

若 `/input/case.json` 不存在，用 `ls /input` 找到实际输入文件后替换下面命令中的路径。若 `/input/task.md` 对输出字段另有要求，以任务说明为准，并在 `result.evidence.notes` 记录差异。

## 1. 读题并规范化输入

```bash
mkdir -p /app/work /app/output
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
```

确认 `case_id`、目标编号（E01…）、高亮短语、`note`、锁定段落及 `case.warnings`。若是 `.docx`，黄色高亮与 `E01` 编号前缀会被自动识别；无编号前缀的段落整体作为锁定上下文。

## 2. 逐段诊断与计划

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
```

`plan.json` 给出每个目标的：tell 分值与命中（规则 ID、类别、`deletable`、`swap`、位置）、硬/软保护项快照、改写指令 `directives` 与建议步骤 `rewrite_steps`。先读它再动笔，重点看 `deletable=false` 的角色类命中和受保护的数字、引文、限定词。

## 3. 可选：规则基线草稿

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py draft /input/case.json /app/work/drafts_guarded.json --mode guarded
```

`guarded` 是带保护检查的保守回退稿：只删除/替换不触碰保护项的命中，可能残留不可删除的 tell（`W_RESIDUAL_TELLS`）或原样不动（`W_UNCHANGED_TELLS`）。`naive` 仅用于对照演示，不要作为交付。

## 4. 撰写改写稿 `/app/work/drafts.json`

格式为 `{"E01": "...", "E02": "..."}`，每个编号目标一段可直接替换原文的完整段落。逐段遵守：

1. 只改编号目标；锁定段落一字不动，目标里的 `locked` 片段原样保留。
2. 先列出硬保护项再删套话：数字与单位、引文及其归属位置、引语、定位、缩写/术语、研究状态（拟/尚需 vs 已完成）、限定词、否定与例外（除…外）、方向/作用词、范围量词（均/仅/所有/部分）。
3. 删除套话时保留同句中的非套话信息（缩写全称、样本量、条件、引用）；删除后整理为语法完整、标点正常的句子。
4. `deletable=false` 或角色地位类断言：整句重写，用事实陈述替代评价，不保留夸大措辞。
5. 保护论断强度：计划不写成已完成，相关不写成因果，限定不删减，“不能据此判断因果关系”“尚需检验”“可能不适用”类边界句保留。
6. 长度控制在原文的 0.45–1.4 倍，内容单元保持率不低于 0.5；不要整段换写成另一层意思。
7. 原文清楚且 `note` 允许保留时，可原样返回，由工具在 `reason_if_kept` 写明理由。

规则细节与全部 `F_*`/`W_*` 代码见 `references/rules.md`，字段别名与输出结构见 `references/contract.md`。

## 5. 核对并组装结果

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback guarded
```

`assemble` 输出完整 `result.json`（外层 `case_id/result/evidence/status/status_detail/uncertainties`），并在返回前做契约自检。`--fallback guarded` 表示：若某目标草稿 `fail`，尝试用 guarded 规则稿替代并通过核对则采用，`action=rule_fallback` 并写入 `U_FALLBACK_USED`。

## 6. 迭代修正

按 `status` 与逐目标 `verdict` 处理：

- `fail`（有 `F_*`）：必须修正。按 `failures` 里的代码与明细改稿，再 `assemble`。
- `needs_review`（有 `W_*`）：尽量修正；例如 `W_RESIDUAL_TELLS` 需重写整句，`W_LOW_CONTENT_RECALL` 需补回遗漏信息单元，`W_LENGTH_OUTLIER` 调整详略。
- 若某目标反复 `fail` 且难以改写（如不可删除的断言），保留 `--fallback guarded` 的结果并在最终答复中说明该目标需人工复核。
- 建议最多 2–3 轮改写；每轮只针对报告指出的目标，不重写已通过的目标。

## 7. 契约复核与写出

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

返回问题清单为空即通过。还要确认：

- 文件为 UTF-8（无 BOM）、`case_id` 与输入一致、`status` 在词表内；
- `deliverables` 覆盖全部编号目标，`replace_ready=true`、`rewrite` 为成段可替换文本；
- `locked_paragraphs_untouched` 全部为真；
- `uncertainties` 如实列出失败/复核项与全局说明（`U_SCOPE`、`U_NOT_CHECKED` 等）。

如需直接由已有结果重算：`verify /input/case.json /app/output/result.json` 会从 `result.json` 抽取草稿重新核对。

## 8. 异常处理

脚本遇到坏输入会打印 `错误[CODE]: 说明` 并以退出码 2 结束，不写半成品：

| 代码 | 含义 | 处理 |
| --- | --- | --- |
| `E_FILE` / `E_FORMAT` | 输入不存在或扩展名不支持 | 检查路径；把材料转成受支持格式后重试 |
| `E_JSON` / `E_ENCODING` | JSON 语法错误或非 UTF-8 | 修正编码/语法；不要用猜测补全缺失字段 |
| `E_INPUT` / `E_TARGET` / `E_DUPLICATE` | 缺 `case_id`、目标缺文本或 ID 非法、ID 重复 | 按 `references/contract.md` 的别名与格式修正输入或草稿 |
| `E_NO_TARGET` / `E_DOCX` | 没有可识别编号目标、docx 无法解析或无高亮 | 检查编号前缀（`E01`）与高亮颜色；必要时改用 `.md`/`.json` 并保留原始编号 |
| `E_CONTRACT` | 组装结果未通过契约自检 | 按提示补齐字段后重跑 `assemble` |

若输入本身无法读取且无替代材料，最终输出仍应写明已知信息，并把 `status` 设为 `无法判断` 或 `失败` 并在 `uncertainties` 说明原因（不要编造改写）。

## 9. 确定性与耗时

- 无网络、无随机数、无时间戳写入结果主体；相同输入与草稿重复运行得到逐字节相同输出。
- 内置样例（中英各一）全流程 demo 只需数秒：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

该命令比较 identity / naive / guarded / curated / flawed / flawed+guarded 回退 的核对结果，退出码 0 表示 curated 全部通过、植入缺陷的草稿被抓出、回退稿无保真失败。样例均为自造虚构文本，不代表官方评分。
