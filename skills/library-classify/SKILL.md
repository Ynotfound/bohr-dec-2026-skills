---
name: library-classify
description: >-
  科研资料库分类、自动命名、去重与版本整理技能。读取 /input/case.json、真实文件与 task.md/工单文本，兼容清单、目录扫描、映射与嵌套输入，以及元数据、别名、版本备注、管理备注、权限等覆盖层；从文件名、正文、PDF（含压缩流 Info 字典与尾部 XMP 元数据）、BibTeX/RIS/JATS/DOCX 和显式元数据中抽取带证据的字段，解析工单里的模板与问题提示及自由文本备注中的版本/重复关系，按可配置规则归类目录、生成标签和模板文件名，识别重复下载、预印本与正式版、补充材料、勘误、旧版本和版本冲突，默认把整理副本写入 /app/output/library 并在 result.json 旁复制审计清单，输出包含 library、versions、inventory、index、recovery_log、query_results（含 answer 与 citations）的 result.json，支持问题扩展检索、契约字段别名与启发式适配、verify 自检、rollback 回滚和一条命令完成整理。
  English keywords: literature classification, metadata extraction, automatic file naming, deduplication, version detection, research library organization, evidence and provenance, deterministic pipeline, rollback, audit trail, inventory, search index, query search.
keywords:
  - literature-classification
  - metadata-extraction
  - automatic-naming
  - deduplication
  - version-detection
  - library-organization
  - deterministic
  - rollback
  - audit-trail
  - search-index
---

# library-classify

把一批混杂的科研资料（期刊论文 PDF、预印本、会议论文、学位论文、补充材料、数据集、扫描件、说明文本）整理成可检索、可交接、可回滚的文件库，并交付一份自检通过的结构化结果。

- 只依赖 Python 3.10+ 标准库，离线、确定性、输出 UTF-8 无 BOM；相同输入重复运行得到相同结果。
- 输入文件只读：整理结果是 `library/` 下的副本；归档与版本保留在 `library/_archive/`，不删除任何原始内容。
- 每个分类、主题、命名和版本判断都带可复核证据（`kind_evidence`、`topic_evidence`、`metadata_evidence`、`metadata_sources`、`sources`），缺失字段保持 null 并进入 `uncertainty`，不猜测。

## 适用条件

适用于科研资料库的批量整理：目录归类、元数据补全、标签生成、模板重命名、哈希/DOI/标题去重、版本关系识别、操作日志与回滚。不负责单篇精读、翻译、写作润色或文献检索发现。

## 运行时路径与依赖

- 技能安装位置：`/skills/weekly-skill`（以下命令均在该目录执行）。
- 输入：`/input/case.json` 及同目录/其声明的实际资料文件、`task.md`（或 case 内 `task`/`workorder`/`instructions` 文本）。
- 默认输出：`run` 把整理后的文件库副本写到 `/app/output/library`，完整结构化结果写到 `/app/output/result.json`（包含 `case_id` 与输入 `output_contract` 的全部字段），自检报告写到 `/app/work/verify-report.json`；当结果目录与库目录不同时，`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json` 会同步复制到 `result.json` 旁便于直接审计。`/app/work` 仍可用于 plan 等中间产物。
- 依赖：Python 3.10+ 标准库；无网络、无第三方包、无需安装步骤。脚本已关闭字节码缓存（`sys.dont_write_bytecode`），可用 `python3 -B` 运行。

## 快速开始

```bash
cd /skills/weekly-skill

# 1) 推荐：一条命令完成 整理 + 自检（沙箱默认路径）
#    等价于 apply /input/case.json /app/output/library --result /app/output/result.json
#    再 verify --report /app/work/verify-report.json；清单同步复制到 result.json 旁
python3 -B scripts/library_classify.py run

# 2) 也可分步执行：先盘点、预览分类（不写文件）
python3 -B scripts/library_classify.py inspect /input/case.json
python3 -B scripts/library_classify.py plan /input/case.json --out /app/work/plan

# 3) 执行整理：副本写入 /app/output/library，结果同步到 /app/output/result.json
python3 -B scripts/library_classify.py apply /input/case.json /app/output/library --result /app/output/result.json

# 4) 独立复核（重算计划并核对文件、哈希、日志、派生索引、契约字段）
python3 -B scripts/library_classify.py verify /input/case.json /app/output/library --report /app/work/verify-report.json

# 5) 需要撤销时只删除受管副本（输入始终不变）
python3 -B scripts/library_classify.py rollback /app/output/library
```

`run` 也可显式指定路径：`run --case <case.json> --outdir <dir> --result <result.json> --report <verify-report.json>`；不带任何参数时等同于 `run`。可选参数：`--rules <rules.json>` 覆盖 `case.json` 内联规则；`--sidecars <dir>` 为扫描件或无文本层 PDF 提供 `<相对路径>.txt` 文本层。

