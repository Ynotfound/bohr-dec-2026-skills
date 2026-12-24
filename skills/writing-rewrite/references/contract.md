# 输入输出契约（rw-policy-v3 / tells-v3）

本文件说明输入材料可接受的形态（嵌套 JSON、id→文本映射、内嵌高亮标记）、包装 JSON 递归引用、备注推导、草稿格式、`run` 命令产物与 `run_record.json`、`result.json` 结构以及自检命令。所有路径均为运行时命令行参数：Skill 安装位置为 `/skills/weekly-skill`，常见输入为 `/input/` 下材料，输出写入 `/app/output/result.json`，中间文件放 `/app/work` 或 `/tmp` 下。

## 1. 输入材料

### 1.1 支持的扩展名

| 扩展名 | 读取方式 |
| --- | --- |
| `.json` | `rw_io._normalise_case` 统一字段别名；`targets` 可为数组，也可为 `{E01: "段落", E02: {...}}` 映射；`targets` 等键可位于嵌套对象（`case/meta/metadata/task/input/case_info/info/settings/data/material/source/manuscript/document/content/payload`）内（递归 ≤4 层）；段落文本中内嵌的 `<mark>…</mark>`/`==…==` 会剥离并自动并入 `highlights`；若无 `targets` 等字段且含材料引用，则按“包装 JSON”解析（见 1.3） |
| `.docx` | 仅用标准库 `zipfile` + XML 解析 `word/document.xml`；按元素本地名匹配，兼容 transitional 与 strict（`purl.oclc.org/ooxml/...`）两种命名空间；按文档顺序收集正文段落与表格单元格内段落；跳过 `w:del`/`w:moveFrom` 修订删除；黄色高亮（`w:highlight` 为 yellow/darkYellow/gold，或 `w:shd` 填充 `ffff00`/`fff200`/`ffeb3b`/`fff176`/`fff59d`/`ffff99`/`ffed6f`/`ffe082`/`ffd966`/`ffe600`/`f4e842`/`ffca28` 共 12 种）识别为 `highlights`（run 级或段落 `pPr/rPr` 级）；`E01`/`e01`/`E-01`/`[E01]` 及“目标 E01：”等前缀统一规范为 `E01`，仅含编号的段落自动接续下一段正文，无编号段落进 `locked_paragraphs` |
| `.md` / `.markdown` / `.txt` | 以空行分块；`<mark>…</mark>` 或 `==…==` 标记高亮；`[E01]` / `E01:` 前缀识别编号目标，其余块为锁定上下文；`case_id: XXX` 独立块可指定编号；`instructions` 中命中保留用法的片段按 E 编号推导为目标备注（见 1.4） |

其他扩展名 → `E_FORMAT`；文件不存在 → `E_FILE`；编码非 UTF-8 → `E_ENCODING`；JSON 解析失败 → `E_JSON`；docx 损坏或缺少正文 → `E_DOCX`；没有任何编号目标 → `E_NO_TARGET`。

### 1.2 JSON 字段与别名

顶层：

| 规范字段 | 可接受别名 | 说明 |
| --- | --- | --- |
| `case_id` | `caseId`、`id` | 必填，写入结果外层；缺失 → `E_INPUT` |
| `targets` | `passages`、`numbered_targets`、`items`、`paragraphs`、`segments`、`edits`、`edit_targets` | 必填非空（数组或 `{E01: 段落}` 映射）；缺失 → `E_TARGET` |
| `locked_paragraphs` | `locked_context`、`context`、`readonly` | 可选，未编号段落（字符串数组或 `{ref, text}` 数组；缺 `ref` 时编为 `P01`…） |
| `title` | `manuscript_title` | 可选 |
| `instructions` | `instruction`、`task`、`edit_requirements`、`brief`、`task_instruction`、`description` | 可选；命中保留用法的片段可推导为目标备注（见 1.4） |
| `language` | `lang` | 可选；`zh`/`en`，缺省按文本自动判断 |

