# 规则与统计定义（experiment-anomalies）

本文件说明 `scripts/tables.py`（读表与单位）与 `scripts/engine.py`（统计与判定）里实际执行的规则。所有阈值都写在 `engine.DEFAULTS` 中，可由 `case.json` 的 `options` 覆盖；覆盖后的值记录在 `result.json` 的 `options_used` 与 `experiment_plan.parameters`。

## 1. 读表（tables.py）

- **CSV/TSV/分号/竖线分隔**：自动嗅探分隔符；跳过空行与 `#` 注释行（注释记入 `notes`）；第一条非注释行作为表头，`header_line` 记录物理行号；每行带 `_row`（物理行号）与 `_data_index`（数据行序号）。
- **XLSX**：纯标准库（`zipfile` + `xml.etree.ElementTree`）读取 `sharedStrings`、内联字符串、布尔、数值与多工作表；**日期保持 Excel 序列号**，不自动转日期。
- **JSON 布局**：记录列表、`{columns, rows}`、`{series: {name: {x/time/t/cycle, y/value/values, unit, sample, batch, channel, group, replicate}}}`、`{sheets: {...}}`，以及键为 `data/records/rows/tables/items` 的包装对象。
- **曲线/轨迹数组展平**（v5，`deep_json_tables`）：
  - 字典中一个严格单调的数值数组 + 同级的“字典值均为等长数值列表”（如 `{x:[...], traces:{trace_01:[...], ...}}`）→ 合并为一个宽表（首列 x + 各 trace 列），不再把 x 数组当成独立序列；
  - 字典的值均为“含等长数值数组的记录”（如 `{C1:{sample, batch, x:[...], y:[...]}, ...}`）→ 合并为“元数据 + x + 指标”长表，外层键保留为 `series` 列；
  - 记录列表中每条记录带元数据与等长数值数组（如 `[{name, estimator, split, x:[...], y:[...]}, ...]`）→ 展平为“元数据 + x + 指标”长表（元数据逐点重复）；`x_column/y_column` 等 `*_column`/`*_columns` 标签键不进入数据列；x 列按 `x/t/ts/time/epoch/index/step/disp/displacement/deflect/strain/wavelength/freq/angle/dose/concentration/voltage/temp/...` 等名称（或 `*_x`/`*_t` 后缀）在所有记录中共同出现者识别，找不到时合成 `x_index`；
  - 不满足上述形状时退回逐数组递归抽取（矩阵、`{cols, values}`、`{columns, rows}` 等原有分支不变）。

- 列名去重（重名追加 `__2`）；列画像最多扫描前 200000 行。

### 1.1 列角色识别（detect_roles）

- 带括号或尾缀单位：`load (kN)`、`load_kN`、`load/kN`、`load kN`、`load-kN`；单位尾缀为单字母时，只有基名包含指标线索词（strain/force/load/temp/time/displacement/reading/measure/score/…）才拆为单位。
- 角色关键字（按优先级 unit → flag → replicate → time → sample → batch → channel → group）：
  - time（强）：time, timestamp, t, x, cycle, step, epoch, iteration, iter, round, row_index, point_index, x_index, index, idx, 时间, 周期, 轮次, 步, 序号；time（弱）：split, fold, dose, concentration, conc, period, date, day, week, month, 采样点, 时间点；`Unnamed: 0`（pandas 行号列）按弱 time 处理
  - sample：sample, specimen, object, subject, id, name, 样本, 样品, 试件, 试样，以及 estimator, model, method, algorithm, pipeline, approach, classifier, regressor, variant, implementation, trace, curve, series, factor, level, category, 模型, 估计器, 方法, 曲线, 序列
  - batch：batch, lot, run, plate, 批次, 批
  - channel：channel, chan, ch, sensor, gauge, probe, station, well, position, site, electrode, detector, 通道, 测点, 传感器, 孔位, 位置
  - group：group, condition, treatment, arm, class, label, cohort, split_name, genotype, 组别, 分组, 处理, 条件, 类别, 类型, 实验组, 对照组
  - replicate：replicate, rep, repeat, trial, repetition, rep_id, 重复；unit：unit, units, 单位；flag：flag, status, quality, note, notes, remark, comment, 备注, 标记
