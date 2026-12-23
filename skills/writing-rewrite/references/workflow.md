# 工作流程 runbook（Harbor 环境）

Skill 安装在 `/skills/weekly-skill`，使用 `python3 -B` 运行脚本（避免在 Skill 目录生成字节码缓存）。所有命令离线、确定性、仅用 Python 3.10+ 标准库。

## 0. 路径约定

| 用途 | 路径 |
| --- | --- |
| Skill 目录 | `/skills/weekly-skill`（内含 `SKILL.md`、`scripts/`、`references/`、`assets/`） |
| 任务说明 | `/input/task.md`（若存在），以它为准 |
| 输入材料 | `/input/` 下的 `.json` / `.docx` / `.md` / `.txt`（可为包装 JSON 指向同目录 docx/md/txt，支持带空格文件名） |
| 备注与草稿 | `/input/notes.json`、`/input/drafts.json` 或 `/app/work/notes.json`、`/app/work/drafts.json` |
| 中间文件 | `/app/work/`（`plan.json`、`drafts_used.json`、`run_record.json` 等） |
| 最终输出 | `/app/output/result.json` |

若 `/input/task.md` 对输出字段另有要求，以任务说明为准，并在 `result.evidence.notes` 记录差异。

## 1. 推荐流程：run 一键落盘 → 读 plan → 写 drafts → 重跑 → 复核

