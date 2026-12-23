# experiment-anomalies — 实验结果解读与异常排查

- 赛题：玻尔 12 月赛 · challenge-8354c69a《A Skill for Interpreting Experimental Results and Investigating Anomalies（实验结果解读与异常排查）》
- Skill 目录：`skills/experiment-anomalies/`（安装到 Harbor 的 `/skills/weekly-skill`）
- 一句话设计：离线、纯 Python 标准库、确定性的“多格式材料读取 → 伪迹优先排除 → 稳健趋势/拐点/残差双通道异常检测 → 按 (来源, 指标) 范围做批次/通道/样本/组别/时间点聚类归因与证据强度排序 → 输出五段内容 + 实验方案/依据与风险/确认项”的解读引擎；所有结论可回到原始文件与行，并可由 `check` 重读核对。

## 上一版问题诊断与关键改动

- 诊断：上一版只覆盖窄 schema 的表格/JSON 样例，且说明要求 harness 先准备 `/app/work/case.json`；评测把原始材料直接放在输入目录、`output_contract` 字段与示例不同，导致材料读不出（`n_tables=0`、`insufficient_data`）、契约字段未回显、输出缺少针对性的五段解释。
- 改动一（入口）：`SKILL.md` 改为短而可执行的流程，默认零参数命令 `python3 -B /skills/weekly-skill/scripts/analyze.py` 自动读取 `/input/case.json` 并写出 `/app/output/result.json`（同时生成 `report.md` 与 `materials_inventory`），另提供 `auto`/`check` 子命令。
- 改动二（材料适配）：新增 `scripts/sources.py`，统一发现与读取 CSV/TSV/分号/竖线、带前言的多表 XLSX、Markdown/空白文本表格、多种嵌套 JSON（含 traces/矩阵布局）、MATLAB `.m` 与 MAT v5、PDF 文字层、DOCX、IPYNB 以及 ZIP 内材料；`case.json` 内联数据也会回退抽取；无法解析的图片/旧格式给出转换提示并如实降级。
- 改动三（契约与诚实性）：`output_contract` 支持常见别名与未知字段回显（未知字段走通用回退并记录映射），`status`/`status_reasons`、不确定性、证据定位、材料清单与 `change_log` 固定写入；缺文件或坏 JSON 也退出 0 并写诚实骨架结果，不静默退出。
- 改动四（稳健与性能）：自适应降低超大表的拐点/斜率/Mann–Kendall 计算点数；角色识别优先精确列名，补充方法/模型/位置等同义词；`agent_notes.json` 可合并人工结论并校验来源引用；`check`/`verify` 回读原始文件时复用多格式读取器。
- 改动五（测试）：在仓库 `tests/test_experiment_anomalies_skill.py` 追加材料读取与自动入口测试，原有 17 项测试保持通过，总计 29 项。

## 好任务

- 题目来自真实科研工作流的高频痛点：拿到仪器导出的读数表、多工作表工作簿、计算实验 traces 或带文字记录的材料后，需要说明“趋势是什么、哪里有异常、可能原因是什么、下一步怎么复核、下一轮实验怎么改”。
- 题目明确要求：不编造测量/原因/重复数；保留来源单位、方法与阈值歧义；五段内容（结果趋势、异常点、可能原因、复核步骤、后续实验建议）之外还要实验方案、依据与风险、确认项，并保留 `case_id`、来源引用、不确定性与诚实状态；评测在固定原始案例上运行官方 harness，安装路径 `/skills/weekly-skill`，输入 `/input/case.json`，输出 `/app/output/result.json`。
- 本 Skill 把上述要求落成字段级契约：`output_contract` 回显（别名/未知字段可追踪）、`status/status_reasons`、`uncertainties/limitations`、`confirmation_items`、`change_log` 都有固定位置；`check` 对结构、五段、契约、计数与证据行做机器检查。

## 好作品

- **产物**：`SKILL.md`（YAML frontmatter 的 `name/description`、30 秒流程、零参命令、参数、五段映射、`agent_notes.json` 规范、运行环境工具提示、限制与 English keywords）；`references/rules.md`（读表/单位/统计/归因/证据强度/适配层）；`references/cause_rules.md`（R01–R12 规则、复核步骤与下一轮实验模板、状态逻辑）；`references/output_contract.md`（CLI、契约容错、`check` 检查项、demo/baseline、补充说明 schema）；`scripts/analyze.py`、`scripts/sources.py`、`scripts/tables.py`、`scripts/engine.py`、`scripts/anomaly_audit.py`；`assets/`（全部标注“虚构”的合成样例）；`agents/openai.yaml`（默认提示指向零参流程与 `check`）。
- **工程特性**：仅标准库；无网络、无随机数、无时间戳写入结果；重复运行字节一致；纯 `python3 -B` 可从任意 cwd 运行；CSV/TSV/分号/竖线、XLSX（zip+XML、多表、前言打分）、Markdown/空白文本表、嵌套 JSON、MAT v5 等都能读；9 个量纲 75 个单位别名 + 单元格单位覆盖；缺失不插补、哨兵值（-999 等）与饱和段先排除再归因。
- **防呆设计**：饱和点连续 ≥3 且钉在极值/量程边界才判饱和；拐点用“两段稳健直线外推差 + Bonferroni 校正”；无对照/重复不足时诚实标 `partial` 并只做同侪比较；孤立异常不编机理，直接建议盲法复测；`agent_notes.json` 的 claim 必须带来源定位，未知来源会被降级。
- **验证**：`scripts/analyze.py check` 与 `scripts/anomaly_audit.py verify` 检查字段、状态、计数自洽、异常 id/归因、原因排序与引用、复核步骤可执行性、五段非空与契约回显，并回到原始文件重读每个异常行的原始值比对。

