# library-qa 提交说明

- slug: `library-qa`
- challenge id: `challenge-80dd5ddc`
- 题目: A Skill for Source-Linked Question Answering over Research Libraries（科研知识库问答：整理文件，也保留版本关系）
- 演示命令: `python -X utf8 /skills/weekly-skill/scripts/lq.py demo --out /app/output/demo`（本机自测时把 `/skills/weekly-skill` 换成产品目录 `skills/library-qa`）

> 说明：本仓库全部样例、文档、数值与人名均为自造虚构，仅用于自测；所有效果数字来自自测，自造样例，不代表官方评分。

## 好任务

科研资料管理既要“整理文件”，也要保留版本关系。本题样例（自造）包含同一报告的 v1/v2 两个版本、逐字节相同的下载副本、管理员版本说明、受访问限制的原始样方数据、无文字层的扫描 PDF、传感器 JSON、方法文档与实验记录。问题覆盖：当前版本的取值、历史版本的取值、跨文档数值冲突、资料缺失时不能作答、受限资料不可引用、扫描件无文字层等。任务边界清晰：每个结论都要给出来源文件、段落/行/页码/JSON 指针定位与精确引文，并可被独立复核；无法回答时必须诚实说明原因与不确定性，而不是编造。

## 好作品

产品目录 `skills/library-qa/`：`SKILL.md`、`references/rules.md`、`references/contract.md`、`scripts/`（7 个仅用 Python 3.10+ 标准库的离线确定性模块）、`assets/sample/`（自造虚构样例与自造标签）、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`。

- **输入自适应**：自动识别 case.json 中库目录、问题列表、输出契约、元数据清单、别名与权限等常见键名与别名。
- **多格式抽取**：md/txt/csv/tsv/json/yaml/log/html/docx/xlsx/pptx；PDF 先试 `pdftotext` 与同目录 `.txt`，再用内置文本流扫描，均无文字层则标记 `scanned_no_text`。
- **资料库整理**：文件清单与目录统计、sha256 重复归并、别名重定向、`doc_id` 版本族与权威版本判定、管理员版本说明解析、缺口（gaps）、元数据与 provenance 合并。受限文件从不读取内容（哈希记为 `skipped_permission`）。
- **检索与回答**：BM25 + 标题加权 + 精确短语；加权覆盖率与核心词门槛决定 answered / partial / conflict / insufficient；支持历史意图与显式版本路由；跨文档数值/极性冲突只报告不裁判；逐句证据选择并给出精确字符偏移、行号/页码/JSON 指针引用；缺口（受限、扫描、缺失、损坏）归因为明确不确定性错误码。
- **独立自查 `verify`**：重新扫描并重新抽取原文，逐条核对引文精确子串、字符偏移、sha256、段落定位、清单字段一致性、状态约束与输出结构；自查失败时运行状态降级为 partial 并记录原因。
- **人工答案 overlay**：允许补充作者答案，但引文必须是抽取文本中的精确子串，受限/不可检索文件一律拒绝；校验失败以退出码 2 结束且不写输出。
- **朴素基线对照 `bench`**：在同一期望标签下比较朴素检索与 skill 的状态准确率、引文可验证率、正确拒答率、冲突检出率等。

## 好效果

以下数字来自本仓库实际自测（自造样例，不代表官方评分）。

样例端到端演示（`scripts/lq.py demo --out <dir>`）：

- 7 题状态与自造期望标签全部一致：answered 3（q1 当前版本 38%、q5 JSON 指针 11.7、q6 历史版本 31%）、conflict 1（q2 土壤 pH 5.4 vs 5.1）、insufficient 3（q3 缺失字段、q4 受限资料、q7 扫描件无文字层）。
- 自查 `verify`：ok，0 errors，0 warnings；8/8 输出契约字段为 `present`；运行状态 `complete`。
- 资料库计数：files 9，searchable_files 6，authoritative_files 5，paragraphs 35，directories 7，duplicates 1，aliases 1，version_groups 1，restricted_files 1，gaps 2，metadata_sources 1。
- 受限文件哨兵串不出现在 result.json、report.md 与 verify 输出中。

朴素基线对照（同一自造标签）：

| 指标 | 朴素基线 | library-qa skill |
|---|---|---|
| 状态准确率 | 0.43 (3/7) | 1.00 (7/7) |
| 引用文件匹配 | 0.50 (2/4) | 1.00 (4/4) |
| 关键数值出现 | 0.50 (2/4) | 1.00 (4/4) |
| 不确定性错误码 | 0.00 (0/5) | 1.00 (5/5) |
| 综合正确率 | 0.29 (2/7) | 1.00 (7/7) |
| 不可答题正确拒答 | 0.00 (0/3) | 1.00 (3/3) |
| 冲突检出 | 0.00 (0/1) | 1.00 (1/1) |
| 引文可验证率 | 0.00 (0/7) | 1.00 (6/6) |

自动化测试：`repo/tests/test_library_qa_skill.py` 共 24 个 unittest 用例（正常/边界/错误/确定性），提交前已实际运行全部 24 个用例，24/24 通过（耗时约 50 秒），且不在产品目录产生 `__pycache__`；覆盖文档与编码约束、样例端到端与逐题断言、确定性字节一致、篡改检测、overlay 正反例、空库与坏输入诊断、版本历史/显式版本/未找到、docx/xlsx/内置 PDF 抽取、中文提问、损坏与缺失来源、输入 schema 变体与输出契约别名、基线对照。

## 已知限制

- 无文字层的扫描 PDF 不做 OCR，只能诚实标记 `scanned_no_text` 并在问题涉及时给出高等级不确定性。
- 内置 PDF 文本流抽取是尽力而为：不解析 ToUnicode 字形映射，不还原页码，只能作为线索并显式标注警告；有 `pdftotext` 时优先使用。
- 冲突检测基于数值邻近关键词与简单极性判断，同义改写或跨句推理可能漏检；覆盖率阈值对短短语提问偏保守，会倾向弃答而非猜测。
- 中文按二元切分加未知词降权，复杂中文问句可能只能得到 partial；`short_answer` 在中文场景回退到证据句中的首个数值。
- 版本关系依赖 `doc_id`/`version`/`status`/`supersedes` 元数据或文件名模式；资料完全缺少版本元数据时只按文件独立处理。
- 公开仓库不接受二进制样例文件，样例中的扫描 PDF 以 base64 文本 `assets/sample/library/scans/field-scan.pdf.b64` 分发；`demo` 与测试在临时目录中解码还原为 `.pdf` 后再扫描，结束后清理临时目录。
