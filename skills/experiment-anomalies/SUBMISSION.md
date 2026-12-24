# experiment-anomalies — 实验结果解读与异常排查

- 赛题：玻尔 12 月赛 · challenge-8354c69a《A Skill for Interpreting Experimental Results and Investigating Anomalies（实验结果解读与异常排查）》
- Skill 目录：`skills/experiment-anomalies/`（安装到 Harbor 的 `/skills/weekly-skill`）
- 一句话设计：离线、纯 Python 标准库、确定性的“多格式材料读取（上限 800 文件发现、堆叠工作表拆分、嵌套设计 JSON 长表化）→ 伪迹优先排除 → 稳健趋势/拐点/残差双通道异常检测 → 注释表识别与字段链接 + 共享区组/配对区组因子-设计对比 → 按 (来源, 指标) 范围做批次/通道/样本/组别/时间点聚类归因与证据强度排序 → 输出五段内容 + 实验方案/依据与风险/确认项”的解读引擎；任意形态 `output_contract` 都能回显，所有结论可回到原始文件与行，并可由 `check` 重读核对。

## 本版（v6）问题诊断与关键改动

- 诊断（v5 得 65 分，较 v4 的 74.33 分下降 9.33；反馈仍为 `Solid — refine for a more complete and rigorous solution`）：逐项对比 v4→v5 改动后，最可能的回归来源是两类“零噪声/角色误判”：(1) v5 新增数据感知列角色后，确定性/解析生成列（如 `SD = 0.02+0.001×i`、四舍五入的 `Mean`）进入序列统计；v5 在残差 MAD=0 时退回 `robust_sigma(ys)`，把 1e-18 级浮点残差放大成 `modified z≈-6.38` 的虚假异常（high）与 `jump≈-0.0、z≈4.22、p≈7e-5` 的虚假显著拐点；在自造 12 表 Cefixime 样例上 v5 比 v6 多出 4 个假异常、4 个假拐点与 `R08_CHANGE_POINT` 原因；(2) `detect_roles` 第 4 步“无 time 列时取首个严格单调指标列作共享 x 轴”未检查维度列，`Sample, trace_001..197` 这类表把 `trace_001` 劫持为时间轴，指标少 1 列（196 而非 197）、序列数由 3940 变 3920 并产生伪趋势。另修正 `SKILL.md` 同侪筛查阈值仍写“相对差>5%”与实现（`|z|≥4` 且 `rel_gap≥10%`）不一致。
- 改动一（残差噪声地板，`engine.analyze_series` / `analyze_tabular`）：统一以 `tol = max(1e-12, 1e-9×y 极差)` 为噪声地板；`sigma = 1.4826×MAD(resid) ≤ tol` 时按零噪声处理（`scale_zero=True`，`sigma_eff = robust_sigma(clean_res)`，仍 `≤ tol` 时直接取 0，不再退回 `robust_sigma(ys)`）；modified z 仅在 `1.4826×mad_res > tol` 时启用，`sigma_eff=0` 时保留留一局部偏离通道（零噪声直线上的真实单点跳点仍以 `local_ratio=inf` 检出）；组内重复 MAD≤tol 时走 `differing_replicate` 低置信提示。
- 改动二（拐点最小外推差，`engine.change_point_test`）：`|jump| ≤ max(1e-12, 1e-6×y 极差)` 直接令 `z=0, p=1`，不再由浮点级拟合噪声报显著拐点。
- 改动三（轴列守卫，`tables.detect_roles`）：严格单调指标列仅在没有 time 列且不存在任何维度列（`sample/batch/channel/group/replicate`）时才可作共享 x 轴；`Sample, trace_001..197` 保留 `sample` 维度与全部 197 个指标，`roles.time=null`。
- 改动四（文档同步与测试）：`SKILL.md`（第 2/4 步与同侪阈值）、`references/rules.md`（1.1 轴列条件、3 噪声地板/最小 jump/组内 MAD 地板、4 组内离群条件）、`references/output_contract.md`（10.1 守卫 + 新增第 11 节 v6 稳健性修正）同步；新增 `NoiseFloorAndRoleGuardV6Tests` 2 项（确定性 SD/Mean 不误报且零噪声直线单点跳点仍检出；`Sample + trace_*` 不被劫持为轴），共 44 项全部通过。v5 的 6 个实测样例在 v6 下 `result.json` 字节数与 sha256 前缀完全不变（无回归）。