- **按数据形态复核**（v5）：先对每列做 `column_profile`（除原有计数外新增 `all_integer`、`n_distinct`（上限 513）、`monotonic_up`、`monotonic_down`）。
  - 维度名（sample/batch/channel/group/replicate/unit/flag）但数值占主导（numeric≥1 且 numeric_fraction≥0.6）的列：去掉尾部编号后（`trace_001`→`trace`）若有 ≥2 个数值列共享同一主名，则一律改判指标（宽表 `trace_001..197` 等）；否则仅当 `all_integer` 且满足（group：`n_distinct≤12` 或 `n_distinct≤20%` 数值格；flag：`n_distinct≤8`；其余不限）时保留为维度，否则改判指标（如 `sample` 列存放非整数读数的宽表）。
  - time 类列：数值占主导 → 强名优先于弱名，再按列序选 1 个作为 `roles['time']`；其余 time 类数值列若为整数且 `n_distinct≤12` 改作 group，否则作指标（不再无声进入 other）；非数值占比 ≥0.5 的 time 类列在无 group 时降为 group，否则进 other。
  - sample 冲突消解：按优先级 sample/specimen/subject（0）> estimator/model/method/…（1）> trace/curve/series（2）> id/name（3）> 其他（4）保留 1 个，同优先级按列序；其余维度按“精确角色名优先、先到先得”。
  - 无 time 列且数值指标 ≥2 时：若存在严格单调（`monotonic_up` 或 `monotonic_down`）、数值点数 ≥3 且无哨兵的指标候选列，则“轴名像轴”（`_AXIS_WORDS`：x, disp, displacement, deflect, extension, stroke, position, pos, coord, coordinate, distance, depth, wavelength, wavenumber, freq, frequency, angle, dose, concentration, conc, voltage, potential, temp, temperature, strain 及中文同义词；或 `c1/v1/col1/x1/y` 这类通用名）的列优先，仅当表中不存在任何维度列（`sample/batch/channel/group/replicate`）时，才以位于首列且指标数 ≥3 的首个严格单调列作为共享 x 轴（`roles['time']`），有维度列时不会把首个严格单调指标列误选为轴；因此 `disp_mm, trace_001..197` 得到 1 条 x 列 + 197 个指标序列，而 `Sample, trace_001..197` 保留 `Sample` 为样本维度、全部 trace 为指标。
  - 其余数值占主导列 → 指标列（metrics），按“基名含指标线索词优先 → numeric_fraction 降序 → 原始列序”排序；无角色且非数值占主导的列进 `other_columns`。

### 1.2 数值解析与单位换算（parse_number / normalize_unit）

- 支持 Unicode 负号 `−`、千分位逗号、前后空白、尾随单位（如 `12.5 kN`）、百分比。
- 缺失记号：空串、NA、N/A、NaN、null、none、--、-、?、…（不区分大小写）→ 记 gap。
- 哨兵值：`-999`、`-9999`、`9999`、`-99999`（数值精确相等）→ 记 `sentinel_suspect` gap，原始字面量保留供复核，不参与统计。
- 单位表（75 个别名，9 个量纲）换算到各量纲的规范单位，记录 `factor` 与 `offset`：

| 量纲 | 支持单位（示例） | 规范单位与换算要点 |
| --- | --- | --- |
| 应变 strain | ue/με（微应变）、me/mε（毫应变）、strain、% | 乘法到规范应变（微应变 1e-6，毫应变 1e-3，% 0.01） |
| 长度 length | um/µm、mm、cm、m、nm | 乘法到规范长度 |
| 温度 temperature | degC/℃/°C、K | K → degC 为仿射 −273.15 |
| 电压 voltage | V、mV、uV/µV | 乘法 |
| 时间 time | s、ms、min、h | 乘法 |
| 角度 angle | deg/°、rad | 乘法到弧度 |
| 压强 pressure | Pa、kPa、MPa、bar、psi | 乘法到 Pa |
| 力 force | N、kN、mN、lbf | 乘法到 N |

