# 输入变体、输出契约与边界（reading-nanopubs 1.0.0）

## 1. 输入识别（`prepare` / `inspect`）

`case.json` 为 JSON 对象。脚本按以下顺序找正文，找到即用：

1. 文本容器键（按顺序）：`paragraphs`、`passages`、`blocks`、`materials`、`sections`、`documents`、`corpus`。也可出现在 `case` / `input` / `data` 包装对象里。
   - 列表元素为字符串 → 一段；为对象 → 取 `text` / `content` / `paragraph` / `body` / `passage` / `sentence`，并可带 `id` / `paragraph_id` / `pid`、`page` / `page_number` / `page_no`、`section` / `section_title` / `heading`；对象内嵌 `paragraphs` / `passages` / `blocks` 列表时递归展开，外层 `title` 作文段 `section`。
   - 字典 → 键作文段 `section`（或 `id` 前缀），值为字符串/列表/对象。
2. `full_text` / `text` / `body` / `abstract_text`（仅当上面没找到段落）：纯文本按换页符与页标记分段、按空行分块。
3. `files` / `materials_files` / `corpus_files` / `attachments` 与 `materials_dir` / `corpus_dir` / `input_dir`（仅当仍无段落）：`.txt` / `.md` / `.json` 直接读入并递归；`.pdf` 或其他二进制记 `NEEDS_TEXT_EXTRACTION`（标准库不解析 PDF，先用环境工具转文本再重跑）。

来源字段识别：`paper` / `source` / `publication` / `metadata` / `article` / `document` 对象，或顶层同名键。字段：`title`、`authors`（字符串按 `;` `,` ` and ` 拆分或列表）、`year`（取第一个四位年份）、`venue`、`doi`、`version`、`url`、`identifier`。缺失字段进 `paper.missing_fields` 并生成 `SOURCE_FIELD_MISSING`。

`case_id` 取 `case_id` / `id` / `caseId`；都没有时用 `case-<sha256 前 12 位>` 由来源与首段派生。`task` 取 `task` / `task_description` / `instruction`；`output_contract` 取 `output_contract` / `output_spec` / `required_fields`。

## 2. `result.json` 顶层契约

`run` 保留输入顶层中未被结果占用的字段（如 `task`、`output_contract`、自定义问题或约束），并写入：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `case_id` | string | 与输入一致 |
| `status` | string | `success` / `partial` / `cannot_determine` / `failed` |
| `task` | string/null | 输入任务说明 |
| `output_contract` | any | 原样保留 |
| `paper` | object | 规范化来源元数据 + `missing_fields` + `source_id` |
| `paragraphs` | list | 规范化段落（`id`、`page`、`section`、`text`），证据偏移的基准 |
| `claims` | list | 原子断言（字段见 rules.md §2），按 `claim_id` 排序 |
| `nanopublications` | list | 每条断言一个 Nanopublication：`id`、`assertion`、`provenance`（`evidence` + `source` + `extraction`）、`publication_info`、`confidence`、`checks` |
| `evidence_index` | list | `E001..`，与 claims 一一对应的证据定位表（`evidence_id`、`claim_id`、`paragraph_id`、`page`、`section`、`char_start`、`char_end`、`snippet`、`length`、`verbatim`、`evidence_type`） |
| `sources` | list | 单元素列表：`source_id`、`title`、`authors`、`year`、`venue`、`doi`、`version`、`url`、`identifier`、`missing_fields`、`paragraph_count` |
| `duplicate_groups` | list | `{kept, duplicates: [{claim_id, paragraph_id, char_start, char_end}], normalized}` |
| `uncertainties` | list | `{uid, code, severity, message, related_claim}`，按出现顺序 |
| `checks` | list | 全部断言的检查码汇总 `{code, severity, message, claim_id}` |
| `summary` | object | 计数与分布（见下） |
| `output_contract_fields` | object | 输入 `output_contract` 列出的字段 → `{mapped_to, present, note}` |
| `ingestion` | object | 输入规范化统计与跳过的材料 |
| `run` | object | `{skill, version, command, deterministic: true, input, generated_with}`；不含时间戳 |

`summary` 键：`paragraphs`、`sentences`、`raw_clauses`、`claims`、`duplicates_removed`、`direct`、`indirect`、`confidence`（`high/medium/low`）、`relations`（关系→计数，按键排序）、`check_counts`（码→计数，按键排序）、`uncertainties`（`info/warn/error` 计数）、`evidence_verbatim`（偏移逐字回读通过的断言数）、`source_missing_fields`。

`output_contract_fields` 别名表（键名小写、去空白后匹配，其次子串匹配）：

