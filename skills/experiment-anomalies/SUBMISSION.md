# experiment-anomalies — 实验结果解读与异常排查

- 赛题：玻尔 12 月赛 · challenge-8354c69a《A Skill for Interpreting Experimental Results and Investigating Anomalies（实验结果解读与异常排查）》
- Skill 目录：`skills/experiment-anomalies/`（安装到 Harbor 的 `/skills/weekly-skill`）
- 一句话设计：离线、纯 Python 标准库、确定性的“多格式材料读取（上限 800 文件发现、堆叠工作表拆分、嵌套设计 JSON 长表化）→ 伪迹优先排除 → 稳健趋势/拐点/残差双通道异常检测 → 注释表识别与字段链接 + 共享区组/配对区组因子-设计对比 → 按 (来源, 指标) 范围做批次/通道/样本/组别/时间点聚类归因与证据强度排序 → 输出五段内容 + 实验方案/依据与风险/确认项”的解读引擎；任意形态 `output_contract` 都能回显，所有结论可回到原始文件与行，并可由 `check` 重读核对。

## 上一版问题诊断与关键改动（v3）

- 诊断（v2 尝试 179491 得 0 分，评测未找到完整、真正由输入推导的解）：材料发现上限 180 会截断 197 条原始曲线；每样本一行/单值表被逐组刷屏 `replicate_shortfall`（788 组、797 条标记、`result.json` 约 1.86 MB）；元数据/注释表未识别，宽表各列缺少分组因子；`%` 一律按应变 ×1e4 污染普通百分比列；堆叠工作表与嵌套 estimator/split JSON 被压扁；契约回显只覆盖窄 schema；因子/设计比较（`factors.py`）未接入主流程；窄控制台编码可能破坏中文 stdout 摘要。
- 改动一（入口，harness-first）：`SKILL.md` 前 60 行改为固定流程：看 `/input/case.json` 与 `/input/task.md` → 运行唯一零参数命令 `python3 -B /skills/weekly-skill/scripts/analyze.py` → 从 stdout 摘要确认 `ok=true`、`contract_missing=[]` 与 `/app/output/result.json` 写出 → 可选 `check`；stdout 摘要在重定向时直接写 UTF-8 字节、交互控制台回退 ASCII 转义，避免编码崩溃。
- 改动二（材料与解析容错）：文件发现上限提高到 800；XLSX 同表堆叠块自动拆为 `sheet#2/#3`；嵌套设计 JSON（estimator/split/metric）自动展开为长表并解包单层容器；`%` 按列语义区分普通百分比（factor 1.0）与应变百分比（×1e4）；单值表只记 1 条 scope 级 `single_value_per_sample` 标记；`case.json` 内联数据在无外部指标表或含 records/measurements/... 键时也会抽取。
- 改动三（因子/设计对比与注释表接入主流程）：`scripts/factors.py` 接入 `engine.interpret` 与 `analyze.py`：识别注释表（宽表伴随表/元数据表）并按 `dim-id`/`numeric-suffix`/`row-order` 等链接字段（推断链接带 caveat）；对共享区组/配对区组做 5 种设计的因子比较，输出 `factor_analysis`（`comparisons/comparisons_notable/verdict_counts/outlier_blocks`，别名 `factor_comparison`）与 `annotation_links`（别名 `annotation`）；新增 `factor_comparison`/`metadata_link` 证据、五段叙述中的因子摘要与「区组特异离群」段、`report.md` 第 15 节；零 MAD 差值序列的离群阈值改为 `max(tol, 0.10*|其余差值中位数|, 0.05*差值极差)`，避免误报。
- 改动四（契约回填）：`output_contract` 支持 JSON Schema（`properties`+`required`）、字段名列表、`{name, required}` 列表、自由文本四种写法；补充中英文别名（`实验方案→experiment_plan`、`因子对比/对比分析→factor_analysis`、`元数据→annotation_links`、`主结果→five_sections` 等）；未知字段回退为含 `summary/five_sections/evidence_ids/factor_highlights/result_trends/result_anomalies/cause_candidates/annotation_linked_series` 的摘要对象；`missing_fields` 恒为空，始终保留 `case_id`。
- 改动五（测试与文档）：仓库 `tests/test_experiment_anomalies_skill.py` 新增 7 项 v3 回归测试（因子水平差、嵌套 JSON 区组离群、注释表链接 + JSON Schema 契约、契约形态与百分比单位、堆叠 XLSX 拆表 + 单值标记抑制、190 文件发现、零参数流程 + UTF-8 摘要），原有 29 项保持通过，共 36 项；同步更新 `SKILL.md`、`references/rules.md`、`references/output_contract.md`、`references/cause_rules.md`、`agents/openai.yaml`。

## 好任务

