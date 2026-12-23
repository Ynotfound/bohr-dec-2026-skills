# 输入输出契约（rw-policy-v1）

本文件说明输入材料可接受的形态、草稿格式、`result.json` 结构以及自检命令。所有路径均为运行时命令行参数，Skill 安装位置为 `/skills/weekly-skill`，常见输入为 `/input/case.json`，输出写入 `/app/output/result.json`，中间文件放 `/app/work` 或 `/tmp` 下。

## 1. 输入材料

### 1.1 支持的扩展名

| 扩展名 | 读取方式 |
| --- | --- |
| `.json` | `rw_io._normalise_case` 统一字段别名 |
| `.docx` | 仅用标准库 `zipfile` + XML 解析 `word/document.xml`；黄色高亮（`w:highlight` 为 yellow/darkYellow/gold，或 `w:shd` 填充 ffff00/fff200/ffeb3b/fff176）识别为 `highlights` |
| `.md` / `.txt` | 以空行分块；`<mark>…</mark>` 或 `==…==` 标记高亮；`[E01]` / `E01:` 前缀识别编号目标，其余块为锁定上下文 |

其他扩展名 → `E_FORMAT`；文件不存在 → `E_FILE`；编码非 UTF-8 → `E_ENCODING`；JSON 解析失败 → `E_JSON`；docx 损坏或缺少正文 → `E_DOCX`；没有任何编号目标 → `E_NO_TARGET`。

### 1.2 JSON 字段与别名

顶层：

| 规范字段 | 可接受别名 | 说明 |
| --- | --- | --- |
| `case_id` | `caseId`、`id` | 必填，写入结果外层；缺失 → `E_INPUT` |
| `targets` | `passages`、`numbered_targets`、`items` | 必填非空；缺失 → `E_TARGET` |
| `locked_paragraphs` | `locked_context`、`context`、`readonly` | 可选，未编号段落 |
| `title` / `instructions` / `language` | — | 可选；`language` 为 `zh`/`en`，缺省按文本自动判断 |

每个 target：

| 规范字段 | 可接受别名 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `target_id`、`label`、`target`、`name` | 是 | 必须匹配 `^E\d{1,3}$`（如 E01），否则 `E_TARGET`；重复 → `E_DUPLICATE` |
| `paragraph` | `text`、`original`、`passage`、`source` | 是 | 原始段落全文 |
| `highlights` | `highlight`、`highlighted`、`marked`、`spans` | 否 | 高亮短语列表（信息性，供改写定位） |
| `locked` | `locked_segments`、`fixed`、`must_keep` | 否 | 目标内不可改动片段 |
| `note` | `edit_note`、`requirement`、`instruction`、`goal`、`brief` | 否 | 编辑要求；命中保留提示时允许原样保留 |

编号不连续或顺序异常只记入 `case.warnings`（通过 `notes` 透传），不报错。

## 2. 草稿（drafts）格式

`assemble` / `verify` 接受下列任一 JSON 形态：

```json
{"E01": "改写后的段落", "E02": "..."}
{"drafts": {"E01": "..."}}
{"SYN-ZH-01": {"E01": "..."}}
```

也可直接传入已有 `result.json`，由 `drafts_from_result` 抽取每个 `deliverable.rewrite`。缺少某个编号目标时 `verify` 记 `F_MISSING_DRAFT`；多出的未知 ID 写入 `notes`。

## 3. 输出 `result.json`

### 3.1 外层字段（必需）

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `case_id` | string | 与输入一致 |
| `result` | object | 交付主体，见 3.2 |
| `evidence` | object | 证据与快照，见 3.3 |
| `status` | string | 仅取 `成功` / `部分完成` / `无法判断` / `失败` |
| `status_detail` | object | `reason`、`counts`、`requires_review`（辅助说明，可选保留） |
| `uncertainties` | array | 每项 `{target, code, level, detail, action}`；`level` 为 `info` / `review` / `blocking` |

### 3.2 `result` 内部

- `language`、`instructions`：来自输入（可空）。
- `deliverables`：按 target 顺序排列，每个目标一项：
  - `id`、`action`（`keep` / `rewrite` / `rule_fallback`）、`note`、`highlights`、`original`、`rewrite`、`replace_ready`（`rewrite` 可直接替换原段）、`reason_if_kept`（保留时非空）、`verdict`（`pass` / `needs_review` / `fail`）；
  - `fidelity_checklist`：固定五组 `facts_and_terms`、`citations_and_quotes`、`evidence_and_claim`、`ai_style_fix`、`scope_and_length`，每组含 `label`、`status`、`status_zh`、`checks`（逐项核对列表）、`details`、`summary`；
  - `unresolved`：该目标仍未解决的告警/失败代码与说明；
  - `metrics`：`tell_before`、`tell_after`、`tell_drop_ratio`、`length_ratio`、`content_recall`、命中列表等。
- `fidelity_checklist`：把所有目标的五组核对汇总成表格行，便于评审逐行核对。
- `locked_paragraphs_untouched`：锁定段落原样清单及“未改动”标记。
- `summary`：目标数、通过/复核/失败/保留/回退计数、tell 前后均值、案例级 `mentions`。

### 3.3 `evidence` 内部

`source`（输入文件名/来源）、`case_id`、`language`、`tool`（`name`、`catalog`、`policy`、`command`）、`policy_snapshot`（`keep_threshold` 等阈值与 `extra_terms` 快照）、`targets`（每个目标的 note、highlights、保护项快照、tell 命中与分值）、`locked_paragraphs`、`deterministic: true`、`external_lookup: false`、`notes`。

### 3.4 状态推导（`status`）

| 条件 | status |
| --- | --- |
| 未提供任何草稿 | `无法判断`（仅原稿占位，`U_NO_DRAFTS`） |
| `fail=0` 且 `needs_review=0` | `成功` |
| `fail=0` 但 `needs_review>0` | `部分完成`（列出复核目标） |
| `fail>0` 且至少一个目标非失败 | `部分完成`（列出未通过目标） |
| 全部目标失败 | `失败` |

`uncertainties` 中：失败项 `level=blocking`，复核项 `level=review`；全局条目包括 `U_SCOPE`（核对覆盖范围）、`U_NOT_CHECKED`（未联网核验引文等）、`U_TOOL_SCOPE`、`U_INPUT_WARNING`、`U_FALLBACK_USED`（哪些目标替换为 guarded 回退稿）。

## 4. 契约自检

`check_contract(obj, case=None, policy=None)`（`scripts/rw_verify.py`）检查：

1. 顶层必需字段齐全：`case_id`、`result`、`evidence`、`status`、`uncertainties`；
2. `case_id` 与输入一致（提供 `case` 时）；
3. `status` 属于 `status_vocabulary`；
4. `result.deliverables` 与输入目标一一对应，字段完整；
5. 列表/字典类型正确，`verdict` 取值合法。

`build_result` 在返回前自行调用该检查，不通过时抛出 `E_CONTRACT`；`rewrite.py contract result.json [--input case.json]` 可用于手工复核，返回问题清单。

## 5. CLI 退出码

- 正常完成：`0`。
- `verify`：仅当没有 `fail` 且没有告警时返回 `0`，否则返回 `1`（仍输出完整报告文件）。
- `demo`：仅当 curated 全部通过且 status 为 `成功`、flawed 至少 1 个失败、回退稿全部无失败时返回 `0`。
- 输入/参数错误：打印 `错误[CODE]: 说明`，返回 `2`。
