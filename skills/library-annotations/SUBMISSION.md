# Library Annotations · 阅读批注与知识沉淀

[作品目录](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/library-annotations) · [使用说明](SKILL.md) · [规则与阈值](references/rules.md) · [输出契约](references/output-contract.md)

> 本文全部数字来自随附的虚构合成样例与自写测试，属于自造样例，不代表官方评分；未使用官方固定案例或预制答案。

## 好任务

科研人员的阅读批注经常离开原文件就失效：页码写错或经过 OCR 坐标漂移，双栏扫描件被串行读取；高亮、划线、页边批注和手写标记被混成一类，颜色含义被抹平；笔记只剩摘抄，无法指回原文；仅共享一个术语就把批注连成一片；同一文献的多个版本和重复副本把批注拆散；缺少哈希与复跑记录，换台机器结果就变。

这个 Skill 处理一个问题：把带来源信息的阅读批注整理成能逐条回到原文、能被真实问题检索、能被他人复跑的笔记库。它输出锚点、结构化笔记、版本归并、受控关联、检索结果、操作与恢复记录，并明确标出冲突、跳过和不确定项，而不是把未完成写成完成。

## 好作品

在本目录使用 Python 3.10 及以上版本，只依赖标准库，离线、确定性运行。首次演示选择一个不存在的输出目录：

```sh
python -B scripts/library_annotations.py demo --out /tmp/la_demo
python -B scripts/library_annotations.py verify /tmp/la_demo/result.json --case assets/demo_case.json --rerun
```

正式案例把输入挂到 `/input/case.json`，材料捆绑清单在 `/input/environment/resources.yaml`，结果写到 `/app/output`（安装目录为 `/skills/weekly-skill`）。零参数默认命令即可完成读取与落盘：

```sh
python3 -B /skills/weekly-skill/scripts/library_annotations.py
python3 -B /skills/weekly-skill/scripts/library_annotations.py inspect /input/case.json --json
python3 -B /skills/weekly-skill/scripts/library_annotations.py run /input/case.json --out /app/output
python3 -B /skills/weekly-skill/scripts/library_annotations.py verify /app/output/result.json --case /input/case.json --rerun
```

零参数等价于 `run /input/case.json --out /app/output`（直接传案例路径也按 `run` 处理）；写出 `result.json`（保留原 `case_id` 与全部 `output_contract` 字段及类型）以及人读摘要 `report.md`、`index.json`、`manifest.json`、`checksums.sha256`；`report.md` 汇总状态、摘要计数、文档表、批注表（页/字符区间/匹配方式/引文）、笔记表、关联、问答、操作、恢复、冲突、不确定项、跳过项与产物哈希，并列入 `manifest.json` 与 `checksums.sha256`。退出码 0 表示自查通过，1 表示自查失败或管线内部异常，2 表示输入错误并给出可读诊断；任何异常都仍写出合法、诚实的回退 `result.json`（`status=failed`，`case_load_error` 或 `internal_error_fallback`），单阶段异常只降级该阶段（`section_failed`），不输出 traceback。

**关键流程**

1. 清点真实文档内容、分页、块与列、哈希、权限与版本说明；支持内联文本、Markdown/HTML、`.docx`/`.xlsx`/`.pptx`（标准库解包 Office XML）、`.pdf`（优先借用运行环境已装的 pypdf/PyPDF2/pdfplumber/PyMuPDF/pdfminer/pdftotext 按页抽取并输出 `--- page N ---` 分页标记，环境没有这些库时自动退回标准库文本流与原生批注解析）、UTF-16、内联或 `--text-dir` 旁车 OCR；兼容 `/input/environment/resources.yaml` 捆绑清单（只接纳材料文件，过滤 `case.json`、`task.md`、`resources.yaml`、`gold/rubric` 等清单答案文件与 `environment/`、`tools/` 目录及脚本；未列文档时按清单加载，已列时补录遗漏，标 `from_resources_yaml`），输入清点写入 `sources.input_files` 与 `sources.inputs.resources`；受限文档只保留元数据，缺失文件不补造。
2. 规范类型、颜色、页码与中英文日期；用「声明页精确 → 跨页精确 → OCR 混淆折叠 → 模糊相似」四级策略定位锚点，并核对 bbox 与偏移。
3. 每条批注生成可回溯笔记并归一分类；预置笔记按 `annotation_id`、文档或引文推断归属并核验引文证据，无法定位时保留并记冲突。
4. 按版本说明与哈希建立版本组和副本；重复文档的批注参与归并、副本独有批注标 `duplicate_doc_annotation`；跨版本批注仅在引文一致或高度相似时归并，数值漂移单独报冲突。
5. 关联必须有多重证据（显式引用、实体、标签、词面重合），弱候选明确抑制并写原因；检索支持标签、实体别名、类型、文档、分类、颜色、作者、年份、精确日期与日期区间、页码区间过滤，`date/page/doc/category/author/score` 排序，结构化意图与检索意图消歧（`intent_source`、`alternate_intents`）及无结果建议。
6. 离线可做的操作实际执行（含 `reindex`、`search_notes`、`recover_prior_state`、`checksum_verify` 等别名），破坏性操作跳过，外部发布标为不支持；`prior_state` 逐项续跑、保留已完成、列出仍缺失项。

