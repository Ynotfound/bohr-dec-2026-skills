# 统计方法、效应量与区间口径

`scripts/statlib.py` 用纯标准库实现下列分布与检验（正态/ t / 卡方 / F 分布的分位数与尾概率、不完全贝塔/伽马函数等）；`scripts/analyze.py` 负责按假设检验结果自动选择主方法并组织输出。实施细节如下，所有阈值以命令行 `--alpha`（默认 0.05）为准。

## 1. 通用口径

- 显著性判定：`p_value < alpha` 为显著（用未舍入的原始 p 比较后再回填）；输出数值四舍五入到 6 位小数或 6 位有效数字（`_round`），复核脚本按 2e-4 相对容差比对，避免显示舍入误判。
- 置信水平 95%。均值类区间用 t 分布或非中心 t；比例用 Wilson 与 Clopper-Pearson；相关用 Fisher z；Bootstrap 为百分位法，固定种子 20261224，常规 1000 次（重活/多组效应量 CI 用 400 次），结果完全可复算。
- 多重比较：每个检验族同时计算 Holm（主，控制 FWER）与 Benjamini-Hochberg（次，FDR）校正 p 值；结论以 Holm 为准，`primary` 上写 `p_adjusted_holm/p_adjusted_bh/significant_holm`；族内各条目给 `p_raw/p_holm/p_bh/reject_holm_0.05`。
- 数值异常保护：组内方差为 0、样本量不足（如每组 <2、总 n<5）时返回 `p_value=null` 与中文 `note`，不崩溃、不编造 p。

## 2. 描述统计

- n=非缺失观测数；sd 为样本标准差（ddof=1）；se=sd/√n；均值 95% CI = mean ± t(0.975, n−1)·se；分位数用线性插值（R type 7）；偏度/峰度为矩估计，`kurtosis_excess` 为超额峰度；另有 10% 截尾均值、CV、IQR、极差、离群计数。分类变量给频数、占比、n_levels、n_missing（缺失不计入任何水平）。

## 3. 假设检验与检验选择

正态性：每组/每变量用 Shapiro-Wilk（3≤n≤5000）；n>5000 用 D'Agostino K²；n<3 记 `test="none"` 视为“未证实正态”。**p≥α 只表示未拒绝正态，不是证明正态**。方差齐性：Levene（以中位数为中心，即 Brown-Forsythe），另报组间标准差之比（>2 写入 caveats）。

### 两组比较（factor 两水平 × 数值 outcome）

| 条件 | 主方法 | 次要对照 |
| --- | --- | --- |
| 两组正态均未拒绝 且 Levene p≥α | Student 独立样本 t（合并方差） | Welch t、Mann-Whitney U |
| 两组正态均未拒绝 且 Levene p<α（或无法检验） | Welch t | Student t（标注前提不满足）、Mann-Whitney U |
| 非正态 且 两组 n≥30 | Welch t（CLT 近似） | Student t、Mann-Whitney U |
| 非正态（或 n<3 无法证实）且 至少一组 n<30 | Mann-Whitney U | Student t、Welch t |

### 多组比较（k≥3）

| 条件 | 主方法 | 事后两两比较 |
| --- | --- | --- |
| 各组正态均未拒绝 且 Levene p≥α | 单因素 ANOVA | Welch t + Holm/BH |
| 正态未拒绝 且 Levene p<α | Welch ANOVA | Welch t + Holm/BH |
| 非正态 且 最小分组 n≥30 | Welch ANOVA | Welch t + Holm/BH |
| 非正态 且 最小分组 n<30 | Kruskal-Wallis | Mann-Whitney U + Holm/BH |

- 所有候选方法都会算出并放在 `secondary` 中供对照；`method_selection.reason_zh` 写明选择依据（哪些 p 值触发了何种选择）。
- 事后比较族：`posthoc:<factor>:<outcome>`；每个配对给 `p_raw/p_holm/p_bh/significant_holm`，参数法附带均值差及 Welch 95% CI，秩方法附带 rank_biserial_r 与 Hodges-Lehmann 位移（及其 Bootstrap CI；当 `n1×n2 > 4000` 时只给 HL 点估计，并在 `ci.hodges_lehmann_ci_note` 说明已跳过 Bootstrap）。
- `group_summary` 给每组 n、mean、sd、se、ci_95_mean、median、q1、q3、min、max、skewness。

