---
name: library-classify
description: >-
  科研资料库分类、自动命名、去重与版本整理技能。读取 /input/case.json 与真实文件，从文件名、正文、PDF/BibTeX/RIS/JATS/DOCX 和显式元数据中抽取带证据的字段，按可配置规则归类目录、生成标签和模板文件名，识别重复下载、预印本与正式版、补充材料、勘误、旧版本和版本冲突，输出可独立复核的 result.json、manifest.json、operations.jsonl 与 rollback.json，并支持 verify 自检与 rollback 回滚。
  English keywords: literature classification, metadata extraction, automatic file naming, deduplication, version detection, research library organization, evidence and provenance, deterministic pipeline, rollback, audit trail.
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
- 输入：`/input/case.json` 及同目录/其声明的实际资料文件、`task.md`。
- 工作目录与输出：`/app/work`；最终结果写到 `/app/output/result.json`（包含 `case_id` 与输入 `output_contract` 的全部字段）。
- 依赖：Python 3.10+ 标准库；无网络、无第三方包、无需安装步骤。脚本已关闭字节码缓存（`sys.dont_write_bytecode`），可用 `python3 -B` 运行。

## 快速开始

```bash
cd /skills/weekly-skill

# 1) 盘点并预览分类（不写文件）
python3 -B scripts/library_classify.py inspect /input/case.json
python3 -B scripts/library_classify.py plan /input/case.json --out /app/work/plan

# 2) 执行整理：副本写入 /app/work/library，结果同步到 /app/output/result.json
python3 -B scripts/library_classify.py apply /input/case.json /app/work/library --result /app/output/result.json

# 3) 独立复核（重算计划并核对文件、哈希、日志、契约字段）
python3 -B scripts/library_classify.py verify /input/case.json /app/work/library --report /app/work/verify-report.json

# 4) 需要撤销时只删除受管副本（输入始终不变）
python3 -B scripts/library_classify.py rollback /app/work/library
```

可选参数：`--rules <rules.json>` 覆盖 `case.json` 内联规则；`--sidecars <dir>` 为扫描件或无文本层 PDF 提供 `<相对路径>.txt` 文本层。

## 工作流程

1. **盘点**：`inspect` 读取 `case.json`、扫描文件清单或目录，识别缺失、无权限、符号链接、损坏/加密/无文本层 PDF，给出 `summary` 与逐文件计划。
2. **抽取**：按内联文本/sidecar → 编码探测与文本解码 → PDF/DOCX/Office 文本 → BibTeX/RIS/JATS/KV → 文件名的优先级解析元数据；每个字段记录来源与证据定位，合并时显式元数据与别名优先于正文，正文优先于文件名。
3. **分类**：按 `declared_type` 与内容信号判定 `kind`（article/preprint/conference/thesis/supplement/erratum/dataset/revision/scanned/misc），按词表加权评分确定 `primary_topic`、`topics` 并归一生成去重标签。
4. **命名与归档**：按 `dir_template` 与 `name_template` 生成安全文件名（作者缺失 `anon`、年份缺失 `nd`、标题缺失 `untitled`；长度与词数截断；大小写不敏感冲突加 `-2`、`-3`）。
5. **去重与版本**：用字节 sha256、DOI、related DOI、arXiv（忽略版本后缀）、标题+作者+年份等键分组；按角色优先级与年份选出 canonical，重复项与旧版本分别进入 `_archive/duplicates` 与 `_archive/versions`；同优先级同年份不同内容的冲突双方都保留并标记待复核；补充材料/勘误/数据集作为 `related_material` 正常入库并关联主版本。
6. **写出与自检**：`apply` 在临时目录构建全部产物并运行内部 `verify`，通过后才原子替换目标目录；输出 `result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json`。
7. **复核与恢复**：`verify` 从 `case.json` 与 `rules.snapshot.json` 重算并核对输出；`rollback` 仅删除哈希仍匹配的受管副本，被修改文件会保留并记录在 `rolled_back.json`。

## 输入与输出

输入 `case.json` 支持 `case_id`、`files`/`library`/`items`/`materials`/`entries` 清单或目录定位、内联文件条目（`text` + `render` 便于自测）、`rules`、`sidecars`、`aliases`、`metadata`、`version_notes`、`administrative_notes`、可选的 `queries`/`questions`/`searches` 与 `output_contract`。字段细节、降级规则和边界见 `references/rules.md`。

`result.json` 固定包含：

- 标识与状态：`case_id`、`skill`、`status`（`ok`/`partial`/`failed`）、`status_reasons`、`summary`、`notes`、`limits`；
- 主结果：`library`（逐文件分类、目录、文件名、标签、元数据、证据、状态、哈希）、`directories`、`manifest`、`metadata`、`tags`、`versions`、`path_changes`、`query_results`（输入含问题时）；
- 证据与操作：`sources`、`operations`（与 `operations.jsonl` 一致，全部 `reversible`）、`input`；
- 失败、冲突与恢复：`skipped`、`failures`、`conflicts`、`uncertainty`、`recovery`；
- 契约：`output_contract` 及契约要求的全部键（未映射字段显式置 null 并在 `contract_notes` 说明）。

每一项的 `organized_path`/`archive_path` 对应 `library/` 下的真实文件，`manifest.json` 给出输入路径、输出路径、sha256 与大小，可用于独立复核。

## 异常处理与限制

- 缺失文件、无权限、符号链接、不安全路径、损坏或不可读文件进入 `skipped`/`failures` 并在 `operations` 记录 skip，不假装完成。
- 加密 PDF、无文本层扫描件标记为 `scanned` 并置 `needs_review`；可提供 sidecar 文本改善分类。
- 元数据仅来自输入文件与显式说明；未命中的主题落入 `unknown_topic`，不编造。
- 退出码：0 成功（`verify` 通过）；1 `verify` 发现不一致；2 输入或参数错误（错误信息写到 stderr）。
- 已存在且非空、非本技能管理的输出目录会被拒绝，需换目录或先回滚/清理。

## 自测与示例

```bash
cd /skills/weekly-skill
python3 -B scripts/library_classify.py demo /tmp/lc-demo
```

`assets/synthetic_case.json` 与 `assets/example_rules.json` 为自造虚构样例（16 个条目，覆盖重复副本、预印本、旧版本、冲突版本、补充材料、学位论文、中文论文、扫描件、损坏 PDF、缺失文件），`demo` 会在输出目录生成 `demo-report.json`，其中包含与朴素基线的对比。示例不代表官方评分。

## 资源清单

| 路径 | 作用 |
|-|-|
| `scripts/library_classify.py` | CLI：inspect / plan / apply / verify / rollback / demo。 |
| `scripts/lc_core.py` | IO、规范化、KV/BibTeX/RIS/JATS/PDF/DOCX/文本解析、case 收集与规则加载。 |
| `scripts/lc_engine.py` | 元数据合并、分类、主题标签、命名、去重与版本、计划生成、契约适配、基线对比、verify。 |
| `references/rules.md` | 完整输入输出契约、字段映射、规则 JSON 说明、算法与限制。 |
| `assets/example_rules.json` | 可直接复用的规则示例（主题词表、模板、同义词、优先级）。 |
| `assets/synthetic_case.json` | 自造虚构自测样例（含内联真实可解析 PDF/DOCX 生成数据与金标准参考）。 |

版本：1.0.0。规则与代码一致，修改后请运行 `demo` 与单元测试复核。