以上元数据键位于嵌套对象内时也能取到（`_deep_pick`，递归 ≤4 层）；备注 JSON 中的 `_case_id` 可在输入缺失 `case_id` 时补位。

每个 target：

| 规范字段 | 可接受别名 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `target_id`、`targetId`、`label`、`target`、`name`、`key`、`code` | 是 | 必须匹配 `^E\d{1,3}$`（如 E01，小写自动转大写），否则 `E_TARGET`；重复 → `E_DUPLICATE` |
| `paragraph` | `text`、`original`、`passage`、`source`、`body`、`original_text`、`source_text` | 是 | 原始段落全文；内嵌 `<mark>`/`==…==` 会剥离并并入 `highlights` |
| `highlights` | `highlight`、`highlighted`、`marked`、`spans`、`marks`、`highlight_spans` | 否 | 高亮短语列表（供改写定位与 `W_HIGHLIGHT_UNCHANGED` 检查）；未在段落中逐字出现的片段被忽略并记 `W_HIGHLIGHT` |
| `locked` | `locked_segments`、`fixed`、`must_keep` | 否 | 目标内不可改动片段 |
| `note` | `edit_note`、`requirement`、`instruction`、`goal`、`brief`、`note_zh`、`brief_note`、`requirement_text` | 否 | 编辑要求；命中保留提示时允许原样保留；为空时取备注 JSON 中同编号说明 |

编号不连续或顺序异常只记入 `case.warnings`，不报错。

### 1.3 包装 JSON（只描述材料位置）

当 `.json` 顶层没有 `targets` 等字段，但含材料引用时按包装 JSON 解析，便于直接交付 `/input/brief.json` 这类只指路的题目：

- 引用键（按顺序查找）：`docx`、`docx_path`、`word`、`word_file`、`document`、`document_path`、`manuscript`、`manuscript_path`、`source_file`、`input_file`、`file`、`files`、`materials`、`attachments`、`documents`、`path`；值可为字符串、对象（取 `path`/`file`/`filename`/`name`/`docx`/`document`/`href`/`src`/`file_path`/`source`）或列表。仅接受 `.docx`/`.md`/`.markdown`/`.txt`。引用键不在顶层时，会在嵌套对象（`case/meta/metadata/task/input/case_info/info/settings/data/material/source/manuscript/document/content/payload` 以及 `files`/`attachments`/`materials`）中递归查找（≤4 层）。
- 路径按顺序尝试：相对包装 JSON 目录（含 `materials/` 等子路径）→ 候选声明的 `search_root` → 包装目录树下 `rglob` 同名文件 → 同树 `environment/` 等子目录，取第一个命中；支持带空格路径（如 `manuscript with space.docx`）。引用值可为 base64 docx（`docx_base64` 等键或 `data:...wordprocessingml...;base64,...`）。
- 元数据别名（`_deep_pick` 递归取）：`case_id`/`caseId`/`id`、`language`/`lang`、`title`/`manuscript_title`、`instructions`/`instruction`/`task`/`edit_requirements`/`brief`/`task_instruction`/`description`；备注字典键：`notes`、`target_notes`、`edit_notes`、`case_notes`、`requirements`、`note_map`。
- 多引用与容错：多个引用逐个尝试并记 `W_WRAPPER_MULTI`；缺失/损坏引用记 `W_WRAPPER_SKIP` 后继续；采用第一个可解析文件记 `W_WRAPPER_USED`；显式引用全不可用但同目录（或 `materials/`）恰有一个受支持材料时用它并记 `W_WRAPPER_FALLBACK`；确无可用材料才报 `E_FILE`。`source.wrapper` 记录包装文件名。
- 输出契约：JSON 中出现 `output_contract`/`outputContract`/`output_schema`/`output_requirements`/`required_outputs`/`required_fields`/`output_fields`/`result_contract`/`output_spec`（或 `contract`/`deliverables_spec`）时，按字段名列表、`{name: type}`、`{fields:[...]}` 或 JSON-Schema 风格提取顶层字段、类型与 `children` 子字段写入 `case.output_contract{source, fields}`；未声明时在当前目录及上两级（含 `common/`）查找 `output-requirements.md`/`output_requirements.md` 并解析字段名。回填与校验见 §4、§5。