## 4. 效应量（与设计匹配）

- 两组参数法：**Hedges g**（含小样本校正 J，主效应量）、Cohen d、合并标准差、均值差；g/d 的 95% CI 用非中心 t 反解（非中心 t CDF 用向下递推的泊松-贝塔级数：一次 `betainc` + O(emax) 对数项，按峰值对数概率 −45 截断；分位数 `_solve_nc` 先扩区间定界再二分，`tol=1e-7`；事后两两比较同样调用 `cohens_d(with_ci=True)` 给出 Hedges g 的非中心 t 95% CI（`hedges_g_ci_95`、`effect_ci_method="noncentral_t"`），`cohens_d_point` 保留为只需点估计的工具函数）；粗分 |g|<0.2 可忽略、<0.5 小、<0.8 中、其余大。方向：第一组减第二组（按分组自然顺序，标签写入 `direction`）。
- 两组秩方法：rank-biserial r（=2·U1/(n1·n2)−1，正=第一组偏大）、Hodges-Lehmann 位移（两两差值中位数）、AUC。
- 多组：主方法为 ANOVA 时 η²（副 ω²），Welch ANOVA 时 ω²（副 η²），Kruskal-Wallis 时 ε²=H/(n−1)（含结校正的 H、df）；粗分阈值 <0.01 可忽略、<0.06 小、<0.14 中、其余大。k≥3 时主效应量另给百分位 Bootstrap 95% CI（`effect_size.ci_95`、`ci_for` 指明对应效应量、`ci_method="percentile_bootstrap"`、`bootstrap_reps=min(boot, 400)`，随机种子由 `BOOT_SEED` 与 factor/outcome 派生），`interpretation_zh` 与 `interpretation_zh.summary` 同步带出该区间。
- 配对：Cohen dz=均值差/差值 sd 及 CI；差值均值 t 法 CI 与 Bootstrap CI；Wilcoxon 时附 rank_biserial_r、零差值剔除数。
- 相关：r 或 ρ（主）、r²、|r| 粗分 <0.1/0.3/0.5 可忽略/小/中/大。
- 列联表：Cramér's V 与偏倚校正 V（Bergsma 校正），按 Cohen w 口径结合 df\*=min(R,C)−1 粗分；2×2 另给 Fisher OR、Haldane 校正 OR 及 95% CI。
- 比例：样本比例、Cohen h（相对 p0）、Wilson 与 Clopper-Pearson 区间。
- 回归：R²、校正 R²、整体 F 与 p、Cohen f²=R²/(1−R²)、残差 sd、各系数 t/p/CI/标准化 beta/VIF。

## 5. 相关与回归

- 相关（成对完整个案 n≥3）：两变量正态性均未拒绝 → Pearson 为主；否则 Spearman 为主；两者都算，另附 Kendall tau-b（Fenwick 树按 x 升序分组统计一致/不一致对，O(n log n)，含并列校正，与 O(n²) 定义在含并列数据上一致）。主相关给 95% CI（Pearson 用 Fisher z；Spearman 用 Fisher z 近似）。Pearson 与 Spearman 相差 >0.15 或符号相反时写入 caveats（提示离群点/非线性）。同时给 OLS 斜率与截距。
- 回归（OLS，成对/多变量完整个案，n>预测变量数+1 且 n≥5）：目标变量先匹配常见响应列名（strength/score/y/target/response/outcome/产率/yield/price/销量 等，其中 `y` 按独立词元匹配），其中任务也点名的优先；其次取任务提及的数值列；再否则取最后一个数值列。预测变量最多 10 个（任务提及列优先），多预测变量时计算 VIF。必须检查并写入 caveats：残差正态性、异方差代理（|残差| 与拟合值的 Spearman）、VIF>10、|残差|>3·sd 的观测数、n 小于参数个数 10 倍。预测变量共线导致设计矩阵奇异时返回 `status="failed"` 与原因，不伪造系数。回归成功后另生成残差 vs 拟合值散点图（`purpose="regression_residual"`、`chart_type="residual_vs_fitted"`），点围绕 y=0 随机分布提示线性设定合理，漏斗形提示异方差、弯曲趋势提示遗漏非线性项、远离点提示强影响观测，与残差正态性和异方差代理检验互证。

