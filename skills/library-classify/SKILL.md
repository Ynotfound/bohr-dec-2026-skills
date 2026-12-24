---
name: library-classify
description: >-
  科研资料库分类、自动命名、去重与版本整理技能。读取 /input/case.json、真实文件与 task.md/工单文本，兼容清单、目录扫描、映射、嵌套与顶层列表输入，以及元数据、别名、版本备注、管理备注、权限等覆盖层；从文件名、正文、PDF（含压缩流 Info 字典、ToUnicode CMap 与十六进制字符串文本、尾部 XMP 元数据）、BibTeX/RIS/JATS/DOCX 和显式元数据中抽取带证据的字段，解析工单模板键与问题提示及自由文本备注中的版本/重复关系，按可配置规则归类目录、生成标签和模板文件名，识别重复下载、预印本与正式版、补充材料、勘误、旧版本和版本冲突，默认把整理副本写入 /app/output/library 并在 result.json 旁复制审计清单与派生索引，输出包含 library、versions、inventory、index、topics、recovery_log、query_results（含 answer 与 citations）的 result.json，支持问题扩展检索、契约字段别名与启发式适配、verify 自检、rollback 回滚和一条命令完成整理。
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
- 默认输出：`run` 把整理后的文件库副本写到 `/app/output/library`，完整结构化结果写到 `/app/output/result.json`（包含 `case_id` 与输入 `output_contract` 的全部字段），自检报告写到 `/app/work/verify-report.json`；当结果目录与库目录不同时，`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json` 及派生文件 `index.json`、`inventory.json`、`versions.json`、`recovery_log.json` 会同步复制到 `result.json` 旁便于直接审计。`/app/work` 仍可用于 plan 等中间产物。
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

1. **盘点**：`inspect` 读取 `case.json`、扫描文件清单、路径映射或目录，识别缺失、无权限、符号链接、损坏/加密/无文本层 PDF，给出 `summary` 与逐文件计划；同时读取 `task.md` 或 case 中的 `task`/`workorder`/`instructions`/`brief` 文本（含 `workorder` 对象的 `instructions` 与 `questions` 列表），抽取或引用顶层/`workorder` 的模板键（`name_template`/`dir_template` 等）与问题章节（Questions/问题/检索任务）并记入 `task_context`。
2. **抽取**：按内联文本/sidecar → 编码探测与文本解码 → PDF（正文流 + Info 字典 + XMP，支持 Flate 压缩流内的 Info/XMP、文件尾部 XMP、字面量与 `<十六进制>` 字符串，并用流内 ToUnicode CMap 的 bfchar/bfrange 解码 CID 字体文本；流内多个 CMap 按映射一致性分组，互不一致时仅在解码结果唯一时采用，否则该文本留空不猜字；无 CMap 的十六进制字符串仅在字节可读作 ASCII 纯文本时解码）/DOCX 文本 → BibTeX/RIS/JATS/KV → 文件名的优先级解析元数据；每个字段记录来源与证据定位。条目自带元数据与 case 级 `metadata`/`aliases`/`version_notes`/`administrative_notes` 覆盖层作为显式元数据优先于正文，正文优先于文件名；别名说明、版本备注、管理备注逐条写入 `entry_notes` 并汇总到逐条目的 `aliases` 字段；自由文本的版本/管理/别名备注若同时提到两个条目（条目名、路径或长度≥12 的规范化标题）并含“版本/预印本/旧版/duplicate/copy/副本”等线索，会自动推断 `version_of`/`duplicate_of` 关系并记入 `note_relation`；含明确否定表述（如 not a version/unrelated/无关/并非/不是同一版本）的备注会被跳过，不参与推断。
3. **分类**：按 `declared_type` 与内容信号判定 `kind`（article/preprint/conference/thesis/supplement/erratum/dataset/revision/scanned/misc），按词表加权评分确定 `primary_topic`、`topics` 并归一生成去重标签。
4. **命名与归档**：按 `dir_template` 与 `name_template` 生成安全文件名（作者缺失 `anon`、年份缺失 `nd`、标题缺失 `untitled`；长度与词数截断；大小写不敏感冲突加 `-2`、`-3`）。
5. **去重与版本**：用字节 sha256、DOI、related DOI、arXiv（忽略版本后缀）、标题+作者+年份、标题+第一作者等键分组，并支持 `duplicate_of`/`version_of`（含 `same_as`/`identical_to`/`supersedes`/`replaces` 等别名）显式关联以及由自由文本备注推断的关系；按角色优先级与年份选出 canonical，重复项与旧版本分别进入 `_archive/duplicates` 与 `_archive/versions`；同优先级同年份不同内容的冲突双方都保留并标记待复核；补充材料/勘误/数据集作为 `related_material` 正常入库并关联主版本。
6. **写出与自检**：`apply` 在临时目录构建全部产物并运行内部 `verify`，通过后才原子替换目标目录；输出 `result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json`，并派生 `inventory`、`index`、`topics`、`duplicates`、`file_types`、`recovery_log` 与 `query_results`，同时把 `index.json`、`inventory.json`、`versions.json`、`recovery_log.json` 写为独立文件；结果目录与库目录不同时自动把四个清单与四个派生文件复制到 `result.json` 旁。
7. **复核与恢复**：`verify` 从 `case.json` 与 `rules.snapshot.json` 重算并执行 23 项核对（含派生分区 `topics` 与 `index.json`/`inventory.json`/`versions.json`/`recovery_log.json` 独立文件的存在性与一致性）；`rollback` 仅删除 `rollback.json` 中路径安全且哈希仍匹配的受管副本，被修改文件与不安全路径条目会保留并记录在 `rolled_back.json`。

