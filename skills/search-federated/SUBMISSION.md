# search-federated 提交说明

## 好任务
本题（challenge-5c918ff0，多数据库联合检索）要求把多库离线导出合并为可信、可解释结果：跨库去重、逐字段溯源、记录冲突、统计覆盖与缺口、按可配置规则排序筛选并满足输出契约。平台读取 `/input/case.json` 并取 `/app/output/result.json`。

## 好作品
纯标准库、离线、确定性（`method.version=1.1.0`）；保留 v3 的评测输入/输出体积控制，并针对真实多库响应、字段归一、去重合并与可靠体验做了 v1.1 增强：
- `scripts/fs_core.py`：容错结构发现（`sources`/包装文档/嵌套 `response`：Crossref `message.items`、EuropePMC `resultList.result`、PubMed ESummary 以 UID 为键的 `result`、OpenAlex `results`、出版商 `items`、`{request,response}` 块、列表/字典/叶子记录；引用追踪候选 `reference_chasing`）；字段归一到 16 规范字段（JATS/HTML 标记清理、HTML 实体反转义、mojibake 修复、OpenAlex `abstract_inverted_index` 重建、`uid`→PMID、EuropePMC `PMCxxxx`→PMCID、`authorString`/`authors[].name` 作者解析），区分 `missing`/`unknown`/`invalid`；去重加入 PMCID 精确合并与 `merge.links`（`doi_exact`/`pmid_exact`/`pmcid_exact` 等）、DOI 冲突判 `distinct`、模糊 0.62/0.20/0.13/0.05 与 0.86/0.62 阈值及门控、仲裁队列；合并按 `source_priority` 逐字段 provenance、冲突保留候选、撤稿 any-true；排序按 title(3)/keywords(2)/abstract(1) 相关性与 agreement/completeness；顶层 `reference_graph` 保留输入提供的引用/被引边并解析到合并 ID（`reference_graph_linked`）；`sources[]` 增加 `input_paths`/`meta`（query/request/reported_total/import）/`fields_seen`/`fields_missing_core`；`coverage` 增加字段填充（present/missing/unknown/invalid）、期望/缺失库、单源分布、`import_scope`（组织者本地增量导入）；分页/覆盖截断与失败状态记入 gaps（`source_response_truncated`、`source_failed` 等）与 uncertainty（`partial_source_coverage`、`organizer_local_import_scope`、`reference_graph_retained`、`markup_cleaned` 等）；`queries` 保留 filters/page/iteration 等来源；`method` 记录完整策略、`trace_chain` 与文档列表。
- 确定性输出压缩与预算：字段限长（abstract 600 / title 300 / url 300 等）、provenance 精简为 source/raw_id/raw_field、field_states 只保留非 ok 分组、conflicts 保留必要字段、嵌套 reference/citation 列表不当作独立检索记录；紧凑 JSON 序列化（顶层键分行，记录/候选一行一条）；默认 `output_budget` 120000 字节，超限按 `trim_long_text` → `slim_details` → `drop_tail_records`（必要时 `minimal_sections`）裁剪，步骤、省略记录数与 id 样本写入 `output_budget`、`limitations`、`uncertainty`，`summary.total_merged` 与保留数+省略数对账，verify 仍可重算通过。
- `scripts/fedsearch.py`：`inspect`/`run`/`verify`/`compare`/`demo`；省略路径时自动使用 `/input/case.json` 与 `/app/output/result.json`；stdout 均 ≤2KB 只含摘要；错误信息 ≤200 字符；坏输入仍写 failed 结果。
- `SKILL.md`：唯一主命令、节省评测预算指引与 v1.1 处理流程/输出说明。
- 文档：`references/databases.md`（来源清单与响应结构、分页/限流/认证/增量导入处理、新增来源方法）、`references/field-mapping.md`（16 字段别名表、状态语义、归一/去重/合并/排序规则）、`references/rules.md`、`references/contract.md`（v1.1 契约增量）；`assets/config.json`（含 `output_budget`、扫描上限 24 文件/500KB）与虚构样例 `assets/demo_case.json`。

## 好效果
以下为仓库自测（自造样例，不代表官方评分；demo 为虚构数据）。
- 单元测试：`python -B -m unittest discover -s tests -p test_search_federated_skill.py -v` → 30/30 通过（原有 25 项 + 新增 5 项：包装来源与引用图/导入范围、PubMed ESummary 与标记清理、OpenAlex 倒排摘要与 PMCID 精确合并、来源元数据与分页/增量导入、字段见闻与链接溯源）；含输出预算压缩与 verify 对账、小预算诚实裁剪、嵌套 reference 列表不展开、紧凑序列化与 stdout 上限。
- 合成 demo（4 来源：3 正常 + scopus 429 失败）：原始 10 → 解析 9、跳过 1 → 合并 5、去重移除 4；冲突 3；边界重复 1 对（0.7406）留 arbitration_queue；撤稿 1 条排除保留；模糊合并 1 条；单源 2 条；失败来源 1 个；缺口 6、不确定性 7；verify 重算 ok（33 项检查、0 错误）。
- 体积实测：demo `result.json` 19,278 字节（预算 120,000 字节，未触发裁剪）；stdout：run 606 字节、demo 1,163 字节、verify 274 字节、inspect 1,801 字节、compare 564 字节；两次运行输出逐字节一致（同 sha256）。
- 复杂合成样例（9 个包装来源文档：Crossref 12 条含 JATS 摘要/引用、EuropePMC 8 条、PubMed 6 条、OpenAlex 5 条含倒排摘要、出版商 1 条 + 显式 reference_graph、reference_chasing 1 条、Semantic Scholar 1 条、IEEE 1 条、Scopus 429 失败；顶层 import_state）：35 条原始 → 35 解析 → 28 合并（去重 7），9 来源 8 正常/1 失败；2 条引用边全部解析到合并 ID；`result.json` 82,521 字节 ≤120,000（未裁剪），run stdout 631 字节，verify ok；分页截断（crossref 40/12、semanticscholar 10/1）与失败来源均记入 gaps/uncertainty，覆盖范围标为 `organizer_local_incremental`。
- compare：朴素拼接 9 行，精确去重后 5 条但无来源/冲突/缺口；本 Skill 5 条均含 provenance、3 处冲突有裁决、6 项缺口。演示：`python3 -B /skills/weekly-skill/scripts/fedsearch.py demo /app/work/demo`。

限制：仅处理输入记录，不联网补检；不声称实时检索、全库覆盖或引文核验；相关性为词项重叠启发式；结构发现与字段映射为确定性启发式（未识别字段如实标记）；边界重复只提示仲裁；冲突按优先级裁决；组织者本地增量导入只代表所提供快照；超大输入按预算省略低名次记录并在 `output_budget`/`limitations` 说明；`inspect` 只显示扫描摘要与截断预览。