退出码：0 成功且 `verify` 全部通过；1 `verify` 发现不一致；2 输入/参数/运行错误（stderr 输出一行 `error: ...`，不打印回溯）。`run`/`apply` 失败时若给了 `--result`，仍会写出诚实标记 `status=failed` 的 `result.json`（含 `case_id`、契约键与错误原因），不伪造已完成的分区。

## 工作流程

1. **盘点**：`inspect` 读取 `case.json`、扫描文件清单、路径映射或目录，识别缺失、无权限、符号链接、损坏/加密/无文本层 PDF，给出 `summary` 与逐文件计划；同时读取 `task.md` 或 case 中的 `task`/`workorder`/`instructions`/`brief` 文本，抽取模板提示（name/dir template）与问题章节（Questions/问题/检索任务）并记入 `task_context`。
2. **抽取**：按内联文本/sidecar → 编码探测与文本解码 → PDF（正文流 + Info 字典 + XMP，支持 Flate 压缩流内的 Info/XMP 与文件尾部 XMP）/DOCX 文本 → BibTeX/RIS/JATS/KV → 文件名的优先级解析元数据；每个字段记录来源与证据定位。条目自带元数据与 case 级 `metadata`/`aliases`/`version_notes`/`administrative_notes` 覆盖层作为显式元数据优先于正文，正文优先于文件名；别名说明、版本备注、管理备注逐条写入 `entry_notes`；自由文本的版本/管理/别名备注若同时提到两个条目并含“版本/预印本/旧版/duplicate/copy/副本”等线索，会自动推断 `version_of`/`duplicate_of` 关系并记入 `note_relation`。
3. **分类**：按 `declared_type` 与内容信号判定 `kind`（article/preprint/conference/thesis/supplement/erratum/dataset/revision/scanned/misc），按词表加权评分确定 `primary_topic`、`topics` 并归一生成去重标签。
4. **命名与归档**：按 `dir_template` 与 `name_template` 生成安全文件名（作者缺失 `anon`、年份缺失 `nd`、标题缺失 `untitled`；长度与词数截断；大小写不敏感冲突加 `-2`、`-3`）。
5. **去重与版本**：用字节 sha256、DOI、related DOI、arXiv（忽略版本后缀）、标题+作者+年份、标题+第一作者等键分组，并支持 `duplicate_of`/`version_of`（含 `same_as`/`identical_to`/`supersedes`/`replaces` 等别名）显式关联以及由自由文本备注推断的关系；按角色优先级与年份选出 canonical，重复项与旧版本分别进入 `_archive/duplicates` 与 `_archive/versions`；同优先级同年份不同内容的冲突双方都保留并标记待复核；补充材料/勘误/数据集作为 `related_material` 正常入库并关联主版本。
6. **写出与自检**：`apply` 在临时目录构建全部产物并运行内部 `verify`，通过后才原子替换目标目录；输出 `result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json`，并派生 `inventory`、`index`、`duplicates`、`file_types`、`recovery_log` 与 `query_results`；结果目录与库目录不同时自动把四个清单复制到 `result.json` 旁。
7. **复核与恢复**：`verify` 从 `case.json` 与 `rules.snapshot.json` 重算并执行 21 项核对；`rollback` 仅删除 `rollback.json` 中路径安全且哈希仍匹配的受管副本，被修改文件与不安全路径条目会保留并记录在 `rolled_back.json`。

## 输入与输出

输入 `case.json` 支持 `case_id`（或 `id`/`task_id`）、文件清单（`files`/`library`/`items`/`materials`/`entries`/`documents`/`docs`/`records`/`papers` 等，可为路径列表、条目对象列表、`{路径: 条目}` 映射或含 `files` 的嵌套对象）、目录定位（`library_dir`/`input_dir`/`materials_dir`/`library` 等，缺省时自动探测 `library/`、`files/`、`materials/` 等同级目录或唯一子目录）、内联文件条目（`text`/`body` + `render` 便于自测）、`rules`、`sidecars`、`aliases`/`alias_map`、`metadata`/`metadata_overrides`（对象或带 `file`/`path` 的列表）、`version_notes`/`admin_version_notes`、`administrative_notes`/`admin_notes`、权限限制（`permissions`/`restricted_files` 等）、可选的 `queries`/`questions`/`searches`、任务/工单文本（`task`/`workorder`/`instructions`/`brief` 或资料目录 `task.md`，其中模板提示与 Questions 问题章节会被采用）与 `output_contract`（对象、字段列表或逗号分隔字符串）。目录扫描模式还会自动读取资料根目录下的 `metadata.json`、`aliases.json`、`version_notes.json`、`admin_notes.json` 并跳过这些清单文件本身；`version_notes`/`administrative_notes`/`aliases` 中未按文件键控的自由文本说明会按提及的条目名/路径匹配条目并推断版本或重复关系。字段细节、降级规则和边界见 `references/rules.md`。

`result.json` 固定包含：