## 输入与输出

输入 `case.json` 支持 `case_id`（或 `id`/`task_id`）、文件清单（`files`/`library`/`items`/`materials`/`entries`/`documents`/`docs`/`records`/`papers`/`file_entries` 等，可为路径列表、条目对象列表、`{路径: 条目}` 映射或含 `files` 的嵌套对象；顶层为字符串/条目对象列表时也按 `files` 读取，其他非法列表仍报错）、目录定位（`library_dir`/`input_dir`/`materials_dir`/`library` 等，缺省时自动探测 `library/`、`files/`、`materials/` 等同级目录或唯一子目录）、内联文件条目（`text`/`body` + `render` 便于自测）、`rules`、`sidecars`、`aliases`/`alias_map`/`alias`/`name_aliases`/`old_names`、`metadata`/`metadata_overrides`/`metadata_map`/`metadata_records`（对象或带 `file`/`path` 的列表）、`version_notes`/`admin_version_notes`/`administrative_version_notes`/`version_relations`、`administrative_notes`/`admin_notes`/`admin_memos`、权限限制（`permissions`/`restricted_files`/`permission_denied`/`restricted_paths` 等）、可选的 `queries`/`questions`/`searches`/`search_questions` 等、任务/工单文本（`task`/`workorder`/`instructions`/`brief` 或资料目录 `task.md`；`workorder` 可为对象并读取其 `instructions` 与 `questions`；顶层或 `workorder` 的 `name_template`/`dir_template` 等模板键经占位符白名单校验后采用（至少 1 个且无未知占位符，允许单个占位符如 `{year}`；无占位符或含未知占位符的键被忽略；任务文本中的模板提示仍要求至少两个占位符）；task 文本中的模板提示与 Questions 问题章节会被采用）与 `output_contract`（对象、字段列表或逗号分隔字符串）。目录扫描模式还会自动读取资料根目录下的 `metadata.json`、`aliases.json`、`alias_map.json`、`version_notes.json`、`administrative_version_notes.json`、`admin_notes.json`、`administrative_notes.json` 并跳过这些清单文件本身；`version_notes`/`administrative_notes`/`aliases` 中未按文件键控的自由文本说明会按提及的条目名/路径/长标题匹配条目并推断版本或重复关系。字段细节、降级规则和边界见 `references/rules.md`。

`result.json` 固定包含：

