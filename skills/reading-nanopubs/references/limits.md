# 适用边界、限制与维护（limits）

## 1. 适用范围
- 主要面向英文科研论文段落（摘要、结果、结论）的断言级抽取与核对；中文材料提供有限但可测试的支持（见 rules.md §6）。
- 推荐流程：空间/时间紧时直接 `run`（规则抽取）；若需更准确的主语/关系/宾语或补漏，先用 `candidates` 让 Agent 审阅，再以 `curate` 绑定原文导出（确定性校验保证无法编造 quote/偏移）。
- 目标：把复合句拆成可逐条核验的原子 claim，绑定逐字证据偏移，输出结构化 Nanopublication、检查代码、不确定性与诚实降级结果。
- 运行环境：Python 3.8+ 标准库，离线、无网络、无模型调用、无外部依赖；单例通常 < 5 秒，满足 900 秒/例预算。

## 2. 已知限制（请勿过度解读结果）
- 规则是启发式，不是句法/语义解析器：关系、主语、宾语与限定条件可能不完全准确；`states`/`has_value` 是常见兜底（如词表外名词化谓词、无单位描述可能落入 has_value）。规则抽取出错时优先改用 `candidates` → `curate` 由 Agent 修正，而不是手改 `result.json`。
- 策展模式（`curate`）：不校验 text 与 quote 的语义等价，只校验 quote 能在段落中定位、text 与 snippet 的 token 重叠（重述 ≥ 0.5）与数值均有证据支持；Agent 仍可能给出语义错误的主语/关系/宾语（`RELATION_CUE_CONFLICT` 仅覆盖 increases/decreases/no_effect 的明显反向）。省略号 quote（`matched=ellipsis`）允许跳过中间文字，但回填的 `snippet` 是首段到末段之间的连续原文切片（包含被省略的中间内容），`verify` 会按同规则复核引用顺序。策展仍受 17 词表、最多 400 条 claim、结果 1.2MB 上限与去重规则约束。
- `--include-auto` 仅按证据区间是否重叠与规范化文本去重来补入自动候选，不判断语义重复或矛盾（跨 claim 数值冲突仍只标记不裁决）。
- 主语继承仅覆盖显式代词/所有格（it/they/its/their/he/she/his/her 与中文“其/它/它们”），不做完整共指消解；继承句 `text` 为组合文本，非逐字原文，已用 `composed_subject_inheritance` 标注。策展组合继承通过 `compose_text(subject, snippet)==text` 或 text 以 snippet 结尾判定，前缀上限 80 字符。
- `change_log` 只是确定性处理步骤摘要（输入解析、跳过/自动发现、抽取或策展绑定、去重、截断、数值冲突标记、契约回填、导出状态），不是模型思维链，也不参与语义判定；`verify` 只校验其形状与必需键存在。
- 否定与模糊检测基于词面线索，作用域浅；不要将 `negation`/`hedges` 当作完整语义否定或情态分析。
- 关系词表固定 17 项、5 组；超纲关系会走 `REL_ALIAS` 别名或线索表回退（记 `RELATION_AUTO_MAPPED`），仍无命中时退化为 `states`/`has_value`；数值冲突只标记 `NUMERIC_CONFLICT`/`POSSIBLE_NUMERIC_CONFLICT`，不裁决真伪。
- 去重仅基于规范化文本（小写、空白折叠、去首尾标点）精确匹配；近似重复与同义改写不会合并。
- 置信度 high/medium/low 是启发式规则，不是校准概率；`confidence.basis` 明示依据。
- qualifiers 最多 4 个；偏移是包含介词的上下文跨度（`slice.endswith(text)`，前缀≤30 字符），不是 qualifier 文本的精确起点。
- 数值支持检查基于数字/单位 token 是否出现在证据片段（或继承上下文），不做单位换算。
- 中文抽取按字符规则实现，主语/宾语切分较英文粗；适合保守抽取与定位，不保证完整语义。
- PDF 提取（v3.7.0）：仅适用于带文本层的 PDF，不做 OCR；扫描件仍记 `pdf_text_unavailable`/`NEEDS_TEXT_EXTRACTION`。内置 `nano_pdf.py` 支持 Flate/ASCIIHex/ASCII85/RunLength（含 PNG/TIFF predictor）、ObjStm、Form XObject、ToUnicode/Differences/Type0 字体映射、`Tj`/`TJ`/`'`/`"` 与 `Do`，但版面重建是启发式（按坐标分行/段、跨行连字符合并、重复页眉页脚去除），复杂多栏、表格、脚注混排可能顺序错乱或把相邻栏拼到同一段；连字符合并（fi/fl/ffi 等）会改写原文拼写，导致极少数 snippet 与 PDF 原始字形序列不完全一致（仍与提取文本逐字一致）；无 ToUnicode 且无简单编码名的 CID/CJK 字体、加密 PDF、带密码或损坏交叉引用表的 PDF 可能提取为空或乱码，此时回退旧版流扫描与可选 `pdftotext`；若回退仍失败则记 `pdf_text_unavailable` 并跳过该材料。PDF 解析上限：300 页、3,000 个流、单流 8MB、总解压 64MB、对象数 20,000、引用深度 30；超限部分截断不报错；页间以 `\f` 分隔。
- 被动因果方向（v3.8.0）：仅当 `rel=causes` 且 `core` 含 be 助动词 + 可选副词 + `attributed/ascribed/credited to`、`due to`、`owing to`、`because of`、`caused by`，且主语不是代词/关系词时交换主宾语；主动语态、无 be 助动词（如 "The catalyst deactivated due to …"）或代词主语（This/That/It/They…）保持原方向，含上述线索但被规则判成其它关系（如 `reduction` 命中 decreases）的句子不交换；嵌套从句或长句中线索归属可能错位，交换后宾语首词为限定词时仅做小写化，不重排修饰语。
- 外部 `pdftotext` 仅作可选后备（内置提取与旧版流扫描均无有效文本时才尝试，且结果须更长）；不同机器若 pdftotext 版本不同，PDF 后备文本可能不同；标准库解析路径确定，重跑请固定环境。
- 深度文本回退（v3.7.0）：仅在未发现标准段落字段时启用，从嵌套 JSON 的 `text`/`content`/`paragraph(s)` 等键（跳过 id/url/note 等后缀键与超长无关字段）收集文本并逐段标 `origin=deep_text_fallback`，同时写入 `ingestion.deep_text_fields` 与 `DEEP_TEXT_FALLBACK`(info)；它不判断字段语义（可能混入摘要/说明等非正文文本），仍受 60,000 字符预算、4,000 段与 8,000 字符单段限制。
- 问答（v3.7.0；v3.8.0 增同目录 task.md 兜底与嵌套显式查找）：`questions` 来自显式字段（含不超过 4 层的嵌套显式键，跳过 output_contract/rubric/schema 等契约与评分键）、顶层 `question`、任务/问题中的疑问句行或同目录 `task.md`/`task.txt` 的疑问句行（最多 40 条，可经 `config.json` 的 `defaults.max_questions` 调整）；行提取会跳过 Markdown 表格/标题/引用/围栏/URL 行并清洗编号、`Q1.` 前缀与强调符号，属于启发式：没有疑问线索的长句、纯关键词式问题或表格内问题可能漏提，同目录 `task.md` 仅用于任务文本与问题行（≤4000 字符），case 自带任务文本或显式问题时优先用 case；`answers` 是抽取式单句回答，从候选中按词干化词项覆盖率（`_ans_terms`，轻量词干：复数 s、ing/ed/ly、词尾 e）选最高分句，覆盖不足 `answer_min_coverage`（默认 0.5）则判 `not_reported` 并记 `QUESTION_NOT_REPORTED`(info)。这是词面匹配而非语义蕴含：同义改写、跨句综合、数值计算、指代消解与否定推理都可能漏答或选错句；答案句可能与问题仅共享关键词但答非所问；`linked_claim_ids` 只按证据区间与答案句是否重叠关联，不保证语义对应；不生成材料外内容。
- 派生字段：`confidence_summary` 只是现有 claim 置信度的聚合计数，`identifiers` 只汇总已给出的 doi/arxiv 等标识与来源计数，不校验外部真实性。
- `config.json` 仅影响 `questions` 数量上限与答案覆盖率阈值；缺失或非法时静默回落内置默认值（40 / 0.5），不报错；其余上限为固定常量，不可配置。
- 资产样例（sample/benchmark）均为虚构合成数据，gold 为本版本规则输出的已复核快照（回归参考），不是独立人工标注金标准，也不代表官方评分；v3.7.0 的问答与 PDF 逻辑不改变 20 条 gold 与 11 题答案快照；v3.8.0 仅修正被动因果方向，同步更新 benchmark-expected 第 4 条 gold 的主语/宾语，20 条 gold 与 11 题答案及全部指标保持不变（单元测试守护）。