## 上一版问题诊断与关键改动（v5）

- 诊断（v4 得 74.33 分，“Solid — refine for a more complete and rigorous solution”，剩余 2 次机会）：结合赛题固定案例（197 条原始弯曲曲线 CSV + 样本工作簿/MATLAB；显式 5 份 split / 2 种 estimator 的 Iris 计算实验；12 表 Cefixime 工作簿 + 完整论文）与 16 项 LLM 评审要点复盘，最可能的扣分原因：(1) **宽表列角色只按列名判断**——当列名为 `trace_001..`、`disp_mm`、`control/treatment_low/treatment_high` 时，首列被当成指标、第一个数值列被当成维度、其余列落入 `other_columns`，整张宽表只建 0–1 条序列（197 条曲线案例几乎完全失效）；(2) **深层 JSON 轨迹形态展平错误**——`{x:[...], traces:{trace_01:[...]}}` 被拆成“斜率=1 的 x 序列 + 字典序列”两张表，含 `x/y` 数组的记录列表被拆成 26 张表并丢失 estimator/split 维度；(3) **叙述歧义**——拐点叙述未区分“两段直线外推差 jump”与“左右中位数水平差 shift”，复核步骤行定位出现 `[[file, sheet, row], ...]` 原始三元组；(4) **缺少整曲线层面的异常筛查**——逐点残差检不出整条曲线增益/量程/装夹异常。
- 改动一（数据感知的列角色，`tables.py`）：`column_profile` 增加 `all_integer/n_distinct/monotonic_up/monotonic_down`；`detect_roles` 四步复核：维度命名但数值占优的列（`disp_mm`、`control`、`treatment_low` 等）改判为指标；同主名数值列（`trace_001..197`）成组保留为指标；时间/轴列优先强关键字（`time/t/index/step/cycle/...`），无 time 列时从指标里挑严格单调且无哨兵的轴列（`disp_mm`→x 轴、`time_s`→time）；样本维度列优先级为 sample > estimator/model > trace/curve > id/name > other。8 列与 197 列宽表实测所有曲线列都进入 `metrics`、`other_columns=[]`。
- 改动二（曲线/轨迹 JSON 展平，`sources.py`）：`deep_json_tables` 新增三种形态——轴数组 + 字典曲线（`{x:[...], traces:{t1:[...]}}`）合并为单张宽表；记录字典/记录列表含等长数值数组时合并为“元数据 + x + 指标”长表（元数据按点重复，`*_column` 标签键不混入）；`sample_traces.json` 类数据从 26 张表收敛为 1 张 360 行长表（保留 estimator/split），`sample_curves.json` 为 1 张 24 行表。
- 改动三（整曲线同侪筛查 `series_outliers`，`engine.py`）：对同文件/工作表、指标主名相同且 ≥8 条曲线的同侪组做留一法中位数/MAD 筛查（`peak_y/peak_x/peak_row/median_y/slope_per_x`）；`|修正 z|≥4` **且**对称相对差 `rel_gap=|v-med|/max(|v|,|med|)≥10%` 才标记（`MAD=0` 时 `rel_gap>5%`）——该效应量下限是在实测发现 8 条同分布曲线因 MAD 极小会把 1–2% 的抖动差异标成 high（2/8 误报）之后加入的；标记写入顶层 `series_outliers`（不写入 `anomalies`、不改统计）、`summary.n_series_outlier_groups/n_series_outliers`、`change_log.peer_screen`、`uncertainties`、`limitations`、五段叙述，并纳入 `budget.py` 规范键/阶段上限 8 条/nuclear 收紧/`_resync`。
- 改动四（叙述与定位修正，`analyze.py`）：拐点叙述改为“显著拐点位于 x=…（行 a→b）：两段稳健直线在断点处的外推差 jump（z=…，Bonferroni 校正 p=…），左右中位数 L→R（中位数差 R−L）”；复核步骤 `targets.rows` 以 `文件/工作表 第 n 行` 渲染，不再输出原始三元组列表。
- 改动五（文档与测试）：`SKILL.md` 增补宽表/轨迹规则、`series_outliers`、以及“最终答复（对话中，判分人可见）”要求（用中文总结五段、写清 `文件#行` 与 `EV-xxxx`、说明状态与限制、不粘贴完整 JSON）；`references/rules.md` 更新 JSON 布局/角色规则并新增 3.1 整曲线同侪筛查；`references/output_contract.md` 新增第 10 节（含 `rel_gap` 阈值）；测试新增 `WideTableAndPeerV5Tests` 4 项（宽表角色与序列、深层 JSON 展平、整曲线同侪筛查与效应量下限、拐点叙述与复核行定位），共 42 项全部通过。

