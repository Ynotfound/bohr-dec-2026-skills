# Library Ingest · 科研文件入库、版本与归档

## 好任务

一个课题组交来十几份文件：原始数据、实验记录 v1/v2/终稿、报告的草稿与终稿、带「副本」的拷贝、一份声明哈希对不上的测量表、一份找不到的扫描件，还有两张规范化后会同名但内容不同的摘要。行政备注混着中英文说明谁替代谁，元数据散落在 front matter、表格和文件名里。靠文件名去重会把不同内容的同名文件当成重复，靠「末尾数字」串版本会漏掉终稿、又会把无关文件串成一条链。

这个 Skill 面向这类科研文件入库任务：按 SHA-256 判定重复与别名，用有依据的规则重建版本链和行级差异，抽取带来源的元数据，生成规范化目录、确定性归档清单、校验和与 tar，并回答重复/版本/权限/归档等查询、报告先前进度的恢复情况。输入是一份 `case.json`（清单可内联内容或指向磁盘文件，可附管理员备注、元数据表、查询、操作与进度），输出是严格按 `output_contract` 回填的 `result.json` 及归档产物。

## 好作品

本目录使用 Python 3.10 及以上版本，只依赖标准库，离线运行，输出确定。首次运行请指定一个不存在的输出目录。

```sh
python3 -B scripts/library_ingest.py demo --dir demo-out
python3 -B scripts/library_ingest.py run /input/case.json --out /app/output
python3 -B scripts/library_ingest.py verify /app/output/result.json
```

`demo` 读取自造样例 `assets/demo_case.json`，依次完成解析、哈希核对、元数据溯源、版本链、去重与冲突裁决、目录规划、保留期、归档、查询、恢复与操作执行，再自动运行 `verify` 并写出 `naive_comparison.json` 对照基线。`demo-out/output/` 下应有 `result.json`、`manifest.json`、`checksums.sha256`、`archive.tar`、`index.json` 与 `organized/` 目录。

**换材料时**　把 `case.json` 交给 `run`；先 `inspect` 看适配器识别到的文件、备注、元数据表（内联或独立 CSV/JSON 文件）、查询与操作。绝对路径文件、库内行政备注文本文件（文件名含 admin/version_notes/history/rename/备注等）、中文契约字段名/中文日期、`不公开` 等权限写法、`5 年` 等保留期写法与 `files: [...]` 多文件元数据行都会按同一规则处理；查询覆盖重复/版本/权限/归档/保留/缺失/冲突/恢复/文件清单（`inventory`）与全文检索（文本类文件内容权重 0.5 且只参与检索类查询，`不公开`/`不是公开`/`内部公开` 等权限短语按受限/内部过滤；`queries` 也接受 `{Q1: 问题}` 映射）；版本备注支持终稿/草稿/修订版/箭头 `A -> B` 与中文版本号（`第二版`），元数据列名支持 `文件/密级/文件类型/项目编号/保留期` 等中文写法与 `rules.retention_policy`/`rules.access_default`，`operations` 支持 `{操作名: 参数}` 映射与中文操作名；运行异常时 `run` 仍写出 `status=failed` 的最小 `result.json`（含 `error` 与 `pipeline_exception`），不会无输出崩溃。字段规则见 [references/rules.md](references/rules.md)，输出各段落字段见 [references/output-contract.md](references/output-contract.md)，元数据规范名与来源权重见 [assets/field_dictionary.json](assets/field_dictionary.json)。`output_contract` 出现未知字段名时用 `--map-field 名字=canonical` 或 `rules.field_aliases` 指定映射；映射不了就输出 `null` 并在 `uncertainty` 留警告。

### 最小调用示例（示例，非正式案例结果）

以下输入、命令与输出均为示例，用来展示接口与完整使用流程，不代表官方案例或评分结果。

输入 `/input/case.json`（示例）：

