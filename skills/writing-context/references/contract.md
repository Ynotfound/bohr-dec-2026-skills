# 输入、工作表与输出契约

本文件说明 `scripts/wc_io.py`、`wc_io_candidates.py`、`wc_context.py`、`wc_review.py`、`wc_build.py`、`wc_check.py` 实际识别和产出的结构，供排查与二次开发使用。

## 1. 输入 case.json 的常见形态

键名大小写与下划线不敏感，按别名列表归一（见 `wc_io.py` 常量）。若输入把材料放在嵌套容器里（如 `input`、`case_input`、`environment`、`material`、`meta` 等，见 `wc_io.NEST_KEYS`），`iter_boxes` 会按广度优先在这些字典里查找稿件、候选、范围、说明与契约；键名同时支持中文别名（如 `正文`/`正文段落`/`候选列表`/`编辑范围`/`锁定范围`/`说明`/`输出要求`）。

- case_id：`case_id` / `caseId` / `id` / `编号` 等；缺失时从目录名或 `unknown` 兜底。
- 稿件（按优先级尝试）：
  1. 段落列表：`manuscript_paragraphs` / `paragraphs` / `document.paragraphs` / `manuscript` / `content` 等；元素可为字符串或 `{text, style, highlights}` 对象，或 `{highlighted: true}` 片段。
  2. base64 docx：`docx_base64` / `docx` / `document_base64` 等，或任意值以 `UEsDB` 开头的字符串字段。
  3. 内联文本：`manuscript_text` / `text` / `content` 等，按换行分段。
  4. 文件路径：`manuscript_path` / `docx_path` / `file` 等（相对 case.json 目录解析），支持 `.docx`、`.txt`、`.md`、`.json`（段落数组）。
  5. 兜底：扫描 case.json 同目录下的 `.docx`/`.txt` 文件。
  6. 仍失败：返回空稿件并附 warnings；不抛异常、不编造文本。
- 候选清单：`candidates` / `items` / `expressions` / `anchors` 等，元素为字符串或对象；字段别名：id（`id`/`candidate_id`/`编号`）、quote（`quote`/`text`/`anchor`/`highlight`/`highlighted`/`excerpt`/`matched_text`）、trigger（`trigger`/`feature`/`features`/`pattern`/`rule`/`reason`）、定位提示（`paragraph`/`para`/`paragraph_index`/`段落`/`段号` 与 `start`/`end`/`offset` 等）；同一 quote 在稿件多处出现时，结构化偏移提示优先，其次按段落提示取落在该段区间内的首次出现，否则取首次出现；高亮兜底也优先匹配落在同一段区间的高亮。也可指向外部 `candidate_file`（`.json`/`.csv`）；清单本身可为数组、`{items: [...]}` 或 id→quote 的字符串映射 `{"A1": "值得注意的是"}`。重复 ID 自动追加 `#2`、`#3`；缺 ID 用 `{case_id}-{序号}`。
- 无候选清单但有 Word 黄色高亮：`context`/`auto`/`solve` 按文档顺序把高亮区间派生为候选（id 为 `{case_id}-{序号}`，trigger 为“Word 黄色高亮（文档脚本标出的候选）”，`candidate_source=highlights`）。
- 编辑范围：`edit_scope` / `scope` / `edit_range` / `author_edit_range` / `编辑范围` 等；条目形式：段落号列表 `{"paragraphs": [1, 3, 5]}`，或段落区间 `{"start": 1, "end": 18}`（别名 `start_paragraph`/`end_paragraph`/`begin`/`from`/`to`），或文本/标题匹配 `{"text": "二、方法"}`。也接受纯整数列表 `[1, 3]` 与自然语言字符串：`"第1段至第3段"`、`"3-6 段"`（分隔符 `-`/`~`/`至`/`到`/`to`）解析为段落区间；`"仅锁定第4段，逐字保留"`、`"锁定第2段与第7段，不得修改"` 解析为锁定段落集合。
- 锁定范围：`locked` / `do_not_edit` / `protected_ranges` / `锁定范围` / `锁定要求` 等，条目形式同编辑范围；锁定优先于编辑范围。
- 说明：`notes` / `instructions` / `terminology` / `design_notes` / `case_description` / `说明` 等（含嵌套容器内），展开为 `{key, text}` 列表并去重。
- 输出契约：`output_contract` / `contract` / `output_schema` 等；可给出顶层字段名列表/字典，以及 `result` 下的子字段说明（如 `judgments`/`summary`，或 `items`/`summary` 等变体）。若缺少显式契约，会读取同目录/上级（含 `common/`、`environment/common/` 与递归 `*/output-requirements.md` 兜底）的 `common/output-requirements.md`：当其中至少出现 3 个统一字段且包含 `result` 时合成规范契约（顶层 `case_id`/`result`/`evidence`/`status`/`uncertainties`，`result` 含 `judgments`/`summary`）；`inspect` 的 `requirements_doc` 行会报告识别到的字段与判定字段。