- 单元格自带单位（如 `12.5 kN`）会覆盖表头单位并记入 `unit_normalization.notes` 与序列 `unit_mixed`；不认识的单元格单位记 `unit_unrecognized` 并沿用表头单位。
- 换算后的数值写入 `y_value`（规范单位），原始字面量写入 `y_raw`，两者都保留。
- `%` 按列语义解析（`resolve_unit`）：普通百分比列（`recovery (%)`、`yield (%)` 等）保持 `percent`（factor 1.0），不乘 1e4；仅当列名/基名含 `strain`、`应变` 等应变语义时才按应变百分比 ×1e4。`normalize_unit('%')` 仍返回应变百分比（兼容旧接口）。

## 2. 序列拆分（build_series）

- 拆分键：`(来源文件, 工作表, 指标列, sample, batch, channel, group, replicate)`。
- x：time 列为数值列时逐行解析（非数值记 `x_not_numeric` gap）；否则用 `_data_index` 行序号，`x_kind` 标为 row index。
- 点按 `(x, 行号)` 排序；同一序列 x 重复时记 `duplicate_x` 质量标记并保留两点。

## 3. 序列统计（analyze_series）

- **趋势**：Theil–Sen 斜率（≤300 点用精确成对斜率中位数，>300 点用分块中位数近似，`trend.method` 注明），截距取 `median(y - slope*x)`；Mann–Kendall 检验（含并列校正的 S、方差与 Z，p 用 `erfc` 正态近似）；`significant = p < mk_alpha`（默认 0.05），方向 `increasing/decreasing/flat`（未显著统一记 `flat`，汇总在 `summary.trend_counts.flat_or_ns`）。报告 `slope_per_x`、`total_change = slope * (x_max - x_min)`、`mk_S/mk_Z/mk_p`。
- **拐点 / 阶梯检验（change_point_test，趋势稳健）**：
  - 先把饱和点排除；对每个切分点 k（两侧各 ≥3 点）分别拟合两段 Theil–Sen 直线，计算切分中点 `x_mid=(x_k+x_{k+1})/2` 处的外推跳跃 `jump = (a_R + b_R*x_mid) - (a_L + b_L*x_mid)`；
  - 噪声尺度 `sigma_noise` 取一阶差分斜率的中位数绝对偏差 `1.4826*MAD(diff)/sqrt(2)`（对单个台阶或单个离群点稳健；为 0 时退回残差稳健 sigma）；
  - 杠杆 `lev = Σ_side [1/m + (x_mid - xbar)^2/Sxx]`，`z = |jump| / (sigma_noise*sqrt(lev))`，原始 p = `erfc(z/sqrt(2))`；
  - 取 |z| 最大的切分点，p 乘以切分点个数做 Bonferroni 校正；`significant = p_adj < change_point_alpha`（默认 0.01）。外推差 `|jump| ≤ max(1e-12, 1e-6×(y 最大值−最小值))` 视为数值零，直接令 `z=0, p=1`（避免零噪声拟合的浮点残差被放大成显著拐点）。
  - 纯单调趋势因两侧直线各自跟随趋势，jump ≈ 0，不会像原始 Pettitt 那样“逢趋势必报拐点”。点数 < max(6, min_change_points) 或 > max_change_points 时跳过并记录 `reason`。`engine.pettitt` 作为经典实现保留，但不参与判定。
