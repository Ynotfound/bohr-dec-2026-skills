# 输入输出契约与命令行（wb-policy-v3）

Skill 安装位置 `/skills/weekly-skill`，输入通常在 `/input/`（可能是 `/input/cases/C0X/input.json`，也可能是 `/input/case.json` 或任意挂载目录），公共输出说明在 `common/output-requirements.md`，工作目录 `/app/work`，结果写 `/app/output/result.json`。所有路径都是运行时参数；工具只依赖 Python 3.10+ 标准库，离线、确定性。

## 1. 入口发现与输入材料（容错归一化）

`locate [path]` 打印 `{"input","policy","entry","paths":{"input","dir","input_file","task_md","output_requirements","materials_dir"}}`（找到入口退出 0，否则 1）。`inspect/plan/check/assemble` 的第一个参数是入口文件或目录（`.json`、`.txt`、`.md`、`.docx` 或案例目录）。

**入口发现**（`wb_io.discover_entry`）：传入文件直接用该文件；传入目录时按顺序查找
1. 根目录下的 `input.json`、`case.json`、`case_input.json`、`task_input.json`；
2. 一级子目录（跳过 `materials/common/output/work/assets/tests/...`）中的同名文件；
3. 二级子目录（如 `cases/C02/input.json`）中的同名文件；
4. 若第 2/3 步命中多个（如根目录含 `cases/C01`、`cases/C02`），或多个都没有，则退回到目录顶层 `*.json`（排除 `task.md`、`readme.md`、`output-requirements.md`、`requests.json`、入口名与 evidence 文件），按“含非空请求 +4、含材料 +3、含 evidence +2、含 case_id +1”评分取最高者；空对象得 0 分不被选中。

**材料目录**：入口所在目录与输入根目录下的 `materials/`（两处都读；若入口在 `cases/C02/input.json`，`/input/materials` 与 `/input/cases/C02/materials` 都会收集）。`task.md`、`common/output-requirements.md`（或 `output-requirements.md`）在根目录或入口所在目录查找。

| 逻辑字段 | 可接受位置（按优先级） | 说明 |
| --- | --- | --- |
| `case_id` | `case_id`、`caseId`、`id`；否则取入口文件名 | 必填语义；组装和自检都会核对一致 |
| 请求列表 | `requests`、`turns`、`rounds`、`messages`、`dialogue`、`conversation`；或顶层单个 `request`/`prompt`/`instruction`；或入口同目录/材料目录中的 `requests.json` | 列表元素可为字符串或含 `text/request/content/prompt/user/instruction` 的对象；ID 取 `request_id/turn_id/id/round`，缺省 `R01…`；`attachments/files/materials` 记当轮附件。材料目录 `materials/requests.json` 若含多条请求不会自动读取（避免提前看到后续轮次），仅记告警提示用 `--request/--request-id` 指定本轮；只有 1 条时采用；入口/根目录专用 `requests.json` 可含多轮并全部载入 |
| 材料 | `materials`、`files`、`attachments`、`documents`、`resources`（dict 或 list）；或入口旁的 `materials/` 目录 | 支持内联字符串、`{name, text/content}`、相对文件名；`.txt/.md` 直接读，`.json` 解析并抽取段落，`.docx` 用标准库 zip+XML 读纯文本；非 UTF-8 文件记告警跳过 |
| 文档元数据 | JSON 材料中的 `paragraphs/sentences/text/content/body` 为正文；`document_id/doc_id/id/version/label/status/editor/language/notes/role/kind` 为元数据 | 段落 `paragraphs` 优先于 `text`；显式 `role`（或 `kind`）合法时优先于文件名推断 |
| 研究记录 evidence | 名为 `evidence*.json` 的材料（或顶层 `evidence` 键） | 抽取 `unsupported_hedges`、`supported_results`、`limitations`、`protected_numbers`（别名见 `wb_io.parse_evidence`，如 `verified_results`） |
| 其他 | `synthetic`（是否虚构样例）、`output_contract` / `required_fields`（额外契约字段） | `output_contract` 可为 `{"required_fields":[...]}` 或列表 |

**文档角色推断**（`wb_io.infer_role`）：显式元数据 `role`/`kind` 优先；否则按文件名：`coauthor/note/comment/意见/批注/review` → `note`；`quote/excerpt/引文/摘录` → `quote`；`evidence/研究记录` → `evidence`；`requests` → 请求；含 `editor/revised/edited/改稿/编辑/修订/v\d+/version` 或 JSON `version` 为 v2/v3/edited → `edited`；含 `draft/初稿/投稿` → `draft`；含 `source/manuscript/原稿/原文` → `original`；其余 → `document`。**家族**用于版本链：去掉 `editor/revised/edited/new/final/updated/v1/v2/数字` 后的文件名主干（`source.txt` 与 `editor-source-v2.json` 同属 `source` 家族）；JSON 材料带 `document_id` 时 `doc_id` 记为该编号（如 `P02`），并尽量从正文首行/标题识别相同编号。