| 契约字段名（常见写法） | 映射到 |
| --- | --- |
| `claims`, `assertions`, `atomic_claims` | `claims` |
| `nanopublications`, `nanopubs` | `nanopublications` |
| `evidence`, `evidence_index`, `evidence_spans` | `evidence_index` |
| `sources`, `source`, `source_metadata`, `provenance` | `sources` |
| `status`, `run_status` | `status` |
| `uncertainties`, `uncertainty` | `uncertainties` |
| `summary`, `summary_stats` | `summary` |
| `case_id`, `checks`, `run` | 同名 |

未识别的契约字段不会丢弃：仍在 `output_contract` 原样保留，`output_contract_fields[name]` 标 `present: false` 并提示主结果位于 `claims` / `nanopublications`。若题面另有强制字段名（例如要求顶层 `assertions` 数组），在 `result.json` 拷贝一份别名即可（`verify` 只要求原契约字段可被映射或在 `output_contract_fields` 中声明）。

## 3. 运行与子命令

```sh
python3 -B scripts/nanopubs.py inspect <case.json>
python3 -B scripts/nanopubs.py prepare <case.json> -o <workorder.json>
python3 -B scripts/nanopubs.py run <case.json|workorder.json> -o <result.json> [--input-label <label>]
python3 -B scripts/nanopubs.py verify <case.json|workorder.json> <result.json>
python3 -B scripts/nanopubs.py compare <case.json|workorder.json> <result.json> -o <comparison.json>
python3 -B scripts/nanopubs.py demo <new_dir>
```

- 退出码：0 成功；1 `verify` 发现问题；2 输入/参数错误（`error: ...` 可读诊断，无 traceback）。
- `demo` 输出目录必须不存在或为空，避免覆盖既有结果。
- 输出均为 UTF-8 无 BOM、`\n` 换行、`json.dumps(indent=2, ensure_ascii=False)`，键顺序稳定，相同输入逐字节一致。

## 4. 验证（`verify`）

1. 结构：顶层必备字段齐全且类型正确；`status` 合法；`case_id` 与输入一致。
2. 断言：必备字段齐全；`relation` 在 17 项词表内；`claim_id` / `nanopub_id` 唯一；`len(claims) == len(nanopublications) == len(evidence_index)`。
3. 证据：每条证据用 `paragraphs` 中对应段落文本按 `[char_start, char_end)` 回读，必须等于 `snippet` 且非空；页码与段落一致。
4. 重算：从输入重新构建，逐条比较 `(claim_id, text, relation, paragraph_id, char_start, char_end, evidence_type, confidence.level, 检查码列表)`；任何漂移记 `RECOMPUTE_DRIFT`。若 Agent 手改了断言（例如补写证据），重算必然漂移；此时应以输入+补充证据重新生成，或在 `result.json` 的 `run` 中记录 `manual_edits` 并让 `verify` 报出以便人工接管（不通过时退出码 1）。
5. 汇总：`summary` 计数与实际列表一致；`output_contract_fields` 存在且每个契约字段有记录。

## 5. 朴素基线（`compare`）与指标

朴素基线 = 每段一条断言（`NC001..`），`text` 与证据片段均为整段原文（`char_start=0`, `char_end=len(text)`），`relation=states`，无 qualifiers，`evidence_type=direct`，`confidence=medium`。

指标（两者用同一函数计算）：`claims_total`、`atomic_claims`（`relation != states` 且 `len(text) <= 220`）、`atomic_ratio`、`mapped_relation_ratio`、`direct_evidence_ratio`、`median_evidence_len`、`median_evidence_ratio`（片段长度 / 所属段落长度）、`evidence_verbatim_ratio`、`locator_valid_ratio`、`qualifier_bearing_ratio`、`numeric_support_ratio`（含数字断言中全部数字受支撑的比例）、`duplicate_removed`、`source_completeness_ratio`（`title/authors/year/doi` 非空比例）、`uncertainty_count`。`comparison.json` 含 `methods.naive`、`methods.skill` 与 `deltas`（skill − naive）。

## 6. 边界与失败处理

- 输入非 JSON、非对象、文件不存在、非 UTF-8 → 退出码 2 + `error:` 诊断。
- 无正文段落 → `status=cannot_determine`，`uncertainties` 含 `NO_TEXT_MATERIAL`，`claims=[]`；不伪造断言。
- 只有 PDF/二进制材料 → `NEEDS_TEXT_EXTRACTION`（warn）+ `cannot_determine`；Agent 应先用环境工具提取文本、写成 `workorder.json` 再 `run`。
- 来源字段缺失 → 字段为 null + `SOURCE_FIELD_MISSING`（warn）+ `partial`。
- 扫描版/图表证据：脚本只处理文本层；跨图表结论由 Agent 补充到 `uncertainties`（`type: figure_or_table_dependent`, `evidence_needed` 指向图/表编号），不得写成无逐字证据的断言。
- 重复运行：相同输入生成相同 `result.json`；`demo` 因目录不可复用需换新目录。