**适用条件与材料**　输入为带 `case_id`、`output_contract`、文档、批注、图例、实体、元数据、版本说明、问题、操作或 `prior_state` 的 `case.json`，材料可为内联文本或相对路径文件，也可由 `environment/resources.yaml` 描述；字段别名、嵌套形态与中英文字段名均做容错解析。更换材料无需改代码，只读 `inspect` 输出，必要时在 `case.json.rules` 中调整四个阈值（见 [规则](references/rules.md)）。输出字段与契约映射见 [输出契约](references/output-contract.md)；所有 `output_contract.fields` 与 `case_id` 始终保留，无法映射的字段保留为 `null` 并显式记录。

**限制**　不安装依赖、不联网、不内置 OCR 或版面识别；`.docx`/`.xlsx`/`.pptx` 用标准库解包 Office XML；`.pdf` 仅在运行环境恰好已装 pypdf/PyPDF2/pdfplumber/PyMuPDF/pdfminer/pdftotext 时借用其按页抽取（缺失或失败不影响运行，自动退回标准库文本流、ToUnicode、字面量与原生批注解析），复杂编码、加密或损坏文件可能只得到部分文本并标 `*_text_unavailable`；扫描件需要案例提供 OCR 文本（内联或 `--text-dir` 旁车）或分页坐标层。缺少原文、低置信锚点和自定义字段都会保留为不确定性，由人工复核；`case.json` 损坏或管线异常时会写出 `status=failed` 的诚实回退结果，不伪造文档或批注。

## 好效果

随附一份完全虚构的自测样例（`assets/demo_case.json` 与 `assets/demo_gold.json`，自造样例，不代表官方评分）：7 份文档，包括同一文献的两个版本 D1、D2，内容相同的副本 D3，网页剪藏 D4，OCR 双栏扫描 D5，附录协议 D6，以及受限文档 D7；18 条批注 A01–A18，含未知颜色 A17 和无法定位的 A12；2 条预置笔记 N1、N2；8 个问题 Q1–Q8；7 个操作；5 项中断前状态。简单关键词基线（`scripts/la_baseline.py`）与本 Skill 读取同一输入、使用同一份自造标注评分，运行 `demo` 即输出对照数字。

| 指标 | 本 Skill | 朴素基线 |
| --- | ---: | ---: |
| 锚点准确率 `anchor_accuracy` | 1.0（18/18） | 0.777778（14/18） |
| 类型准确率 `type_accuracy` | 1.0 | 0.0 |
| 颜色含义率 `color_meaning_rate` | 1.0 | 0.0 |
| 笔记分类准确率 `category_accuracy` | 1.0 | 0.0 |
| 跨版本合并 `merge_f1` | 1.0 | 0.0 |
| 冲突检出率 `conflict_detection_rate` | 1.0（2/2） | 0.0（0/2） |
| 关联 `link_f1`（精确/召回） | 1.0（1.0 / 1.0） | 0.275862（0.173913 / 0.666667） |
| 问题通过率 `query_pass_rate` | 1.0（8/8） | 0.25（2/8） |
| 笔记证据支撑 `note_evidence_support` | 0.9（18/20） | 0.8（16/20） |
| 综合均值 `overall_mean` | 0.988889 | 0.233738 |

具体表现：

