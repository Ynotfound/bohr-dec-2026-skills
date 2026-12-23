# 原因规则、复核步骤与后续实验模板（experiment-anomalies）

`cause_candidates` 是按证据强度排序的**假设**（`status: hypothesis_ranked_by_evidence`、`requires_expert_confirmation: true`），不是因果结论。每条候选统一包含：

- `id`（`C-01…`）、`rule`、`statement`、`target_anomalies`（`AN-xxx`）、`target_rows`（`[文件, 工作表, 行号]`）、`context`
- `support`（`[{claim, rows, source}]`，带行号引用）、`against`（反证/例外）、`confound_risk`（混杂风险）
- `evidence_strength`（0–1）、`confidence`（high ≥0.75 / medium ≥0.5 / low）、`what_would_confirm`（确认清单）

证据强度：`0.35*consistency + 0.25*coverage + 0.20*artifact_free + 0.20*control_status`（定义见 `rules.md` 第 6 节）。无异常的干净数据不会产生任何原因候选。

## 1. 规则一览（R01–R12）

| 规则 | 触发条件 | 目标/证据行 | 典型反证（against） | 典型混杂（confound_risk） |
| --- | --- | --- | --- | --- |
| `R01_SATURATION_OR_CLIPPING` | 任一序列存在 `saturated` 标记（连续 ≥ `saturation_min_run` 个相同读数钉在极值，或精确落在 `sensor_range` 边界） | 饱和点所在行；`artifact_free=1.0`，固定强度 0.90 | 个别饱和点可能是真实超量程事件而非截断 | 把截断值当真实物理响应会低估幅度、误导趋势 |
| `R02_DATA_QUALITY` | 存在质量项（`sentinel_suspect`、`unit_unrecognized`、`duplicate_x`）或 `series_gaps`（缺失/非数值/哨兵） | 质量项行 + gap 行 | 缺失与哨兵可能只是录入习惯（如 -999 表示无信号），并非真实读数 | 把缺测当 0 或把哨兵当读数会制造假异常 |
| `R03_BATCH_FACTOR` | 同一 `(来源, 指标)` 范围内，某**批次**值的异常数 ≥2 且占该范围异常 ≥ 60% | 簇内异常行；一致性看覆盖序列数（≥2 条序列 1.0，否则 0.6） | 簇外异常、暴露但未异常的序列 | 批次常与时间/操作员共线，无法与时间因素区分 |
| `R04_CHANNEL_FACTOR` | 同上，维度为**通道/传感器** | 簇内异常行 | 簇外异常、暴露未异常通道 | 通道效应可能与样本位置/测量顺序混淆 |
| `R05_SAMPLE_FACTOR` | 同上，维度为**样本** | 簇内异常行 | 簇外异常、暴露未异常样本 | 单个样本问题可能与其批次/通道重叠 |
| `R05_GROUP_LEVEL` | 同上，维度为**组别**（跳过对照组） | 簇内异常行 | 簇外异常、暴露未异常组 | 组间差异可能来自基线或测量位置，不必然是处理造成 |
| `R06_SHARED_WITH_CONTROL` | 同一 x 上 ≥2 条序列同时异常，且涉及对照组 | 该时间点异常行；`control_status=1.0` | 并非所有序列都在该 x 异常 | 对照同时异常也可能因测量串扰；需核对测量顺序 |
| `R07_SHARED_TIMEPOINT` | 同一 x 上 ≥2 条序列同时异常，且不涉及对照组 | 该时间点异常行；无对照记 0.5，有对照但未涉及记 0.3 | 并非所有序列都在该 x 异常 | 可能只是偶然同点或该 x 处采样条件变化 |
| `R08_CHANGE_POINT` | 存在显著拐点（两段稳健直线外推差检验，Bonferroni 校正 p < `change_point_alpha`） | 每个拐点的 `row_before` 与 `row_after` | 阶跃也可能来自试件物理转折（屈服、饱和前非线性） | 把阶跃当工艺变更或反之都会误导 |
| `R09_TREND_OR_DRIFT` | 存在 Mann–Kendall 显著趋势（p < `mk_alpha`） | 各显著序列的首末点行 | 显著趋势也可能是真实处理/加载响应 | 把真实剂量响应误判为漂移，或反之；趋势≠因果 |
| `R10_REPLICATE_SHORTFALL` | 存在 `replicate_shortfall`（某组可用重复 < `min_replicates`） | 该组首行；固定 `coverage = 短组数/总组数` | 低重复组的偏差可能来自真实个体差异 | 把功效不足导致的“未达显著”当成“无效应” |
| `R11_GROUP_SHIFT_VS_CONTROL` | 存在 `group_shift`（组中位数偏离对照 > `group_shift_threshold` 倍稳健 sigma） | 偏移组异常行；一致性 0.8、覆盖 = 偏移组数/总组数 | 全组整体偏移也可能由批次/位置效应造成 | 把组间差异直接当处理效应（相关≠因果） |
| `R12_UNEXPLAINED` | 存在未被任何已生成候选的 `target_anomalies` 覆盖的异常 | 未被覆盖的异常行 | 样本量小或阈值偏严时，孤立异常可能只是尾部波动 | 未排除测量误差/录入错误就编造机理 |

