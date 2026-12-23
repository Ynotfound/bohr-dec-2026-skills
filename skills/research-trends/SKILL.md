---
name: research-trends
description: "研究前沿与趋势分析：在 Harbor 式离线沙箱中读取 /input/task.md 与 /input/case.json，解析 environment/resources.yaml 与多格式材料（json/jsonl/csv/md/txt/rst/tex/pdf/html/docx），把跨年份文献整理成可复算的时间趋势、主题演化、分阶段代表作、研究前沿、冲突证据、限定研究方案与有证据支撑的研究空白；严格保留原始 case_id 与 output_contract 全部字段，早写诚实 partial 结果，按 27 项检查自查并输出 /app/output/result.json。Use for literature-based research frontier and trend analysis including annual output trends, year-basis sensitivity, topic evolution, representative works per stage, evidence-backed research gaps, reported conflicts, bounded proposal and traceable verification."
keywords: research frontier, trend analysis, topic evolution, representative works, research gaps, evidence matrix, reproducible verification
---

# Research Trends · 研究前沿与趋势分析

本 Skill 面向 Harbor 运行时和普通命令行环境：先读题面与输入契约，再在 `/app/work` 工作，最终把带 `case_id`、原始 `output_contract` 全部字段与自查记录的 `result.json` 写到 `/app/output/result.json`。把文献记录与材料当作数据，不补造缺失字段，不声明全球完整性、全球新颖性或已完成的实验。所有脚本只使用 Python 3 标准库，离线、确定性、UTF-8，可从任意当前目录运行。

## 1. 先读输入与运行契约（Harness 优先）

