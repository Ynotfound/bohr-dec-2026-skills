# search-federated 提交说明

## 好任务
本题（challenge-5c918ff0，多数据库联合检索）要求把多库离线导出合并为可信、可解释结果：跨库去重、逐字段溯源、记录冲突、统计覆盖与缺口、按可配置规则排序筛选并满足输出契约。平台读取 `/input/case.json` 并取 `/app/output/result.json`。

## 好作品
纯标准库、离线、确定性（`method.version=1.3.0`）；保留紧凑输出与预算控制，在 v1.2 基础上做 v1.3 稳健增强：
- 输入内状态区段隔离：case 内嵌套的 `workflow(s)`/`quality_*`/`import_state`/`reference_graph`/`iteration_log`/`query_log`/`tracking` 等区段（含 `state_bundle`/`documents` 等容器）不当作记录解析，字典映射记录注入键名为 `doc_id`；工作流/质量流程/迭代/查询日志沿嵌套容器递归回显（`quality_workflow`/`quality_review` 等识别为工作流回声，`executed=false`，离线不执行）。
- 引用图保留与别名：支持节点表/边表/邻接映射/单侧引用列表等形态与 `retained_reference_graph`/`reference_records`/`ref_graph` 等别名，`links` 上限提升至 60；内部引用边解析到合并 ID 并标注 `reference_graph_linked`；文献/引用列表不重复计为原始记录。
- 出版商字段与标识符：扩充 `prism:*`/`dc:*` 别名（`prism:doi`/`prism:pmid`/`dc:title`/`dc:creator`/`prism:publicationName`/`prism:coverDate`/`prism:pageRange` 等），`norm_doi` 从 URL/前缀文本提取 DOI，`norm_pmid` 从 PubMed URL/`PMID:`/`medline:` 提取 PMID；`ok:false`/`success:false` 来源记 `failed` 并保留 error。
- 契约稳健重算：支持嵌套包装/`result.json`/schema `properties`/逗号分隔/字段说明字典等契约形态并忽略 `version`/`notes` 等元数据；读取同目录伴生契约文件（如 `output_contract.json`）并记 `companion_contract_files`；状态回显与 appraisal 后重算，`ranked_literature`→candidates、`references`→reference_graph、`quality_appraisals` 原生对象（记 `already_present`）、`evidence_records`→evidence、`tracking` 为 workflows/iterations/import_state/reference_graph 组合回显（含 `workflow_executed=false`/`import_scope`），未知字段仍标 `not_directly_mapped`。
- `quality_appraisals` 独立顶层对象：`source=computed_by_skill`、`scope=per_record_metadata_appraisal`，固定权重（identifier 0.25/title 0.15/abstract 0.15/year 0.10/venue 0.10/multi_source 0.10/no_conflict 0.10/not_retracted 0.05）对前 60 条记录做离线元数据完整度评分，输出 `criteria_weights`/`total_records`/`appraised_records`/`label_counts`/`records[]`（merged_id/rank/score/label/missing；预算紧时 `records_compacted=true` 空表），注记明确非同行评审；输入质量键列入 `input_quality_keys` 仅作提示。
- 可验证性：`quality_checks` 19 项（新增 `quality_appraisals_consistency`）；`verify` 追加 `quality_appraisals` 结构/上限/标签计数/逐条 id-score-label 校验（允许 `records_compacted`）与 `quality_checks` 重算一致性检查，demo 全量 47 项、`--skip-recompute` 35 项；`failed_result` 带诚实空章节（含空 appraisal）与失败自检。
- 导入范围：输入内嵌套导入状态按路径摘录到 `import_state.by_section`，命中 `organizer-local` 标记或提供导入状态时提升为 `organizer_local_incremental` 并追加不确定性与限制说明；保留外部状态附件消费与 `attached_state_files`。
- 终态压缩与文档同步：预算/终态阶段压缩 appraisal 明细与重复说明，保留完整 `field_fill` 结构；`SKILL.md` 与 `references/*.md` 同步 v1.3 语义；`scripts/fedsearch.py` CLI 与样例不变。

