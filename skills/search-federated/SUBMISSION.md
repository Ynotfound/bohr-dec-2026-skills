# search-federated 提交说明

## 好任务
本题（challenge-5c918ff0，多数据库联合检索）要求把多库离线导出合并为可信、可解释结果：跨库去重、逐字段溯源、记录冲突、统计覆盖与缺口、按可配置规则排序筛选并满足输出契约。平台读取 `/input/case.json` 并取 `/app/output/result.json`。

## 好作品
纯标准库、离线、确定性（`method.version=1.2.0`）；保留紧凑输出与预算控制，并在 v1.1 基础上做了 v1.2 增强：
- 状态/索引附件消费：同目录扫描识别 `reference_graph.json`、`import_state.json`、`*workflow*`/`*iteration*`/`*queries*` 等状态文件，标记 `state_file=true`/`role=state_or_index_file`，不当作记录来源；外部引用图边合并进 `reference_graph`（`attached_graph_files`），外部导入状态补齐 `import_state`/`coverage.import_scope`（`attached_state_files`），工作流/迭代/查询日志回显到 `workflows`/`iterations`/`queries`（标注 `executed=false`，离线不执行）。
- 结构发现增强：记录外层包装字典（`metadata`/`bib`/`bibliographic`/`record`/`work`/`paper`/`item`/`document`/`attributes` 等）先扁平化再归一，包装的 PubMed/EuropePMC 等记录可直接解析。
- 去重身份优先级：doi/pmid/pmcid/arxiv_id 任一精确相等即 `exact`（得分 1.0，`via` 为首个匹配原因），同时把其他身份字段冲突记入该链接 `reasons`（多原因时附 `reasons`，如 `pmid_exact` + `doi_conflict`）并在字段冲突中保留候选值；仅当无任何精确匹配且两侧 DOI 不同时判 `distinct`。
- 契约重算与别名：状态回显后重算 `output_contract`，`ranked_literature`→candidates、`references`→reference_graph、`quality_appraisals`→quality_checks、`evidence_records`→evidence、`tracking`→workflows 等别名命中，`workflows`/`iterations`/`import_state` 已存在记入 `already_present`，未知字段仍标 `not_directly_mapped` 不编造。
- 可验证性：`quality_checks` 输出 18 项确定性自检（对账、ID/名次、成员唯一、溯源、契约字段、来源计数、撤稿、引用图、离线诚实性、工作流 `executed=false`、导入范围）；`verify` 在其基础上追加 6 项检查（quality_checks 结构与 all_passed、与保存结果重算一致、workflows/iterations/import_state），demo 全量 39 项检查、internal 27 项；`failed_result` 也带诚实空章节与失败自检。
- 查询合并：`queries` 合并来源查询与迭代/工作流日志（含 `source_file`、`iteration`、`returned_count`），被实际查询覆盖的派生模板被移除，剩余模板标 `executed=false`/`not_executed_offline`；`method` 增加 `identifier_priority`、`verifiability`、`state_files_consumed`；预算多轮收缩时合并 omitted 计数与步骤、去重 limitations/uncertainty。
- `scripts/fedsearch.py`：`inspect`/`run`/`verify`/`compare`/`demo` 不变，stdout ≤2KB；`SKILL.md` 与 `references/*.md` 同步 v1.2 语义；`assets/config.json` 与虚构样例 `assets/demo_case.json` 不变。

## 好效果
以下为仓库自测（自造样例，不代表官方评分；demo 为虚构数据）。
- 单元测试：`python -B -m unittest discover -s tests -p test_search_federated_skill.py` → 36/36 通过（原有 30 项全部保持通过 + 新增 6 项：状态文件消费、包装元数据与标识符冲突合并、契约别名重算、demo 自检与 verify 扩展/篡改、失败结果诚实章节、状态样例确定性与 CLI）。
- 合成 demo（4 来源：3 正常 + scopus 429 失败）：原始 10 → 解析 9、跳过 1 → 合并 5、去重移除 4；冲突 3；边界重复 1 对留 arbitration_queue；撤稿 1 条排除保留；模糊合并 1 条；单源 2 条；失败来源 1 个；缺口 6、不确定性 7；`result.json` 22,022 字节（预算 120,000，未裁剪）；verify 重算 ok（39 项检查、0 错误）；stdout：run 614 字节、verify 274 字节、inspect 1,801 字节、compare 564 字节、demo 1,171 字节。
- 状态文件样例（`case.json` + `reference_graph.json` + `import_state.json`，2 来源 2 条记录）：状态文件不成为来源；2 条记录合并 2；引用图 1 条边解析到 2 个合并 ID（两记录 `reference_graph_linked`）；`workflows` 回显 4 项、`executed=false`，`iterations` 2 轮（crossref/pubmed 各 1 查询），`queries` 3 条（workflow_log 1 + iteration_log 2，无派生模板）；`import_scope=organizer_local_incremental`、`import_state.attached_state_files=["import_state.json"]`；`result.json` 15,067 字节，run stdout 615 字节、inspect 1,328 字节，verify ok（39 项）；两次运行 JSON 完全一致。
- 包装记录与标识符冲突（crossref `10.1000/w.1` + 包装在 `metadata` 下的 pubmed `10.1000/w.2`，共享 PMID）：2 原始 → 1 合并（`exact`，`via=pmid_exact` 并标 `doi_conflict`），DOI 按优先级取 `10.1000/w.1`，冲突保留两个候选值。
- 契约别名校验（11 个字段：ranked_literature/references/quality_appraisals/evidence_records/tracking 等）：全部存在；5 项映射、3 项 `already_present`、`final_report` 仍 `not_directly_mapped`；verify ok（39 项）。
- 体积与预算：30 条双源批量样例（含契约）`result.json` 105,434 字节 ≤120,000，未触发裁剪，自检全过；`output_budget=40000` 小预算样例收缩到 33,656 字节，保留 11 条记录、`omitted_records=13`、步骤 `trim_long_text→slim_details→drop_tail_records`，verify 仍 ok；嵌套 25 条 reference 列表不当作记录时 `result.json` 11,589 字节（<12,000）。
- compare 演示：`python3 -B /skills/weekly-skill/scripts/fedsearch.py demo /app/work/demo`；朴素拼接 9 行，精确去重后 5 条但无来源/冲突/缺口；本 Skill 5 条均含 provenance、3 处冲突有裁决、6 项缺口。

限制：仅处理输入记录，不联网补检；不声称实时检索、全库覆盖或引文核验；相关性为词项重叠启发式；结构发现、状态文件识别与字段映射为确定性启发式（未识别字段如实标记）；边界重复只提示仲裁；冲突按优先级裁决；组织者本地增量导入只代表所提供快照；超大输入按预算省略低名次记录并在 `output_budget`/`limitations` 说明；`inspect` 只显示扫描摘要与截断预览。