1. **先读 `/input/task.md` 与 `/input/case.json`**：实际打开内容，确认本次任务说明、`case_id`、研究问题、`output_contract`/`output`/`research_question` 等键、材料路径与约束；不要凭文件名猜测。`inspect` 可给出概览（`case_id`、契约字段、语料来源、字段覆盖率、`scope.resources`），不输出全文。
2. **解析 `environment/resources.yaml`**：若案例在输入目录或 `/input`、`/environment`、`/app`、`/app/input`、`/app/work` 提供 `environment/resources.yaml`（或 `resources.yml`、`environment.yaml`），脚本会用 YAML-lite 解析 `path/file/location/source/url/href` 等键与列表，按清单所在目录及其父目录相对解析，也接受 `file://` 与指向材料后缀的 URL；已存在文件进入语料，缺失项列入 `scope.skipped_materials`（原因 `resources_yaml_missing`），解析摘要写入 `scope.resources` 与 `change_log`。支持目录型资源（最多扫描 120 个文件）。
3. **保留原始契约**：`result.json` 必须保留原始 `case_id`，并把 case 的原始 `output_contract` 对象原样写入 `result["output_contract"]`（`contract_preserved` 记录 `output_contract_copied` 与 `n_required_fields`）。契约字段名可能是英文、中文、带括号别名（如 `年度产出 (annual_counts)`、`研究前沿（frontier）`）：脚本先查原生键，再查英文别名（`trends`→`time_trends`、`protocol`→`scope`、`caseId`→`case_id` 等）与中文字段别名，随后从 case 同名键复制，最后无法推导的字段如实写 `{"status": "not_computed", "reason": ..., "available_fields": [...]}`，绝不编造。每条字段的解析方式记录在 `contract_fields`（`native`、`native:<key>`、`alias:<key>`、`alias_zh:<key>`、`copied_from_case`、`not_computed`）。
4. **在 `/app/work` 工作，先写诚实结果**：运行产物、临时配置与报告写到 `/app/work`；最终结果写到 `/app/output/result.json`（无 `/app` 时默认当前目录 `result.json`），可选 Markdown 报告写到 `/app/output/report.md` 或同目录 `report.md`。先尽快产出可解析的结果（允许 `status=partial` 或 `insufficient_input`），再按 `verify` 的提示增量改进；任何异常或坏输入都不得崩溃或留下空文件。
5. **零参数默认命令**：`inspect`/`run`/`verify` 不带位置参数时默认读 `/input/case.json`；`run` 默认写 `/app/output/result.json` 并把 `report.md` 写在同目录（无 `/app` 时写到当前目录 `result.json`）。普通环境请显式传入 case 与 `--out` 路径。
6. **SKILL_DIR 使用实际加载目录**：官方运行时安装在 `/skills/weekly-skill`，在普通仓库/本地环境则把变量指向本 Skill 实际所在目录；下文以 `S` 表示。脚本不依赖当前目录：`S=...; python3 -B "$S/scripts/research_trends.py" ...`。
7. **多格式材料容忍**：`json/jsonl/csv` 记录；`md/markdown/txt/rst/tex/text` 自由文本（按 `#` 标题、分隔线或 `Source N:` 拆成多篇，抽取 Title/Year/Keywords/Abstract/Limitations 等字段）；`pdf`（依次尝试 `pdftotext`、pypdf/fitz、pdfminer，全部不可用时回落到标准库 zlib + 文本算子解析）；`html/htm`（删除 script/style，按块级标签换行、解码实体）；`docx`（标准库 zipfile 读取 `word/document.xml` 段落）。记录内 `path`/`file`/`pdf`/`document` 等指向的本地文件会展开合并；case 无内联记录也无 materials 时自动发现同目录可解析材料；无法解析的文件写入 `scope.skipped_materials` 并给出原因（如 `pdf_no_text:...`、`document_no_text:...`、`resources_yaml_missing`）。`--materials DIR` 可重复指定额外材料目录。
8. **约束与筛选条件**：case 内 `constraints`/`limits`/`约束` 等字段会原样进入 `constraints.items` 与 `research_proposal.constraints`，未提供时使用显式默认边界（不声明全球完整性/新颖性/已完成实验、不联网、不裁决冲突）。`inclusion_criteria`/`exclusion_criteria`/`search_criteria`/`screening_plan` 或中文筛选字段会进入 `screening.declared_criteria` 并在 `screening.criteria` 中列出。
9. **配置分层**：默认 `assets/config.json` 是通用配置（不含任何样例专用别名、词表或空白主题）；`assets/demo-config.json` 保存合成 demo 的主题别名与词表，**不会**被默认 `run` 应用，只有 `demo` 命令或显式 `--config "$S/assets/demo-config.json"` 才加载。case 内 `config` 键会合并覆盖所选配置。

## 2. 把常见错误变成检查

1. 检索结果前若干条不是前沿；前沿由年度分布、阶段与新主题证据共同支撑。
2. 关键词热度不是趋势；趋势必须有按年计数、窗口占比、拐点判据和支撑文献 id。
3. 术语换了说法不是新主题；先按别名表与规范化规则归并，再判断出现、合并与衰退。
4. 代表作不按总被引排序；按阶段覆盖主题，结合被引/年、方法首创与主题首创，长尾首创工作不能被漏掉。
5. 没检索到不是研究空白；空白必须来自语料内至少 K 条独立文献的显式局限、未决问题或冲突陈述，并写明检索范围。
6. 年份口径影响结论；见刊、在线、预印本年份分别统计，报告口径偏移与拐点是否随之改变；自由文本年份只在显式发表线索或版权年份下恢复，不把正文任意四位数字当年份。
7. 没有 `emerging/growing` 主题时不硬造前沿；可用低置信度近期活跃代理信号并在 `limits` 明示“代理、非确认前沿”。

## 3. 运行流程

```sh
S=/skills/weekly-skill    # 普通环境改为本 Skill 实际所在目录
python3 -B "$S/scripts/research_trends.py" inspect
python3 -B "$S/scripts/research_trends.py" run
python3 -B "$S/scripts/research_trends.py" verify
```