说明：

- 聚类在 `(source, metric)` 范围内独立计算（`clusters`，`CL-xx`），避免不同文件/指标互相稀释比例；`enrichment = share / 该范围内暴露序列占比`。
- 回归/偏移类异常（`group_shift`、`extreme_group`）由组内重复表（短序列）产生，`row` 指向该组首行，`rows` 列出该组全部行。
- 若同一异常同时落在 `batch_cluster` 与 `channel_cluster`，归因标签取优先级更高者（batch > channel > sample > group），但两个维度的候选都会列出，供交叉复核。

## 2. 复核步骤模板（build_review_steps）

每条候选生成一条 `RV-xx` 步骤；最后追加一条 `GLOBAL_RECHECK` 收尾步骤。字段：

`id`、`cause_id`、`rule`、`action_type`、`targets: {files, rows, row_refs, fields}`、`instruction`、`pass_criterion`、`fail_action`、`estimated_minutes`、`owner_hint`。

| 规则 | action_type | 核心动作 | 通过标准（pass_criterion 要点） | 失败处置（fail_action 要点） | 预计分钟 / 角色 |
| --- | --- | --- | --- | --- | --- |
| R01 | `log_crosscheck` | 打开文件定位行，核对是否等于量程边界、连续长度是否 ≥ `saturation_min_run`，调取量程/增益日志 | 原始记录同样钉在边界且连续达标 → 判为饱和伪迹并剔除后重跑 | 原始记录未达量程或与表格不一致 → 回查换算/录入后重跑 | 15 / experiment operator |
| R02 | `data_lookup` | 逐行核对缺测、哨兵、单元格单位、重复 x | 每个被标记单元格有明确处置（缺失/哨兵/更正读数），缺失不插补 | 无法确认来源的值保持 excluded 并保留不确定性 | 20 / data analyst |
| R03 | `batch_check` | 调取该批次耗材/试剂批号与当日操作记录，逐行核对，换批次盲法复测（每样本 ≥ `min_replicates`） | 换批次后异常消失或偏移 < `modz_threshold` 倍稳健 sigma，且同批次未异常序列用不同耗材 → 支持批次因素 | 换批次后异常仍在 → 排除批次，转向通道/样本 | 45 / experiment operator |
| R04 | `channel_check` | 查通道接线/零点/校准，同样本换备用通道或换传感器复测，比对同一样本其他通道 | 换通道后异常消失或仅在该通道复现 → 支持通道因素 | 异常随样本移动 → 排除通道，转向样本/批次 | 40 / instrument engineer |
| R05（样本） | `rerun` | 复核样本制备/装夹/编号，取同批次平行样本复测，核对原始值是否串号 | 平行样本不复现且编号记录有误 → 支持样本/记录问题；平行样本复现 → 样本真实差异 | 均一致 → 排除样本因素，回到通道/批次 | 35 / experiment operator |
| R05（组别） | `control_check` | 核对分组、随机化与测量顺序，补测基线或空白对照 | 随机化完整且补测后差异仍在 → 组别差异更可能真实；基线不平衡 → 记混杂 | 分组记录缺失或与测量顺序共线 → 结论降级为待确认 | 30 / data analyst |
| R06 | `log_crosscheck` | 核对 x 前后设备日志/环境/操作变更，比较对照与处理组偏移方向与幅度，重算原始行 | 对照与处理同向且日志有共同事件 → 支持共性因素 | 对照无偏移或方向相反 → 排除共性因素 | 25 / experiment operator |
| R07 | `log_crosscheck` | 核对 x 的原始记录/采样顺序/日志，重测该时间点并查相邻点 | 重测后消失且日志显示一次性事件 → 支持共同事件；稳定复现 → 真实同步异常 | 日志与记录无异常且不复现 → 记录错位或瞬时干扰 | 25 / experiment operator |
| R08 | `rerun` | 核对拐点前后参数设置与操作日志，拐点附近加密采样，检查各序列拐点是否同一日历时间 | 拐点与日志参数/流程变更一致 → 支持流程变更；拐点随序列变化且日志无变更 → 更可能物理转折 | 无法从日志确认 → 保留并列假设，不做单一归因 | 35 / experiment operator |
| R09 | `recompute` | 回看对照同区间趋势，比较处理组与对照斜率差，查零点漂移记录与校准时间 | 对照同向同量级斜率 → 支持漂移/系统趋势；仅处理组显著 → 更可能处理响应 | 对照不足或缺失 → 归因待确认，先补对照 | 25 / data analyst |
| R10 | `replicate` | 对短组补足到 ≥ max(3, `min_replicates`) 个独立重复，核对重复独立性 | 补足后重算中位数/MAD，结论方向不变 → 维持判定；方向改变 → 以补足后结果为准 | 无法补足 → 相关判定置信度标 low | 30 / experiment operator |
| R11 | `control_check` | 核对偏离组是否集中于同批次/通道，随机化后补测 | 偏离组分散在不同批次/通道且补测复现 → 支持处理效应；集中于同一批次/通道 → 记混杂 | 无法拆开混杂 → 只写“与对照存在差异”，不写因果 | 30 / data analyst |
| R12 | `rerun` | 按原条件盲法复测这些行（每点 n≥3），核对原始记录，检查是否与换档/校准重合 | 复测重现 → 保留为真实异常并升级排查；不复现 → 归为测量/录入误差 | 部分重现 → 记录重现比例并保留不确定性 | 30 / experiment operator |
| GLOBAL_RECHECK | `recompute` | 运行 `verify <result.json> <case.json>` 确认每条异常可回到原始文件行；随机抽 ≥2 条按 `modified z = 0.6745*(r-median)/MAD` 手算 | `verify` 返回 ok=true 且抽查重算一致 | verify 报告不一致 → 以原始输入重跑 `run`，不手改结果 | 10 / data analyst |