- **残差与尺度**：`resid_i = y_i - (a_ts + b_ts*x_i)`；排除饱和点后的残差中位数 `med_res`、MAD `mad_res`、`sigma = 1.4826 * mad_res`；噪声地板 `tol = max(1e-12, 1e-9×(y 最大值−最小值))`：`sigma ≤ tol`（完美直线、解析生成列、四舍五入的确定性列等只剩浮点噪声）时按零噪声处理，`scale_zero=True`，`sigma_eff = robust_sigma(resid)`（IQR/1.349 → 平均绝对偏差）；若 `sigma_eff ≤ tol` 则令 `sigma_eff = 0`（不再退回 `robust_sigma(ys)`，避免把微小或零 MAD 放大成虚假的 modified z）；同时记录 `zero_residual_mad` 标记。
- **饱和判定（先于异常判定）**：把连续相同读数（容差 `1e-9 * 极差`）分段；长度 ≥ `saturation_min_run`（默认 3）且取值等于序列最小值或最大值 → 全部标 `saturated`；整条序列恒定且点数 ≥ `min_series_points` 同样标记；若设置了 `sensor_range=[lo, hi]`，精确落在边界上的点也标 `saturated`。饱和点不参与异常候选、不参与残差尺度，行号保留在 `data_quality.flags`。
- **平台期**：在 `plateau_frac_range`（默认 0.05）倍极差带宽内的连续段，输出 `x_start/x_end/y_median/from_row/to_row`。
- **异常点（双通道）**：
  - modified z：`mz = 0.6745 * (resid_i - med_res) / mad_res`（仅当 `1.4826*mad_res > tol` 时用 `mad_res`；否则用 `sigma_eff/1.4826`，`sigma_eff=0` 时 modified z 不启用，只靠局部偏离通道）；`|mz| > modz_threshold`（默认 3.5）命中。
  - 留一局部偏离：邻域取序列索引 `[i-w, i+w]`（`local_window` 默认 3）内除自身以外的**非饱和点残差**；`local_resid = resid_i - median(邻域残差)`；`local_ratio = |local_resid| / sigma_eff`；当 `local_ratio > local_ratio_threshold`（默认 5.0）且符号与 `resid_i - med_res` 一致（或 sigma_eff=0 时无界）命中。
  - 两者任一命中即为异常；`score = max(|mz|, 0.7*local_ratio)`（无界记 99）；`severity = high` 当 `|mz| >= 5` 或 `local_ratio >= 10`，否则 medium。

### 3.1 整曲线同侪筛查（series_peer_outliers，v5）

- 目的：宽表每条曲线是独立序列时，逐点去趋势残差只能发现“曲线内”跳点，发现不了“整条曲线偏高/偏硬/偏软/峰位异常”。对 `series_results` 按 `(source, sheet, 指标主名)` 分组（指标主名=去尾号小写，`trace_001`→`trace`），组内序列数 ≥8 才筛查。
- 特征（每条曲线）：`peak_y`（最大 y）、`peak_x`（峰值对应 x）、`features.peak_row`（峰值所在物理行）、`median_y`、`slope_per_x`（Theil–Sen 斜率）。
- 留一法打分：对第 i 条曲线，用同组其余曲线计算中位数 `med` 与 `MAD`，相对差 `rel = |v-med| / max(|v|, |med|)`；`MAD>0` 时 `modified_z = 0.6745*(v-med)/MAD`，需**同时**满足 `|z|≥4` 与 `rel≥10%` 才标记（同侪高度一致时 1–2% 的微小差异不会因 MAD 极小被放大误报）；`MAD=0` 时改用 `rel > 5%` 标记（`modified_z: null`）；绝对差 ≤1e-9 量级的纯数值噪声不标记。
- 输出：顶层 `series_outliers[]`（按 `n_flags` 降序、最大 |z| 降序、`series_id` 升序，最多 12 条），每条含 `kind='series_peer'`、`peer_group`、`source/sheet/baseline/x_column`、`n_peers`、`series_id`、`metric`、`dims`、`n_points`、`features{peak_y, peak_x, peak_row, median_y, slope_per_x}`、`flags[{feature, value, peer_median, peer_mad, modified_z, rel_gap}]`（最多 4 个；`rel_gap` 为对称相对差）、`n_flags`、`severity`（最大 |z|≥8 为 high，否则 medium）、`note`。
- `summary` 增加 `n_series_outlier_groups`（参与筛查的组数）与 `n_series_outliers`（标记条数）；`change_log` 增加 `peer_screen` 步骤；存在筛查组时 `limitations` 追加方法/边界说明，有标记时 `uncertainties` 追加 `{topic: "series_peer_outliers"}`；五段「异常点」增加「整曲线同侪离群」段（含峰值行），「复核步骤」增加同侪离群曲线复核条目。
- 定位：筛查只作复核线索，不写入 `anomalies`、不改变统计、不生成原因规则；不同量纲或 x 范围的曲线不跨表比较。

## 4. 短序列 / 组内重复（analyze_tabular）

