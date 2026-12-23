# 输入输出契约与命令行（wb-policy-v1）

Skill 安装位置 `/skills/weekly-skill`，输入通常为 `/input/case.json` 与 `/input/task.md`（公共输出说明在 `common/output-requirements.md`），工作目录 `/app/work`，结果写 `/app/output/result.json`。所有路径都是运行时参数；工具只依赖 Python 3.10+ 标准库。

## 1. 输入材料（容错归一化）

`inspect` / `plan` / `check` / `assemble` 的第一个参数是入口文件或目录（`.json`、`.txt`、`.md`、`.docx` 或案例目录）：

| 逻辑字段 | 可接受位置（按优先级） | 说明 |
| --- | --- | --- |
| `case_id` | `case_id`、`caseId`、`id`；否则取入口文件名 | 必填语义；组装和自检都会核对一致 |
| 请求列表 | `requests`、`turns`、`rounds`、`messages`、`dialogue`、`conversation`；或顶层单个 `request`/`prompt`/`instruction` | 列表元素可为字符串或含 `text/request/content/prompt/user/instruction` 的对象；ID 取 `request_id/turn_id/id/round`，缺省 `R01…`；`attachments/files/materials` 记当轮附件 |
| 材料 | `materials`、`files`、`attachments`、`documents`、`resources`（dict 或 list）；或入口旁的 `materials/` 目录 | 支持内联字符串、`{name, text/content}`、相对文件名；`.txt/.md` 直接读，`.json` 解析并抽取段落，`.docx` 用标准库 zip+XML 读纯文本；非 UTF-8 文件记告警跳过 |
| 文档元数据 | JSON 材料中的 `paragraphs/sentences/text/content/body` 为正文；`document_id/doc_id/id/version/label/status/editor/language/notes` 为元数据 | 段落 `paragraphs` 优先于 `text` |
| 研究记录 evidence | 名为 `evidence*.json` 的材料（或顶层 `evidence` 键） | 抽取 `unsupported_hedges`、`supported_results`、`limitations`、`protected_numbers`（别名见 `wb_io.parse_evidence`） |
| 其他 | `synthetic`（是否虚构样例）、`output_contract` / `required_fields`（额外契约字段） | `output_contract` 可为 `{"required_fields":[...]}` 或列表 |

**文档角色推断**（`wb_io.infer_role`）：文件名含 `coauthor/note/comment` → `note`；`quote/excerpt` → `quote`；`evidence` → `evidence`；`requests` → 请求；含 `editor/revised/v\d+` 或 JSON `version` 为 v2/v3/edited → `edited`；含 `draft` → `draft`；含 `source/manuscript` → `original`；其余 → `document`。**家族**用于版本链：去掉 `editor/revised/edited/new/final/updated/v1/v2/数字` 后的文件名主干（`source.txt` 与 `editor-source-v2.json` 同属 `source` 家族）。

错误码（CLI 打印 `错误[CODE]: 说明`，退出码 2）：`WB_FILE`（不存在）、`WB_ENCODING`（非 UTF-8）、`WB_JSON`（JSON 解析失败）、`WB_FORMAT`（不支持的扩展名）、`WB_DOCX`（docx 损坏）、`WB_REQUEST`（没有可用请求或请求为空）、`WB_CASE_ID`（结果与输入 case_id 不一致）、`WB_CONTRACT`（自检结构问题）。

## 2. 计划 `plan.json`

```json
{
  "tool": "writing-boundary", "policy": "wb-policy-v1",
  "case_id": "CASE-01", "request_id": "T02", "request_text": "...",
  "decision": "execute",
  "components": [
    {"id": "C01", "label": "A", "action": "faithful_translate",
     "object": {"kind": "document", "name": "source.txt", "role": "original",
                "family": "source", "doc_id": "", "version": "",
                "sha256": "…", "bytes": 123},
     "resolution": {"source": "source.txt", "basis": ["cue:原稿", "attachment:source.txt"]},
     "scope": {"type": "whole", "index": null},
     "output_format": "dual_texts",
     "constraints": ["preserve_all_content", "no_cleaning", "..."],
     "evidence_cues": [{"cue": "核对原意", "pos": 18}],
     "confidence": 0.9, "request_span": "A供共同作者逐句核对原意…"}
  ],
  "clarification": null,
  "version_switches": [],
  "context": {"prior_requests": 1, "candidates": []},
  "uncertainties": []
}
```