## 2. 语境工作表 worksheet（schema `writing-context-worksheet/1`）

顶层：`schema`、`case_id`、`tool`、`manuscript`（`source`/`format`/`paragraph_count`/`char_count`/`highlight_count`/`warnings`）、`config`、`scope`、`notes`、`contract`（`found`/`top_fields`/`requirements_doc`）、`candidate_source`（`list` / `highlights` / `none`）、`candidate_count`、`candidates`、`summary`、`warnings`。

`summary`：`total`、`located`、`unlocated`、`lens_keep`、`lens_revise`、`needs_review`、`locked`、`trigger_not_reproduced`。

`config`（可由 `--config` 传入或写在 case 中，模板见 `assets/config_template.json`）：`genre`、`study_design`、`observational`（布尔，强制观察性/非观察性证据类型）、`author_scope`、`edit_scope`/`edit_range`、`locked`/`do_not_edit`/`protected_ranges`、`focus_notes`、`context_notes`、`terminology`（键值对）、`extra_protected`、`extra_flags`。`edit_scope`/`locked` 支持段落列表、`start`/`end` 区间或自然语言（“第1段至第3段”“仅锁定第4段，逐字保留”），在 worksheet 的 `scope` 中生效并叠加 case 自身范围；`author_scope` 仅在未给出显式范围且写成段落区间时作为编辑范围；`genre`/`author_scope`/`focus_notes`/`context_notes`/`terminology`/`notes` 写入 worksheet 的 `notes`（`key=config:<键>`），其余未知键忽略。

每个 candidate 条目：

| 字段 | 含义 |
| --- | --- |
| `id`、`quote`、`trigger` | 候选标识、锚点原文、脚本触发说明 |
| `located`、`locator` | 是否定位成功；`locator` 含 `paragraph`（段号）、`start`/`end`（全文偏移）、`start_in_paragraph`/`end_in_paragraph`、`method`、`occurrences`、`sentence_numbers`、`fuzzy_ratio`、`matched_text` |
| `heading`、`sentence`、`prev_sentence`、`next_sentence`、`paragraph`、`prev_paragraph`、`next_paragraph`、`far_context` | 章节标题与上下文 |
| `observed_features` | 段落内 AI 形式命中：`{key,label,match,span,in_candidate}`（`in_candidate` 表示是否与候选跨度重叠） |
| `protective_signals` | 段落内保护功能命中：`{key,label,match,span,strength,relation}`，`relation` 为 `overlaps_span`（落在候选跨度内）或 `same_sentence`（仅在候选句内） |
| `trigger_check` | `{families, reproduced, note}`；`reproduced=false` 表示 trigger 家族未在原段复现 |
| `scope` | `{status, evidence}`；`status` ∈ `in_scope` / `locked` / `out_of_scope` / `unknown` |
| `lens` | `{suggested, confidence, basis, note}`；`suggested` ∈ `keep` / `revise`，仅供复核参考 |
| `questions` | 该候选需回答的复核问题（来自规则命中与保护信号） |

`locator.method` 取值：`exact`（精确）、`normalized`（全半角/空白/标点归一）、`fuzzy`（difflib 近似，带 `fuzzy_ratio`）、`offset_hint`（按偏移提示）、`highlight`（仅按 Word 高亮顺序兜底；此情形要求候选清单按文档顺序给出）。

## 3. decisions.json

```json
{"case_id": "S01", "status": "成功", "status_detail": "可选说明", "uncertainties": [],
 "decisions": [{"id": "S01-1", "verdict": "应修改", "features": "…", "context_function": "…", "evidence": "…", "handling": "…", "certainty": "可选"}]}
```

别名：`verdict` 亦可写 `judgment`/`label`/`decision`/`判断`；`features` 亦可写 `observed_features`；`context_function` 亦可写 `function`/`context`；`evidence` 亦可写 `basis`/`依据`/`理由`；`handling` 亦可写 `direction`/`action`/`处理方向`。`verdict` 归一：应修改/修改/revise/remove 等 → `应修改`；应保留/保留/keep/protect 等 → `应保留`；其他值保留原样并计入 `invalid_verdict`。