- 点数 < `min_series_points`（默认 4）的序列不单独做趋势，按 `(来源, 工作表, 指标, sample, batch, channel, group)` 汇总为一组重复值。
- 每组输出 `n_values`、`median`、`mad`、`robust_sigma`、`min`、`max`、`rows`、`is_control`。
- 组内离群：`1.4826*MAD > tol`（`tol = max(1e-12, 1e-9×极差)`）时 `|0.6745*(y-med)/MAD| > modz_threshold` → `replicate_outlier`；否则（MAD 为 0 或仅剩浮点噪声）且存在与多数值不同的读数 → `differing_replicate`（`score=2.0`，`severity=low`，提示先核对录入）。
- 重复数不足：`n < min_replicates`（默认 3）记 `replicate_shortfall` 标记（不足 2 个或全相等时也会记录）；但若某表全部分组 `n_values == 1` 且组数 ≥4（每样本/条件单读数表），改为只记 1 条 scope 级 `single_value_per_sample` 标记（含 `n_groups`、`group_ids[:12]`、`min_replicates`），不逐组刷屏。
- 对照范围（同来源+工作表+指标内）：有对照组时，`center = median(对照全部读数)`，`scale = robust_sigma(对照读数)`，为 0 时退回非对照组的组内 MAD 中位数；某组 `|组中位数 - center| > group_shift_threshold * scale` → `group_shift` 异常（`methods=[control_shift]`）。
- 无对照范围：若组数 ≥ 4，则对每组用其余组中位数做留一比较，超过 `group_shift_threshold` 倍稳健 sigma → `extreme_group`（`methods=[leave_one_out_group_median]`，`severity=medium`）。无对照范围记录在 `no_control_scopes`。
- 对照组识别：`control_names` 列表 + 默认词（control、ctrl、blank、sham、vehicle、对照、空白、阴性 等，忽略大小写）；匹配 group 或 sample 维度。

## 5. 异常归因（attribute_anomalies_by_scope）

- 在 `(source, metric)` 范围内聚类，避免不同数据集互相稀释：
  - **共享时间点**：同一 x 上出现 ≥2 条不同序列的异常 → `shared_timepoints`；含对照 → 标签 `shared_with_control`，否则 `shared_timepoint`。
  - **维度簇**：对 batch、channel、sample、group 四个维度，若某取值的异常数 ≥2 且占该范围异常总数比例 ≥ 0.6 → 生成簇（`CL-xx`），并计算 `enrichment = share / (该范围暴露序列占比)`。
- 每条异常标签优先级：`shared_with_control`/`shared_timepoint` → `batch_cluster` → `channel_cluster` → `sample_cluster` → `group_cluster`（跳过对照组）→ `isolated`。
- 异常编号 `AN-001…` 按稳定顺序分配，归因结果写入 `anomaly.attribution = {label, dimension, value, cluster_size, share, cluster_id?}`。

## 6. 证据强度（_strength）

`evidence_strength = 0.35*consistency + 0.25*coverage + 0.20*artifact_free + 0.20*control_status`，四舍五入 3 位：

- `consistency`：复现一致性（如簇覆盖 ≥2 条序列记 1.0，否则 0.6；趋势规则为多数方向占比）。
- `coverage`：涉及范围（如簇 share，或异常数/总异常数，封顶 1.0）。
- `artifact_free`：`1 - 饱和点数/总点数`。
- `control_status`：对照逻辑（对照涉及该因素记 0.2 反对；该 (source, metric) 范围内存在对照记 1.0；无对照记 0.5 或 0.3）。
- `confidence`：≥0.75 high，≥0.5 medium，否则 low。排序按 `(-evidence_strength, rule)`，编号 `C-01…`。

## 7. 确定性与可复现

- 无随机数、无时间戳参与结果（`change_log` 只记录动作与路径），字典顺序固定，ID 分配顺序固定；同一输入与阈值重复运行得到字节一致的 `result.json` / `report.md`。
- 仅用 Python 3.10+ 标准库；无网络访问；输出路径由命令行参数决定。


## 9. 适配层（`scripts/sources.py` 与 `scripts/analyze.py`）