## 3. 大输入与失败模式（诚实降级）
| 场景 | 行为 | status | 关键代码/字段 | 退出码 |
|---|---|---|---|---|
| 输入缺失/非 UTF-8/非法 JSON/顶层类型错误 | 写完整 fallback 结果（保留可用 case_id/paper/task/output_contract），stderr 单行 error: | cannot_determine | INPUT_ERROR, ingestion.fallback=true | 0 |
| 抽取内部异常或兜底触发 | 同上，最小兜底 gff 也写出同结构结果 | cannot_determine | INTERNAL_ERROR | 0 |
| 无可用文本 | 空 claims，保留契约字段 | cannot_determine | NO_TEXT_MATERIAL | 0 |
| 扫描 PDF 无文本层 | 内置解析、旧版流扫描、可选 pdftotext 均失败则记跳过材料；若全文无文本则空 claims | cannot_determine/partial | NEEDS_TEXT_EXTRACTION（skipped: pdf_text_unavailable，v3.7.0 为最后手段） | 0 |
| PDF 带文本层但解析为空/乱码 | 依次回退旧版流扫描与 pdftotext；仍无有效文本按上一行处理 | 同无文本 | 无额外代码 | 0 |
| 未发现标准段落字段但嵌套 JSON 有文本值 | 启用深度文本回退作为材料 | 不变 | DEEP_TEXT_FALLBACK(info), ingestion.deep_text_fields | 0 |
| 问题在文本中无足够词项覆盖的句子 | 该题记 `not_reported`，不编造答案 | 不变 | QUESTION_NOT_REPORTED(info), answers[].status=not_reported | 0 |
| `config.json` 缺失或非法 | 静默回落默认 `max_questions=40`/`answer_min_coverage=0.5` | 不变 | 无（不崩溃） | 0 |
| 缺少 title/authors/year | 保留其余元数据并降级 | partial | SOURCE_FIELD_MISSING(warn) | 0 |
| 缺少可选来源字段（doi/venue/version 等） | 保留其余元数据 | partial | SOURCE_FIELD_MISSING(info) | 0 |
| 材料文本 > 60,000 字符或段落数 > 4,000 | 截断材料并记录（skipped: text_budget_exceeded / paragraph_limit_exceeded） | partial | MATERIAL_TRUNCATED | 0 |
| 单段超长（> 8,000 字符） | 按句切分并记录 | success/partial | LONG_PARAGRAPH_SPLIT | 0 |
| requests claim > 400 或结果 > 1.2MB | 截断并追加记录 | partial | CLAIM_LIMIT_REACHED | 0 |
| 策展文件缺失/非法 JSON/结构错误 | 回退确定性自动抽取，stderr 单行 error: | 至少 partial | CURATION_INPUT_ERROR(warn), run.mode=curation-fallback-auto, change_log:curation_fallback | 0 |
| 策展项 quote 找不到或缺失 | 拒绝该项并继续其余项 | partial | CURATION_CLAIM_REJECTED(warn), ingestion.curation.rejected_items | 0 |
| 策展项 paragraph_id 错误但 quote 唯一 | 自动在其它段落定位修复 | 不变 | PARAGRAPH_REPAIRED(info) | 0 |
| 策展声明增减方向与文本线索相反 | 保留声明值并警告 | partial | RELATION_CUE_CONFLICT(warn) | 0 |
| 输入未声明材料且 case 目录存在文本/PDF | 自动发现并接入 | 不变 | MATERIALS_AUTO_DISCOVERED(info) | 0 |
| stdout 结果 > 120KB | 写完整文件 `/app/work/result.json`，stdout 输出摘要 | 不变 | truncated_stdout=true | 0 |
| 不支持的附件扩展名/读取失败 | 记 skipped 与 uncertainty，继续其余材料 | partial | MATERIAL_SKIPPED | 0 |
| verify 发现篡改/漂移/输入错误 | stdout 输出 `{ok:false, problems}`，stderr error:（输入错误时） | — | INPUT_ERROR 或具体问题代码 | 0 |