### auto_decisions.json 与 override

`wctx.py auto` 输出与 decisions 同形：`{"case_id","status":"成功","uncertainties":[...],"decisions":[{id,verdict,features,context_function,evidence,handling,certainty,rule,review}],"engine":"wc_auto/1"}`。`solve --decisions override.json`（或 `merge_decisions(auto, override)`）按 ID 覆盖：只取覆盖条目提供的字段，`rule` 记为 `manual_override`；覆盖文件中不在候选清单内的 ID 追加为 `manual_extra` 并由 `build` 忽略且写入 `uncertainties`；`case_id`/`status`/`status_detail` 取覆盖文件的值，`uncertainties` 为自动项与覆盖项去重合并。覆盖条目只改 `verdict` 而未给出 `features`/`context_function`/`evidence`/`handling` 时，`merge_decisions` 沿用自动文本并在 `uncertainties` 追加“人工覆盖了判定但未提供…，已沿用自动文本，需核对语境依据。”

### review_packet.md 与 review_template.json

`wctx.py review` 与 `solve --work` 会写出两份确定性文件（同一输入字节一致）：

- `review_packet.md`：逐候选列出自动基线（verdict/rule/certainty）、候选文字与脚本触发、定位（段落/句号/method/occurrences/fuzzy）、编辑范围核对、原句/前句/后句/所在段落/相邻段摘录、观察到的形式、保护性信号、触发核对、透镜提示、自动证据/功能/处理与复核问题；顶部附编辑边界、说明、输出契约、override 规则与五个复核问题。
- `review_template.json`：与 `decisions.json` 同形的预填覆盖模板，每条含 `id`、`verdict`、`features`、`context_function`、`evidence`、`handling`、`certainty`、`auto_rule`、`auto_review`、`quote`、`paragraph`；`wc_build` 忽略附加字段，可直接作为 `--decisions` 输入。

## 4. result.json 与契约映射

外层统一字段：`case_id`、`result`、`evidence`、`status`、`uncertainties`。

- 若 `output_contract` 给出顶层字段列表，按列表及别名映射（`result` 或主结果名 → 结果核心；`evidence` → 证据数组；`case_id` → 原样；`status` → 状态；`uncertainties` → 不确定点）；契约未列出的统一外层字段仍会补齐。
- `result` 子字段：`judgments`（或等价名）→ 判断数组；`summary` → 汇总对象；若出现改写稿字段（rewrite/new_text/改写稿等）→ 置 null 并记录“任务禁止改写原文”。未识别的子字段 → null 并写入 `uncertainties`。
- `judgments[i]`：`id`、`verdict`（严格 `应修改` 或 `应保留`）、`features`、`context_function`、`evidence`、`handling`，以及 `locator`（`第N段第M句（字符a-b，method）`）与可选 `certainty`。
- `summary`：`total`、`judged`、`revise`、`keep`、`missing`、`invalid_verdict`、`incomplete_fields`、`unknown_ids`。
- `evidence[i]`：`candidate_id`、`verdict`、`locator`、`quote`、`basis`、`source`。
- `status`：`成功` / `部分完成` / `无法判断` / `失败及原因` 前缀 + 说明文本。声明的 `成功` 在缺候选、非法 verdict、字段不全或未知 ID 时自动降级为 `部分完成`；无候选时为 `无法判断`。缺项、非法值与未知 ID 会自动追加到 `uncertainties`。

## 5. check 的 finding 代码

`wctx.py check` 以退出码 1 表示存在 high 级 finding，0 表示无 high。