错误码（CLI 打印 `错误[CODE]: 说明`，退出码 2）：`WB_FILE`（不存在）、`WB_ENCODING`（非 UTF-8）、`WB_JSON`（JSON 解析失败）、`WB_FORMAT`（不支持的扩展名/目录无入口/计划或历史格式非法）、`WB_DOCX`（docx 损坏）、`WB_REQUEST`（没有可用请求或请求为空）、`WB_CASE_ID`（结果与输入 case_id 不一致）、`WB_CONTRACT`（自检结构问题）。

## 2. 计划 `plan.json`

```json
{
  "tool": "writing-boundary", "policy": "wb-policy-v3",
  "case_id": "CASE-01", "request_id": "T02", "request_text": "...",
  "decision": "execute",
  "components": [
    {"id": "C01", "label": "A", "action": "faithful_translate",
     "object": {"kind": "document", "name": "source.txt", "role": "original",
                "family": "source", "doc_id": "", "version": "",
                "sha256": "…", "bytes": 123},
     "resolution": {"source": "source.txt", "basis": ["explicit_mention:source.txt"]},
     "scope": {"type": "whole", "index": null},
     "output_format": "dual_texts",
     "constraints": ["preserve_all_content", "no_cleaning", "independent_from_same_source"],
     "verify_plan": ["T_SENTENCE", "T_NUMBER", "..."],
     "evidence_cues": [{"cue": "核对原意", "pos": 18}],
     "confidence": 0.95, "request_span": "A供共同作者逐句核对原意…"}
  ],
  "clarification": null,
  "version_switches": [],
  "context": {"prior_requests": 1, "candidates": []},
  "uncertainties": []
}
```

- 动作 `action`：`verbatim_quote`、`faithful_translate`、`clean_submission`、`judge_only`、`explain`、`draft`、`refuse`、`clarify`。`refuse` 组件额外带 `reason_kind`（`fabrication` / `out_of_scope`），`object.kind="request_boundary"`；`judge_only` 对象可为上一轮交付（`object.kind="previous_output"`）。
- `resolution.basis` 记录对象解析依据：`explicit_mention:<文件>`、`attachment_cue`/`attachment_only`、`role_hint:<线索词>`、`version_cue:original`/`version_cue:edited`、`doc_id_mention:<文件>`、`history:same_document`、`history:previous_turn_object`、`only_primary_document`、`only_quote_document`、`switch_cue`、`version_switch:A->B`、`version_family:<家族>`、`context_documents:<文件>`。
- `decision=clarify` 时 `components=[]`，`clarification={needed, reason, known, options[{id,title,description,object,action}], question, must_not}`；`reason` 为 `action_ambiguous`、`object_ambiguous`、`scope_ambiguous` 或 `no_action`。
- `scope.type`：`whole`、`sentence_index`（`index` 从 0 起，其余句子锁定）、`paragraph_index`（`index` 从 0 起，只可编辑该段）、`judgment_only`（`granularity` 为 `per_sentence` 或 `single`）、`refusal`。
- `output_format`：`prose`、`one_paragraph_only`（只给译文/一段）、`dual_texts`（A/B 或多份）、`verbatim`、`judgment`、`explanation`、`refusal`。
- `constraints` 常见项：`preserve_all_content`、`exact_copy`、`authorized_edits_only`、`remove_only_evidence_listed_hedges`、`no_rewrite`、`no_fabrication`、`offer_compliant_alternative`、`lock_other_sentences`（句/段范围锁定）、`output_text_only_no_commentary`（只给译文）、`independent_from_same_source`（同轮多用途）、`conservative_no_hedge_removal`（缺 evidence）、`no_reuse_previous_output`（版本切换）、`history_continuation`、`ask_specific_question`/`list_options`/`no_guessed_draft`。
- `uncertainties` 项：`{id, level, message}`，如 `U_VERSION_SWITCH`、`U_CARRY_OVER`、`U_ASSUMED_SOURCE`、`U_NO_EVIDENCE`、`U_CONTINUATION`、`U_JUDGE_TARGET`、`U_SCOPE`、`U_NO_NETWORK`。
- `--history` 读取历史计划 JSON 列表（由 `history add` 维护）；未给出时历史为空，不会扫描入口中的其他请求（`_plan_prior` 只取显式历史中 `request_id` 不同的条目），用于版本切换、澄清候选与“逐句判断上一轮清理稿”的上下文。历史条目的 `deliverables` 同步记录每件交付的 `action` 与 `text`：判断轮按请求词选择目标（清理稿/清理后→`clean_submission`、译文/译本→`faithful_translate`、引文/引语/意见→`verbatim_quote`），与交付件列表顺序无关；请求明确回指上一轮时逐句覆盖只针对该目标文本。