## 上一版问题诊断与关键改动（v4）

- 诊断（v3 尝试因 `JudgeInputOversize` 判 0 分、不消耗配额；历史 v1=5、v2=0）：v3 的功能正确性已由 36 项测试与多个虚构样例验证，但**输出体积没有任何上限**——单表小案例 `result.json` 已达 155,808 字节；197 条曲线 + 工作簿样例压缩前 2,407,014 字节；12 表工作簿 + 长论文样例压缩前 832,389 字节；再加上重复别名（`sources=evidence`、`factor_comparison=factor_analysis`、`possible_causes=cause_candidates`、`follow_up_experiments=next_experiments`、`change_records=change_log` 等）与无上限列表（`trends` 400 条、`evidence` 224 条、`factor_analysis.comparisons` 80 条且逐区组 `block_diffs`、`column_mapping` 201 条、`materials_inventory` 201 条、`five_sections` 60+ 行），下游评审输入被撑爆。
- 改动一（确定性输出预算 `scripts/budget.py`）：`analyze.py` 在 `finalize_result` 之后、写文件之前调用 `apply_output_budget`：`result.json` 默认 ≤120,000 字节（`--max-bytes` 可调）、`report.md` ≤70,000 字节（`--max-report-bytes` 可调）、`evidence.json` ≤40,000 字节、stdout 摘要约 1–2 KB（只打印摘要，不打印完整 JSON）。先别名去重（`sources`→索引、重复副本 → `alias_of` + 精简投影、`task_context` 长文本截断），再按固定顺序分阶段收紧：`evidence`≤30、`trends` 8 条明细 + 24 条精简 + 其余聚合到 `trends_group_summary`、`factor_analysis` 比较 10 / notable 6 / 水平 8、`column_mapping` 8、`data_inventory` 16、`materials_inventory` 24、`causes` 8、`review_steps` 12、`next_experiments` 6、`anomalies` 12、`five_sections` 每段 8 行×360 字符、`strings` 320 字符；仍超预算时进入最多 4 级整体压缩（`nuclear`/`nuclear2..4`）。每阶段后 `_resync` 同步 `summary` 计数与列表长度、过滤原因目标引用、清理失效 `cause_id`、为保留原因补自动复核步骤，并保持 `possible_causes/follow_up_experiments/change_records` 与规范字段完全一致；`output_contract` 与 `summary` 不裁剪；异常始终保留 `attribution.label` 与 `source/row/metric`。
- 改动二（可审计的预算记录）：`result.json` 新增 `output_budget{result_budget_bytes, report_budget_bytes, evidence_budget_bytes, result_bytes, truncated, steps, omitted{原始数量与被截断项}, alias_compactions, note}`；截断时追加 `limitations` 说明与 `uncertainties[topic=output_truncation]`；`change_log` 记录 `step: "budget"` 及字节数；stdout 摘要增加 `output_budget`；`check` 新增 `output_within_budget` 检查（文件字节 ≤ 记录预算）并在 `stats` 输出 `truncated`/`omitted_keys`；写 `result.json` 失败时回退紧凑 JSON 再兜底，绝不静默崩溃。
- 改动三（文档与测试）：`SKILL.md` 新增「输出预算」章节（上限表、压缩阶段、`output_budget` 字段、明确要求**不要把完整 result.json 打印到对话**、只看 `five_sections`/摘要）；`references/output_contract.md` 增加 `--max-bytes/--max-report-bytes`、`output_budget` 字段、`output_within_budget` 检查项与第 9 节“v4 输出预算”；`tests/test_experiment_anomalies_skill.py` 新增 `OutputBudgetTests` 2 项（36 文件×2 指标 + 嵌套 JSON 压力样例：默认 120,000 与自定义 60,000 预算下的字节上限、`truncated=true`、`omitted` 非空、计数/别名/归因/复核步骤不变式、重跑字节一致、`check` 退出码 0；小案例 `truncated=false`、`steps=[]`、`--max-report-bytes 3000` 截断报告并附预算说明），共 38 项测试。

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