### 1.4 备注（notes）

`inspect/plan/assemble/verify/run` 可接收备注 JSON（`--notes` 或 `run` 自动发现）：目标键（大小写规范为 `E01` 等）映射到编辑说明；保留元键 `_case_id`、`_language`、`_title`、`_instructions`（也接受 `case_id`/`language`/`title`/`instructions` 等写法并归一为下划线小写元键）。备注文件不存在 → `E_FILE`；顶层非对象 → `E_NOTES`。

从 `instructions` 推导备注：`rw_io._derive_notes` 按 `。；;` 与换行切分指令，只保留命中保留提示（`KEEP_HINT_TEXT_RE`：原样保留/保持原样/保持不变/原封不动/无需改动/无需修改/不做改动/不做修改/可原样/可保留/保留原文/不改动/直接保留/keep as is/keep it as is/keep it unchanged/leave as is/leave unchanged/no change/retain as is）的片段，并把片段中出现的目标编号（如 E03）归属为该目标的 `note`；未显式给 `note` 的目标采用推导结果，并记入 `plan.targets[].keep_hint_in_note`。

## 2. 草稿（drafts）格式

`assemble` / `verify` / `run` 接受下列任一 JSON 形态：

```json
{"E01": "改写后的段落", "E02": "..."}
{"drafts": {"E01": "..."}}
{"SYN-ZH-01": {"E01": "..."}}
```

也可直接传入已有 `result.json`，由 `drafts_from_result` 抽取每个 `deliverable.rewrite`。缺少某个编号目标时 `verify` 记 `F_MISSING_DRAFT`；多出的未知 ID 写入 `notes`。进入 `result.json` 后 `case_id` 以输入为准。

## 3. 输出 `result.json`

### 3.1 外层字段（必需）

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `case_id` | string | 与输入一致 |
| `result` | object | 交付主体，见 3.2 |
| `evidence` | object | 证据与快照，见 3.3 |
| `status` | string | 仅取 `成功` / `部分完成` / `无法判断` / `失败` |
| `status_detail` | object | `reason`、`counts`、`requires_review` |
| `uncertainties` | array | 每项 `{target, code, level, detail, action}`；`level` 为 `info` / `review` / `blocking` |

### 3.2 `result` 内部

- `language`、`instructions`：来自输入（可空）。
- `deliverables`：按 target 顺序排列，每个目标一项：
  - `id`、`action`（`keep` / `rewrite` / `rule_fallback`）、`note`、`highlights`、`original`、`rewrite`、`replace_ready`（`rewrite` 可直接替换原段）、`reason_if_kept`（保留时非空）、`verdict`（`pass` / `needs_review` / `fail`）；
  - `fidelity_checklist`：固定五组 `facts_and_terms`、`citations_and_quotes`、`evidence_and_claim`、`ai_style_fix`、`scope_and_length`（多一组或少一组都过不了契约），每组含 `label`、`status`（`pass`/`warn`/`fail`）、`status_zh`、`checks`（本组触发的代码列表）、`details`、`items`（该组逐项核对条目）、`summary`（含数字/中文数词/术语/语言、引文锚点最低重合度、公式/代码/链接、否定类别、因果/结果/转折、边界、条件/比较/定义/示例/序次、高亮消解、信息保持率与改动统计的实算摘要）；
  - `edit_map`：见 3.5；
  - `unresolved`：该目标仍未解决的告警/失败代码与说明数组（`["F_...: 明细", ...]`）；
  - `metrics`：`tell_before`、`tell_after`、`tell_drop_ratio`、`length_ratio`、`content_recall`、`information_recall`、`edit_count`、`protected_touch_count`、`language_ok`、`unchanged`、`kept`、`highlight_total`、`highlight_resolved`、`highlight_unresolved`。
