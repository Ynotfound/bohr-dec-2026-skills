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

- **Harness 优先运行约定**：`SKILL.md` 按官方运行期写清输入（`/input/case.json` 与 `/input/task.md`，存在 `/input/environment/resources.yaml` 时先据其确认随附资源真实位置）、工作目录 `/app/work`、产物 `/app/output/result.json`；提供零参数默认命令（`python3 /skills/weekly-skill/scripts/lq.py` 等价于 `run`，默认读 `/input/case.json` 写 `/app/output/result.json`；POSIX 才使用 `/...` 绝对路径，Windows 自测回退到相对路径）；`run` 启动即写诚实占位（`partial` + `run_in_progress` + 契约字段 null 占位），结束时覆盖；输入错误或未预期异常都会被顶层捕获并写出诚实兜底（`input_error` → `partial`/`blocked`，`skill_internal_error` → `partial`），绝不崩溃；退出码：写出 `result.json` 即 0，输入无法解析返回 2，参数错误 2。
- **输入自适应**：自动识别 case.json 中库目录、问题列表、输出契约、元数据清单、别名与权限等常见键名与别名；库目录键按固定优先级尝试（`library_root` 最先，`root`/`workspace` 最后），指向文件系统根或 case 目录严格祖先的目录会被跳过并记 `library_key_skipped_not_library_root`，库根即 case 目录时自动跳过 `case.json`/`task.md`/`expected.json`/`answers.json`/`schema.json`；并支持版本/行政备注 `version_notes`/`admin_notes`（自由文本或 `{newer, older, file}` 结构，中英文“取代/supersedes”句式均可解析）、检索请求 `searches`、操作请求 `operations` 与 `searches` 派生的检索结果。
- **多格式抽取**：md/txt/csv/tsv/json/yaml/log/html/docx/xlsx/pptx；PDF 先试 `pdftotext` 与同目录 `.txt`，再用内置文本流扫描，均无文字层则标记 `scanned_no_text`。
- **资料库整理**：文件清单与目录统计、sha256 重复归并、别名重定向、`doc_id` 版本族与权威版本判定、管理员版本说明解析（文档段落与 case 输入备注合并解析、按文档组上下文解析版本/文件关系）、缺口（gaps）、元数据与 provenance 合并；清单路径与磁盘实际文件名仅大小写/前缀/基名不同时自动唯一重映射并记录警告；受限文件从不读取内容（哈希记为 `skipped_permission`），超过 64MB 的文件不读内容并登记 `too_large`/`oversized_file` 缺口。
- **检索与回答**：BM25 + 标题加权 + 精确短语；加权覆盖率与核心词门槛决定 answered / partial / conflict / insufficient；支持历史意图与显式版本路由；跨文档数值/极性冲突只报告不裁判；逐句证据选择并给出精确字符偏移、行号/页码/JSON 指针引用；每个证据句在 `answer` 中带内联 `[cNNN]` 引用标记，并汇总为每题 `evidence_summary`；缺口（受限、扫描、缺失、损坏、超大）归因为明确不确定性错误码。
- **诚实的边界规则**：`insufficient` 时 `answer` 写明缺失关键词、仍需核查的已登记文档（`Documents that still need checking ...` / `仍需核查的文档…`）与低于阈值的弱候选段落，并以结构化 `missing_evidence` 输出（coverage、阈值、缺失词、related_gaps、suggested_documents、candidate_documents_below_threshold、searched_documents）；空问题确定性返回 `insufficient` + `empty_question`，不检索不引用。
- **结构化检索与只读操作**：`searches` 逐条独立检索并输出 `search_results`（每个命中含文件/段落/定位符/逐字引句/字符偏移/哈希/版本元数据，无命中记 `no_match` 与 `no_search_hits`）；`operations` 映射到只读步骤（`performed`），变更类请求一律 `refused`、无法识别记 `unsupported`，运行前后资料库字节保持不变，未执行请求使状态降级为 `partial` 并附 `operation_request_limited`。命中数有体积上限：显式 `searches` 请求每个 `top_k` 至多 5 条命中，按问题派生的 `s-<qid>` 请求至多 3 条，`search_log.top_candidates` 至多 3 条且每条 `matched_terms` 至多 8 个。
- **派生章节与契约映射**：输出 `summary`、`metadata`、`permissions`、`index`、`search_results`、`recovery`、`operation_requests`；契约字段按“同名 present → 别名 aliased_from → 关键词 derived_from → 未满足 unfilled_placeholder（null 占位并置 partial）”确定性处理，并在契约模板给出不同容器类型时按模板改形（对象→取主体列表，列表→包为 `{"items": [...]}`）。结果 JSON 用确定性紧凑可读格式写出（短值与键同行、长容器逐键换行、键序固定、UTF-8 无 BOM），样例 `result.json` 为 92,982 字节。
- **独立自查 `verify`**：重新扫描并重新抽取原文（含 case 版本备注），逐条核对引文精确子串、字符偏移、sha256、段落定位、版本元数据（version_state/doc_group/historical）、claim 文本与定位、问题引用绑定 claim、清单字段一致性、`contract_coverage` 状态一致性、状态约束与输出结构；并重算派生章节（summary/permissions/index/metadata/recovery 计数与 search_results 每个命中的文件、哈希、段落、定位符、逐字子串与偏移）。自查失败时运行状态降级为 partial 并记录原因；`verify` 自身异常被包装为结构化 `verify_internal_error` 而不崩溃，`run` 遇到此类内部错误时保留原状态并记 `verify_unavailable`（不因工具自身故障误降级），只有真实自查错误才降级并记 `self_verify_failed`。
- **人工答案 overlay**：允许补充作者答案，但引文必须是抽取文本中的精确子串，受限/不可检索文件一律拒绝；校验失败以退出码 2 结束且不写输出。
- **朴素基线对照 `bench`**：在同一期望标签下比较朴素检索与 skill 的状态准确率、引文可验证率、正确拒答率、冲突检出率等。