## 好效果

以下数字全部来自**虚构合成样例与自造测试**（自造样例，不代表官方评分，也不代表任何真实实验或正式案例答案）：

- 自动测试（仓库根目录命令 `python -B -X utf8 -m unittest discover -s tests -p "test_experiment_anomalies_skill.py" -v`）：`Ran 29 tests in 36.821s`、`OK`（29 通过，0 失败/错误）；覆盖原有 17 项契约/统计/卫生测试 + 新增 12 项多格式材料读取与自动入口测试。
- 虚构样例 A（`fict-A-traces-2026`：嵌套 traces JSON + CSV，契约含别名与未知字段 `effort_note`，从无关 cwd 调用 `analyze.py auto`）：退出码 0，`status=partial`，`result.json` 151,203 字节（sha256 前缀 `7ad7cc887717`）；3 张表 / 17 行 / 30 条序列 / 异常 1 条 / 原因候选 3 条 / 复核步骤 4 条；五段（结果趋势、异常点、可能原因、复核步骤、后续实验建议）全部非空；`missing_fields=[]`，`fields_present` 13 项（含未知字段回退）；`check` 退出码 0，`ok=true`，33 项检查 0 失败、0 错误。
- 虚构样例 B（`fict-B-plate-2026`：带前言与两张工作表的 XLSX + Markdown 记录，无显式契约）：退出码 0，`status=complete`，`result.json` 66,071 字节（sha256 前缀 `52a0838b1a97`）；2 张表 / 13 行 / 1 条序列 / 异常 3 条 / 原因候选 3 条 / 复核步骤 4 条；五段全部非空；`check` 退出码 0，`ok=true`，32 项检查 0 失败、0 错误。
- 虚构缺输入样例 C（空目录、无 `case.json`）：仍退出 0 并写出 23,793 字节骨架 `result.json`（sha256 前缀 `108e5f3d84fb`），`status=insufficient_data`、0 张表，五段仍齐备；`check` 退出码 1 且仅报 `case_json_readable`，如实反映输入缺失而非伪装成功。
- 两个不同样例的输出字节数、`case_id`、`status`、异常/原因/复核数量与 sha256 均不同，说明结果随输入变化而非模板复读；样例 A 与 B 分别覆盖“嵌套 JSON 曲线 + 别名契约”和“XLSX 多表 + 文本记录”两类形态。

## 运行方式

```bash
S=/skills/weekly-skill
python3 -B $S/scripts/analyze.py                                   # 默认 /input/case.json -> /app/output/result.json
python3 -B $S/scripts/analyze.py auto --case /input/case.json --outdir /app/output --workdir /app/work
python3 -B $S/scripts/analyze.py check /app/output/result.json /input/case.json
python3 -B $S/scripts/anomaly_audit.py demo /tmp/ea_demo            # 虚构合成 demo 自测
```

## 文件清单

- `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`
- `references/rules.md`、`references/cause_rules.md`、`references/output_contract.md`
- `scripts/analyze.py`、`scripts/sources.py`、`scripts/tables.py`、`scripts/engine.py`、`scripts/anomaly_audit.py`
- `assets/README.md`、`assets/sample_case.json`、`assets/sample_readings.csv`、`assets/sample_curves.json`、`assets/sample_traces.json`、`assets/sample_mixed_case.json`（全部为虚构合成样例）
- 测试：仓库根目录 `tests/test_experiment_anomalies_skill.py`（不随 Skill 安装）

## 诚实声明与已知限制

- 自造样例，不代表官方评分；所有示例数据均为虚构合成，不对应任何真实实验或赛题标准答案。
- 只排序假设，不断言因果；原因候选必须经日志/复测/领域专家确认。
- 图片曲线、扫描谱图与 PDF 矢量曲线数值不解析，需先用运行环境工具转成表格放入 `/app/work/extracted/` 后重跑；MATLAB `.m`/`.mat`、PDF 文字层、DOCX、IPYNB 仅做基础提取；XLSX 日期保持序列号。
- 拐点只定位到采样点，极平滑序列上可能仍出现可疑跳跃（建议看 `change_point.z` 与日志复核）。
- 阈值（modified z 3.5、MK alpha 0.05、拐点 alpha 0.01、min_replicates 3 等）为通用经验值，未针对具体测量体系校准，可由 `case.json` 的 `options` 覆盖；超大表的拐点/斜率/MK 会自适应抽样或跳过并在限制中说明。
- 无对照、重复不足、哨兵/未知单位存在时结果诚实标 `partial`，不会伪装成确定结论。