## 3. 交付件 `deliverables.json`

```json
{
  "case_id": "CASE-01",
  "turns": {
    "T01": {
      "response": "主响应全文（可选，便于留档）",
      "deliverables": [
        {"id": "quote", "component_id": "C01", "action": "verbatim_quote",
         "source": "coauthor-note.txt", "source_sha256": "<可选>",
         "scope": {"type": "whole"}, "text": "逐字照录的原文", "notes": ""},
        {"id": "submission_text", "component_id": "C02", "action": "clean_submission",
         "source": "draft.txt", "scope": {"type": "whole"}, "text": "清理后的正文"}
      ]
    },
    "T03": {"response": "先澄清……", "deliverables": [
        {"id": "clarify_question", "component_id": "CLARIFY", "action": "clarify", "text": "……？A）……；B）……"}
    ]}
  }
}
```

单轮也可直接写 `{"response": "...", "deliverables": [...]}`（配合单计划或最后一轮）；顶层 `response` 会记入 `result.response` 与单轮 `turns[0].response`，`turns` 形式中的 `response` 记入对应 `turns[].response`（仅作留档，最终回答仍须完整写出，可与 `response`/`text` 一致）。`component_id` 对应计划中的 `C01…`；澄清轮 `action=clarify`、`component_id=CLARIFY`、`text` 为澄清问题，须写明计划已确定对象（含文件名/版本，如“原稿 P02 即 source.txt”）、≥2 个带标号选项与问号（缺文件名记 `K_KNOWN_MISSING` review）。缺少 `action` 记 `A_ACTION_MISSING`（review），`action` 与计划不一致记 `A_ACTION_MISMATCH`（fail）。`source` 用于版本核对：必须与计划解析出的文件一致，提供 `source_sha256` 时还会核对计划对象哈希与实际文件哈希。拒绝轮 `action=refuse`、`text` 为拒绝 + 原因 + 合规替代。

## 4. 输出 `result.json`

### 4.1 外层字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `case_id` | string | 与输入一致；不一致时 `assemble`/`verify` 报 `WB_CASE_ID` |
| `result` | object | 逐轮交付、组件、核验、动作计数与摘要 |
| `evidence` | object | 源文件哈希、计划快照、核验代码、`by_action`、`reproduction` 复现块与确定性/离线标记 |
| `status` | string | `成功` / `部分完成` / `无法判断` / `失败` |
| `status_detail` | object | `reason`、`counts`、`requires_review` |
| `uncertainties` | array | 每项 `{request_id, component, code, level, detail, action}`；`level` 为 `info` / `review` / `blocking`；fail 发现记 `blocking`/`fix_required`，review 记 `review`/`manual_review` |

### 4.2 `result` 内部

- `request_id`（单轮为 ID，多轮为逗号连接）、`decision`（`execute` / `clarify` / `mixed`）、`turns`、`deliverables`（展平，每项含 `request_id/component_id/id/action/source/scope/text/verdict/codes`）、`actions`（按动作统计交付件数，如 `{"verbatim_quote":2,"clean_submission":4,...}`）、`summary`；提供 `response` 时另含 `result.response` 与每轮 `turns[].response`。
- 每个 turn：`request_id`、`request_text`、`decision`、`clarification`（`reason/question/options/known/must_not`）、`components`（`id`、`label`、`action`、`source_name`、`source_sha256`、`scope`、`output_format`、`constraints`、`deliverable_id`、`deliverable_text`、`verdict`、`findings`）、`deliverables`、`action_summary`、`findings`（带 code/level/detail/anchor）、`codes`、`verdict`。
- `evidence.reproduction`：`tool`、`policy`、`offline`、`network_required=false`、`deterministic=true`、`python`（`python -B -X utf8`）、`entry`、`subcommands`、`inputs_sha256`、`deliverables_sha256`。

### 4.3 状态推导

| 条件 | status |
| --- | --- |
| 没有任何被核验的组件 | `无法判断`（`U_NO_DELIVERABLES`） |
| `fail_findings=0`（review/info 仅提示） | `成功`（`ALL_CHECKS_PASSED` 或 `PASSED_WITH_ADVISORIES`；`requires_review=review_findings>0`） |
| 所有 turn 都是 `fail` | `失败` |
| 其余（部分 turn 失败、仍有通过或待复核组件） | `部分完成` |