- **材料发现**：从 `case.json` 的 `inputs/files/data/...`、同目录、`/input`、`WORKDIR`（含 `extracted/`）发现文件；跳过 `SKIP_NAMES`（case.json、task.md、SKILL.md、隐藏文件、输出目录等）；ZIP 解压到 `WORKDIR/extracted/_zip_<stem>/` 后继续解析（单文件 ≤20MB、总量 ≤100MB、条目 ≤400）。
- **读表增强**（不改变 `tables.py` 既有 API 与列角色规则，只扩充了 `_ROLE_WORDS` 同义词：如 `estimator/model/method/trace/curve/series` 归为 sample 维度，`well/position/electrode` 归为 channel，`date/day/序号/x_index` 归为 time，`genotype/strain/类别` 归为 group，`repetition/rep_id` 归为 replicate）：
  - CSV/TSV 等文本表：识别注释行、自动嗅探分隔符（`,` `;` `\t` `|`），选择最宽表头行作为表头，保留物理行号 `_row`，表头前说明写入 `notes`。
  - XLSX：共享字符串、内联字符串、多工作表、前置标题/说明行后真正的表头行；含日期序列号提示。
  - 文本：Markdown 管道表（sheet `md@L<n>`）与空白对齐数值块（sheet `block@L<n>`），无表头宽度 2 时列名为 `x,value`。
  - JSON：递归抽取 `{columns, rows}`、`{cols, values}`、记录列表、值列表字典、嵌套 traces/curves/group 数组、纯数值数组；超长文本叶子记入 notes。
  - MATLAB：`.m` 矩阵赋值（sheet `matlab:<name>`）；MAT v5/v6 的数值矩阵/向量（含 zlib 压缩元素，列主序转置，sheet `mat:<name>`）；v7.3/HDF5 或纯 struct/cell 仅记提示（可选 scipy 已安装时才尝试）。
  - PDF 文字层（可选 pypdf/PyPDF2/fitz，否则标准库扫描 BT..ET 文本串与十六进制串）、DOCX 正文与表格文本、IPYNB 单元格文本；图片/旧版 `.xls/.ods`/二进制只记清单与转换建议。
- **表级预处理**：同名 `(source, sheet)` 自动加 `#2/#3` 后缀；无 time 列且无任何维度列时按条件注入 1 起始的行序号 `x_index`（多指标，或单指标且 8–5000 行、数值占比 ≥0.9）；`x_index` 作为 `x_kind='index'` 参与趋势/拐点分析，并在表 notes 中注明。
- **自适应性能选项**（仅在未显式指定更小值时收紧，最终值见 `options_used`；不改变任何统计定义）：
  - 设 `cp_cost = Σ_tables max(1, 指标数) × n_rows³ / 4`：`cp_cost > 1.5e6` → `max_change_points ≤ 12`、`max_slope_points ≤ 150`；`> 6e6` → `max_change_points ≤ 8`；`> 25e6` → `max_change_points ≤ 6`。点数超过 `max_change_points` 时拐点检验按既有逻辑跳过并写 `reason`。
  - 设 `est_points = Σ n_rows × 指标数`：`> 5e4` → `max_mk_points ≤ 250`；`> 1.5e5` → `max_mk_points ≤ 150` 且 `max_slope_points ≤ 80`。
  - `max_mk_points`（默认 500）：序列点数 `n > max_mk_points` 时，Mann–Kendall 检验在 `ys[::ceil(n/max_mk_points)]` 上计算，并在 `trend.method` 注明 `subsampled every k of n points (max_mk_points=...)`；Theil–Sen 斜率仍用原序列（在 `max_slope_points` 限制内）。
- **诚实状态降级**（只降不升）：存在未解析/出错材料→追加 limitation，必要时 `partial`；只有文本无表格→`insufficient_data`（仍保留文本证据与五段说明）；0 个可分析点→`insufficient_data`；无对照组、质量标记、重复不足等沿用引擎规则。
- **确定性**：结果不写时间戳、随机数或绝对工作路径（`case_file` 仅为文件名），同输入重跑字节一致。

## 10. 因子/设计对比与注释表（`scripts/factors.py`，v3 接入主流程）

### 10.1 注释表识别与字段链接

- `detect_annotation_tables(tables, roles)`：满足以下条件之一的表被判为注释/元数据表（`roles['annotation']=True`、`annotation_reason`）：
  - `wide_companion`：同源工作簿里既有宽表（指标列远多于行维度的宽表）又有以维度 id + 分类/数值元数据为主的伴随表；
  - `unit_metadata`：表内容以元数据/单位说明行为主（无时间序列结构）。