- `fidelity_checklist`：数组，与 deliverables 一一对应，每行含 `id`、`changed`、`kept`、`verdict`、`status_zh`、`group_status`（五组分组状态映射）、`tell_before`、`tell_after`、`information_recall`、`highlight_unresolved`、`edit_stats`（`sentences_modified`/`sentences_removed`/`sentences_added`/`protected_touch_count`）、`original_excerpt`、`rewrite_excerpt`、`review_flags`。
- `replacements`：`{目标编号: rewrite}`，仅含 `verdict != fail` 且 `rewrite` 非空的目标，值必须与 deliverables 中同编号的 `rewrite` 一致。
- `locked_paragraphs_untouched`：`count`、`refs`、`statement`；`locked_paragraphs`：数组，每项 `{ref, text, changed: false}`，`text` 必须与输入锁定段落一致。
- `pending_review`：字符串数组（如 `"E03: W_HIGHLIGHT_UNCHANGED: …"`），汇总全部 deliverable 的 `unresolved`。
- `summary`：`targets`、`pass`、`needs_review`、`fail`、`kept`、`fallback_used`、`fallback_mode`（`polish`/`guarded`/`null`）、`tell_before_mean`、`tell_after_mean`、`tell_drop_ratio_mean`、`fidelity_pass_rate`、`information_recall_mean`、`edits_total`、`sentences_changed_total`、`protected_touch_total`、`highlight_total`、`highlight_resolved`、`highlight_unresolved`、`fail_codes`、`warn_codes`、`fully_delivered`。

### 3.3 `evidence` 内部

`source`（输入文件名/kind/sha256，包装 JSON 含 `wrapper`）、`case_id`、`language`、`tool`（`name`、`catalog: tells-v3`、`policy: rw-policy-v3`、`command`）、`policy_snapshot`（`keep_threshold`、`keep_hint_threshold`、`min_tell_drop_ratio`、`length_ratio_min`、`length_ratio_max`、`content_recall_min`、`masked_recall_min`、`edit_map_limit`、`extra_terms`）、`targets`（数组，每个目标含 `id`、`note`、`highlights`、`highlight_resolution`、`tell_before`、`tell_after`、`tell_hits_before`、`tell_hits_after`、`facts`（`numbers`、`citations`、`citation_checks`、`quotes`、`locators`、`terms`、`cn_numbers`、`formulas`、`code`、`urls`）、`claims`（`plan`、`done`、`tentative`、`hedges`、`negations`、`directions`、`scope`、`conditions`、`comparators`、`definitions`、`examples`、`causal`、`consequence`、`contrast`、`boundary`、`negation_classes`、`order`）、`content_recall`、`information_recall`、`edits_total`、`protected_touch_count`、`sentences_changed`、`language_ok`、`content_units_total`、`content_units_dropped`、`length_ratio`、`locked_ok`、`failures`、`warnings`、`rule_fallback`）、`locked_paragraphs`（编号列表）、`deterministic: true`、`external_lookup: false`、`notes`。

### 3.4 状态推导（`status`）

| 条件 | status |
| --- | --- |
| 未提供任何草稿 | `无法判断`（仅原稿占位，`U_NO_DRAFTS`） |
| `fail=0` 且 `needs_review=0` | `成功` |
| `fail=0` 但 `needs_review>0` | `部分完成`（列出复核目标） |
| `fail>0` 且至少一个目标非失败 | `部分完成`（列出未通过目标） |
| 全部目标失败 | `失败` |

`uncertainties` 中：失败项 `level=blocking`，复核项 `level=review`；全局条目包括 `U_SCOPE`（核对覆盖范围）、`U_NOT_CHECKED`（未联网核验引文等）、`U_TOOL_SCOPE`、`U_INPUT_WARNING`（输入警告如 `W_MULTI_INPUT`/`W_WRAPPER_MULTI`）、`U_EDIT_MAP`（逐处改动仅供定位复核）、`U_FALLBACK_USED`（哪些目标替换为 `polish`/`guarded` 回退稿）。