- 标识与状态：`case_id`、`skill`（名称与版本）、`status`（`ok`/`partial`/`failed`）、`status_reasons`、`summary`、`notes`、`limits`；
- 主结果：`library`（逐文件分类、目录、文件名、标签、元数据、证据、状态、哈希）、`directories`、`manifest`、`metadata`、`tags`、`versions`、`path_changes`、`query_results`（无问题时为空列表；每个问题含 `top_match`、`answer` 与最多 3 条 `citations`，并支持中英文同义词扩展命中）；
- 派生检索与恢复分区：`inventory`（输入盘点：可读性、权限、来源、sha256）、`index`（倒排词项、按标签/目录/类型/主题索引）、`duplicates`、`file_types`、`recovery_log`（跳过/归档/冲突/复核/回滚事件与建议动作）；
- 证据与操作：`sources`、`operations`（与 `operations.jsonl` 一致，全部 `reversible`）、`input`、`artifacts`（结果/库目录路径基准与各清单文件名）、`task_context`（任务文本来源、字数、摘录、抽取的问题数与模板提示）；
- 失败、冲突与恢复：`skipped`、`failures`、`conflicts`、`uncertainty`、`recovery`；
- 覆盖层回显：`aliases`、`version_notes`、`administrative_notes`（未提供时为空对象或空列表），便于核对输入备注是否被采用；
- 契约：`output_contract` 及契约要求的全部键；常见同义字段（如 `files`/`items`/`documents` → `library`，`stats` → `summary`，`search_index`/`catalog` → `index`，`renames` → `path_changes`，`questions`/`answers` → `query_results`，`recovery_operations` → `recovery_log` 等）自动映射，未知键再按词元启发式匹配已有分区（如 `document_inventory`→`inventory`、`search_answers`→`query_results`、`version_relationships`→`versions`、`recovery_history`→`recovery_log`），并在 `contract_coverage` 标注 `direct`/`aliased_from:<目标>`/`heuristic_alias_from:<目标>`/`null_unmapped`，未映射字段显式置 null 并在 `contract_notes` 说明。

每一项的 `organized_path`/`archive_path` 对应 `library/` 下的真实文件，`manifest.json` 给出输入路径、输出路径、sha256 与大小，可用于独立复核。

## 异常处理与限制

- 缺失文件、无权限、符号链接、不安全路径、损坏或不可读文件进入 `skipped`/`failures` 并在 `operations` 与 `recovery_log` 记录 skip 与建议处理动作，不假装完成。
- 加密 PDF、无文本层扫描件标记为 `scanned` 或带 `no_text_layer` 警告并置 `needs_review`；可提供 sidecar 文本或覆盖层元数据改善分类。
- 元数据仅来自输入文件与显式说明；未命中的主题落入 `unknown_topic`，不编造。
- 退出码：0 成功（`verify` 通过）；1 `verify` 发现不一致；2 输入、参数或运行错误（错误信息写到 stderr，不含绝对路径与回溯）。`run` 失败时会向 `--result` 写出 `status=failed` 的诚实结果文件。
- 已存在且非空、非本技能管理的输出目录会被拒绝，需换目录或先回滚/清理；回滚只接受相对、无 `..`、无盘符的清单路径，其余写入 `kept_modified` 而不触碰。

## 自测与示例

```bash
cd /skills/weekly-skill
python3 -B scripts/library_classify.py demo /tmp/lc-demo
```

`assets/synthetic_case.json` 与 `assets/example_rules.json` 为自造虚构样例（16 个条目，覆盖重复副本、预印本、旧版本、冲突版本、补充材料、学位论文、中文论文、扫描件、损坏 PDF、缺失文件），`demo` 会在输出目录生成 `demo-report.json`，其中包含与朴素基线的对比。示例不代表官方评分。

## 资源清单

| 路径 | 作用 |
|-|-|
| `scripts/library_classify.py` | CLI：run / inspect / plan / apply / verify / rollback / demo。 |
| `scripts/lc_core.py` | IO、规范化、KV/BibTeX/RIS/JATS/PDF（含压缩流 Info 与尾部 XMP）/DOCX/文本解析、多形态 case 收集与覆盖层、任务文本提示抽取、自由文本备注关系推断、规则加载。 |
| `scripts/lc_engine.py` | 元数据合并、分类、主题标签、命名、去重与版本、计划生成、派生分区（inventory/index/recovery_log）、问题扩展检索与回答引用、契约别名/启发式适配、基线对比、verify。 |
| `references/rules.md` | 完整输入输出契约、字段映射与别名、规则 JSON 说明、算法、自检项与限制。 |
| `assets/example_rules.json` | 可直接复用的规则示例（主题词表、模板、同义词、优先级）。 |
| `assets/synthetic_case.json` | 自造虚构自测样例（含内联真实可解析 PDF/DOCX 生成数据与金标准参考）。 |

版本：1.2.0。规则与代码一致，修改后请运行 `demo` 与单元测试复核。
