# 工作流程 runbook（Harbor 环境）

Skill 安装在 `/skills/weekly-skill`，使用 `python3 -B` 运行脚本（避免在 Skill 目录生成字节码缓存）。所有命令离线、确定性、仅用 Python 3.10+ 标准库。

## 0. 路径约定

| 用途 | 路径 |
| --- | --- |
| Skill 目录 | `/skills/weekly-skill`（内含 `SKILL.md`、`scripts/`、`references/`、`assets/`） |
| 任务说明 | `/input/task.md`（若存在），以它为准 |
| 输入材料 | `/input/` 下的 `.json` / `.docx` / `.md` / `.txt`（可为包装 JSON 指向同目录 docx/md/txt，支持带空格文件名；也可能位于 `/input/environment/cases/C0X/` 等嵌套布局，`locate /input` 可列出候选、被引用辅助材料、输出契约与推荐文件） |
| 备注与草稿 | `/input/notes.json`、`/input/drafts.json` 或 `/app/work/notes.json`、`/app/work/drafts.json` |
| 中间文件 | `/app/work/`（`plan.json`、`drafts_used.json`、`run_record.json` 等） |
| 最终输出 | `/app/output/result.json` |

若 `/input/task.md` 对输出字段另有要求，以任务说明为准，并在 `result.evidence.notes` 记录差异。

## 1. 推荐流程：run 一键落盘 → 读 plan → 写 drafts → 重跑 → 复核

