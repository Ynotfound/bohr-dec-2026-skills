# search-federated 提交说明

## 好任务
本题（challenge-5c918ff0，多数据库联合检索）要求把多库离线导出合并为可信、可解释结果：跨库去重、逐字段溯源、记录冲突、统计覆盖与缺口、按可配置规则排序筛选并满足输出契约。平台读取 `/input/case.json` 并取 `/app/output/result.json`。

## 好作品
纯标准库、离线、确定性；本次将 `verify` 合并进核心库并删除冗余脚本与冗长文档以适配评测入口：
- `scripts/fs_core.py`：来源发现与附件扫描 → 字段归一（修复 mojibake）→ 精确+模糊去重（auto 0.86 / review 0.62，DOI 冲突判 distinct）→ 并查集 → 来源优先级合并（provenance、冲突、撤稿）→ 排序与决策 → 状态/缺口/不确定性 → 契约适配 → verify 全量/内部检查。
- `scripts/fedsearch.py`：`inspect`/`run`/`verify`/`compare`/`demo`，支持 `--config`、`--no-scan`、`--skip-recompute`；坏输入仍写 failed 结果。
- `references/rules.md`、`references/contract.md`、`assets/config.json` 与虚构样例 `assets/demo_case.json`。

## 好效果
以下为仓库自测（自造样例，不代表官方评分；demo 为虚构数据）。
- 单元测试：`python -B -m unittest discover -s tests -p test_search_federated_skill.py -v` → 21/21 通过，覆盖归一、去重/仲裁、合并/冲突/撤稿、排序/配置、契约、verify 篡改检测、坏输入、附件扫描、确定性与 demo。
- 合成 demo（4 来源：3 正常 + scopus 429 失败）：原始 10 → 解析 9、跳过 1 → 合并 5、去重移除 4；冲突 3；边界重复 1 对（0.7406）留 arbitration_queue；撤稿 1 条排除保留；模糊合并 1 条；单源 2 条；失败来源 1 个；缺口 6、不确定性 7；verify 重算 ok。
- compare：朴素拼接 9 行，精确去重后 5 条但无来源/冲突/缺口；本 Skill 5 条均含 provenance、3 处冲突有裁决、6 项缺口。演示：`python3 -B /skills/weekly-skill/scripts/fedsearch.py demo /app/work/demo`。

限制：仅处理输入记录，不联网补检；相关性为词项重叠启发式；边界重复只提示仲裁；冲突按优先级裁决。