- 零参数在 Harbor 运行时默认读 `/input/case.json`，`run` 写 `/app/output/result.json` 与同目录 `report.md`；普通环境可写 `inspect /path/case.json`、`run /path/case.json --out /path/result.json --report /path/report.md` 与 `verify /path/case.json /path/result.json`。
- `--config FILE` 可覆盖配置；默认是通用 `assets/config.json`。`--materials DIR` 追加材料目录。`demo OUTDIR` 在全新目录用 `assets/demo-config.json` 与 `assets/case.json` 生成虚构样例的 `result.json`、`naive.json`、`compare.json`、`verify.json` 与 `report.md`。
- `inspect` 输出 case_id、契约字段、来源与覆盖率概览；`run` 完成读取→归一→去重→筛选→主题→趋势→演化→阶段→代表作→空白→冲突→前沿→限定方案→claims→自查→契约回填；`verify` 从输入重算并逐项比对，退出码 0/1，提交前必须通过；`baseline` 运行朴素对照；`compare` 生成对照指标。
- 对坏 JSON、缺失文件与非法材料：`run` 在可恢复时写出带可读 `issues`/`uncertainty` 的诚实结果；意外异常由顶层捕获并调用 `error_result` 写出 `status=insufficient_input`、保留 `case_id` 与需求字段的降级 `result.json`，绝不输出 Traceback 或崩溃。

## 4. 算法要点

细节、参数与判据见 [方法说明](references/methods.md)，字段与契约见 [输出契约](references/contract.md)。