```bash
mkdir -p /app/work /app/output
# 0) 可选：诊断输入布局（候选文件、被引用辅助材料、输出契约、推荐文件与命令）
python3 -B /skills/weekly-skill/scripts/rewrite.py locate /input
# 1) 首跑：零参数等价于 run --input /input --output /app/output/result.json --work /app/work
#    自动发现输入/备注/草稿（无草稿时生成 polish 占位稿，仅为保真下限），写出 plan.json 与阶段 result.json
python3 -B /skills/weekly-skill/scripts/rewrite.py run
# 2) 必做：按 /app/work/plan.json 与下方第 3、4 节逐段撰写 /app/work/drafts.json（首跑的 polish 占位稿不得交付）
# 3) 重跑：自动采用 work/drafts.json；失败目标默认按 polish 自动回退（可显式 --fallback guarded）
python3 -B /skills/weekly-skill/scripts/rewrite.py run
# 4) 契约复核（多案例时把 /input/case.json 换成实际输入文件；run 也可用位置参数 run <文件>）
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

**不得把首跑的 `polish` 占位稿当作最终交付**：找不到 `drafts.json` 时 `run` 用 `polish` 规则稿占位（`work/drafts_used.json` 的 `source=polish_generated`，stdout 会明确警告），它只是保真下限；必须完成第 3 节撰写 `drafts.json` 后重跑 `run`。多案例目录（`W_MULTI_CASE` 或 `locate` 列出多个候选）须按题面指定案例显式 `run <路径>`，不要依赖零参数默认的首个候选。

`run` 的自动发现规则：

- 输入可为文件或目录；`run <位置参数>` 等价 `--input`，无参数默认 `/input`。目录递归 ≤4 层（跳过 `work/output/tests/assets/skills` 等），排序：首选 JSON 名 > 其他 `.json`（包装优先）> 首选 docx/md/txt 名 > 其他，再按层级浅优先与 `.json > .docx > .md > .markdown > .txt`；多候选记 `W_MULTI_INPUT`、跨目录同名记 `W_MULTI_CASE`；`locate /input` 可先列出候选、被引用辅助材料、输出契约与推荐文件。
- 包装 JSON（如 `brief.json` 只含 `{"docx": "manuscript with space.docx", "instructions": "..."}`）自动解析材料并合并元数据与备注：引用键可位于嵌套对象内（≤4 层），路径先相对包装 JSON 目录，再按文件名同目录，再在该目录树下 `rglob` 同名文件（另试 `materials/`、`search_root`、`environment/`）。多个引用逐个尝试：`W_WRAPPER_MULTI`/`W_WRAPPER_SKIP`/`W_WRAPPER_USED`，同目录单一材料兜底 `W_WRAPPER_FALLBACK`，也支持 base64 docx；`output_contract` 与附近 `output-requirements.md` 自动识别（详见 `references/contract.md` §1.3）。
- 备注依次查 `--notes`、`work/notes.json`、`work/case_notes.json`、`work/edit_notes.json`、输入目录同名文件、输入根目录及其 `common/`、`notes/` 同名文件；`instructions` 中命中保留提示（原样保留/保持原样/keep as is 等）的片段会按 E 编号推导为目标备注（`plan.targets[].keep_hint_in_note`）。
- 草稿依次取 `--drafts`、`work/drafts.json`、输入目录 `drafts.json`、输入根目录 `drafts.json`、无草稿时用 `polish` 自动生成（`drafts.source=polish_generated`，对保留提示目标直接输出原文；使用自动生成时 stdout 明确警告该占位稿仅保真下限、不是最终交付）。`--fallback polish|guarded` 省略时默认按 `polish` 自动回退失败目标（记录 `auto_fallback="polish"`）。
- 策略：`run --policy p.json` 中 `language`/`target_language` 覆盖输入语言（`W_POLICY_LANGUAGE`），`genre`/`register`/`locked_scope`/`author_requirements` 并入 `instructions` 并派生保留备注（`W_POLICY_REQUIREMENTS`）；输入声明 `output_contract` 或附近有 `output-requirements.md` 时自动回填契约字段（`evidence.output_contract`，详见 `references/contract.md` §4、§5）。
- 失败兜底：输入缺失/损坏或内部异常时仍写出诚实 `result.json` 与 `run_record.json`（`status=无法判断`/`失败`、`deliverables=[]`、`result.error`、`U_INPUT_*`/`U_NO_DELIVERABLES`），打印 `错误[CODE]` 并返回 2；这类结果只保证诚实，不能当作改写交付。
- 落盘：`work/plan.json`（`quality_bar`、逐目标 `highlight_goals`/`rhythm`/`protections`/`directives`/`rewrite_steps`）、`work/drafts_used.json`、`output/result.json`、`work/run_record.json`（`config/process/runtime/model/operator/output/evidence/status/missing` 等字段，只含文件名/sha256/步骤/警告/不确定码，无绝对路径与时间戳；重复运行 `result.json` 逐字节一致，`run_record.json` 仅 `output.name` 与 `evidence.result` 不同）。正常写出后退出码为 `0`，无论结果状态是否为 `成功`；输入/参数错误退出码 `2`（若 `run` 仍写出兜底结果，见下）。

## 2. 分步命令（可选）

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py inspect /input/case.json
python3 -B /skills/weekly-skill/scripts/rewrite.py plan /input/case.json /app/work/plan.json
python3 -B /skills/weekly-skill/scripts/rewrite.py draft /input/case.json /app/work/drafts_polish.json --mode polish
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback polish
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

确认 `case_id`、目标编号（E01…）、高亮短语、`note`、锁定段落及 `case.warnings`。`plan.json` 给出 `quality_bar`（5 条验收标准）、`policy_version`/`catalog`，以及每目标 tell 分值/命中（规则 ID、类别、`deletable`、`swap`、位置）、`highlight_goals`（每个高亮句对应规则与是否已匹配）、`rhythm`（句长/长句/重复句首/被动标记）、硬/软保护项快照、`directives` 与 `rewrite_steps`；先读它再动笔，重点看 `deletable=false` 的角色类断言、空泛承诺（`zh_promise`）、机械对举（`zh_both_sides`/`en_both_sides`）与无限外推（`zh_generalize`/`en_generalize`）。

`draft --mode` 支持 `identity`/`naive`/`guarded`/`polish`（默认 `polish`）。`polish` 在 `guarded` 基础上做词表内保义压词（如 with regard to→regarding、in order to→to、由于X的原因→由于X），带 `_cue_ok`（限定/否定/情态/类别集合不减弱、不新增因果/结果/转折）与 `_sentence_case` 守卫，但仍只是保真下限：可能残留不可删除的 tell（`W_RESIDUAL_TELLS`）、未消解高亮（`W_HIGHLIGHT_UNCHANGED`）或原样不动（`W_UNCHANGED_TELLS`），需按第 3 节人工/模型重写；`guarded` 只删/换不触碰保护项的命中。`naive` 仅用于对照演示，不要作为交付。

## 3. 撰写改写稿 `/app/work/drafts.json`

格式为 `{"E01": "...", "E02": "..."}`（或按 `case_id` 包一层），每个编号目标一段可直接替换原文的完整段落。逐段遵守：

1. 只改编号目标；锁定段落一字不动，目标里的 `locked` 片段原样保留；保持原语言（中文段用中文，英文段用英文）。
2. 先列出硬保护项再删套话：数字与单位（含 `mg·kg-1` 等写法）、中文数词（百分之…、三座/两座等）、引文及其归属位置（引文须留在原分句、紧邻所支持的论断）、引语、定位、缩写/术语、公式/行内代码/链接与 DOI（字符原样保留）、研究状态（拟/尚需 vs 已完成）、限定词、否定与例外（除…外）及否定类别（统计不显著/无关联、例外或排除、不能或无法、未发现/尚未/缺乏）、方向/作用词（同义方向词可换，如“提高到”→“提升到”）、因果连接、范围量词（均/仅/所有/部分）、条件/前提、比较基准（与…相比/对照/空白/基线）、定义/命名、示例状态（构造/假设示例不得删成真实数据）、适用边界（仅/只适用于…）、序次（首先/其次/最后等不得颠倒）。
3. 删除套话/空泛过渡时保留同句中的非套话信息（缩写全称、样本量、条件、比较基准、引用）；删除后整理为语法完整、标点正常的句子。
4. `deletable=false` 或角色地位类断言：整句重写，用事实陈述替代评价，不保留夸大措辞；无限外推改为数据支持的具体范围（如“可推广到供试酸性土壤”），过度断言降级是被允许的。`highlights[].unresolved` 列出的高亮句必须被改写或删除（哪怕 tell 分已降），否则报 `W_HIGHLIGHT_UNCHANGED`；句式可参照 `rhythm` 避免连续同头句与过长句。
5. 保护论断强度：计划不写成已完成，相关不写成因果，限定不删减，“不能据此判断因果关系”“尚需检验”“可能不适用”类边界句保留。
6. 长度控制在原文的 0.45–1.4 倍，全量内容单元保持率不低于 0.5，屏蔽套话后的信息保持率不低于 0.55；不要整段换写成另一层意思。
7. 原文清楚且 `note` 明确允许保留（命中保留提示，见 `references/rules.md` 第 6 节）且 tell < `keep_hint_threshold`（默认 18.0）时可原样返回，由工具在 `reason_if_kept` 写明理由；`kept` 目标豁免 `W_HIGHLIGHT_UNCHANGED`。
8. 新增因果/转折、丢失或新增结果连接仅告警（`W_CAUSAL_ADDED`/`W_CONSEQ_DROPPED`/`W_CONSEQ_ADDED`/`W_CONTRAST_ADDED`），但不得把相关写成因果；公式只做字符原样比对、链接与 DOI 只核对是否原样出现，语义等价与真实性须通读确认（见 `references/rules.md` 第 9 节）。

规则细节与全部 `F_*`/`W_*` 代码见 `references/rules.md`，字段别名、包装 JSON 与输出结构见 `references/contract.md`，逐步示例见 `references/examples.md`，P01 公开开发材料的复跑记录见 `references/p01_dev_run.md`。

## 4. 核对、逐处改动与迭代

`verify` / `assemble` 对每段输出 `verdict`、五组 `fidelity_checklist`、`unresolved` 与 `edit_map`：

- `fail`（有 `F_*`）：必须修正。按 `failures` 的代码与明细改稿，并对照 `deliverables[].edit_map.edits`（`op`、原/改区间、`rules`、`protected_kinds`、`reason`）定位到具体字符；若某改动触及 `protected_kinds` 且并非刻意，优先回退该处。
- `needs_review`（有 `W_*`）：尽量修正。`W_RESIDUAL_TELLS` 需重写整句；`W_HIGHLIGHT_UNCHANGED` 需改写/删除未消解的高亮句本身；`W_LOW_CONTENT_RECALL` / `W_LOW_INFORMATION_RECALL` 需补回遗漏信息单元；`W_LENGTH_OUTLIER` 调整详略；`W_ORDER_SIMPLIFIED` / `W_ORDER_ADDED` 核对步骤顺序；`W_CONDITION_ADDED`/`W_CAUSAL_ADDED`/`W_CONSEQ_DROPPED`/`W_CONSEQ_ADDED`/`W_CONTRAST_ADDED` 等新增或变更类告警核对是否改变语义。
- `edit_map` 超过 `edit_map_limit`（默认 40 条）时 `truncated=true`，`edits_total` 仍为真实总数；需要逐条复核时可复制 policy 并调大 `edit_map_limit` 重跑 `verify`。
- 若某目标反复 `fail` 且难以改写（如不可删除的断言），保留 `--fallback polish`（或 `guarded`）的结果（`action=rule_fallback`、`U_FALLBACK_USED`、`summary.fallback_mode`）并在最终答复中说明需人工复核。
- 建议最多 2–3 轮改写；每轮只针对报告指出的目标，不重写已通过的目标。

`assemble --fallback polish`（或 `guarded`）会先尝试原草稿；失败/缺失目标尝试规则回退稿且仅当回退稿通过核对（非 `fail`）时替换；状态可能为 `部分完成`（回退稿或复核项）。`status` 推导见 `references/contract.md` 3.4。

## 5. 契约复核与写出

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py contract /app/output/result.json --input /input/case.json
```

