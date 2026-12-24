# library-classify — 文献与资料自动分类 Skill

- 赛题：A Skill for Classifying, Naming, and Deduplicating Research Materials（slug: `library-classify`，challenge id: `challenge-666fefb0`）
- 公开链接：见 `GITHUB_URL.txt`（目录 `skills/library-classify`，入口 `SKILL.md`）
- 运行环境：Python 3.10+ 标准库，离线、确定性、UTF-8 无 BOM，无第三方依赖
- 当前版本：1.3.1（变更与维护流程见 `SKILL.md` 末尾“维护与版本”，完整字段契约见 `references/rules.md`）

## 好任务

科研资料库通常混杂期刊论文 PDF、预印本、会议论文、学位论文、补充材料、数据集、扫描件和说明文本，文件名与内容不同步，重复下载与新旧版本混在一起，来源和版本备注散落在别名和管理记录里。人工整理费时且容易覆盖或误删，聊天式建议又无法落成可复核的资料库。

本题要求 Skill 真正完成可执行、可核验的整理：按规则归类目录、抽取并如实标注元数据、按模板命名并处理特殊字符/超长标题/多语言/缺失字段、识别重复与版本关系、保留冲突和失败记录，并给出可回滚的操作日志。这些要求同时对应实际效果、使用增益、创新增益、可靠体验与生态贡献五个评分维度，因此值得作为一个独立、可复用、可离线验证的工程化 Skill 来做。

## 好作品

`library-classify` 是一个只依赖 Python 3.10+ 标准库的离线 CLI + 规则 Skill，安装在 `/skills/weekly-skill` 后由 Agent 按 `SKILL.md` 调用：

```bash
cd /skills/weekly-skill
# 一条命令完成 整理 + 自检（沙箱默认 /input/case.json -> /app/output/library -> /app/output/result.json）
python3 -B scripts/library_classify.py run
# 也可分步调用
python3 -B scripts/library_classify.py inspect /input/case.json
python3 -B scripts/library_classify.py apply /input/case.json /app/output/library --result /app/output/result.json
python3 -B scripts/library_classify.py verify /input/case.json /app/output/library --report /app/work/verify-report.json
python3 -B scripts/library_classify.py rollback /app/output/library
```

**最小调用示例（输入 / 调用方式 / 示意输出）**

- 输入：随包自造合成样例 `assets/synthetic_case.json`（16 个虚构条目，含内联 PDF/DOCX/文本，覆盖重复、版本、冲突、权限与缺失文件）。
- 调用方式：
```bash
cd /skills/weekly-skill
python3 -B scripts/library_classify.py run --case assets/synthetic_case.json \
  --outdir /tmp/lc-demo/library --result /tmp/lc-demo/result.json \
  --report /tmp/lc-demo/verify-report.json --rules assets/example_rules.json
```
- 示意输出：随包 `assets/example_output.json` 是上述合成样例实际运行后裁剪的示例（首字段 `"example_only": true` 并附中文 `example_note`），仅展示 `library`/`manifest`/`topics`/`index`/`query_results` 等字段形态，不是正式案例结果，也不代表官方评分。

**关键流程**

