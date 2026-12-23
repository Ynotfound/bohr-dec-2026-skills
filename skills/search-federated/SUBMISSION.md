# search-federated 提交说明

## 好任务

本题（challenge-5c918ff0，多数据库联合检索）要求把多个学术数据库的导出结果（字段命名、嵌套结构和格式各不相同）合并成一份可信、可解释的检索结果：跨库识别同一篇文献、保留每个字段的来源、显式记录冲突、统计各来源覆盖与缺口、按可配置规则排序筛选，并严格满足输出契约。平台会用 3 个隐藏固定案例在 `/input/case.json` 上运行本 Skill，读取 `/app/output/result.json`。

## 好作品

纯标准库、离线、确定性的流水线：

- `scripts/fs_core.py`：模式无关的来源发现（递归遍历 case 结构 + 扫描同目录附件 JSON/JSONL/CSV/TSV，跳过 ground-truth 类键）→ 别名字段规范化（DOI/PMID/PMCID/arXiv/年份/作者/期刊等，区分 missing 与 unknown/invalid，修复 mojibake 并保留原始快照）→ 精确标识符 + 标题/作者/年份/期刊模糊打分（auto_merge 0.86、review 0.62，DOI 冲突直接判 distinct）→ 并查集聚类 → 按来源优先级合并，逐字段 provenance、冲突日志、撤稿 safety_any_true → 相关性/多源一致性/完整度排序与 include/exclude 决策 → 来源状态（ok/partial/failed/empty）、缺口、不确定性、状态说明 → 输出契约适配器（未知字段标记 not_directly_mapped，不编造）。
- `scripts/fs_verify.py`：verify 双模式——全量重算比对（摘要计数、记录指纹、排名与归属）与内部一致性（对账等式、provenance 归属、排名连续、契约字段）。
- `scripts/fedsearch.py`：`inspect` / `run` / `verify` / `compare` / `demo` 子命令；case 不可读时仍写出 `status=failed` 的 result.json。
- `references/rules.md`、`references/contract.md`：规则与契约文档；`assets/demo_case.json`、`assets/config.json`：合成演示与配置。

## 好效果

以下数字全部来自本仓库自测（自造样例，不代表官方评分）。

- 自测：`python -B -m unittest discover -s tests -p test_search_federated_skill.py -v` → 21 个用例全部通过（规范化、模糊/精确去重、仲裁区间、优先级合并与冲突、撤稿、mojibake、失败/空/缺失来源、排序与配置开关、契约映射、verify 全量/内部/篡改检测、坏输入 failed、附件 CSV/JSON 扫描、确定性、demo 端到端）。
- 合成 demo（4 个来源：crossref/openalex/pubmed 正常，scopus 429 失败）：原始 17 条 → 解析 16 条、跳过 1 条 → 合并 10 条、去重移除 6 条；记录 12 处字段冲突并全部带 provenance；1 对边界重复（得分 0.7406）保留在 arbitration_queue 不强行合并；1 条撤稿（跨源冲突按 safety_any_true）被排除且保留在 records；1 条模糊合并且打标；5 条单源记录单独提示；缺口 4 项、不确定性 8 项；verify 全量重算 ok。
- 对照（同一 demo，`compare` 子命令）：朴素拼接得到 16 行，仅按 DOI/标题精确去重后为 10 条，但无字段来源、无冲突日志、无覆盖缺口、无失败来源提示；本 Skill 10 条合并记录 10/10 有字段级 provenance、12 处冲突有裁决记录、1 个失败来源被显式报告、4 项缺口全部列出。
- 演示命令：`python3 -B /skills/weekly-skill/scripts/fedsearch.py demo /app/work/demo`（输出 result.json、compare.json、verify.json）。

已知限制：离线只处理输入中已有的记录，不联网补检；相关性为词项重叠启发式；边界重复只提示不自动合并；字段冲突按来源优先级裁决，不代表语义正确。