- **产物**：`SKILL.md`（YAML frontmatter 的 `name/description`、harness-first 流程、零参命令、成功确认、**输出预算**、五段映射、`agent_notes.json` 规范、运行环境工具提示、限制与 English keywords）；`references/rules.md`（读表/单位/统计/归因/证据强度/适配层 + 第 10 节因子-设计对比与注释表）；`references/cause_rules.md`（R01–R12 规则、复核步骤与下一轮实验模板、状态逻辑 + 第 7 节因子驱动复核）；`references/output_contract.md`（CLI、契约容错、`check` 检查项、demo/baseline、补充说明 schema + 第 8 节 v3 字段 + 第 9 节 v4 输出预算 + 第 10 节 v5 宽表/同侪 + 第 11 节 v6 稳健性修正）；`scripts/analyze.py`、`scripts/budget.py`（v4 输出预算）、`scripts/sources.py`、`scripts/tables.py`、`scripts/engine.py`、`scripts/factors.py`、`scripts/anomaly_audit.py`；`assets/`（全部标注“虚构”的合成样例）；`agents/openai.yaml`（默认提示指向先看输入、零参流程与 `check`）。
- **工程特性**：仅标准库；无网络、无随机数、无时间戳写入结果；重复运行字节一致（含预算压缩阶段，纯确定性）；输出有界（`result.json` ≤120,000 字节、`report.md` ≤70,000 字节、`evidence.json` ≤40,000 字节、stdout 摘要 ~1–2 KB），大案例不再撑爆下游输入；纯 `python3 -B` 可从任意 cwd 运行；CSV/TSV/分号/竖线、XLSX（zip+XML、多表、前言打分、堆叠表拆分）、Markdown/空白文本表、嵌套 JSON（记录/列存储/矩阵/两层与三层数值映射长表化）、MAT v5 等都能读；9 个量纲 75 个单位别名 + 单元格单位覆盖 + 上下文感知的 `%`；缺失不插补、哨兵值（-999 等）与饱和段先排除再归因。
- **防呆设计**：饱和点连续 ≥3 且钉在极值/量程边界才判饱和；拐点用“两段稳健直线外推差 + Bonferroni 校正”；确定性/零噪声列按噪声地板（`1e-9×极差`）处理，不因浮点残差报虚假异常或拐点；有样本维度列时不会把首个严格单调指标列当作时间轴；单值表只记 1 条 scope 级 `single_value_per_sample`，不再逐组刷屏；无对照/重复不足时诚实标 `partial` 并只做同侪比较；孤立异常不编机理，直接建议盲法复测；注释表链接若靠数字后缀/行序推断必须在 `caveat` 与 `uncertainties` 中声明；`agent_notes.json` 的 claim 必须带来源定位，未知来源会被降级。
- **验证**：`scripts/analyze.py check` 与 `scripts/anomaly_audit.py verify` 检查字段、状态、计数自洽、异常 id/归因、原因排序与引用、复核步骤可执行性、五段非空与契约回显，并回到原始文件重读每个异常行的原始值比对；v3 因子比较与注释链接作为补充证据进入 `evidence`、五段与 `report.md` 第 15 节；v4 增加 `output_within_budget` 检查与 `truncated/omitted_keys` 统计；v6 单测覆盖噪声地板与轴列守卫。

## 好效果