### 3.5 `edit_map` 结构

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `sentence_alignment` | array | 每项 `original_index`/`rewrite_index`（可为 null）、`status`（`same`/`modified`/`removed`/`added`）、`similarity`、`original`、`rewrite` |
| `edits` | array | 每项 `op`（`delete`/`insert`/`replace`）、`original_span`（`[i1,i2]`）、`rewrite_span`（`[j1,j2]`）、`original`、`rewrite`、`rules`（规则 ID 数组）、`protected_kinds`（保护项类型数组）、`reason`（中文理由）；超过 `edit_map_limit` 时截断 |
| `edits_total` | int | 真实改动总数（不因截断缩小） |
| `truncated` | bool | 是否因超过 `edit_map_limit` 被截断 |
| `stats` | object | `sentences_original`、`sentences_rewrite`、`sentences_modified`、`sentences_removed`、`sentences_added`、`edits_total`、`deleted_chars`、`inserted_chars`、`unchanged_ratio`、`protected_touch_count` |

## 4. `run` 命令（自动发现与落盘）

```bash
# 零参数主命令（等价于 --input /input --output /app/output/result.json --work /app/work；首跑无 drafts 时生成的 polish 稿仅为保真下限占位，不得直接交付，须写 drafts.json 后重跑）
python3 -B /skills/weekly-skill/scripts/rewrite.py run
# 完整形式（位置参数 path 等价于 --input；可加 --drafts/--notes/--policy/--fallback）
python3 -B /skills/weekly-skill/scripts/rewrite.py run [path] \
  [--input /input] [--output /app/output/result.json] [--work /app/work] \
  [--drafts /app/work/drafts.json] [--notes /input/notes.json] [--policy ...] [--fallback polish|guarded]
# 先诊断输入目录：候选文件、被引用辅助材料、输出契约、推荐文件
python3 -B /skills/weekly-skill/scripts/rewrite.py locate /input
```