1. **盘点**：读取 `case.json` 的文件清单、路径映射、嵌套对象或目录定位，识别缺失、无权限、符号链接、不安全路径、空文件、二进制、乱码、损坏/加密/无文本层 PDF；跳过项进入 `skipped`/`failures`、`recovery_log` 与 `inventory` 并保留原因与建议动作。
2. **抽取与证据**：支持 UTF-8/UTF-16/GB18030/Big5/Latin-1 文本、KV 行（中英文键与冒号）、BibTeX、RIS、JATS、DOCX、PDF 内容流（字面量与 `<十六进制>` 字符串，支持流内 ToUnicode CMap 的 `beginbfchar`/`beginbfrange` 解码 CID 字体文本，CMap 按字体一致性分组，多字体冲突歧义时不猜字）+ Info 字典（字面量转义/十六进制 UTF-16BE，含 Flate 压缩对象流内的 Info 字典）+ XMP（`dc:title`/`dc:creator`/`dc:subject`/DOI，支持文件前段与尾部追加的 XMP）、多种文件名模式（`Author (2020) Title`、`2021-Author-Title`、`Author2022`、副本标记清理）、sidecar 文本层；字段按“文件名 < 正文 < PDF/BibTeX/RIS/JATS < 显式元数据/别名/覆盖”优先级合并，每个字段记录 `metadata_sources` 与 `metadata_evidence`，缺失字段保持 null，不编造。
3. **分类与标签**：按 `declared_type` 与内容信号判定 article/preprint/conference/thesis/supplement/erratum/dataset/revision/scanned/misc（使用词边界避免把 synthesis/photosynthesis 误判为 thesis）；按可配置主题词表加权评分（标题 3、关键词 2、摘要 1）确定主主题与主题序列，按同义词表归一生成受 `max_tags` 限制的标签并输出倒排 `tags`。
4. **命名与归档**：支持 `{first_author}-{year}-{short_title}` 等模板与 `{topic}/{kind}/{year}` 等目录模板；作者/年份/标题缺失分别降级为 `anon`/`nd`/`untitled` 并记录 `name_notes`；保留中英文与数字、过滤非法字符、按长度与词数截断；同路径冲突按 id 顺序追加 `-2`、`-3`，不覆盖。
5. **去重与版本**：并查集按 sha256、DOI、related DOI、arXiv（忽略版本后缀）、归一标题+第一作者（+年份）与显式 `duplicate_of`/`version_of`（兼容 `same_as`/`identical_to`/`supersedes`/`replaces`/`preprint_of` 等别名）以及由自由文本备注推断的关系分组（`version_notes`/`administrative_notes`/`aliases` 中同时提到两个条目（条目名、路径或长度 ≥ 12 的规范化标题）并含版本/副本线索的说明自动推断 `version_of`/`duplicate_of` 并记入 `note_relation`；含否定表述的备注不参与推断）；按角色优先级与年份选出 canonical 并惩罚 `(1)`/copy 副本；重复件进 `_archive/duplicates`，旧版本/预印本进 `_archive/versions`，补充材料/勘误/数据集作为 `related_material` 关联主版本；同优先级同年份不同字节的冲突双方都保留、标记待复核。
6. **输出与自检**：`apply` 在临时目录构建 `library/`、`result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json` 及独立派生文件 `index.json`/`inventory.json`/`versions.json`/`recovery_log.json`，内部 `verify` 通过后原子替换目标目录；输入文件只读。`verify` 独立重算并执行 23 项检查（输出文件、`case_id`、必需分区、契约字段、manifest、library 投影、操作日志可逆性、输入覆盖、路径安全、文件完整性与哈希、rollback 清单、`path_changes`/`sources`/`skipped` 一致性、派生分区（含 `topics`）与状态摘要一致性、派生文件 `index.json`/`inventory.json`/`versions.json`/`recovery_log.json` 的存在性与逐字节一致性）。`rollback` 只删除路径安全且哈希仍匹配的受管副本，被修改文件与 `../`、盘符、绝对路径等不安全条目保留并写入 `rolled_back.json`。
7. **契约、检索与恢复**：`result.json` 保留 `case_id` 与输入 `output_contract` 的全部字段（支持对象/字段列表/字符串契约；`files`/`documents`/`items`/`organized_library`→`library`、`stats`→`summary`、`search_index`/`catalog`/`file_index`→`index`、`topic_index`/`topic_groups`→`topics`、`renames`/`renamed_files`→`path_changes`、`questions`/`answers`/`question_answers`→`query_results`、`recovery_operations`→`recovery_log`、`administrative_version_notes`→`version_notes` 等同义键自动映射并写入 `contract_coverage`/`contract_aliases`；未知键再按词元启发式匹配已有分区，如 `document_inventory`→`inventory`、`search_answers`→`query_results`、`version_relationships`→`versions`、`recovery_history`→`recovery_log`，标注 `heuristic_alias_from:<目标>`；仍未匹配字段显式 null 并写 `contract_notes`）；支持 `aliases`/`alias`/`name_aliases`/`old_names`（含按值反查目标条目的旧名别名，采用后写入逐条目 `aliases` 字段）、`metadata`/`metadata_map`/`metadata_records`（对象或列表）、`version_notes`/`administrative_version_notes`、`administrative_notes`/`admin_memos`、`permissions`/`permission_denied`/`restricted_paths`、`sidecars` 与可选 `queries`/`questions`/`searches`/`search_questions` 等（输出带词元、命中项、证据、`answer` 与最多 3 条 `citations` 的 `query_results`，支持中英文同义词扩展，`answer` 含 `stored at` 归档路径、DOI 与 `duplicate_of`/`related_to` 线索，命中项含 `doi`/`aliases`/`duplicate_of`/`related_to`）；顶层为非空字符串/条目对象列表时直接作为文件清单，也兼容 `workorder` 对象（`instructions` 与 `questions`）及顶层/`workorder` 的 `name_template`/`dir_template` 等模板键（占位符白名单校验，允许单个已知占位符如 `{year}`）；读取 `task.md` 或 case 内 `task`/`workorder` 文本，抽取模板提示（未显式配置规则时生效）与 Questions 问题列表并输出 `task_context`；覆盖层 `aliases`/`version_notes`/`administrative_notes` 原样回显；始终派生 `inventory`、`index`、`topics`、`duplicates`、`file_types` 与 `recovery_log`，并写出独立派生文件 `index.json`/`inventory.json`/`versions.json`/`recovery_log.json`；默认把副本写到 `/app/output/library`，`result.json` 在别的目录时自动复制 `manifest.json`/`operations.jsonl`/`rollback.json`/`rules.snapshot.json` 与四个派生文件到其旁，并在 `artifacts` 记录 `index_json`/`inventory_json`/`versions_json`/`recovery_log_json` 等键；`run`/`apply` 失败时仍写出 `status=failed` 的诚实 `result.json`（含契约键与错误原因）。