- 注释表不进入趋势/异常统计（`n_metrics`、`build_series`、`build_plan` 均排除），但在 `data_inventory` 标 `annotation: true` 并保留原因说明。
- `link_annotation_tables(anno_pairs, series_list, opts)`：按优先级把注释字段挂到序列维度上：
  1. `dim-id`：目标维度值与注释表 id 列直接匹配；
  2. `numeric-suffix`：`sample01`/`SP01`/`c01` 等尾部数字对齐注释表行序或 id 编号；
  3. `row-order`：同源同长度按行序；
  4. `index-suffix`、`id-in-label`：索引后缀或标签内嵌 id。
- 每条链接输出 `{metadata_table, metadata_sheet, method, n_metadata_rows, n_linked, target_sources, fields_added, caveat}`；`fields_added` 形如 `batch:batch`、`sample:specimen_id`。推断链接必须带 `caveat` 并写入 `uncertainties`（先核对再用于结论）。
- 结果字段：`annotation_links{n_metadata_tables, metadata_tables, links[], notes[], n_linked}`（顶层别名 `annotation`）；`summary` 增加 `n_annotation_tables`、`n_metadata_linked`；证据类型 `metadata_link`。

### 10.2 因子比较设计（`analyze(series_list, opts)`）

- 因子维度：`sample`、`batch`、`channel`、`group` 以及按 `metric` 分组的指标列；只在水平间存在**共享区组**（共享 x、宽表列索引或样本/条件组合）时比较，无共享区组则不产生比较。
- 设计类型：
  - `shared_x_blocks`：同一长表内同一 x 上不同水平成对（如长表 `estimator, split, rmse`）；
  - `cross_source_shared_x`：不同来源文件共享 x 网格；
  - `wide_columns_shared_x`：宽表各列共享同一 x 轴（每列一条序列；注释字段挂到列序列后按水平比较，如 `batch` 的 B1 vs B2）；
  - `metric_columns_shared_x`：同一宽表内不同指标列（`metric` 维度）共享 x；
  - `paired_blocks_categorical`：每个区组同时含两个类别水平（如 `sample,group,score` 中每样本在 ctrl/trt 各 1 行），按区组配对。
- 每条比较（`FC-xx`）记录：`id, dimension, levels[a, b], design, source, sheet, metric, metric_scope, x_column, n_blocks/n_pairs, mean_diff, median_diff, diff_min, diff_max, wins{a, b, ties}, sign_test_p`（两侧符号检验）、`verdict`、`block_diffs[]`；存在离群时附 `outlier_blocks[{x, diff, modified_z, rows_a, rows_b}]`（行号用于复核与 `check` 回读）。
- 判定规则：
  - `level_difference`：区组差值方向一致（多数同号）且符号检验 `p < 0.05`，且不存在主导的区组特异离群；
  - `block_specific_outlier`：差值序列中存在离群区组（MAD > 0 时用 modified z > 3.5；MAD = 0 时阈值取 `max(tol, 0.10*|其余差值中位数|, 0.05*差值极差)`），提示差异只来自个别区组（数据质量/操作异常或交互效应），不应直接当作主效应；
  - `no_detectable_difference`：其余情况（方向不一致或效应不显著）。
- 结果字段：`factor_analysis{n_factors, n_comparisons, n_notable, levels, comparisons[], comparisons_notable[], verdict_counts{}, uncertainties[]}`（顶层别名 `factor_comparison`）；`summary` 增加 `n_factors`、`n_factor_comparisons`、`n_factor_notable`；证据类型 `factor_comparison`（含 `factor_id`、`dimension`、`levels`、`design`、`verdict`、`median_diff`、`sign_test_p` 与离群块行号）。
- 叙述与报告：五段 `结果趋势` 附因子/设计对比摘要与 `FC-xx` 行；`异常点` 附「区组特异离群」段（先复核该区组原始记录）；`复核步骤`/`后续实验建议` 纳入因子驱动条目；`report.md` 增加第 15 节「因子/设计对比摘要」。