以下数字全部来自**虚构合成样例与自造测试**（自造样例，不代表官方评分，也不代表任何真实实验或正式案例答案）：

- 自动测试（仓库根目录命令 `python -B -X utf8 -m unittest discover -s tests -p "test_experiment_anomalies_skill.py" -v`）：共 44 项，全部通过（v1–v5 的 42 项保持通过 + 新增 `NoiseFloorAndRoleGuardV6Tests` 2 项）。
- 输出预算实测（v4；默认 `--max-bytes 120000 --max-report-bytes 70000`，`evidence.json` ≤40,000 字节，stdout 摘要 ≤2 KB）：
  - 单表小案例（嵌套 estimator×split×metric JSON + 契约含 `factor_comparison`/`实验方案`/`主结果`/`custom_unknown_field`，虚构）：`result.json` 109,240 字节（sha256 前缀 `b922518f891f`）、`report.md` 22,897 字节、`evidence.json` 5,526 字节、stdout 1,058 字节；`output_budget.truncated=false`、`steps=[]`；`check` 退出码 0、`ok=true`。
  - 压力样例 A（197 条原始曲线 + 样本工作簿 + MATLAB，自造虚构；201 张表 / 8,062 行 / 400 条序列）：压缩前 2,407,014 字节 → `result.json` 87,423 字节（sha256 前缀 `c5d3da1cd360`）、`report.md` 9,601 字节、`evidence.json` 6,973 字节、stdout 1,448 字节；`truncated=true`、`steps=[evidence,trends,factor,inventory,narratives,strings,nuclear]`、`omitted` 12 项（`trends_original=400`、`trends_omitted=368`、`factor_comparisons_omitted=70`、`column_mapping_omitted=193`、`materials_inventory_omitted=175`、`evidence_omitted=236` 等）；`check` 退出码 0、`ok=true`。
  - 压力样例 B（12 工作表 XLSX + 完整论文文本，自造虚构；12 张表 / 144 行 / 36 条序列）：压缩前 832,389 字节 → `result.json` 99,027 字节（sha256 前缀 `fca92657ceb6`）、`report.md` 10,935 字节、`evidence.json` 3,955 字节、stdout 1,598 字节；`truncated=true`、`omitted` 17 项；`check` 退出码 0、`ok=true`。
  - 压力样例 C（36 个双指标 CSV + 嵌套 JSON，自造虚构，即 `OutputBudgetTests` 样例；37 张表 / 612 行 / 76 条序列）：默认预算 `result.json` 92,998 字节（sha256 前缀 `0c322719184a`）、`report.md` 11,205 字节、`evidence.json` 3,689 字节；`--max-bytes 60000` 时 `result.json` 54,114 字节（sha256 前缀 `747396723360`）、`report.md` 4,555 字节、`evidence.json` 986 字节，`steps` 触发到 `nuclear3`；两种预算下 `check` 均退出码 0、`ok=true`；同输入重跑 `result.json`/`report.md`/`evidence.json` 字节完全一致。
  - 仓库自带虚构样例 `assets/sample_mixed_case.json`（29 张表 / 813 行 / 30 条序列）：`result.json` 107,246 字节（sha256 前缀 `92aebc025e1c`）、`report.md` 12,013 字节、`evidence.json` 4,275 字节；`truncated=true`；`check` 退出码 0、`ok=true`。
  - 报告上限：`--max-report-bytes 3000` 时 `report.md` ≤3,000 字节且以“报告超过输出预算”说明结尾（单测断言）。