**资源与复用**：`scripts/lc_core.py`（解析与收集，含 PDF CMap/十六进制文本）、`scripts/lc_engine.py`（分类/命名/版本/检索/验证/基线对比）、`scripts/library_classify.py`（CLI）、`assets/example_rules.json`（可复用规则表与命名模板示例）、`assets/tag_vocabulary.json`（可复用标签同义词、主题种子词表与命名占位符）、`assets/synthetic_case.json`（自造题集与金标准参考）、`assets/example_output.json`（标明 `example_only` 的示意输出）、`references/rules.md`（完整契约与算法说明）、`GITHUB_URL.txt`/`LICENSE.txt`（公开仓库与许可）。

**适用条件与限制**：适用于批量科研资料整理、元数据补全、命名、去重、版本关系与审计回滚；不适用于单篇精读/翻译/检索发现。内置 PDF 解析不做 OCR、不处理加密，仅在流内提供 ToUnicode CMap（`bfchar`/`bfrange`）时可解码 CID 字体文本，不完整支持其他编码、复杂过滤器或跨行断词；多字体互相冲突的 CMap 不合并猜字（宁可留空也不输出错字），无 CMap 的十六进制字符串仅在字节可读作 ASCII 纯文本时解码；主题/标签由词表驱动，未命中落到 `unknown_topic`；版本合并在缺少 DOI/arXiv/标题作者年份/哈希等证据时保持保守，不强行合并。

## 好效果

全部数据来自仓库内自造合成样例与本地脚本实测；这些是自造样例，不代表官方评分，也不包含任何官方固定案例结果或预先写好的答案。

**合成样例 `demo`（16 个条目）**：运行 `python3 -B scripts/library_classify.py demo /tmp/lc-demo`，`verify` 23 项检查全部通过（`failed_checks = 0`，`library_files = 15`，`operations = 16`），独立派生文件 `index.json`/`inventory.json`/`versions.json`/`recovery_log.json` 与结果分区一致。结果摘要：`input_files=16`、`placed=12`、`archived=3`（`duplicates=1`、`versions_archived=2`）、`related_material=1`、`conflict_retained=2`（`conflicts=1`）、`skipped=1`（缺失文件如实记录）、`needs_review=2`（损坏 PDF 与无文本层扫描件）、`canonical=9`、`groups=3`、`tags=24`、`directories=12`。

与同一合成样例上的朴素基线（仅按文件名关键词猜 kind、用文件名 slug 命名、不做版本/去重/元数据解析）对比：

| 指标 | 本技能 | 朴素基线 |
|-|-|-|
| kind 正确数 | 15/15 | 10/15 |
| 主题正确数 | 12/12 | 0/12 |
| 元数据字段正确数（title/year/doi） | 30/30 | 0/30 |
| 状态/版本关系正确数 | 16/16 | 9/16 |
| 命名冲突丢失文件数 | 0 | 1 |
| 未产出文件数（缺失输入） | 1 | 1 |

说明：未产出文件数两侧均为 1，是因为样例中故意包含一个不存在的输入文件；本技能将其显式记入 `skipped`/`failures` 并在操作日志记录 skip，而不会伪装为已完成。