- 题目来自真实科研工作流的高频痛点：拿到仪器导出的读数表、多工作表工作簿、计算实验 traces 或带文字记录的材料后，需要说明“趋势是什么、哪里有异常、不同方法/分片/批次之间是否存在真实差异、可能原因是什么、下一步怎么复核、下一轮实验怎么改”。
- 题目明确要求：不编造测量/原因/重复数；保留来源单位、方法与阈值歧义；五段内容（结果趋势、异常点、可能原因、复核步骤、后续实验建议）之外还要实验方案、依据与风险、确认项，并保留 `case_id`、来源引用、不确定性与诚实状态；评测在固定原始案例上运行官方 harness，安装路径 `/skills/weekly-skill`，输入 `/input/case.json`，输出 `/app/output/result.json`。
- 本 Skill 把上述要求落成字段级契约：`output_contract` 任意形态回填（四种写法 + 中英文别名 + 未知字段可追踪）、`status/status_reasons`、`uncertainties/limitations`、`confirmation_items`、`change_log` 都有固定位置；`check` 对结构、五段、契约、计数与证据行做机器检查。

## 好作品

- **产物**：`SKILL.md`（YAML frontmatter 的 `name/description`、harness-first 流程、零参命令、成功确认、五段映射、`agent_notes.json` 规范、运行环境工具提示、限制与 English keywords）；`references/rules.md`（读表/单位/统计/归因/证据强度/适配层 + 第 10 节因子-设计对比与注释表）；`references/cause_rules.md`（R01–R12 规则、复核步骤与下一轮实验模板、状态逻辑 + 第 7 节因子驱动复核）；`references/output_contract.md`（CLI、契约容错、`check` 检查项、demo/baseline、补充说明 schema + 第 8 节 v3 字段）；`scripts/analyze.py`、`scripts/sources.py`、`scripts/tables.py`、`scripts/engine.py`、`scripts/factors.py`、`scripts/anomaly_audit.py`；`assets/`（全部标注“虚构”的合成样例）；`agents/openai.yaml`（默认提示指向先看输入、零参流程与 `check`）。
- **工程特性**：仅标准库；无网络、无随机数、无时间戳写入结果；重复运行字节一致；纯 `python3 -B` 可从任意 cwd 运行；CSV/TSV/分号/竖线、XLSX（zip+XML、多表、前言打分、堆叠表拆分）、Markdown/空白文本表、嵌套 JSON（记录/列存储/矩阵/两层与三层数值映射长表化）、MAT v5 等都能读；9 个量纲 75 个单位别名 + 单元格单位覆盖 + 上下文感知的 `%`；缺失不插补、哨兵值（-999 等）与饱和段先排除再归因。
- **防呆设计**：饱和点连续 ≥3 且钉在极值/量程边界才判饱和；拐点用“两段稳健直线外推差 + Bonferroni 校正”；单值表只记 1 条 scope 级 `single_value_per_sample`，不再逐组刷屏；无对照/重复不足时诚实标 `partial` 并只做同侪比较；孤立异常不编机理，直接建议盲法复测；注释表链接若靠数字后缀/行序推断必须在 `caveat` 与 `uncertainties` 中声明；`agent_notes.json` 的 claim 必须带来源定位，未知来源会被降级。
- **验证**：`scripts/analyze.py check` 与 `scripts/anomaly_audit.py verify` 检查字段、状态、计数自洽、异常 id/归因、原因排序与引用、复核步骤可执行性、五段非空与契约回显，并回到原始文件重读每个异常行的原始值比对；v3 因子比较与注释链接作为补充证据进入 `evidence`、五段与 `report.md` 第 15 节。

## 好效果

以下数字全部来自**虚构合成样例与自造测试**（自造样例，不代表官方评分，也不代表任何真实实验或正式案例答案）：