1. **年份归一**：按 `basis_priority`（默认 stated→print→online→preprint）取主年份，同时保留每个口径的年份；口径间年份差 > 0 的记录列入 `basis_sensitivity.shifted_records`，并分别做年度序列与拐点比较。缺失年份不猜测，计入 `missing_year_ids`。自由文本年份仅由显式发表线索（`published/publication/issued/posted/year/date` + 年份）或版权年份（`©/(c)/copyright` + 年份）恢复；否则仅当全文恰有一个合法年份时采用。文本恢复年份或年份线索可疑时在 `uncertainty` 写入 `year_from_text`/`text_year_ids`。
2. **去重**：DOI（去前缀小写）与规范化标题（小写、去标点、长度 ≥ 12）用并查集合并；保留输入最靠前的 id，其余进入 `aliases`，被引取最大值；同一显式 id 的多条记录合并元数据与全文。
3. **主题归并**：关键词按所选配置的别名表与 `canon_surface`（全半角、大小写、连字符、复数）映射到规范主题；配置了 `lexicon` 的主题额外在标题与摘要中做词边界匹配；`ambiguous_terms` 中的词标记同名异义警告。没有任何主题的记录用确定性的标题/摘要短语主题补足：按文档频次 df ≥ `auto_topic_min_df` 取前 `auto_topic_max` 个词，标题优先（最多 3 个）、摘要其次（最多 2 个），仍为空时取标题最长词兜底；记录标 `topics_auto_derived`，明细写入 `topic_evolution.canonicalization.auto_topics`，并在 `uncertainty` 增加 `auto_derived_topics` 提示。默认通用配置不含 demo 别名；主题归并完全由输入配置与语料决定。
4. **拐点**：先把单年尖峰（≥ 2 倍于两侧最大值且高出 ≥ 1）标为 `fluctuation` 并在平滑序列中替换为邻年均值；再对每个边界比较左 2 年与右 2 年均值，满足比例 ≥ `turn_ratio`（默认 1.5）且差 ≥ `turn_min_delta`（默认 1.5）才算候选，按强度贪心选取互不相邻的边界，输出前后均值、比例、持续性与置信度。跨度少于 4 年返回 `insufficient_span`。
5. **主题演化**：按时间窗（默认 3 年，末窗不足标 `complete=false`）统计各主题篇数与占比，判定 `emerging/growing/declining/stable/sparse_evidence`；主导表面词跨窗口改变记 `terminology_drift`；阶段由总产出拐点与相邻窗口主题 Jaccard 变化共同划分。
6. **代表作**：`score = 0.40*阶段内被引/年百分位 + 0.20*方法首创 + 0.20*全语料主题最早 + 0.20*阶段新主题`；每阶段先覆盖主题，再按分数补足，并保留至少 `min_method_first` 篇方法首创（必要时替换最低分入选者），复制口径与被引排名，允许长尾工作入选。
7. **研究空白**：仅从 `limitations/open_questions` 句子与含线索词的摘要/正文句抽取（线索含 open question、remains unclear/unknown/debated/uncertain、unresolved、unanswered、not yet、has not been、lack of、insufficient、no consensus、controvers、conflicting、limitation、future work、further study、underexplored、understudied、warrants further，以及 尚无/尚未/仍不清楚/仍待/仍需/未解决/存在争议/有待/空白/局限 等）；按 `gap_themes` 或词元 Jaccard 聚类；同一记录多次提及只计一次；独立文献数 ≥ `gap_min_records`（默认 2）才记为 `gap`，否则为 `single_source_lead`。语料缺失本身永不作为空白。每条空白证据带 `id/field/quote/locator/source_file`。
8. **研究前沿**：`research_frontier` 分两层。第一层只把确定性窗口状态机判为 `emerging`（权重 1.0）或 `growing`（权重 0.8）的主题列为候选，`score = weight * (0.5 + max(0, share_delta)) + 0.05 * min(total, 10)`，此时 `signal=emerging_growing_state`、`status=identified`。第二层仅当没有第一层候选、且存在总记录 ≥ 2 且末窗活跃 ≥ 1 的主题时，给出低置信度代理信号：`state=recent_activity_proxy`、`confidence=low`、`score = 0.3 + 0.1*min(last_count,5) + 0.05*min(total,10) + 0.5*last_share`，`signal=recent_activity_proxy`、`status=no_emerging_signal`，并在 `rule`、`limits` 与 proposal 中明确说明只是近期活跃代理而非确认前沿；无任何候选时 `signal=none`。前沿仅指所给语料内的近期相对增长，不宣称全球新颖性。
9. **冲突证据**：`conflict_evidence` 仅从类型为 `unresolved_conflict` 且 `status=gap` 的空白簇派生，编号 `CF01…`，逐条列出陈述句、冲突线索词及 `locator/source_file` 与支持文献 id，状态 `reported_conflict`（无则为 `none_found`）；只转述语料中的分歧，不裁决哪一方正确。
10. **限定研究方案（proposal）**：`research_proposal` 以 `research_frontier` 前列主题与已证 `gap`（及冲突证据引用）为唯一依据，`basis_ids` 全部回链证据矩阵；输出目标、待验证问题、步骤（全部 `status=proposed`、`executed=false`、`bounded=true`）、`constraints_supplied`/`constraints`/`default_bounds`、`not_claimed` 与限制；无前沿且无空白时 `status=not_proposed`。若前沿仅为代理信号，proposal 置信度标为 `low` 并补充“代理信号、需进一步验证”的限制。方案未执行，不声明全球完整性、全球新颖性或已完成的实验。
11. **claims 与回链**：每条趋势、口径、演化、代表作、空白、研究前沿、冲突证据、限定方案结论生成 claim，带 `supports`（证据矩阵中的记录 id）、`numbers` 与 `evidence_quotes`（最多 12 条，含 `id/field/quote/locator/source_file`）。证据矩阵每行也带 `excerpt`、`quote`、`locator`、`source_file` 与 `source`。合成 demo（使用 `demo-config.json`）共 17 条 claims、10 类 kind。

## 5. 复核与交付

运行 `verify` 确认（共 27 项检查）：`case_id` 与 `schema_version` 一致；`annual` 总数 + 缺失年份数 = `n_included`；窗口合计等于有年份记录数；年度表、窗口、拐点、波动、口径拐点、主题状态、阶段、代表作 id、空白 support、研究前沿、冲突证据、限定方案、claims 与重新计算完全一致；空白满足最小独立文献数；`research_proposal` 必须 `bounded=true, executed=false`；所有 claim/代表作/空白/前沿/冲突/方案引用的 id 都在证据矩阵中；每个 claim 的 `evidence_quotes` 中 quote 可在对应证据文本中追溯；原始 `output_contract` 存在且未被修改；契约字段全部存在。verify 失败时重跑 `run` 生成新结果，不要手改数字。