`targets.fields` 由涉及行的异常/序列/质量标记自动推出（指标列名），找不到时写 `value` 或 `all analysed fields`。`targets.rows` 最多列 60 行，`row_refs` 为 `文件#行` 字符串。

## 3. 后续实验建议（build_next_experiments）

每条 `NX-xx` 含 `id`、`priority`（high/medium/low）、`change`（具体改动）、`rationale`、`linked_causes`（关联候选 id 列表）、`linked_evidence`（证据缺口）、`resource_note`、`confirmation_required`。常见模板：

- 无对照（任何数据都适用）：优先补空白/阴性对照并随机化测量顺序 → high。
- R01：降低增益/扩量程或用 `sensor_range` 覆盖边界后复测同一点；必要时提高采样率。
- R02：回到原始导出文件核对缺测与哨兵来源，统一单位与录入模板。
- R03：同批次样本换批次耗材盲法复测；记录耗材/试剂批号。
- R04：通道交叉换位（同一样本走两个通道）；检查接线、零点与量程。
- R05/R11：增加独立重复与平行样本；随机化分组与测量顺序；补基线。
- R06/R07：重复相同时间窗并插入空白/标准样监测漂移；对照与处理交替测量。
- R08：在拐点 x 附近把步长缩为当前最小步长的 1/3，两侧各覆盖 2~3 个新步长。
- R09：加入空白/漂移监测序列，记录零点与校准时间；处理组与对照组斜率对比。
- R10：补足到 ≥ max(3, `min_replicates`) 个真正独立的重复。
- R12：按原条件盲法复测（每点 n≥3），并记录是否与设备换档或校准重合。

## 4. 诚实状态（status / status_reasons）