## 6. 配对设计

- 列名配对：识别 pre/before/baseline/前/基线/t0/visit1/week0/w0 与 post/after/followup/后/随访/t1/visit2/week1/w1 前缀或后缀，其余部分相同者成对（`find_pairs`）；任务含“配对/前后”或只找到唯一一对时自动做配对分析。
- 分析单位是差值（post−pre）：差值正态或 n≥30 用配对 t 为主（附 Wilcoxon），差值非正态且 n<30 用 Wilcoxon 符号秩为主（附配对 t 对照）；Wilcoxon 剔除零差值并记数。Wilcoxon p 值：非零差值 n≤30 时用精确条件分布（把平均秩乘 2 后用动态规划枚举 2^n 个符号分配，含并列秩；已用穷举验证），n>30 用带并列校正的正态近似；注意 scipy 在含并列秩时沿用无并列秩表，数值可能略有差异。给差值均值、中位数、t 法 CI、Bootstrap CI、dz 及其 CI 与粗分。

## 7. 列联表与比例

- 列联表（两分类变量，n≥5，行×列 ≤60 格）：R×C 用 Pearson 卡方；2×2 且 n≥40 且最小期望频数≥5 用 Yates 校正卡方（Fisher 作次要）；2×2 且最小期望<5 或 n<40 用 Fisher 精确检验为主。报告期望频数<5 的格子百分比与相应 caveats（>20% 提示卡方近似不可靠），并给行比例。
- 比例（二分类 0/1 变量，n≥3）：对 p0 的双侧二项精确检验（p0 默认 0.5，可从任务文本 `p0 = 60%` 读取）；Wilson 与 Clopper-Pearson 95% CI；n<30 写入保守性 caveat。0/1 列在任务含比例/率/responder/success/阳性/死亡/感染/passed 等意图时自动运行。

## 8. 多重比较族

| 族 | 成员 |
| --- | --- |
| `group_outcome_tests` | 每张表各 outcome 的两组/多组主检验 |
| `posthoc:<factor>:<outcome>` | 多组检验的两两事后比较 |
| `correlations` | 全部相关分析 |
| `paired_tests` | 全部配对检验 |
| `categorical_associations` | 全部列联表检验 |
| `proportion_tests` | 全部比例检验 |

`finalize_families` 在 `multiple_comparisons` 写出每族条目（ref、label、p_raw、p_holm、p_bh、reject_holm_0.05），同时把校正结果回填到每个分析的 `primary`。

## 9. 敏感性与稳健性

- 组间比较（两组与多组）：`sensitivity.exclude_extreme_outliers_3iqr`（剔除该 outcome 的 3×IQR 极端行后按同一主方法重跑）与 `sensitivity.include_exact_duplicates`（把整行重复放回重跑），各给 excluded_rows、n_used、statistic、p_value、significant；用来说明结论是否被极端值或重复记录左右。
- 所有分析的 `caveats` 汇总进 `data_quality.flags` 与 `interpretation_zh.caveats`，并在 `build_*_zh` 的中文解读中带出关键句。

## 10. 结果解读模板

- 每条分析生成 `interpretation_zh`：方法选择理由 → 统计量/p/效应量及 CI → 是否显著 → 粗分大小 → 局限（相关不等于因果、配对前后差异可能来自时间趋势/练习效应、列联表不能判断先后、观察性回归系数不是因果效应、区间不是个体取值范围）；多组主效应量的 Bootstrap CI 与显著事后配对的 Hedges g 95% CI 同时写入对应解读文本。
- `interpretation_zh.ci_meaning` 明确 95% CI 的重复抽样含义；`statistical_vs_practical` 区分统计显著与实际/临床意义；`summary` 概括分析数、最突出结果、多重比较与人工复核数量；`findings` 逐条列出。
- 顶层 `method_selection` 以 `by_analysis` 汇总每个分析的 `{type, primary_method, method_selection, model_formula}` 并附 `rule`，与各分析内的 `method_selection.reason_zh` 对应，便于按顶层字段核对方法选择依据。
- 不适用/需人工：分层/整群抽样、重复测量>2 次、生存数据、混杂调整、单位冲突、哨兵值、缺失>40% 等只在 `manual_review`/`limitations` 如实标注，不擅自套模型。