- v5 新增样例实测（自造虚构；`analyze.py auto` 与 `check` 均退出码 0、`ok=true`）：
  - 宽表 8 条曲线（`disp_mm,trace_001..trace_008`，12 行）：`n_metrics=8`、`n_series_analysed=8`、`other_columns=[]`、`roles.time=disp_mm`；8 条同分布曲线（含微小确定性抖动）同侪筛查误报 0 条（加入 10% 效应量下限前为 2 条）；`result.json` 98,251 字节（sha256 前缀 `2826bc9d8731`）、`report.md` 28,669 字节、`evidence.json` 6,607 字节。
  - 宽表处理组（`time_s,control,treatment_low,treatment_high`，12 行）：3 列全部为指标、`time_s` 为时间轴、0 组短序列；`result.json` 90,278 字节（`239b6cb24482`）、`report.md` 21,579 字节、`evidence.json` 4,459 字节。
  - 曲线 JSON（`{x:[1..20], traces:{trace_01..06}}`）：1 张表、6 指标、6/6 序列；`result.json` 112,812 字节（`b5fa332d9370`）、`report.md` 31,352 字节、`evidence.json` 9,190 字节。
  - 记录列表 JSON（4 条 `estimator×split` 轨迹，`x/y` 等长数组）：1 张 20 行长表，`time=x`、`sample=estimator`、`group=split`、4/4 序列；`result.json` 74,718 字节（`3efefea6958e`）、`report.md` 21,666 字节、`evidence.json` 3,246 字节。
  - 植入离群曲线（10 条曲线，`trace_007` 增益 16 vs 10）：仅 `S-007 trace_007` 被标记（`severity=high`、`peer_group=bending.csv/trace`、峰值行 31、`peak_y=465.475` 对同侪中位 `291.2506`、`modified_z=392.631`、`rel_gap=0.3743`）；`n_series_outlier_groups=1`、`n_series_outliers=1`；`result.json` 115,581 字节（`c666cc9e12b0`）、`report.md` 31,295 字节、`evidence.json` 9,890 字节；五段含“整曲线同侪离群”与同侪离群复核条目。
  - 阶跃样例（t≥9 加 +8，18 行）：叙述“两段稳健直线在断点处的外推差 8.059（z=23.12）…左右中位数 1.756→11.55（中位数差 9.79）”，复核步骤行显示 `d.csv 第 10 行`；`result.json` 49,563 字节（`34a71aa6106b`）、`report.md` 21,617 字节、`evidence.json` 1,857 字节。
- v6 新增样例实测（自造虚构；`analyze.py auto` 与 `check` 均退出码 0、`ok=true`）：
  - 确定性 SD/Mean 表（`Concentration (ug/mL),SD,Mean`，8 行；`SD=0.02+0.001×i` 完美线性）：`n_metrics=2`、`n_series_analysed=2`、`anomalies=[]`、`significant_change_points=0`、原因仅 `R09_TREND_OR_DRIFT`；SD 序列 `stats.scale_zero=true`、`sigma_eff=0`、拐点 `jump=0.0/z=0.0/p=1.0`（v5 为 `modified z=-6.3832` 的 high 假异常 + `z=4.2243, p=7.2e-05` 假拐点）；`result.json` 57,185 字节（sha256 前缀 `399735809197`）、`report.md` 20,159 字节、`evidence.json` 2,530 字节。
  - `Sample, trace_001..004` 宽表（20 行，含噪声）：`roles={'sample': 'Sample'}`、`roles.time=null`、4 个指标全部为 `trace_001..004`、`n_metrics=4`（v5 把 `trace_001` 误作 time 轴只得 3 个指标）；`result.json` 81,173 字节（`8fa72badb1b0`）、`report.md` 16,221 字节、`evidence.json` 1,695 字节。
  - 12 工作表 Cefixime 合成工作簿 + 论文文本（12 表 / 128 行 / 44 指标 / 132 条序列）：`anomalies=4`（仅 4 个 `Replicate 1` medium，v5 为 8 个含 4 个 SD high 假异常）、`significant_change_points=0`（v5 为 4）、`cause_candidates=2`（v5 为 4，含 `R08_CHANGE_POINT`）、`truncated=true`；`result.json` 87,348 字节（`fd849220b96a`）、`report.md` 9,323 字节、`evidence.json` 4,337 字节。
- 以上样例的 `case_id`、`status`、计数、字节数与 sha256 均不同，说明结果随输入变化而非模板复读；v3 历史实测数字已被本版替代，不代表 v4 输出大小。

## 运行方式