```json
{
  "case_id": "mini-001",
  "as_of": "2026-12-01",
  "files": [
    {"id": "F01", "path": "notes/trial_v1.md", "content": "---\nTitle: Trial\nProject: PRJ-2024\nYear: 2024\n---\nline one\n"},
    {"id": "F02", "path": "notes/trial_v2.md", "content": "---\nTitle: Trial\nProject: PRJ-2024\nYear: 2024\n---\nline one\nline two\n"},
    {"id": "F03", "path": "notes/trial_v1_copy.md", "content": "---\nTitle: Trial\nProject: PRJ-2024\nYear: 2024\n---\nline one\n"}
  ],
  "metadata": [{"files": ["F01", "F02", "F03"], "project": "PRJ-2024", "year": 2024, "doc_type": "document", "access": "不公开"}],
  "queries": ["哪个是最新版本？"],
  "operations": ["repair_index"],
  "output_contract": {"fields": ["case_id", "文件清单", "版本链", "查询结果"]}
}
```

调用方式：

```sh
python3 -B scripts/library_ingest.py run /input/case.json --out /app/output
python3 -B scripts/library_ingest.py verify /app/output/result.json
```

示意输出（`/app/output/result.json` 字段节选，仅作示例）：

```json
{
  "case_id": "mini-001",
  "status": "complete",
  "summary": {"input_files": 3, "verified": 3, "aliases": 1, "documents": 1, "version_links": 1, "warnings": 0, "contract_fields_missing": 0},
  "versions": [{"title": "Trial", "version_count": 2, "chain": [
    {"primary_file": "F01", "version_label": "v1"},
    {"primary_file": "F02", "version_label": "v2", "supersedes": "F01"}]}],
  "inventory": [
    {"file_id": "F01", "status": "verified", "archive_path": "PRJ-2024/2024/document/trial_v1.md"},
    {"file_id": "F02", "status": "verified", "archive_path": "PRJ-2024/2024/document/trial_v2.md"},
    {"file_id": "F03", "status": "alias", "archive_path": null}],
  "retention": [{"doc_id": "doc-bf165b29", "access_scope": "restricted", "retention_class": "standard"}],
  "query_results": [{"query": "哪个是最新版本？", "kind": "versions", "status": "answered",
    "answer": "doc-bf165b29（Trial）最新版本为 trial_v2.md（v2），替代 trial_v1.md"}],
  "operations": [{"op": "repair_index", "status": "ok",
    "detail": "built search index index.json with 21 terms over 1 documents (sha256=...)"}],
  "contract": {"fields": ["case_id", "文件清单", "版本链", "查询结果"],
    "mapping": {"case_id": "case_id", "文件清单": "inventory", "版本链": "versions", "查询结果": "query_results"}, "missing": []}
}
```

示例中 F03 与 F01 内容哈希相同，作为别名只存一份；`不公开` 归一为 `restricted`；`3 个输入文件 → 1 个文档、1 条版本边、1 个别名` 为实际运行结果，此处只摘录字段形状，完整字段见 [references/output-contract.md](references/output-contract.md)。

**关键取舍**　同名不同内容不自动算版本，也不静默覆盖：没有版本证据时各自成文档，落入同一目标路径时保留一个、另一个加 `__sha8` 后缀并记入 `conflicts`。别名（相同哈希）只存一份。声明哈希不符的文件隔离不归档。缺日期无法算保留期的文档保留期为 `null` 并告警。`status` 只在无缺口时为 `complete`，有任何缺失、错哈希、未解冲突或警告即为 `partial`。

## 好效果

随附 15 个虚构文件的样例（人名、项目、数值均为自造，仅用于自测）：2 个别名副本、1 条 3 版本链（v1 → v2 → 终稿）、1 条 2 版本链（草稿 → 终稿）、1 张声明哈希不符的测量表、1 份缺失扫描件、1 组同名不同内容的冲突、1 份受限权限文件。实测数字：