- 输入发现：`path` 位置参数或 `--input` 可为文件或目录。目录递归 ≤4 层收集候选，跳过 `work/output/outputs/results/result/node_modules/__pycache__/.git/skills/submission/.venv/venv/tests/assets/references/scripts/roundtrip`、隐藏目录及 `drafts*`/`notes*`/`result*`/`verify_*`/`plan_*`/`run_record*`/`output*`/`task.md`/`readme*`/`output-requirements*`/`skill.md` 等；排序：首选 JSON 名（`case.json`/`input.json`/`case_input.json`/`task_input.json`/`input_case.json`）> 其他 `.json` > 首选 docx/md/txt 名 > 其他，再按层级浅优先与 `.json > .docx > .md > .markdown > .txt/.text`。多候选记 `W_MULTI_INPUT`；跨目录同名输入记 `W_MULTI_CASE`（只处理首个，其余请单独 `run <文件>`）；目录无候选或不存在 → `E_FILE`（退出码 2）。`locate` 输出 `root`、`candidates`、每项 `case_id~`/`kind`/`contract=`/`materials=`、被引用辅助材料与 `推荐:`。
- 备注发现：`--notes` 显式指定；否则依次查 `work/notes.json`、`work/case_notes.json`、`work/edit_notes.json`、输入目录同名文件、输入根目录及其 `common/`、`notes/` 同名文件。
- 草稿选择：`--drafts` 显式 > `work/drafts.json` > 输入目录及输入根目录 `drafts.json` > 无草稿时用 `polish` 规则稿自动生成（`drafts.source` 取 `explicit`/`auto`/`auto_invalid:<CODE>`/`polish_generated`/`auto_invalid:<CODE>+polish_generated`；自动读取失败记录 `auto_invalid:<CODE>` 并回退 `polish`）；自动 `polish` 稿对 `note` 命中保留提示的目标直接输出原文（`kept` 并写理由）。`--fallback polish|guarded` 省略时默认按 `polish` 回退失败/缺失目标（`summary.fallback_used`/`fallback_mode` 记录）。无草稿或使用自动 `polish` 稿时 stdout 明确警告该占位稿仅保真下限、不是最终交付；多候选/多案例（`W_MULTI_INPUT`/`W_MULTI_CASE`）同样在 stdout 警告，多案例须显式传路径逐个运行，不要依赖零参数默认的首个候选。
- 策略覆盖：`--policy` JSON 另支持 `language`/`target_language`（覆盖输入语言，记 `W_POLICY_LANGUAGE`）与 `genre`/`register`/`locked_scope`/`author_requirements`（并入 `instructions` 并派生保留备注，记 `W_POLICY_REQUIREMENTS`）。
- 失败兜底：输入缺失/损坏/解析失败或意外异常（`E_INTERNAL`/`E_VALUE`）时 `run` 仍写出诚实 `result.json` 与 `run_record.json`：`status` 为 `无法判断`（`E_FILE`/`E_NO_TARGET`/`E_EMPTY`）或 `失败`，`deliverables=[]`、`result.error{code,message}`、`summary.fail_codes={code:1}`、`uncertainties` 含 `U_INPUT_<CODE>` 与 `U_NO_DELIVERABLES`（blocking），`run_record` 带 `error`，可读契约时零值回填并写 `evidence.output_contract`；stdout 打印 `已写出诚实兜底结果: <output> (status=…)` 与 `错误[CODE]: …`，退出码 2。
- 固定写出：
  - `work/plan.json`：同 `plan` 命令（含 `catalog: tells-v3`、`policy_version: rw-policy-v3`、`quality_bar`、逐目标 `highlights`/`highlight_goals`/`rhythm`/`protections`/`directives`/`rewrite_steps`、`keep_hint_in_note`）；
  - `work/drafts_used.json`：`{case_id, source, drafts}`；
  - `<output>`：完整 `result.json`（UTF-8 无 BOM）；
  - `work/run_record.json`：`tool`（`writing-rewrite`）、`command`（`rewrite.py run`）、`case_id`、`input{name,kind,sha256}`、`wrapper`、`notes`、`policy_version`、`catalog`、`drafts{source,file}`、`fallback`、`auto_fallback`（省略 --fallback 时为 `polish`，否则 null）、`config{policy_version,catalog,fallback,input,notes}`、`process{steps,command,deterministic,randomness: "none (deterministic)",external_lookup}`、`runtime{python,implementation,platform}`、`model{name: null,note}`、`operator: null`、`output{name,sha256,status,counts,summary 10 项}`、`evidence{plan: "plan.json",drafts_used,result,result_sha256,run_record: "run_record.json"}`、`status`、`steps: [inspect, plan, drafts, assemble, contract]`、`warnings`、`uncertainties`（代码去重排序）、`missing{human_drafts,pending_review_targets,note}`、`deterministic: true`、`external_lookup: false`。只含文件名与哈希，不含绝对路径或时间戳；同一输入重复运行 `result.json` 逐字节一致，`run_record.json` 除 `output.name` 与 `evidence.result` 外一致。`missing.human_drafts=true` 表示已提供 drafts 文件（无需人工补稿），`false` 表示使用规则下限稿。
- `run` 正常写出后返回 `0`（无论 `status` 是否为 `成功`，需按摘要与 `unresolved` 修订草稿后重跑）；输入/参数错误或异常兜底时仍写出结果但返回 `2`。

## 5. 契约自检

`check_contract(obj, case=None, policy=None)`（`scripts/rw_verify.py`）检查：