- 自动测试（仓库根目录命令 `python -B -X utf8 -m unittest discover -s tests -p "test_experiment_anomalies_skill.py" -v`）：`Ran 36 tests in 36.771s`、`OK`（36 通过，0 失败/错误）；覆盖原有 29 项契约/统计/卫生/材料读取/自动入口测试 + 新增 7 项 v3 因子/注释/契约/单值/堆叠表/发现上限/零参数测试。
- 虚构样例 A（`v3-fict-results-001`：嵌套 estimator×split×metric JSON + 契约含 `factor_comparison`、`实验方案`、`主结果`、`custom_unknown_field`）：退出码 0，`status=partial`，`result.json` 155,808 字节（sha256 前缀 `02f7382f9494`）、`report.md` 22,831 字节、`evidence.json` 5,536 字节；1 张表 / 10 行 / 4 条序列全部可分析；异常 2 条、原因候选 1 条、复核步骤 2 条；`factor_analysis` 4 个因子、4 组比较全部可报告（`block_specific_outlier=3`、`level_difference=1`；`FC-01` sample knn vs tree，`shared_x_blocks`，5 区组，中位差 −0.21；`FC-04` metric rmse vs scores，中位差 0.35，`level_difference`）；契约 7 字段全部命中、`missing_fields=[]`、未知字段走 `generic_fallback`；证据 9 条（含 `factor_comparison` 4 条）；`check` 退出码 0、`ok=true`、33 项检查 0 失败。
- 虚构样例 B（`v3-fict-meta-002`：Metadata + Wide 工作表 XLSX + JSON Schema 契约）：退出码 0，`status=partial`，`result.json` 158,307 字节（sha256 前缀 `34aa68d097df`）、`report.md` 29,401 字节（含第 15 节「因子/设计对比摘要」）、`evidence.json` 6,125 字节；2 张表 / 14 行 / 6 条序列；`annotation_links` 识别 1 张注释表并链接 6 条序列（`numeric-suffix`，`fields_added` 含 `batch:batch`、`sample:specimen_id`）；`factor_analysis` 2 组比较（`FC-01` batch B1 vs B2，`wide_columns_shared_x`，8 区组，中位差 −2.5625，p=0.007812，`level_difference`；`FC-02` metric c05 vs c06，`block_specific_outlier`）；契约 `required_fields=5` 全部命中、`missing_fields=[]`；证据 11 条（`factor_comparison` 2、`metadata_link` 1）；`check` 退出码 0、`ok=true`、33 项检查 0 失败。
- 虚构样例 C（空目录、缺 `case.json`）：仍退出 0 并写出 25,055 字节骨架 `result.json`（sha256 前缀 `ddbb267c0c46`），`status=insufficient_data`、0 张表，五段仍齐备；`check` 退出码 1，33 项检查仅 `case_json_readable` 1 项失败，如实反映输入缺失而非伪装成功。
- 虚构样例 D（`v3-fict-traces-190`：190 个 CSV 曲线文件，其中一个在第 187 号文件注入尖峰）：退出码 0，`status=partial`，`result.json` 996,881 字节（sha256 前缀 `0045470f9b66`）、`report.md` 65,762 字节、`evidence.json` 86,497 字节；190 张表 / 1,520 行 / 190 条序列全部可分析（不再在 180 截断）；异常 1 条、原因候选 3 条、复核步骤 4 条；`check` 退出码 0、`ok=true`、33 项检查 0 失败。
- 单值/每样本一行表回归（虚构 2 组×6 样本配对表，测试与本地测量）：`result.json` 由 v2 同类表刷屏约 1.86 MB 降为 54,596 字节；`data_quality.flags` 仅 1 条 `single_value_per_sample`（无 `replicate_shortfall` 刷屏），因子对比 `group` ctrl vs trt（`paired_blocks_categorical`，6 区组，中位差 −2.0，`level_difference`），`status=complete`。
- 四个样例的 `case_id`、`status`、计数、字节数与 sha256 均不同，说明结果随输入变化而非模板复读。

## 运行方式

```bash
S=/skills/weekly-skill
python3 -B $S/scripts/analyze.py                                   # 默认 /input/case.json -> /app/output/result.json
python3 -B $S/scripts/analyze.py auto --case /input/case.json --outdir /app/output --workdir /app/work
python3 -B $S/scripts/analyze.py check /app/output/result.json /input/case.json
python3 -B $S/scripts/anomaly_audit.py demo /tmp/ea_demo            # 虚构合成 demo 自测
```

## 文件清单

整包 20 个文件，合计 467,674 字节（约 456 KB，远低于 2 MB 上限），单文件最大 `scripts/engine.py` 113,055 字节（< 500 KB），全部 UTF-8 无 BOM、无二进制/缓存/`.jsonl`。

- `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`
- `references/rules.md`、`references/cause_rules.md`、`references/output_contract.md`
- `scripts/analyze.py`、`scripts/sources.py`、`scripts/tables.py`、`scripts/engine.py`、`scripts/factors.py`、`scripts/anomaly_audit.py`
- `assets/README.md`、`assets/sample_case.json`、`assets/sample_readings.csv`、`assets/sample_curves.json`、`assets/sample_traces.json`、`assets/sample_mixed_case.json`（全部为虚构合成样例）
- 测试：仓库根目录 `tests/test_experiment_anomalies_skill.py`（不随 Skill 安装）

## 诚实声明与已知限制

- 自造样例，不代表官方评分；所有示例数据均为虚构合成，不对应任何真实实验或赛题标准答案。
- 只排序假设，不断言因果；原因候选必须经日志/复测/领域专家确认；因子对比的 `level_difference` 只表示水平间存在稳定差异，`block_specific_outlier` 提示个别区组异常而非主效应。
- 注释表链接若由数字后缀/行序等推断得出，必须先核对（结果内带 `caveat` 与不确定性）；因子比较只在水平间存在共享区组时成立，单值表无法做样本内趋势。
- 图片曲线、扫描谱图与 PDF 矢量曲线数值不解析，需先用运行环境工具转成表格放入 `/app/work/extracted/` 后重跑；MATLAB `.m`/`.mat`、PDF 文字层、DOCX、IPYNB 仅做基础提取；XLSX 日期保持序列号。
- 拐点只定位到采样点，极平滑序列上可能仍出现可疑跳跃（建议看 `change_point.z` 与日志复核）。
- 阈值（modified z 3.5、MK alpha 0.05、拐点 alpha 0.01、min_replicates 3、符号检验 p<0.05 等）为通用经验值，未针对具体测量体系校准，可由 `case.json` 的 `options` 覆盖；超大表会自适应抽样或跳过并在限制中说明；文件发现上限 800。
- 无对照、重复不足、哨兵/未知单位存在时结果诚实标 `partial`，不会伪装成确定结论。