- 标识与状态：`case_id`、`skill`（名称与版本）、`status`（`ok`/`partial`/`failed`）、`status_reasons`、`summary`、`notes`、`limits`；
- 主结果：`library`（逐文件分类、目录、文件名、标签、`aliases` 别名列表、元数据、证据、状态、哈希）、`directories`、`manifest`、`metadata`、`tags`、`versions`、`path_changes`、`query_results`（无问题时为空列表；每个问题含 `top_match`、`answer` 与最多 3 条 `citations`，并支持中英文同义词扩展命中；`answer` 以 `Top match ` 开头并附带 `stored at` 归档路径、DOI 及 `duplicate_of`/`related_to` 线索）；
- 派生检索与恢复分区：`inventory`（输入盘点：可读性、权限、来源、sha256）、`index`（倒排词项、按标签/目录/类型/主题索引）、`topics`（主题到条目 id 映射）、`duplicates`、`file_types`、`recovery_log`（跳过/归档/冲突/复核/回滚事件与建议动作）；
- 证据与操作：`sources`、`operations`（与 `operations.jsonl` 一致，全部 `reversible`）、`input`、`artifacts`（结果/库目录路径基准、各清单与派生文件名）、`task_context`（任务文本来源、字数、摘录、抽取的问题数与模板提示）；
- 失败、冲突与恢复：`skipped`、`failures`、`conflicts`、`uncertainty`、`recovery`；
- 覆盖层回显：`aliases`、`version_notes`、`administrative_notes`（未提供时为空对象或空列表），便于核对输入备注是否被采用；
- 契约：`output_contract` 及契约要求的全部键；常见同义字段（如 `files`/`items`/`documents`/`organized_library` → `library`，`stats` → `summary`，`search_index`/`catalog`/`file_index` → `index`，`topic_index`/`topic_groups` → `topics`，`renames`/`renamed_files` → `path_changes`，`questions`/`answers`/`question_answers` → `query_results`，`recovery_operations` → `recovery_log`，`administrative_version_notes` → `version_notes` 等）自动映射，未知键再按词元启发式匹配已有分区（如 `document_inventory`→`inventory`、`search_answers`→`query_results`、`version_relationships`→`versions`、`recovery_history`→`recovery_log`），并在 `contract_coverage` 标注 `direct`/`aliased_from:<目标>`/`heuristic_alias_from:<目标>`/`null_unmapped`，未映射字段显式置 null 并在 `contract_notes` 说明。

每一项的 `organized_path`/`archive_path` 对应 `library/` 下的真实文件，`manifest.json` 给出输入路径、输出路径、sha256 与大小，可用于独立复核。

## 异常处理与限制

- 缺失文件、无权限、符号链接、不安全路径、损坏或不可读文件进入 `skipped`/`failures` 并在 `operations` 与 `recovery_log` 记录 skip 与建议处理动作，不假装完成。
- 加密 PDF、无文本层扫描件标记为 `scanned` 或带 `no_text_layer` 警告并置 `needs_review`；可提供 sidecar 文本或覆盖层元数据改善分类。
- PDF 的 ToUnicode CMap 按字体分组：互不一致的 CMap 不合并成一张表猜字，解码结果不唯一时该文本留空（宁可缺文本也不输出错字）；无 CMap 的十六进制字符串仅在字节可读作 ASCII 纯文本时解码。
- 元数据仅来自输入文件与显式说明；未命中的主题落入 `unknown_topic`，不编造。
- 退出码：0 成功（`verify` 通过）；1 `verify` 发现不一致；2 输入、参数或运行错误（错误信息写到 stderr，不含绝对路径与回溯）。`run` 失败时会向 `--result` 写出 `status=failed` 的诚实结果文件。
- 已存在且非空、非本技能管理的输出目录会被拒绝，需换目录或先回滚/清理；回滚只接受相对、无 `..`、无盘符的清单路径，其余写入 `kept_modified` 而不触碰。

## 自测与示例

最小调用示例（输入、调用方式、示意输出均随包提供）：