1. 顶层必需字段齐全：`case_id`、`result`、`evidence`、`status`、`uncertainties`；
2. `case_id` 非空且与输入一致（提供 `case` 时）；
3. `status` 属于 `status_vocabulary`；
4. `result.deliverables` 非空、与输入目标一一对应且不重复；每项必须含 `id`、`original`、`rewrite`、`fidelity_checklist`、`verdict`、`replace_ready`、`action`、`unresolved`、`metrics`、`edit_map`；
5. 非 `fail` 目标的 `rewrite` 非空；`replace_ready` 与 `verdict`/`rewrite` 一致；`verdict` 仅取 `pass`/`needs_review`/`fail`；
6. `fidelity_checklist` 恰好包含五组，且每组 `status` 为 `pass`/`warn`/`fail`；
7. `edit_map` 为含 `edits` 数组的对象，每条改动含 `op`、`original_span`、`rewrite_span`、`rules`、`reason`；
8. `result.fidelity_checklist` 为数组且行编号与 deliverables 一致，每行含 `id`、`verdict`、`group_status`；
9. `evidence` 非空对象，`evidence.targets` 编号与 deliverables 一致；
10. `uncertainties` 数组每项含 `target`、`code`、`level`、`detail`、`action`；
11. `result.replacements` 为对象，仅含非 `fail` 且 `rewrite` 非空的目标，值与对应 deliverable 的 `rewrite` 一致，且不得含未知编号；
12. `result.locked_paragraphs` 为数组，每项 `changed=false`，`text` 与输入锁定段落一致；
13. `result.pending_review` 为字符串数组；
14. deliverables 的 `metrics` 含 `highlight_total`/`highlight_resolved`/`highlight_unresolved`，`summary` 含 `fallback_mode` 与三项高亮统计。
15. 若 `case` 含 `output_contract`：每个契约字段必须存在于顶层（否则“输出契约要求顶层字段 {name} 缺失”），声明类型须与值匹配（string/array/object/integer/number/boolean/null，否则“输出契约字段 {name} 类型应为 {type}，当前为 …”）；`children` 子字段在顶层对象或嵌套对象递归校验（“输出契约要求 {p}.{c} 缺失”/“输出契约字段 {p}.{c} 类型应为 {type}”）。`build_result` 先调用 `apply_output_contract` 回填：已有字段按类型纠正（`coerced`），缺失字段按别名映射（`filled`）或按类型默认补齐（`defaulted`/`unmapped`），报告写入 `evidence.output_contract{found,source,fields,mapped,filled,defaulted,coerced,unmapped}`，并追加 `U_CONTRACT_DEFAULT`（review）与 `U_CONTRACT_FILL`（info）。

`build_result` 在返回前自行调用该检查，不通过时抛出 `E_CONTRACT`；`rewrite.py contract result.json [--input case.json]` 可用于手工复核，返回问题清单。

## 6. CLI 退出码

- 正常完成：`0`（`inspect`/`plan`/`draft`/`assemble`/`run`/`contract` 通过时）。
- `verify`：仅当没有 `fail` 且没有任何告警时返回 `0`，否则返回 `1`（仍输出完整报告）。
- `contract`：通过返回 `0`，发现问题返回 `1`。
- `draft --mode`：`identity`/`naive`/`guarded`/`polish`，默认 `polish`。
- `demo`：仅当四个样例 curated 全部 `pass` 且 `status=成功`、flawed 至少 1 个失败且期望失败码齐全（`missing=[]`）、`flawed+guarded回退` 全部无失败、DOCX 往返检查 10 项（`wrapper_resolved/case_id/language/target_ids/paragraphs/highlights/notes/locked/curated_pass/contract_ok`）全部为真时返回 `0`。
- 输入/参数错误：打印 `错误[CODE]: 说明`，返回 `2`；`run` 仍写出兜底 `result.json`/`run_record.json`（见 §4 失败兜底），其余子命令不写半成品。`main` 顶层兜底把未预期异常转为 `错误[E_INTERNAL]: <类型>: <摘要>` 返回 `2`，`run` 同时写兜底结果；首参不是子命令时按 `run <首参>` 处理，无参数默认 `run`。