## 4. 护栏（Guardrails）
- 所有子命令、未知参数与异常路径退出 0；stderr 不含 traceback；verify 结论只看 JSON `ok/problems`。
- `run` 默认与显式输入失败均写诚实 fallback；写文件失败时回退 stdout；除 `/app/work`、`/app/output` 外不写其他目录。
- PDF 解析限制（v3.7.0）：内置 `nano_pdf.py` 最多 300 页、3,000 个流、20,000 个对象、单流解压 8MB、总解压 64MB、引用深度 30；旧版流扫描后备最多 500 个流、2MB 原始数据；`pdftotext` 后备超时 25 秒；不执行任意外部命令（仅 PATH 中的 `pdftotext`）。
- stdout 上限 120KB；结果文件上限 1.2MB（截断均带显式代码与说明，不静默丢数据）。
- 无时间戳、无随机性：相同输入逐字节相同输出（固定 pdftotext 环境时）。

## 5. 版本与维护
- 当前版本：`3.8.0`（见 `result.run.version` 与 `claim.extraction_method`）；脚本为 `nanopubs.py`、`nano_core.py`、`nano_io.py`、`nano_pdf.py` 与根目录 `config.json`。
- 修改抽取规则时：
  1. 运行 `python3 -B scripts/nanopubs.py demo <空目录>`，人工审阅 14 条 claim 后更新 `assets/sample-expected.json`；
  2. 运行 `python3 -B scripts/nanopubs.py benchmark`，审阅 20 条 claim 与 11 题答案后更新 `assets/benchmark-expected.json`（用 `gproj`/`gans` 快照），保持 `benchmark_id` 或递增版本；
  3. 运行 `CurationWorkflowTests` 与 `benchmark`/`demo`，确认 `assets/curation-example.json` 在 `curate` 下仍为 `status=success`、5 条 claim（`curated=5, restated=4`）、`verify ok=true`；确认 `change_log` 仍为确定性序列且 `verify` 通过；
  4. 运行 `python3 -B -m unittest discover -s tests -p "test_reading_nanopubs_skill.py" -v`，确保全过（当前 85 项，含 PDF 合成样例、问答/校验/契约/配置/深度回退/启发式回归）；
  5. 检查 Python 3.8 语法兼容（无 3.9+ 类型语法、无 match、无移除 API）、无二进制/缓存文件、包体≤50 文件/≤2MB/单文件≤500KB；确认 `config.json` 仍为合法 JSON 且 `defaults` 为数值。
- 禁止静默改 gold；gold 变更必须与规则版本、测试、文档同步，并在提交说明记录原因与前后数字。

## 6. 安全与隐私
- 离线运行，不读取凭据文件，不发起网络请求，不写入文档示例之外的路径。
- 资产与测试仅含虚构合成文本；公开文档不含真实账号、密钥、邮箱或个人路径。