**边界与异常自测**：单元/集成测试共 28 个用例全部通过（`python -B -m unittest discover -s tests -p test_library_classify_skill.py -v`），覆盖：坏 JSON/缺失文件/非法规则的可读错误与退出码、KV（中英文）/BibTeX/RIS/JATS/文件名元数据、thesis 词边界（不误伤 synthesis/photosynthesis）、论文/预印本/会议/学位论文/补充材料/勘误/数据集/扫描件/杂项等 kind 信号、主题并列优先级/同义词归一/标签上限、命名降级与中文字符/非法字符/长度截断、命名冲突不覆盖、精确重复归档与原始件保留、预印本+旧版本+补充材料分组、版本冲突双方保留、PDF 损坏/加密/无文本层与 DOCX、GB18030/UTF-16/Latin-1/空文件/二进制/乱码、缺失/越界/绝对路径/无权限/符号链接跳过原因、幂等与跨输出目录确定性、`verify` 对篡改的检测、`rollback` 只删未修改副本与拒绝非受管目录、`output_contract` 适配与 `case_id` 保留、别名/管理备注/sidecar/`query_results`；新增覆盖：目录扫描模式与根目录覆盖层文件（`metadata.json`/`aliases.json`/`version_notes.json`/`admin_notes.json`）、问题映射与契约别名（`search_index`/`renames`/`questions`/`recovery_operations`/`duplicate_files`）、`Author (2020) Title`/`2021-Author-Title`/`Author2022`/副本标记与通用词文件名、PDF 十六进制标题+转义作者+XMP 关键词/DOI、`run` 一条命令流水线、失败时诚实 `failed` 结果、rollback 拒绝 `../`/盘符/绝对路径、`same_as`/`supersedes` 显式关系、旧名别名反查、中文问题检索、嵌套输入/权限限制/元数据列表/字符串与直接键契约、空输入降级，以及条目顶层元数据字段、`old/new` 别名列表、`sidecar_dir` 目录、单数 `question` 与嵌套 `schema` 契约；新增 v1.2 覆盖：工单文本模板与 Questions 提取、自由文本版本/重复备注关系推断、问题同义扩展与 `answer`/`citations`、契约启发式键映射、压缩流 Info 与尾部 XMP 的 PDF 元数据、`run` 复制审计清单及 `artifacts`/`task_context`/覆盖层回显；新增 v1.3 覆盖：PDF 流内 ToUnicode CMap（`bfchar`+`bfrange`）与十六进制文本抽取、顶层列表 `case.json`、结构化 `workorder` 与顶层模板键、自由文本版本备注长标题匹配与逐条目 `aliases`、`topics` 分区、增强 `answer`（`stored at`/DOI/关系）与契约别名、独立派生文件（`index.json`/`inventory.json`/`versions.json`/`recovery_log.json`）及 `verify` 23 项；新增 v1.3.1 覆盖：冲突的多字体 ToUnicode CMap 不合并猜字、单字体 CMap 解码、无 CMap 的十六进制 ASCII 文本解码与二进制十六进制留空、含否定表述的备注不误建版本/重复关系、显式单占位符模板键（`{year}`）采用与未知占位符模板键拒绝。

**与现有工具对比（创新点）**：Zotero/EndNote 依赖 GUI 与数据库、需网络同步，本技能零依赖离线运行并产出机器可复核证据；fdupes/rmlint 只按字节哈希去重，本技能结合 DOI/arXiv/标题+作者+年份识别同文异名，并区分预印本/正式版/补充材料，冲突双方保留不擅删；批量重命名工具缺少证据链与回滚，本技能提供 `manifest.json`、`operations.jsonl`、`rollback.json`、独立派生索引与 23 项 `verify` 的原子发布；`verify` 检查清单、`assets/example_rules.json` 与 `assets/tag_vocabulary.json` 可直接复用于其他整理流水线；工单/备注文本解析、启发式契约适配与答案引用进一步降低人工整理与对接成本。

**可靠性证据**：`apply` 对同一受管目录重复运行逐字节一致（`result.json`、`manifest.json`、`operations.jsonl`、`rules.snapshot.json` 与文件树哈希一致）；所有操作日志 `reversible=true`；`verify` 在文件被改写、`case_id` 被篡改或缺少 `manifest.json` 时返回退出码 1 并报告具体失败检查；`run`/`apply` 在输入缺失、输出目录非受管或规则非法时返回退出码 2 并写出诚实的 `failed` 结果，不伪造完成状态；`run` 默认输出 `/app/output/library` 与 `/app/output/result.json`，两者目录不同时四个清单与四个派生文件（`index.json`/`inventory.json`/`versions.json`/`recovery_log.json`）自动复制到结果文件旁并在 `artifacts` 记录；v1.3.1 起多字体冲突 CMap 与含否定表述的备注均按保守策略处理（不猜字、不误建关系），宁缺勿错；`assets/example_output.json` 为标明示例的裁剪输出，不冒充正式结果。