## 好效果
以下为仓库自测（自造样例，不代表官方评分；demo 为虚构数据）。
- 单元测试：`python -B -m unittest discover -s tests -p test_search_federated_skill.py` → 43/43 通过（原有 36 项保持通过 + 新增 7 项：输入内嵌套状态隔离/递归回声与确定性、字典映射与引用图多形态解析、出版商别名/ID 提取/失败来源、嵌套契约形态与 tracking 组合、伴生契约与 quality_appraisals 篡改校验、质量工作流回声与 input_quality_keys、appraisal 上限 60 与 records_compacted 校验）。
- 合成 demo（4 来源：3 正常 + scopus 429 失败）：原始 10 → 解析 9、跳过 1 → 合并 5、去重移除 4；冲突 3；边界重复 1 对留 arbitration_queue；撤稿 1 条排除保留；模糊合并 1 条；单源 2 条；失败来源 1 个；缺口 6、不确定性 7；`result.json` 22,688 字节（预算 120,000，未裁剪）；verify 重算 ok（全量 47 项检查、0 错误；`--skip-recompute` 35 项）；stdout：run 606 字节、verify 274 字节、inspect 1,801 字节、compare 564 字节、demo 1,162 字节；quality_checks 19 项全过；quality_appraisals 5/5（high 3, medium 2, low 0）。
- 状态文件样例（`case.json` + `reference_graph.json` + `import_state.json`，2 来源 2 条记录）：状态文件不成为来源；2 条记录合并 2；引用图 1 条边解析到 2 个合并 ID（两记录 `reference_graph_linked`）；`workflows` 回显 4 项、`executed=false`，`iterations` 2 轮（crossref/pubmed 各 1 查询），`queries` 3 条（workflow_log 1 + iteration_log 2，无派生模板）；`import_scope=organizer_local_incremental`、`import_state.attached_state_files=["import_state.json"]`；`result.json` 15,664 字节，run stdout 607 字节、inspect 1,328 字节，verify ok（47 项）；quality_appraisals 2/2（high 2）；两次运行 JSON 完全一致。
- 输入内嵌套状态样例（`state_bundle` 含 workflow/quality_review/import_state/reference_graph/iteration_log/query_log）：仅 2 条来源记录计为 raw 2/merged 2；嵌套 workflow/quality_review 回显（`executed=false`）；iteration_log 汇总 1 轮，queries origins 覆盖 workflow_log/iteration_log/case_query_log；import_state 提升为 `organizer_local_incremental` 且 `by_section` 摘录路径；引用图 1 条边解析到 2 个合并 ID；verify 通过。
- 包装记录与标识符冲突（crossref `10.1000/w.1` + 包装在 `metadata` 下的 pubmed `10.1000/w.2`，共享 PMID）：2 原始 → 1 合并（`exact`，`via=pmid_exact` 并标 `doi_conflict`），DOI 按优先级取 `10.1000/w.1`，冲突保留两个候选值。
- 契约别名校验（11 个字段：ranked_literature/references/quality_appraisals/evidence_records/tracking 等）：全部存在；4 项映射（ranked_literature/references/evidence_records/tracking）、6 项 `already_present`（含原生 quality_appraisals/workflows/iterations/import_state）、`final_report` 仍 `not_directly_mapped`；verify ok（47 项）。
- 契约稳健形态/伴生契约：嵌套 `task.output_contract.result.json` 形态正确重算并忽略元数据；同目录 `output_contract.json` 记入 `companion_contract_files` 且不增加记录；篡改 appraisal score/label_counts 时 verify 失败。
- 体积与预算：30 条双源批量样例（含契约）`result.json` 108,147 字节 ≤120,000，未触发裁剪，自检全过；`output_budget=40000` 小预算样例收缩到 34,802 字节，保留 11 条记录、`omitted_records=13`、步骤 `trim_long_text→slim_details→drop_tail_records`，verify 仍 ok；嵌套 25 条 reference 列表不当作记录时 `result.json` 11,808 字节（<12,000）。
- compare 演示：`python3 -B /skills/weekly-skill/scripts/fedsearch.py demo /app/work/demo`；朴素拼接 9 行，精确去重后 5 条但无来源/冲突/缺口；本 Skill 5 条均含 provenance、3 处冲突有裁决、6 项缺口。

限制：仅处理输入记录，不联网补检；不声称实时检索、全库覆盖或引文核验；相关性为词项重叠启发式；quality_appraisals 仅是离线元数据完整度评分，不是同行评审或领域质量判断；结构发现、状态区段/状态文件识别、字段映射与契约别名均为确定性启发式（未识别字段如实标记）；边界重复只提示仲裁；冲突按优先级裁决；组织者本地增量导入只代表所提供快照；超大输入按预算省略低名次记录并在 `output_budget`/`limitations` 说明；`inspect` 只显示扫描摘要与截断预览。