- `insufficient_data`：没有任何数值读数（`summary.n_points_analysed == 0`）。
- `partial`：以下任一成立，并在 `status_reasons` 逐条写明：
  - 未识别到对照组；
  - 存在 `R12_UNEXPLAINED` 候选（有异常未被任何维度/规则覆盖）；
  - 存在 `R10_REPLICATE_SHORTFALL` 候选；
  - 存在无对照的小表范围（只做了同侪比较）；
  - 存在 `unit_unrecognized` 或 `sentinel_suspect` 质量项。
- `complete`：有数值读数且以上均不成立，理由为“所有分析序列与分组均返回趋势、异常筛查、排序后的原因候选、可执行复核步骤与下一轮建议”。

## 5. 确认项（confirmation_items, CF-xx）

`{id, item, why, owner, priority, blocking}`（`blocking = priority == 'high'`）：

- 有原因候选时：由领域专家确认因果解释（high，blocking）。
- 有单位换算/未知单位时：确认单位口径与换算系数（medium，data owner）。
- 始终：确认阈值设置适用于本实验体系（medium，data analyst + domain expert）。
- 无对照时：确认是否确实没有对照（high，blocking；可能是命名未含关键词，可在 `control_names` 标注）。
- 始终：任何涉及设备操作（降增益/扩量程、换通道、拆装传感器）的复核步骤须先由设备负责人确认安全边界（medium）。
- 始终：涉及人/动物样本、危险试剂或伦理审批时本 Skill 不生成操作建议，须走机构审查（low）。

## 6. 不确定性与异常处理

- `uncertainties`：缺测/哨兵比例（>5% 标 medium，否则 low）、饱和点（high）、单位歧义、无对照（high）、孤立异常、拐点位置只在采样点、短序列功效、组内重复不足、小表无对照范围等。
- `limitations`：仅支持表格/序列数值；XLSX 日期为序列号；规则库不含文献/机理推断；阈值未针对体系校准；拐点需复核；无对照/无长序列/单位歧义时追加对应限制。
- `basis_and_risks.anomaly_handling`：固定给出 6 类情形的处理与残余缺口（缺失、哨兵、饱和、单位不一致、对照缺失/重复不足、未聚类孤立异常）。

## 7. 因子/设计对比与注释链接驱动的复核与建议（v3）

- 因子对比只做假设排序，不新增独立原因规则编号；其结论通过 `factor_analysis.verdict_counts`、证据 `kind=factor_comparison`、五段叙述与 `report.md` 第 15 节对外呈现：
  - `level_difference`（共享区组上方向一致且符号检验 p<0.05）：提示水平间存在稳定差异。若该因子来自注释表推断链接（`annotation_links` 的 `numeric-suffix`/`row-order` 等），须在 `uncertainties` 与 `confirmation_items` 中要求先核对分组/编号；复核步骤建议按水平分层复核原始记录、确认分组变量无误后再解释为主效应。
  - `block_specific_outlier`（个别区组差值离群）：不当作主效应；`异常点` 叙述追加「区组特异离群」段，列出 `FC-xx`、离群区组 x 与差值、两侧行号；复核步骤优先回到该区组原始记录（对应行号）核对录入/操作异常，下一轮实验建议在该区组上补重复或盲法复测。
  - 注释链接（`metadata_link`）：`n_metadata_tables>0` 时，若某链接为推断方法（非 `dim-id`），在 `uncertainties` 写明链接方法、链接数、`fields_added` 与 caveat，并在确认项中请实验者核对该元数据分组；`five_sections["复核步骤"]` 与 `next_experiments` 附带核对元数据分组的条目。
- 表级 `single_value_per_sample`（每个分组只有 1 个读数且组数 ≥4）：`data_quality.flags` 只记 1 条 scope 级标记（含 `n_groups`、`group_ids[:12]`、`min_replicates` 与说明），不再逐个分组产生 `replicate_shortfall`；此时不做样本内趋势，改由因子/设计对比给出配对或分组水平差异；`status_reasons` 与 `uncertainties` 说明单值表的功效限制。
- 前述 R01–R12 规则、复核步骤模板与状态规则保持不变；因子对比与注释链接为补充证据，不改变 `status` 的诚实判定口径（数据完整、有对照且无未解析材料才可能 `complete`）。