| 项目 | 实测结果 |
| --- | ---: |
| 输入 / 校验通过 / 别名 / 缺失 / 哈希不符 | 15 / 13 / 2 / 1 / 1 |
| 文档数 / 版本链边 / 重复组 / 冲突（已解决 + 未解决） | 10 / 3 / 2 / 1 + 1 |
| 归档条目 / 总字节 | 11 / 2563 |
| 元数据字段（其中显式来源） | 107（106） |
| 查询（answered / not_found） / 操作 / 恢复动作 | 5（4 / 1） / 5 / 5 |
| 警告数 / 最终状态 | 4 / partial |
| verify 核对项 | 61 / 61 通过 |
| 两次独立运行产物（result.json 等 5 个文件） | 逐字节一致 |

与「只按文件名判重、按末尾数字串版本、不核对哈希、不记录冲突」的朴素基线（demo 内置并输出到 `naive_comparison.json`）对比：

| 指标 | 本工具 | 朴素基线 |
| --- | ---: | ---: |
| 重复对识别 F1（真值 F01+F02、F03+F11） | 1.00 | 0.00（误报 F13+F14） |
| 版本边识别 precision / recall / F1（真值 3 条） | 1.00 / 1.00 / 1.00 | 0.50 / 0.33 / 0.40（tp 1, fp 1, fn 2） |
| 声明的 status | partial | complete（误报成功） |
| 检出的缺失 / 哈希不符 / 冲突记录 | 1 / 1 / 2 | 0 / 0 / 0 |
| 入库文件数（被覆盖丢失） | 11 | 13（1 个被覆盖丢失） |
| 带显式来源的元数据字段 | 106 | 0 |
| 恢复动作 | 5 | 0 |

回归测试在仓库根目录运行 `python -B -X utf8 -m unittest discover -s tests -p "test_library_ingest_skill.py"`，共 42 项全部通过（约 20–40 秒），覆盖文件名规范化、版本记号与差异（含中文 `第二版`/`版本三`）、别名去重、中英文备注关系（含终稿/草稿/修订版/箭头/别名与 `final version of`）、库内备注文本文件关系、字典备注键名与分句解析、同名冲突、哈希不符/缺失、元数据优先级与来源、独立 CSV 元数据表与多文件列表引用、中文字段名元数据与 `rules.retention_policy`/`access_default`、front matter 引号与方括号列表、`不公开` 等否定权限与 `5 年` 等保留期写法、保留期与中文日期、自定义目录模板（含占位符别名）与路径消毒、归档清单/校验和/tar 确定性、verify 与篡改检测、查询类别优先级与中文 kind 回退、显式 kind 别名（integrity/expiry/collision/revision）、检索意图与载荷剥离、文本内容检索权重与作用范围、清单类查询（`inventory`）与映射形式 queries、缺失查询区分别名、`内部公开`/`非公开`/`不是公开` 等权限短语过滤、无扩展名文件 front matter 标题、操作与恢复（含中文状态、多状态小节、`ref: status` 字符串、状态小节补状态、非状态字段过滤、操作别名、中文操作名与映射形式 operations）、中英文契约字段映射与未知字段、磁盘/绝对路径文件与根目录、空案例与非法输入、异常兜底 result.json、二进制文件不伪造元数据、朴素基线对照。

上述结果只反映自造样例，不代表官方评分；未使用官方隐藏案例或预写答案。已知限制：二进制文件（含 PDF/DOCX）只做哈希与大小比较，不做内容级差异，也不从二进制字节解析元数据（只采用文件名、元数据表与 sidecar）；归档 tar 与副本物化设有 64MB 上限，超出时只保留清单与校验和；权限拒绝与损坏文件只能依错误类型区分，无法读取内容做进一步判断；异常兜底结果只含完整空段落与错误说明，不伪造归档产物，需人工重跑。作品按 MIT 许可公开。