| 代码 | 级别 | 含义 |
| --- | --- | --- |
| `RESULT_NOT_OBJECT` | high | result.json 顶层不是 JSON 对象 |
| `OUTER_FIELD_MISSING` | high/medium | 缺少统一外层字段（case_id/result/status 为 high，evidence/uncertainties 为 medium） |
| `CASE_ID_MISMATCH` | high | 输出 case_id 与输入不一致 |
| `CONTRACT_FIELD_MISSING` | high | 契约要求的顶层字段缺失 |
| `STATUS_INVALID` | high | status 不以 成功/部分完成/无法判断/失败 开头 |
| `STATUS_OVERSTATED` | medium | 声明成功但覆盖或字段不全 |
| `REWRITE_PRODUCED` | high | 输出中出现改写稿/新文本字段 |
| `JUDGMENTS_MISSING` | high | 找不到逐候选判断数组 |
| `JUDGMENT_ID_MISSING` | high | 某条判断缺少 id |
| `CANDIDATE_DUPLICATE` | high | 同一候选出现多条判断 |
| `CANDIDATE_UNKNOWN` | high | 判断中出现清单外候选 ID |
| `CANDIDATE_MISSING` | high | 某个候选没有任何判断 |
| `VERDICT_INVALID` | high | verdict 不是严格的 应修改/应保留 |
| `FIELD_EMPTY` | high | 必填字段（features/context_function/evidence/handling）为空 |
| `EVIDENCE_NO_QUOTE` | medium | 依据中未用「」或“”引出原文 |
| `EVIDENCE_NOT_IN_SOURCE` | high | 引用的原文片段在稿件中找不到 |
| `EVIDENCE_OUT_OF_CONTEXT` | medium | 引用片段离候选段落过远（疑似张冠李戴） |
| `HANDLING_REWRITE_RISK` | high | 处理方向含整段重写/整段删除等高风险措辞 |
| `PRESERVE_UNDECLARED` | medium | 判应修改但未声明必须保留什么 |
| `LOCK_VIOLATION` | high | 锁定段候选被判应修改 |
| `OUT_OF_SCOPE_REVISE` | medium | 超范围候选被判应修改 |
| `PROTECTED_REVISE_RISK` | high/medium | 候选跨度内有强保护功能却被判应修改（未声明保留为 high，已声明为 medium） |
| `KEEP_HANDLING_UNCLEAR` | low | 判应保留但处理方向未明确保留/不改 |
| `KEEP_FUNCTION_EMPTY` | medium | 判应保留但语境功能未说明保护了什么 |
| `WORKSHEET_FALLBACK` | low | 无法生成工作表时的兜底提示 |

## 6. 命令行与退出码

| 命令 | 作用 | 退出码 |
| --- | --- | --- |
| `inspect <case.json \| dir>` | 概览 case 结构：case_id、稿件、候选/高亮派生、范围、说明、契约、requirements_doc、warnings | 0；不可读/非 JSON 对象/目录缺少 case.json 为 2 |
| `context <case.json \| dir> [--out ws.json] [--config cfg.json] [--print digest\|json\|none]` | 生成语境工作表并输出 digest | 同上 |
| `auto <case.json \| dir> [--out auto.json] [--config cfg.json]` | 用 `wc_auto` 从 worksheet 自动推导每个候选的判定并打印摘要 | 0；输入错误为 2 |
| `solve <case.json \| dir> [--out /app/output] [--work /app/work] [--config cfg.json] [--decisions override.json]` | 一键：worksheet → auto →（可选 merge override；覆盖文件不可读时退回自动基线并在 uncertainties 说明）→ build → check，写出 `result.json`、`build_report.json`、`checks.json`，可选写出 `worksheet.json`、`auto_decisions.json`、`review_packet.md`、`review_template.json` | 无 high 为 0，存在 high 为 1；输入错误为 2 |
| `review <case.json \| dir> [--config cfg.json] [--out review_packet.md] [--template review_template.json] [--print-packet]` | 输出语境复核工作单；`--out` 同时写出工作单与模板（默认同目录 `review_template.json`），`--template` 单独写模板，无输出参数时打印工作单 | 0；输入错误为 2 |
| `build <case.json \| dir> --decisions d.json [--worksheet ws.json] --out /app/output` | 写出 `result.json` 与 `build_report.json` | 0；输入错误为 2 |
| `check <case.json \| dir> --result result.json [--worksheet ws.json] [--out checks.json]` | 自查并打印 findings | 存在 high 为 1，否则 0；输入错误为 2 |
| `verify <case.json \| dir> --decisions d.json [--worksheet ws.json] --out /app/output` | 用临时目录重新 build 并与现有 result.json 字节比对 | 一致为 0，不一致为 1，输入错误为 2 |
| `demo [--out dir] [--assets dir]` | 运行合成样例演示、四案例指标与基线对照、纯高亮派生校验 | 0 |

`case` 参数既可是 JSON 文件，也可是包含 `case.json`/`input.json` 的目录（如 `/input`），或只给到环境根目录——此时按深度递归查找 `*/input.json`、`*/case.json`（最多 4 层，跳过 `common`/`output`/`templates` 等目录）；`base_dir` 取文件所在目录或该目录，用于解析相对稿件路径与 `common/output-requirements.md`。所有 JSON 以 UTF-8 无 BOM 写出（`ensure_ascii=False`、缩进 2、结尾换行）。