## 11. 自测与核验

- `scripts/verify_result.py --crosscheck` 会从 `cleaned_data` 重建组数据并复算 t/Welch/Mann-Whitney/ANOVA/Kruskal、相关、OLS、配对/Wilcoxon、列联表/Fisher、比例/Wilson 与描述统计，与 result.json 比对；`--rerun` 重跑整条管线逐字节比对结果与图表，验证确定性；v4 另校验顶层 `method_selection`（by_analysis 覆盖全部分析 id、主方法与 `primary.method`/`model.method` 一致、各分析 `reason_zh` 非空）、多组 `effect_size.ci_95` 顺序与 `ci_for` 指向、事后 `hedges_g_ci_95` 顺序与对 `hedges_g` 的覆盖。
- `scripts/baseline_naive.py` 仅用于演示对照（把缺失当 0、直接两两 Student t、不检查假设、不换算单位等朴素做法），不参与正式结果生成。`scripts/contrast.py` 是面向评审的同数据对照脚本：输出独立的 `baseline_contrast.json`（12 个维度 + 逐分析 naive vs skill p 值），naive 端是脚本模拟的捷径做法，不是官方基线 Agent 的原始输出，也不参与 `result.json`。

## 12. 实现性能与确定性（v4）

- `noncentral_t_cdf`：t>0 用 Lenth AS 243 泊松-贝塔级数，不完全贝塔项由高起始项向下递推（1 次 `betainc` + O(emax) 对数空间项，按峰值对数概率 −45 截断），与逐项调用 `betainc` 的参考结果最大偏差 < 1e-13，约快 8 倍（`t=0` 直接返回 `Φ(−nc)`，负 t 用对称式）。
- `_solve_nc`：在 nc 上先按步长倍增定界再二分（`tol=1e-7`），`noncentral_t_cdf(t, df, nc)=target` 回代误差 < 1e-8；`noncentral_t_ci` 由它反解两侧端点。
- `cohens_d_point(x, y)` 保留为只需点估计的工具函数（`ci_95=None`、`ci_95_g=None`、`ci_method="not_computed"`）；正式分析（两组主效应与事后 Hedges g）统一调用 `cohens_d(with_ci=True)` 给出完整非中心 t CI。
- `kendall_tau_b` 用 Fenwick 树按 x 升序分组统计一致/不一致对（O(n log n)），并列修正与 z 近似公式不变；n=1030 实测约 0.005 s。
- v4 多组效应量 CI 由 `_boot_k_effect` 调用 `bootstrap_ci`（百分位法，固定种子 `BOOT_SEED + hash(factor|outcome)`，次数 `min(boot, 400)`），单次计算不拖慢主流程。
- `dataclean._stable_float` 将数值列统一到与 JSON 一致的 6 位精度/6 位有效数字，`verify_result.py --crosscheck` 在含并列秩/重复显示值时不再因内存浮点与序列化差异误报（UCI 风格 iris 复算 706 项检查 0 失败）；表头单位标签归一与哨兵极端门控见 `references/cleaning.md` 第 6/7 节，UCI 风格 concrete/iris/wine 实测无 999 误报。
- 大样本保护：HL 位移的 Bootstrap CI 仅在 `n1×n2 ≤ 4000` 时计算；`_fmt_p` 对下溢 p 输出 `<1e-300`。
- 整数编码分组列（0/1/2、1/2/3 等 3–10 个整数水平）在无分类因子且任务含比较语境时由 `_promote_coded_factor` 提升为分组因子（见 `references/cleaning.md` 第 2 节）。
- 每份 `result.json` 带 `artifacts`（产物 bytes/sha256，仅相对路径）与 `self_check`（逐表行数恒等式 + 8 项质量检查），`verify_result.py --rerun` 对这两节同样逐字节比对；千行级、几十项分析的自造样例 `run` 约 1–2 s（组间效应极端分离时数十个事后非中心 t 区间约 5 s），`--crosscheck` 约 1–2 s。