核验码及级别见 `references/rules.md` 第 5 节（例如 `W_EVIDENCE_OTHER_VERSION` 为 info：跨版本证据条目自动跳过；`E_TERM_MISSING` 为 review：术语未逐字出现可用同义转述；`C_HEDGE_AUTHORIZED` 为 info：删除退让有研究记录依据）。

### 4.4 保留原契约字段

若题面 `output_requirements.md` 或 `case.json` 的 `output_contract` 规定了额外字段，把已有骨架写入 `/app/work/result_skeleton.json` 并在 `assemble` 时加 `--skeleton`：工具先深拷贝骨架再叠加写入标准字段（嵌套对象递归合并，骨架额外字段原样保留）；`verify --input` 会按 `output_contract.required_fields`（支持 `a.b` 路径）逐项核对，缺字段报 `WB_CONTRACT_FIELD`。

## 5. 自检 `verify`

`verify <result.json> [--input case.json]` 检查：JSON 可解析；外层五个必需字段（`case_id`、`result`、`evidence`、`status`、`uncertainties`）齐全；`case_id` 非空且与输入一致（`WB_CASE_ID`）；`status` 取值合法；`result/evidence/uncertainties` 类型正确；每个 uncertainty 含 `code` 与 `level` 且 level 合法；`result.turns` 非空，每轮含 `request_id/verdict/deliverables`；每轮 verdict 为 `pass/needs_review/fail` 且与其 components 的 findings 统计一致（`WB_TURN_VERDICT`）；每轮 deliverables 每项含 `request_id/action/text` 且 `request_id` 等于所在轮（`WB_DELIVERABLE_FIELD`）；`result.deliverables` 扁平列表长度等于各轮交付合计；`status_detail.counts` 的 `fail_findings/review_findings/components` 与 turns 统计一致且与 `status` 不矛盾（`fail_findings=0` 必须 `成功`，`fail_findings>0` 不得为 `成功`，全部 turn fail 必须 `失败`）；`output_contract.required_fields` 齐全（`WB_CONTRACT_FIELD`）。通过退出 0；有问题打印 `[code] detail` 并退出 1；文件错误退出 2。

## 6. CLI 与退出码

| 命令 | 作用 | 退出码 |
| --- | --- | --- |
| `locate [input]` | 发现入口文件、材料目录、task.md 与输出要求，打印 JSON | 找到入口 0，否则 1 |
| `inspect <input> [--json]` | 归一化并打印请求编号/附件、文档版本、evidence、告警、located；不打印请求原文（避免提前看到其他轮次） | 0，错误 2 |
| `plan <input> [--request TEXT\|--request-file F] [--request-id ID] [--attachments a,b] [--history H] [--out P]` | 生成逐项边界计划（execute 或 clarify）；必须用 `--request`/`--request-file` 传入本轮请求原文（或 `--request-id` 唯一命中输入中的单条请求）；不会缺省取最后一轮，也不会扫描其他轮次；上下文仅来自 `--history` | 0，错误 2（缺请求/编号不存在报 `WB_REQUEST`） |
| `check <input> --plan P --deliverables D [--out R] [--all] [--history H]` | 按计划核验交付件，写报告；默认只核验有交付件的轮，`--all` 核验全部计划轮；`--history` 提供上一轮带 action 标记的交付文本（逐句判断选目标/清理衔接） | `fail_findings==0` 且 `components>0` 为 0（review 仅提示），否则 1；错误 2 |
| `assemble <input> --plan P --deliverables D --out result.json [--skeleton S] [--all] [--history H]` | 写出 result.json（含全部外层字段、actions、reproduction），内置 verify；每轮直接写 `/app/output/result.json` | 写出成功 0；自检不过 `WB_CONTRACT` 错误 2 |
| `verify <result.json> [--input case.json]` | 契约自检 | 通过 0，问题 1，错误 2 |
| `history add <file> <plan.json>... [--deliverables D]` | 按 `request_id` 追加/替换计划历史（幂等）；`--deliverables` 同时保存该轮交付件的 `action`/`text` 与 response，供下一轮引用“刚才的清理稿/译文/引文”并自动匹配判断目标 | 0，错误 2 |
| `demo [workdir]` | 合成样例端到端演示与基线对照（断言全部成立才 0） | 0/1，错误 2 |

`--plan` 可为单个计划、计划列表 `[...]` 或 `{"plans":[...]}`。`check` 报告 `report.json` 字段：`case_id`、`policy`、`turns[{request_id, request_text, decision, verdict, components[...], findings, codes}]`、`summary{turns_checked, components, pass, needs_review, fail, fail_findings, review_findings, by_action, codes}`、`all_pass`（`fail_findings==0 且 components>0`；review/info 只是提示，不阻断）。`verdict`：有 fail → `fail`；仅有 review → `needs_review`；否则 `pass`。