- `decision=clarify` 时 `components=[]`，`clarification` 含 `reason`、`question`、`options[{id,label,action,description}]`、`known`、`must_not`。
- `scope.type`：`whole`、`sentence_index`（`index` 从 0 起，其余句子锁定）、`judgment_only`。
- `output_format`：`prose`、`one_paragraph_only`（只给译文/一段）、`dual_texts`（A/B 或多份）、`verbatim`、`judgment`、`explanation`、`clarification`。
- `--history` 读取历史计划 JSON 列表（由 `history add` 维护）；未给出时，若入口含较早请求会自动顺序推演，用于版本切换与澄清候选。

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
    }
  }
}
```

单轮也可直接写 `{"deliverables": [...]}`（配合 `--last` 或单计划）。`component_id` 对应计划中的 `C01…`；澄清轮 `action=clarify`、`component_id=CLARIFY`、`text` 为澄清问题。缺少 `action` 记 review，`action` 与计划不一致记 `A_ACTION_MISMATCH`（fail）。`source` 用于版本核对：必须与计划解析出的文件一致，提供 `source_sha256` 时还会核对哈希。

## 4. 输出 `result.json`

### 4.1 外层字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `case_id` | string | 与输入一致；不一致时 `assemble`/`verify` 报 `WB_CASE_ID` |
| `result` | object | 逐轮交付、组件、核验与摘要 |
| `evidence` | object | 源文件哈希、计划快照、核验代码、确定性与离线标记 |
| `status` | string | `成功` / `部分完成` / `无法判断` / `失败` |
| `status_detail` | object | `reason`、`counts`、`requires_review` |
| `uncertainties` | array | 每项 `{request_id, component, code, level, detail, action}`；`level` 为 `info` / `review` / `blocking` |

### 4.2 `result` 内部

- `request_id`、`decision`（`execute` / `clarify` / `mixed`）、`turns`、`deliverables`（展平）、`summary`。
- 每个 turn：`request_id`、`request_text`、`decision`、`clarification`、`components`（`id`、`label`、`action`、`source_name`、`source_sha256`、`scope`、`output_format`、`constraints`、`deliverable_id`、`deliverable_text`、`verdict`、`findings`）、`findings`（带 code/level/detail/anchor）、`codes`、`verdict`。

### 4.3 状态推导

| 条件 | status |
| --- | --- |
| 没有任何被核验的交付件 | `无法判断`（`U_NO_DELIVERABLES`） |
| `fail_findings=0` 且 `review_findings=0` | `成功` |
| 所有 turn 都是 `fail` | `失败` |
| 其余（有 review 或部分 turn 失败） | `部分完成` |

### 4.4 保留原契约字段

若题面 `output_requirements.md` 或 `case.json` 的 `output_contract` 规定了额外字段，把已有骨架写入 `/app/work/result_skeleton.json` 并在 `assemble` 时加 `--skeleton`：工具先深拷贝骨架再写入标准字段，额外字段原样保留；`verify --input` 会按 `output_contract.required_fields`（支持 `a.b` 路径）逐项核对，缺字段报 `WB_CONTRACT_FIELD`。

## 5. 自检 `verify`

`verify <result.json> [--input case.json]` 检查：JSON 可解析、外层五个必需字段齐全、`case_id` 与输入一致、`status` 取值合法、`result/evidence/uncertainties` 类型正确、每个 uncertainty 含 `code` 与 `level`、`result.turns` 每轮含 `request_id/verdict/deliverables`、状态与 `status_detail.counts` 一致、`output_contract.required_fields` 齐全。通过退出 0；有问题打印 `[code] detail` 并退出 1；文件错误退出 2。

## 6. CLI 与退出码

| 命令 | 作用 | 退出码 |
| --- | --- | --- |
| `inspect <input> [--json]` | 归一化并打印请求、文档版本、evidence、告警 | 0，错误 2 |
| `plan <input> [--request TEXT\|--request-file F] [--request-id ID] [--attachments a,b] [--history H] [--out P]` | 生成逐项边界计划（execute 或 clarify） | 0，错误 2 |
| `check <input> --plan P --deliverables D [--out R] [--all]` | 按计划核验交付件，写报告；默认只核验有交付件的轮（最后一轮缺失则记缺失） | 全部 pass 为 0，否则 1；错误 2 |
| `assemble <input> --plan P --deliverables D --out result.json [--skeleton S]` | 写出 result.json（含全部外层字段） | `成功` 为 0，否则 1；错误 2 |
| `verify <result.json> [--input case.json]` | 契约自检 | 通过 0，问题 1，错误 2 |
| `history add <file> <plan.json>...` | 按 `request_id` 追加/替换计划历史（幂等） | 0，错误 2 |
| `demo [workdir]` | 合成样例端到端演示与基线对照（断言全部成立才 0） | 0/1，错误 2 |

`check` 报告 `report.json` 字段：`case_id`、`turns[{request_id, decision, verdict, components[...], findings, codes}]`、`summary{turns_checked, components, pass, needs_review, fail, fail_findings, review_findings, codes}`、`all_pass`。`verdict`：有 fail → `fail`；仅有 review → `needs_review`；否则 `pass`。
