# plugin-personal 命令与字段契约

## 命令

| 命令 | 参数 | 退出码 | 说明 |
| --- | --- | --- | --- |
| `run` | `--case PATH --out DIR [--draft PATH]` | 0 complete；2 partial/needs_input | 构建台账并写出全部产物；异常也会写出诚实的 `result.json` |
| `verify` | `--ledger FILE [--source-dir DIR] [--out FILE]` | 0 全部通过；2 有不一致或不可读 | 独立回读源表逐条核对；`--out` 写出 `verify_report.json` 结构 |
| `lookup` | `--ledger FILE --id ID [--source-dir DIR] [--json]` | 0 找到唯一；2 未找到/多候选 | 输出回查卡片（文本或 JSON），含原表上下文行 |
| `checktext` | `--ledger FILE --draft FILE [--out FILE] [--allow TOKEN ...]` | 0 通过；2 有问题 | 核对稿件 `[@ID]` 引用 |
| `demo` | `--out DIR` | 0 成功；2 失败 | 复制随包样例到 `DIR/input` 并运行到 `DIR/output` |
| `version` | 无 | 0 | 打印版本号 |

无参数且存在 `/input/case.json` 时等价于 `run --case /input/case.json --out /app/output`。

## `result.json` 顶层字段

`schema`（`plugin-personal-result/v1`）、`plugin`、`version`、`case_id`、`status`、`summary{entries,sources,checks_passed,checks_total,verified}`、`entries[]`、`sources[]`、`unit_conflict_groups[]`、`issues[]`、`draft_check`（对象或 null）、`verification{verified,entries,ok,failed,hash_ok,raw_ok,value_ok,results[]}`、`checks[]`（`{id,name,passed,detail}`）、`metrics{}`、`naive_comparison{naive,method}`、`deliverables[]`、`uncertainty[]`、`limitations[]`。

## 条目（entry）字段

`id`、`label`、`quantity`、`status`（`ok` / `unparsed` / `unit_mismatch_cell_header`）、`raw_cell`、`value_text`、`value_decimal`、`uncertainty`、`unit_raw`、`unit_canonical`、`unit_known`、`dimension`、`unit_from`（`cell`/`header`/`none`）、`header_unit`、`unit_conflict`、`note`、`provenance{source_id,file,sha256,format,row,row_line,row_start_line,column,column_index,header}`。

## `ledger.json`

`schema`（`plugin-personal-ledger/v1`）、`case_id`、`source_root`、`sources[]`（`id,file,format,sha256,bytes,n_rows,n_cols,header,columns[]`）、`unit_conflict_groups[]`、`entries[]`、`issues[]`。可独立交给 `verify`/`lookup`/`checktext`。

## `issues[].code`

`bad_source`、`bad_sources`、`duplicate_source`、`source_missing_path`、`absolute_path_rejected`、`source_unreadable`、`bad_selections`、`no_selections`、`bad_selection`、`duplicate_entry_id`、`selection_unresolved`、`non_numeric_cell`、`cell_header_unit_mismatch`、`unit_conflict`。

## `draft_check.json`

`citations_total`、`ok`、`problems`、`problem_counts{}`、`untraced_total`、`passed`、`citations[]`（`id,line,column,status,detail,token?,expected?,found?`）、`untraced[]`（`line,column,token`）、`allow[]`、`draft_file`、`line_count`。

## `verify_report.json`

`verified`、`entries`、`ok`、`failed`、`hash_ok`、`raw_ok`、`value_ok`、`results[]`（`id,file,row,column,hash_match,raw_match,value_match,status,detail`）。

## 确定性

- 输出顺序由 case 中的 `selections` 顺序、源表顺序与排序后的分组键决定；JSON 以 `indent=2`、UTF-8、`\n` 写出；CSV 用 `\n` 行结束。
- 不写时间戳、不用随机数、不依赖环境变量或网络；同一输入在不同目录重复运行，全部产物字节一致。