## 好效果

以下数字来自本仓库实际自测（自造样例，不代表官方评分）。

样例端到端演示（`scripts/lq.py demo --out <dir>`）：

- 7 题状态与自造期望标签全部一致：answered 3（q1 当前版本 38%、q5 JSON 指针 11.7、q6 历史版本 31%）、conflict 1（q2 土壤 pH 5.4 vs 5.1）、insufficient 3（q3 缺失字段、q4 受限资料、q7 扫描件无文字层）。
- 自查 `verify`：ok，0 errors，0 warnings；8/8 输出契约字段为 `present`；运行状态 `complete`；完整 `result.json` 为 92,982 字节（`report.md` 3,707 字节），派生检索 7 条请求共 16 个命中（每个条目至多 3 条），紧凑可读且重复运行字节一致。
- 资料库计数：files 9，searchable_files 6，authoritative_files 5，paragraphs 35，directories 7，duplicates 1，aliases 1，version_groups 1，restricted_files 1，gaps 2，metadata_sources 1，admin_version_notes 1，metadata_fields 12；每题答案中每个证据句均带内联 `[cNNN]` 引用标记，6/6 样本引用均由 verify 逐字复核。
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

结构化合成的自测（均标注为自造虚构样例，不代表官方评分）：

- 结构化输入样例（虚构冷库协议 v1/v2）：4 个问题（2 answered、2 insufficient，其中 1 个为空问题），2 条检索请求（1 条命中 2 个段落、1 条 `no_match`），4 条操作请求（2 performed、1 refused、1 unsupported），6 个契约字段（2 present、3 derived_from、1 unfilled_placeholder）；verify 0 errors，1 warning（`contract_field_unfilled`）；运行前后资料库文件 sha256 全部不变。
- 派生章节与引用篡改检测：对 `search_results`、`summary`、`permissions`、`index`、`metadata`、`recovery`、`contract_coverage`、引用版本元数据、claim 定位等共 15 种篡改逐一运行 `verify`，15/15 以退出码 1 拒绝；仅移除答案内联引用标记时保持 ok 并给出 `answer_missing_citation_marker` 警告。
- 输入驱动一致性：两个内容完全不同的虚构资料库（电池化成记录 vs 温室发芽试验）各自产出不同的答案、引用文件、索引清单与报告，且互不包含对方的关键词与数值。
- Harness 兜底与容错：零参数运行在 `input/case.json` + `library/` 布局下写出 `output/result.json`（rc 0，verify ok，与显式命令字节一致）；无法解析的 case 返回 rc 2 且写出 `status=blocked`、保留文件名为 `case_id` 的诚实兜底；模拟内部异常（`RuntimeError`）返回 rc 0 并写出 `status=partial`、`skill_internal_error`、契约字段 null 占位的完整结构，`verify` 对其给出结构化报告而非崩溃；`root: '..'` 被跳过并记 `library_key_skipped_not_library_root`；显式 `top_k=10` 的检索请求命中不超过 5 条，派生检索不超过 3 条。

自动化测试：`repo/tests/test_library_qa_skill.py` 共 35 个 unittest 用例（正常/边界/错误/确定性/严谨性），提交前已实际运行全部 35 个用例，35/35 通过（耗时约 30–60 秒，视机器负载），且不在产品目录产生 `__pycache__`；覆盖文档与编码约束、样例端到端与逐题断言、确定性字节一致、篡改检测、overlay 正反例、空库与坏输入诊断、版本历史/显式版本/未找到、docx/xlsx/内置 PDF 抽取、中文提问、损坏与缺失来源、输入 schema 变体与输出契约别名、基线对照、结构化输入（版本备注/检索/操作/契约关键词映射）、拒答解释与空问题、派生章节篡改检测、两个不同输入库的输出差异，以及新增的零参数默认命令与可省略参数、坏输入诚实兜底、内部错误诚实兜底（`skill_internal_error` 与契约 null 占位）、库根优先级与祖先目录防护、库根即 case 目录时跳过运行期文件、搜索命中上限与结果体积、契约模板容器改形、verify 对畸形结果的结构化容错。

## 已知限制

- 无文字层的扫描 PDF 不做 OCR，只能诚实标记 `scanned_no_text` 并在问题涉及时给出高等级不确定性。
- 内置 PDF 文本流抽取是尽力而为：不解析 ToUnicode 字形映射，不还原页码，只能作为线索并显式标注警告；有 `pdftotext` 时优先使用。
- 冲突检测基于数值邻近关键词与简单极性判断，同义改写或跨句推理可能漏检；覆盖率阈值对短短语提问偏保守，会倾向弃答而非猜测。
- 中文按二元切分加未知词降权，复杂中文问句可能只能得到 partial；`short_answer` 在中文场景回退到证据句中的首个数值。
- 版本关系依赖 `doc_id`/`version`/`status`/`supersedes` 元数据或文件名模式；资料完全缺少版本元数据时只按文件独立处理。
- 公开仓库不接受二进制样例文件，样例中的扫描 PDF 以 base64 文本 `assets/sample/library/scans/field-scan.pdf.b64` 分发；`demo` 与测试在临时目录中解码还原为 `.pdf` 后再扫描，结束后清理临时目录。
- 单文件读取上限 64MB：更大的文件只登记 `too_large`/`oversized_file` 缺口，不读内容、不参与检索与引用。
- 操作请求只做只读映射与拒绝记录，不执行任何删除、移动、重命名或合并；不支持的请求如实记为 `unsupported` 并使运行状态为 `partial`。