```bash
mkdir -p /app/work /app/output
# 首跑：自动发现输入/备注/草稿，写出 plan.json 与阶段 result.json
python3 -B /skills/weekly-skill/scripts/rewrite.py run --input /input --output /app/output/result.json --work /app/work
# 按 /app/work/plan.json 与下方第 4 节逐段撰写 /app/work/drafts.json
# 重跑：自动采用 work/drafts.json；需要时加 --fallback guarded
python3 -B /skills/weekly-skill/scripts/rewrite.py run --input /input --output /app/output/result.json --work /app/work --fallback guarded
# 契约复核
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

`run` 的自动发现规则：

- 输入可为文件或目录。目录优先精确名 `case.json`、`input.json`、`case.docx`、`input.docx`、`case.md`、`case.txt`；否则按 `.json > .docx > .md > .markdown > .txt` 与文件名排序选择，跳过 `drafts*/notes*/result*/verify_*/plan_*/run_record*/output*`；多候选记 `W_MULTI_INPUT`。
- 包装 JSON（如 `brief.json` 只含 `{"docx": "manuscript with space.docx", "instructions": "..."}`）自动解析同目录材料并合并元数据与备注。
- 备注依次查 `--notes`、`work/notes.json`、`work/case_notes.json`、`work/edit_notes.json`、输入目录同名文件。
- 草稿依次取 `--drafts`、`work/drafts.json`、输入目录 `drafts.json`、`guarded` 自动生成；使用自动生成时输出提示。
- 落盘：`work/plan.json`、`work/drafts_used.json`、`output/result.json`、`work/run_record.json`（只含文件名/sha256/步骤/警告/不确定码，无绝对路径与时间戳，重复运行除输出文件名外一致）。正常写出后退出码为 `0`，无论结果状态是否为 `成功`；输入/参数错误退出码 `2`。

## 2. 分步命令（可选）

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
python3 -B /skills/weekly-skill/scripts/rewrite.py draft /input/case.json /app/work/drafts_guarded.json --mode guarded
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback guarded
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

确认 `case_id`、目标编号（E01…）、高亮短语、`note`、锁定段落及 `case.warnings`。`plan.json` 给出每目标 tell 分值/命中（规则 ID、类别、`deletable`、`swap`、位置）、硬/软保护项快照、`directives` 与 `rewrite_steps`；先读它再动笔，重点看 `deletable=false` 的角色类断言、空泛承诺（`zh_promise`）与无限外推（`zh_generalize`/`en_generalize`）。

`guarded` 是带保护检查的保守回退稿：只删除/替换不触碰保护项的命中，可能残留不可删除的 tell（`W_RESIDUAL_TELLS`）或原样不动（`W_UNCHANGED_TELLS`）。`naive` 仅用于对照演示，不要作为交付。

## 3. 撰写改写稿 `/app/work/drafts.json`

格式为 `{"E01": "...", "E02": "..."}`（或按 `case_id` 包一层），每个编号目标一段可直接替换原文的完整段落。逐段遵守：

1. 只改编号目标；锁定段落一字不动，目标里的 `locked` 片段原样保留；保持原语言（中文段用中文，英文段用英文）。
2. 先列出硬保护项再删套话：数字与单位（含 `mg·kg-1` 等写法）、中文数词（百分之…、三座/两座等）、引文及其归属位置（引文须留在原分句、紧邻所支持的论断）、引语、定位、缩写/术语、研究状态（拟/尚需 vs 已完成）、限定词、否定与例外（除…外）、方向/作用词、范围量词（均/仅/所有/部分）、条件/前提、比较基准（与…相比/对照/空白/基线）、定义/命名、示例状态（构造/假设示例不得删成真实数据）、序次（首先/其次/最后等不得颠倒）。
3. 删除套话/空泛过渡时保留同句中的非套话信息（缩写全称、样本量、条件、比较基准、引用）；删除后整理为语法完整、标点正常的句子。
4. `deletable=false` 或角色地位类断言：整句重写，用事实陈述替代评价，不保留夸大措辞；无限外推改为数据支持的具体范围（如“可推广到供试酸性土壤”），过度断言降级是被允许的。
5. 保护论断强度：计划不写成已完成，相关不写成因果，限定不删减，“不能据此判断因果关系”“尚需检验”“可能不适用”类边界句保留。
6. 长度控制在原文的 0.45–1.4 倍，全量内容单元保持率不低于 0.5，屏蔽套话后的信息保持率不低于 0.55；不要整段换写成另一层意思。
7. 原文清楚且 `note` 允许保留时，可原样返回，由工具在 `reason_if_kept` 写明理由。
8. 英文拼写数字、复杂公式语义等价、引文真实性工具不核对，须通读确认（见 `references/rules.md` 第 9 节）。

规则细节与全部 `F_*`/`W_*` 代码见 `references/rules.md`，字段别名、包装 JSON 与输出结构见 `references/contract.md`，逐步示例见 `references/examples.md`。

## 4. 核对、逐处改动与迭代

`verify` / `assemble` 对每段输出 `verdict`、五组 `fidelity_checklist`、`unresolved` 与 `edit_map`：

- `fail`（有 `F_*`）：必须修正。按 `failures` 的代码与明细改稿，并对照 `deliverables[].edit_map.edits`（`op`、原/改区间、`rules`、`protected_kinds`、`reason`）定位到具体字符；若某改动触及 `protected_kinds` 且并非刻意，优先回退该处。
- `needs_review`（有 `W_*`）：尽量修正。`W_RESIDUAL_TELLS` 需重写整句；`W_LOW_CONTENT_RECALL` / `W_LOW_INFORMATION_RECALL` 需补回遗漏信息单元；`W_LENGTH_OUTLIER` 调整详略；`W_ORDER_SIMPLIFIED` / `W_ORDER_ADDED` 核对步骤顺序；`W_CONDITION_ADDED` 等新增类告警核对是否改变语义。
- `edit_map` 超过 `edit_map_limit`（默认 40 条）时 `truncated=true`，`edits_total` 仍为真实总数；需要逐条复核时可复制 policy 并调大 `edit_map_limit` 重跑 `verify`。
- 若某目标反复 `fail` 且难以改写（如不可删除的断言），保留 `--fallback guarded` 的结果（`action=rule_fallback`、`U_FALLBACK_USED`）并在最终答复中说明需人工复核。
- 建议最多 2–3 轮改写；每轮只针对报告指出的目标，不重写已通过的目标。

`assemble --fallback guarded` 会先尝试原草稿；失败目标尝试 guarded 回退稿且仅当回退稿通过核对（非 `fail`）时替换；状态可能为 `部分完成`（回退稿或复核项）。`status` 推导见 `references/contract.md` 3.4。

## 5. 契约复核与写出

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

返回问题清单为空即通过。还要确认：

- 文件为 UTF-8（无 BOM）、`case_id` 与输入一致、`status` 在词表内；
- `deliverables` 覆盖全部编号目标，`replace_ready=true`、`rewrite` 为成段可替换文本、`edit_map` 与 `fidelity_checklist` 五组齐全；
- `locked_paragraphs_untouched` 全部为真；
- `uncertainties` 如实列出失败/复核项与全局说明（`U_SCOPE`、`U_NOT_CHECKED`、`U_EDIT_MAP` 等）。

如需直接由已有结果重算：`verify /input/case.json /app/output/result.json` 会从 `result.json` 抽取草稿重新核对。

## 6. 异常处理

脚本遇到坏输入会打印 `错误[CODE]: 说明` 并以退出码 2 结束，不写半成品：

| 代码 | 含义 | 处理 |
| --- | --- | --- |
| `E_FILE` / `E_FORMAT` | 输入不存在、包装 JSON 引用材料均缺失、或扩展名不支持 | 检查路径/文件名（含空格路径）；把材料转成受支持格式后重试 |
| `E_JSON` / `E_ENCODING` | JSON 语法错误或非 UTF-8 | 修正编码/语法；不要用猜测补全缺失字段 |
| `E_INPUT` / `E_TARGET` / `E_DUPLICATE` / `E_NOTES` | 缺 `case_id`、目标缺文本或 ID 非法、ID 重复、备注非对象 | 按 `references/contract.md` 的别名与格式修正输入或草稿 |
| `E_NO_TARGET` / `E_DOCX` | 没有可识别编号目标、docx 无法解析 | 检查编号前缀（`E01`）与高亮颜色；必要时改用 `.md`/`.json` 并保留原始编号 |
| `E_CONTRACT` | 组装结果未通过契约自检 | 按提示补齐字段（含 `edit_map`、五组清单等）后重跑 `assemble` |

若输入本身无法读取且无替代材料，最终输出仍应写明已知信息，并把 `status` 设为 `无法判断` 或 `失败` 并在 `uncertainties` 说明原因（不要编造改写）。

## 7. 确定性与耗时

- 无网络、无随机数、无时间戳写入结果主体；相同输入与草稿重复运行得到逐字节相同输出（`run` 两次输出除文件名外一致，`run_record.json` 中 `output.name` 是唯一差异）。
- 内置四个样例（中/英/英文进阶/中文压力）全流程 demo 只需数秒：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

该命令比较 identity / naive / guarded / curated / flawed / flawed+guarded 回退 的核对结果，并做包装 JSON → DOCX（带空格路径）→ 解析 → curated → 契约 的往返检查；退出码 0 表示四个样例 curated 全部通过且状态 `成功`、flawed 期望失败码全部被抓出、回退稿无保真失败、DOCX 往返 10 项检查全部为真。样例均为自造虚构文本，不代表官方评分。