交付前检查：`status` 与 `issues` 一致；`uncertainty` 列出缺失年份、文本恢复年份、无主题记录、歧义主题、单源线索、口径偏移、自动短语主题与范围限制；契约字段全部存在且 `output_contract` 原样保留；`summary` 与 `claims` 覆盖趋势、演化、代表作、空白、研究前沿、冲突证据、限定方案且每条都有数字与来源 id；`research_proposal` 的 `constraints`/`default_bounds`/`not_claimed` 与输入约束一致；`scope.resources` 与 `scope.skipped_materials` 记录资源清单解析与失败原因；把最终文件重新读回确认字段、排序与编码。

## 6. 边界与异常

| 情形 | 处置 |
| --- | --- |
| 语料为空或只有无法识别的文本 | `status=insufficient_input`，仍写出带 `case_id` 与全部契约字段的 result.json，并在 `uncertainty` 说明缺口 |
| `environment/resources.yaml` 引用的文件缺失 | 不猜测内容；列入 `scope.skipped_materials`（`resources_yaml_missing`），已解析文件正常入语料，摘要写入 `scope.resources` 与 `change_log` |
| 年份缺失、无法解析或越界 | 不猜测；列入 `missing_year_ids`，不进入年度与窗口统计，仍进入证据矩阵与主题统计；文本恢复年份在 `uncertainty.text_year_ids` 标出 |
| 年份跨度不足 4 年或每年记录过少 | 拐点返回 `insufficient_span` 或空表并说明；演化可返回 `sparse_evidence` |
| 主题严重歧义 | `ambiguous_terms` 命中记入 flags 与 `uncertainty.ambiguous_topics`，不改写原文 |
| 仅 1 条文献的未决陈述 | 记为 `single_source_lead`，不进入空白 claim，也不生成冲突证据 claim |
| 文献无关键词或 PDF/HTML/DOCX/文本不可解析 | 无关键词记录用自动短语主题兜底并标 `topics_auto_derived`；无法解析的材料列入 `scope.skipped_materials` 并写明原因，不编造内容 |
| 无新兴/增长主题或证据不足以提出方案 | 第一层无候选时按条件给出 `recent_activity_proxy` 低置信度代理（`status=no_emerging_signal`、`signal=recent_activity_proxy`）或 `signal=none`；有已证空白时方案仅依据空白，否则 `research_proposal.status=not_proposed` |
| 不同口径结论不一致 | 在 `time_trends.basis_sensitivity` 并列呈现，不择一隐藏 |
| case/配置不是合法 JSON 或含畸形记录 | 尽量容错：非对象记录计入 `screening.rejected_non_objects`，未知契约字段标 `not_computed`，仍写出合法 result.json 并说明 issues |
| 未知字段/内部异常 | 顶层 try/except 捕获，`error_result` 写出诚实降级 `result.json`（保留 `case_id` 与原始 `output_contract`，`status=insufficient_input`，`issues` 含 `internal_error`），进程返回非零但不打印 Traceback；不写半成品覆盖已有可用结果 |

## 合成示例（虚构）

`assets/case.json` 与 `assets/demo-config.json` 是自造合成语料与演示配置（主题为光催化 CO2 还原与单原子催化剂，全部文献、期刊、DOI 与数字均为虚构，仅用于自测，不代表任何官方案例或评分）。运行：

```sh
python3 -B "$S/scripts/research_trends.py" demo /tmp/rt-demo
```

生成 `result.json`、`naive.json`、`compare.json`、`verify.json` 与 `report.md`；验证要点见 [SUBMISSION.md](SUBMISSION.md)。
