# experiment-anomalies — 实验结果解读与异常排查

- 赛题：玻尔 12 月赛 · challenge-8354c69a《A Skill for Interpreting Experimental Results and Investigating Anomalies（实验结果解读与异常排查）》
- Skill 目录：`skills/experiment-anomalies/`（安装到 Harbor 的 `/skills/weekly-skill`）
- 一句话设计：离线、纯 Python 标准库、确定性的“先读表与单位 → 伪迹优先排除 → 稳健趋势/拐点/残差双通道异常检测 → 按 (来源, 指标) 范围做批次/通道/样本/组别/时间点聚类归因与证据强度排序 → 输出五段内容 + 实验方案/依据与风险/确认项”的解读引擎，所有结论可回到 `文件#行` 并由 `verify` 重读原始文件核对。

## 好任务

- 题目来自真实科研工作流的高频痛点：拿到仪器导出的弯曲曲线、多工作表工作簿或计算实验输出后，需要说明“趋势是什么、哪里有异常、可能原因是什么、下一步怎么复核、下一轮实验怎么改”。
- 题目明确要求：不编造湿实验测量/原因/重复数；保留来源单位、方法与阈值歧义；五段内容（结果趋势、异常点、可能原因、复核步骤、后续实验建议）之外还要实验方案、依据与风险、确认项，并保留 `case_id`、来源引用、不确定性与诚实状态。
- 本 Skill 把上述要求落成可执行的字段级契约：`output_contract` 回显、`status/status_reasons`、`uncertainties/limitations`、`confirmation_items`、`change_log` 都在 `result.json` 中有固定位置；`verify` 对 20+ 项结构与证据行做机器检查。

## 好作品

- **产物**：`SKILL.md`（触发条件、工作流程、CLI、参数、五段映射、限制、English keywords）、`references/rules.md`（读表/单位/统计/归因/证据强度定义）、`references/cause_rules.md`（R01–R12 规则、复核步骤与下一轮实验模板、状态逻辑）、`references/output_contract.md`（Harbor 契约与 result.json/baseline/demo 字段）、`scripts/{tables,engine,anomaly_audit}.py`、`assets/`（全部标注“虚构”的合成样例）、`agents/openai.yaml`。
- **工程特性**：仅标准库；无网络、无随机数、无时间戳写入结果；重复运行字节一致；CSV/TSV/分号/竖线、XLSX（zip+XML）、多种 JSON 布局都能读；9 个量纲 75 个单位别名 + 单元格单位覆盖；缺失不插补、哨兵值（-999 等）与饱和段先排除再归因。
- **防呆设计**：饱和点连续 ≥3 且钉在极值/量程边界才判饱和；拐点用“两段稳健直线外推差 + Bonferroni 校正”（纯单调趋势不会“逢趋势必报拐点”）；无对照时诚实标 `partial` 并只做同侪比较；孤立异常不编机理，直接建议盲法复测。
- **验证**：`scripts/anomaly_audit.py verify` 检查字段、状态、计数自洽、异常 id/归因、原因排序与引用、复核步骤可执行性，并回到原始文件重读每个异常行的原始值比对。

## 好效果

以下数字全部来自**虚构合成样例**（`demo` 自测，自造样例，不代表官方评分，也不代表任何真实实验或正式案例答案）：

- 数据：9 条虚构弯曲曲线（3 样本 × 3 通道 × 20 点，共 180 行，单位 ue）+ 5 组重复读数（22 行，mV）；人工注入 7 个异常（5 个尖峰 + 1 个重复离群 + 1 个组偏移）、3 个饱和点（连续 900.0）、1 个缺测 + 1 个哨兵值 -999。
- 本方法：TP=7、FP=0、FN=0 → Precision=1.0、Recall=1.0、F1=1.0；异常归因 7/7（1.0，标签命中 batch_cluster / channel_cluster / group_cluster）；饱和点 3/3 标记且未混入异常；质量标记 5 项；原因候选 9 条（R01、R09、R05_GROUP_LEVEL、R03、R04、R05_SAMPLE、R10、R11、R02），top=R01_SATURATION_OR_CLIPPING；复核步骤 10 条全部可执行（含文件、行号、字段、通过标准、失败处置）；`status=partial`（因存在重复数不足的组 T4 与哨兵值，如实标注）；`verify` ok=true，25 项检查 0 失败，回读 7 条异常行原始值全部一致。
- 朴素基线（全局均值±2SD，无分组、无去趋势、无伪迹处理）：TP=0、FP=3、FN=7 → F1=0.0；3 个误报全部是饱和点（把 900.0 当异常）；无归因、无原因候选、无复核步骤。
- 素材样例（`assets/sample_case.json`，虚构，64 行 / 6 条序列）：趋势 6/6 正确识别（MK 显著递增）；C1 阶梯 +25 kN 被检出（拐点检验 p≈0.0，显著，`jump≈+24.8`），纯线性 C2 未被误报（p=1.0）；S1/CH2 尖峰（第 16 行）判为孤立异常 `AN-001`；连续 3 点 800.0 判为饱和、缺测与 -999 记 gap；原因候选 R01、R09、R12、R02、R08；`verify` ok=true（25 项 0 失败）；`output_contract` 的别名（`possible_causes`、`follow_up_experiments`）正确镜像到顶层，`missing_fields=[]`。

## 运行方式

```bash
S=/skills/weekly-skill
python3 -B $S/scripts/anomaly_audit.py demo /tmp/ea_demo              # 一键自测（虚构数据）
python3 -B $S/scripts/anomaly_audit.py run /input/case.json /app/output
python3 -B $S/scripts/anomaly_audit.py verify /app/output/result.json /input/case.json
```

## 文件清单

- `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`
- `references/rules.md`、`references/cause_rules.md`、`references/output_contract.md`
- `scripts/tables.py`、`scripts/engine.py`、`scripts/anomaly_audit.py`
- `assets/README.md`、`assets/sample_case.json`、`assets/sample_readings.csv`、`assets/sample_curves.json`（全部虚构）

## 诚实声明与已知限制

- 自造样例，不代表官方评分；所有示例数据均为虚构合成，不对应任何真实实验或赛题标准答案。
- 只排序假设，不断言因果；原因候选必须经日志/复测/领域专家确认。
- 只解析表格与数值序列；PDF、图片、Word 正文、MATLAB `.m` 源码不解析；XLSX 日期保持序列号。
- 拐点只定位到采样点，极平滑序列上可能仍出现可疑跳跃（建议看 `change_point.z` 与日志复核）。
- 阈值（modified z 3.5、MK alpha 0.05、拐点 alpha 0.01、min_replicates 3 等）为通用经验值，未针对具体测量体系校准，可由 `case.json` 的 `options` 覆盖。
- 无对照、重复不足、哨兵/未知单位存在时结果诚实标 `partial`，不会伪装成确定结论。