- **锚点与证据**：精确、跨页纠正、OCR 折叠、模糊与无锚点分别给出可解释匹配方式和置信度；A12 无引文证据保持 `not_found`，预置笔记 N2 的引文在原文中找不到，写入冲突 `note_evidence_not_found`，因此样例整体状态为 `partial`，其中 18/20 条笔记证据已核验。
- **版本与冲突**：D1、D2 形成版本组 VG-01（规范文档 D2），D3 识别为 D1 的 `alias_copy`；合并出 1 个逻辑组 `LA-01-001`（A01 与 A06）；A02 与 A07 引文只差数值 0.12 与 0.15，判为 `value_changed_across_versions` 并分开保留，不强行覆盖。
- **关联去噪**：20 条笔记两两产生 74 条候选，仅接受 6 条（含 1 条权重 1.0 的显式引用），抑制 68 条并给出单一标签、低词面重合等原因，避免单术语连成一片。
- **检索与权限**：8 个问题中 6 个回答、2 个正确返回 `not_found` 并附 `did_you_mean` 建议；Q2 命中合并逻辑组合并列出 A01、A06；Q4 回答版本与副本；Q8 只说明 D7 受限、仅保留元数据，不泄露正文。
- **操作与恢复**：7 个操作中 5 个完成，`publish_external` 标 `unsupported`，`delete_old_annotations` 被跳过并记 `destructive_operation_skipped`；5 项历史状态中续跑 3 项（D2、D4、A12），已完成 1 项（D1），仍缺失 1 项（D9）并写 `prior_state_unresolved`。
- **可复核与复现**：`result.json` 为 175,008 字节，人读摘要 `report.md` 为 12,036 字节（共 2 个产物，列入 `manifest.json` 与 `checksums.sha256`），自查 31 项通过、0 失败；`verify` 共 31 项检查（加 `--rerun` 共 32 项）全部通过，并确认重跑 `result.json`、`report.md`、`index.json`、`manifest.json`、`checksums.sha256` 逐字节一致。

回归测试共 35 个 unittest 用例（正常流程、边界与异常、确定性与篡改检测、基线对照、空案例、多格式抽取、检索过滤与意图、重复版本合并、操作别名与续跑、双输入差异验证、零参数默认、异常回退、resources.yaml 捆绑与过滤、xlsx 与畸形结构、阶段降级、report.md 产物清单与幂等、frontmatter 标签/年份、宽松文档引用、PDF 可选后端分页与 PyMuPDF 原生批注），运行命令：

```sh
python -B -m unittest discover -s tests -p test_library_annotations_skill.py -v
```

测试覆盖虚构样例的契约字段、锚点、类型颜色、笔记实体、版本合并与数值漂移冲突、预置笔记、关联规则、检索语义、结构化查询与权限、操作与恢复，以及未映射契约字段、缺失文件与哈希不符、未知类型、坏输入退出码、篡改检测、朴素基线差距和空案例；另外构造多组相互独立的小型虚构案例，覆盖多格式字段与分类归一、真实 `.docx`/`.xlsx`/`.pdf`/UTF-16/旁车 OCR 文件、检索过滤/排序/意图消歧/回退与窄化检索标记、重复文档合并与 `duplicate_doc_annotation`、操作别名与笔记续跑、篡改新增校验、零参数默认与裸路径调用、`resources.yaml` 加载与补录、管线崩溃与坏输入回退（保留 `case_id` 与契约字段并写 `internal_error_fallback`/`case_load_error`）、畸形版本说明/别名/操作/查询不崩溃并保持自查通过、单阶段异常诚实降级（`section_failed`），以及两个差异明显的合成输入产生不同的批注、笔记、索引与查询结果（确认输出由输入推导而非模板）；新增用例还覆盖 `report.md` 生成与清单/校验和一致、`resources.yaml` 过滤 `case.json`/`task.md`/`gold.json`/`environment/`/`tools/` 等非材料项而保留真实材料并补录、YAML 块列表与方括号标签及字符串年份解析、以文件名宽松匹配版本说明中的文档、模拟 pypdf 后端按页分页（`--- page N ---`）与真实两页 PDF 的页码/原生批注（引文、作者、颜色、页码）抽取（本机装 PyMuPDF 时执行，未装自动跳过）。

上述结果只反映自造材料，不代表官方评分，也没有据此推断相对平台基础 Agent 的收益。真实材料中的 OCR 质量、扫描版式、版本归属与科学含义仍需结合原文判断。作品按 MIT 许可公开；制作记录只包含公开题面与本次独立工作台操作，路径使用占位符，不含凭据或私人会话。