返回问题清单为空即通过。还要确认：

- 文件为 UTF-8（无 BOM）、`case_id` 与输入一致、`status` 在词表内；
- `deliverables` 覆盖全部编号目标，`replace_ready=true`、`rewrite` 为成段可替换文本、`edit_map` 与 `fidelity_checklist` 五组齐全（每组含 `items` 逐项条目）；
- `replacements` 与 deliverables 的非失败 `rewrite` 一致且无未知编号，`locked_paragraphs` 每项 `changed=false` 且文本与输入一致，`locked_paragraphs_untouched` 全部为真，`pending_review` 为字符串数组；
- `uncertainties` 如实列出失败/复核项与全局说明（`U_SCOPE`、`U_NOT_CHECKED`、`U_EDIT_MAP` 等）；
- `/app/work/drafts_used.json` 的 `source` 为 `auto`/`explicit`（不是 `polish_generated`），证明交付稿来自撰写的 `drafts.json` 而非规则占位稿。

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

若输入本身无法读取且无替代材料，最终输出仍应写明已知信息，并把 `status` 设为 `无法判断` 或 `失败` 并在 `uncertainties` 说明原因（不要编造改写）。`run` 在输入缺失/损坏/解析失败或内部异常（`E_INTERNAL`/`E_VALUE`）时会自动写出这样的兜底 `result.json` 与 `run_record.json`（含 `result.error{code,message}`、`summary.fail_codes`、`U_INPUT_<CODE>`、`U_NO_DELIVERABLES`，可读契约时零值回填并写 `evidence.output_contract`），打印 `已写出诚实兜底结果` 与 `错误[CODE]` 并以退出码 2 结束。