```bash
cd /skills/weekly-skill

# 输入：自造合成样例 assets/synthetic_case.json（16 个虚构条目，含内联 PDF/DOCX/文本）
# 调用方式：一条命令整理并自检；--rules 可复用 assets/example_rules.json
python3 -B scripts/library_classify.py run --case assets/synthetic_case.json \
  --outdir /tmp/lc-demo/library --result /tmp/lc-demo/result.json \
  --report /tmp/lc-demo/verify-report.json --rules assets/example_rules.json

# 离线基线对比演示：输出目录生成 demo-report.json
python3 -B scripts/library_classify.py demo /tmp/lc-demo
```

`assets/example_output.json` 是上述合成样例实际运行后裁剪的示意输出（首字段 `"example_only": true` 并附 `example_note` 中文说明），仅用于展示字段与接口，不是正式案例结果，也不代表官方评分；`assets/tag_vocabulary.json` 提供可复用的标签同义词、主题种子词、命名占位符与模板参考。`assets/synthetic_case.json` 与 `assets/example_rules.json` 为自造虚构样例（16 个条目，覆盖重复副本、预印本、旧版本、冲突版本、补充材料、学位论文、中文论文、扫描件、损坏 PDF、缺失文件），`demo` 会在输出目录生成 `demo-report.json`，其中包含与朴素基线的对比。示例不代表官方评分。

## 资源清单

| 路径 | 作用 |
|-|-|
| `scripts/library_classify.py` | CLI：run / inspect / plan / apply / verify / rollback / demo。 |
| `scripts/lc_core.py` | IO、规范化、KV/BibTeX/RIS/JATS/PDF（含压缩流 Info、尾部 XMP、ToUnicode CMap 与十六进制字符串文本）/DOCX/文本解析、多形态 case 收集（含顶层列表与 workorder 对象）与覆盖层、任务模板/问题抽取、自由文本备注关系推断（条目名/路径/标题匹配，否定表述屏蔽）、规则加载。 |
| `scripts/lc_engine.py` | 元数据合并、分类、主题标签、命名、去重与版本、计划生成、派生分区（inventory/index/topics/recovery_log 与独立派生文件）、问题扩展检索与增强回答引用、契约别名/启发式适配、基线对比、23 项 verify。 |
| `references/rules.md` | 完整输入输出契约、字段映射与别名、规则 JSON 说明、算法、自检项与限制。 |
| `assets/example_rules.json` | 可直接复用的规则示例（主题词表、模板、同义词、优先级）。 |
| `assets/synthetic_case.json` | 自造虚构自测样例（含内联真实可解析 PDF/DOCX 生成数据与金标准参考）。 |
| `assets/example_output.json` | 最小调用示例的示意输出（已标注 `example_only`，非正式案例结果或官方评分）。 |
| `assets/tag_vocabulary.json` | 可复用标签同义词、主题种子词表、命名占位符与模板参考。 |

## 维护与版本

- 当前版本：1.3.1（`scripts/`、`references/rules.md`、`assets/` 与单元测试同步）。
- 维护：随公开仓库发布（链接见 `GITHUB_URL.txt`），问题与改进请通过该仓库 issue 反馈；许可证见 `LICENSE.txt`。
- 变更记录：1.3.1 修复/加固 PDF 多字体冲突 CMap 不再合并猜字、无 CMap 的十六进制字符串仅按可读 ASCII 解码、自由文本备注含否定表述时不误判版本/重复关系、显式单占位符模板键（如 `{year}`）可采用；1.3.0 增加 PDF ToUnicode CMap/十六进制文本抽取、顶层列表与更多输入/模板键兼容、逐条目 `aliases`、`topics` 分区与独立派生文件（verify 23 项）、增强回答证据与契约别名；1.2.0 增加工单模板/问题抽取、自由文本版本关系、问题扩展检索与引用、契约启发式映射、压缩流/尾部 XMP PDF 与默认输出/审计副本；1.1.0 增加覆盖层、PDF 元数据、schema 别名与回滚加固。
- 维护流程：修改规则或代码前先补单元测试，修改后运行 `python3 -B -m unittest tests.test_library_classify_skill -q`（28 项，仅标准库）与 `demo`；契约字段或行为变更须同步更新 `SKILL.md`、`references/rules.md` 与 `SUBMISSION.md`。
