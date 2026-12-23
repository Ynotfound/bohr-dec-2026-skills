# search-federated 提交说明

## 好任务
本题（challenge-5c918ff0，多数据库联合检索）要求把多库离线导出合并为可信、可解释结果：跨库去重、逐字段溯源、记录冲突、统计覆盖与缺口、按可配置规则排序筛选并满足输出契约。平台读取 `/input/case.json` 并取 `/app/output/result.json`。

## 好作品
纯标准库、离线、确定性；本版重点是控制评测输入/输出体积，避免 judge 输入超限：
- `scripts/fs_core.py`：来源发现与附件扫描 → 字段归一（修复 mojibake）→ 精确+模糊去重（auto 0.86 / review 0.62，DOI 冲突判 distinct）→ 并查集 → 来源优先级合并（provenance、冲突、撤稿）→ 排序与决策 → 状态/缺口/不确定性 → 契约适配 → verify 全量/内部检查。新增确定性输出压缩与体积预算：字段限长（abstract 600 / title 300 / url 300 等）、provenance 精简为 source/raw_id/raw_field、field_states 只保留非 ok 分组、conflicts 省略与字段值重复的 chosen、嵌套 reference/citation 列表不再当作独立检索记录；紧凑 JSON 序列化（顶层键分行，记录/候选一行一条）；默认 `output_budget` 120000 字节，超限按 `trim_long_text` → `slim_details` → `drop_tail_records` 裁剪，并把步骤、省略记录数与 id 样本写入 `output_budget`、`limitations`、`uncertainty`，`summary.total_merged` 与保留数+省略数对账，verify 仍可重算通过。
- `scripts/fedsearch.py`：`inspect`/`run`/`verify`/`compare`/`demo`；省略路径时自动使用 `/input/case.json` 与 `/app/output/result.json`；stdout 均 <=2KB 只含摘要；错误信息 <=200 字符；坏输入仍写 failed 结果。
- `SKILL.md`：唯一主命令与节省评测预算指引（不整读输入/结果大文件、不重复运行、最终只汇报摘要）。
- `references/rules.md`、`references/contract.md`、`assets/config.json`（含 `output_budget`、扫描上限 24 文件/500KB）与虚构样例 `assets/demo_case.json`。

## 好效果
以下为仓库自测（自造样例，不代表官方评分；demo 为虚构数据）。
- 单元测试：`python -B -m unittest discover -s tests -p test_search_federated_skill.py -v` → 25/25 通过；含输出预算压缩与 verify 对账、小预算诚实裁剪、嵌套 reference 列表不展开、紧凑序列化与 stdout 上限 4 项。
- 合成 demo（4 来源：3 正常 + scopus 429 失败）：原始 10 → 解析 9、跳过 1 → 合并 5、去重移除 4；冲突 3；边界重复 1 对（0.7406）留 arbitration_queue；撤稿 1 条排除保留；模糊合并 1 条；单源 2 条；失败来源 1 个；缺口 6、不确定性 7；verify 重算 ok。
- 体积实测：demo result.json 30,188 → 16,385 字节（-45.7%），未触发预算裁剪；stdout：run 630 字节、verify 274 字节、inspect 1,801 字节；两次运行输出逐字节一致。
- 压力样例（自造 40 条两来源、每条含长摘要）：117,311 字节 <= 120,000 预算，保留 34/40 条并记录 omitted_records=6 与裁剪步骤，verify 仍通过。
- compare：朴素拼接 9 行，精确去重后 5 条但无来源/冲突/缺口；本 Skill 5 条均含 provenance、3 处冲突有裁决、6 项缺口。演示：`python3 -B /skills/weekly-skill/scripts/fedsearch.py demo /app/work/demo`。

限制：仅处理输入记录，不联网补检；相关性为词项重叠启发式；边界重复只提示仲裁；冲突按优先级裁决；超大输入按预算省略低名次记录并在 `output_budget`/`limitations` 说明；`inspect` 只显示扫描摘要与截断预览。