## 7. 确定性与耗时

- 无网络、无随机数、无时间戳写入结果主体；相同输入与草稿重复运行得到逐字节相同输出（`run` 两次输出 `result.json` 逐字节一致，`run_record.json` 仅 `output.name` 与 `evidence.result` 不同）。
- 内置四个样例（中/英/英文进阶/中文压力）全流程 demo 只需数秒：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

该命令比较 identity / naive / guarded / polish / curated / flawed / flawed+guarded回退 的核对结果，并做包装 JSON → DOCX（带空格路径）→ 解析 → curated → 契约 的往返检查；退出码 0 表示四个样例 curated 全部通过且状态 `成功`、flawed 期望失败码全部被抓出（`missing=[]`）、回退稿无保真失败、DOCX 往返 10 项检查全部为真。样例均为自造虚构文本，不代表官方评分。

## 8. P01 公开开发材料复跑（M02 记录）

`assets/` 下附带一份自造虚构的教育学期刊稿件及其人工改稿，用于演示完整的 M02 运行记录（输入、配置、过程、输出、证据、缺失项、状态）：

- `assets/p01_dev_case.json`（`P01-SYN-EDU-01`，9 个目标 E01–E09、2 个锁定段 L01/L02，含高亮、`notes` 与 `locked`；sha256 `b7d96c52…`）；
- `assets/p01_dev_drafts.json`（人工改稿，E01 原样保留并写明理由；sha256 `96adc3b5…`）；
- `assets/policy.json`（`rw-policy-v3`；sha256 `2abc3fc8…`）；
- `assets/p01_dev_run_record.json`（该次运行的 `run_record.json` 原件；sha256 `dc75d284…`）。

复跑命令（输出目录换成任意空目录）：

```bash
python3 -B /skills/weekly-skill/scripts/rewrite.py run \
  --input /skills/weekly-skill/assets/p01_dev_case.json \
  --drafts /skills/weekly-skill/assets/p01_dev_drafts.json \
  --policy /skills/weekly-skill/assets/policy.json \
  --work /app/work/p01 --output /app/work/p01/result.json
```

预期：`status=成功`、pass 9、kept 1、`tell_before_mean=27.41 → 0.0`、`fidelity_pass_rate=1.0`、`information_recall_mean=0.83`、`edits_total=28`、`protected_touch_total=0`、高亮 18/18、`missing.pending_review_targets=[]`；`result.json` 为 97064 字节，sha256 `b651f216adc7bc4b30662e0d39e86c105ed0db30fab6fd7745d313afb4e68b1b`（两次独立运行逐字节一致）。`run_record.json` 的 `runtime`（Python 版本/平台）与 `model`/`operator` 随执行环境变化。完整说明与字段解读见 `references/p01_dev_run.md`。