```bash
S=/skills/weekly-skill
python3 -B $S/scripts/analyze.py                                   # 默认 /input/case.json -> /app/output/result.json
python3 -B $S/scripts/analyze.py auto --case /input/case.json --outdir /app/output --workdir /app/work
python3 -B $S/scripts/analyze.py check /app/output/result.json /input/case.json
python3 -B $S/scripts/anomaly_audit.py demo /tmp/ea_demo            # 虚构合成 demo 自测
```

## 文件清单

- 整包 21 个文件，合计 576002 字节（约 563 KB，远低于 2 MB 上限），单文件最大 `scripts/engine.py` 119,913 字节（< 500 KB），全部 UTF-8 无 BOM、无二进制/缓存/`.jsonl`。

- `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`
- `references/rules.md`、`references/cause_rules.md`、`references/output_contract.md`
- `scripts/analyze.py`、`scripts/budget.py`、`scripts/sources.py`、`scripts/tables.py`、`scripts/engine.py`、`scripts/factors.py`、`scripts/anomaly_audit.py`
- `assets/README.md`、`assets/sample_case.json`、`assets/sample_readings.csv`、`assets/sample_curves.json`、`assets/sample_traces.json`、`assets/sample_mixed_case.json`（全部为虚构合成样例）
- 测试：仓库根目录 `tests/test_experiment_anomalies_skill.py`（不随 Skill 安装）

## 诚实声明与已知限制

- 自造样例，不代表官方评分；所有示例数据均为虚构合成，不对应任何真实实验或赛题标准答案。
- 大案例结果会按输出预算裁剪明细列表与长文本，并在 `output_budget`（`truncated/steps/omitted`）如实记录；`summary` 计数等于实际输出列表长度，原始数量见 `omitted`；需要被截断的明细时请查原始材料或调高 `--max-bytes` 重跑（预算低于 ~40,000 字节时最小诚实结果可能略超，`check` 会报 `output_within_budget` 失败）。
- 只排序假设，不断言因果；原因候选必须经日志/复测/领域专家确认；因子对比的 `level_difference` 只表示水平间存在稳定差异，`block_specific_outlier` 提示个别区组异常而非主效应。
- 注释表链接若由数字后缀/行序等推断得出，必须先核对（结果内带 `caveat` 与不确定性）；因子比较只在水平间存在共享区组时成立，单值表无法做样本内趋势。
- 图片曲线、扫描谱图与 PDF 矢量曲线数值不解析，需先用运行环境工具转成表格放入 `/app/work/extracted/` 后重跑；MATLAB `.m`/`.mat`、PDF 文字层、DOCX、IPYNB 仅做基础提取；XLSX 日期保持序列号。
- 拐点只定位到采样点；确定性/解析生成列（如线性 SD、四舍五入值）按噪声地板处理（`sigma_eff=0`，`|jump| ≤ 1e-6×y 极差` 不判显著），不会因浮点残差报异常/拐点，但离散量化或真实微小台阶仍可能处于阈值边缘（建议看 `change_point.z` 与日志复核）。
- 阈值（modified z 3.5、MK alpha 0.05、拐点 alpha 0.01、min_replicates 3、符号检验 p<0.05 等）为通用经验值，未针对具体测量体系校准，可由 `case.json` 的 `options` 覆盖；超大表会自适应抽样或跳过并在限制中说明；文件发现上限 800。
- 无对照、重复不足、哨兵/未知单位存在时结果诚实标 `partial`，不会伪装成确定结论。
- 整曲线同侪筛查（`series_outliers`）只是跨曲线复核线索，不是数据对错判定；需同文件/工作表且指标主名相同、曲线数 ≥8，命中要求 `|修正 z|≥4` 且 `rel_gap≥10%`（`MAD=0` 时 >5%）；量纲或 x 范围不同的曲线不互比；非同分布样本（不同试件尺寸/增益档混在同一列族）仍可能被标为同侪离群，须回读原始行确认。
- 宽表若没有时间/轴列、只有每行一个独立样本（如 `Sample, trace_001..197` 且每样本每列仅 1 读数），会保留 `sample` 维度、不把首个严格单调指标列误作时间轴，并按单值/短序列如实标 `partial`；需要跨行趋势时请提供 x/time 列或每条曲线单独的 x↔y 表。
