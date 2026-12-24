# Analysis Stats · 科研统计分析与结果解读

[作品和示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/analysis-stats) · [回归测试](https://github.com/Ynotfound/bohr-dec-2026-skills/blob/main/tests/test_analysis_stats_skill.py)

## 好任务

科研数据表很少是干净的：缺失被写成 `NA`/`unknown`/空串，重复行虚增样本量，离群值把均值和方差一起拖偏，同一列混着 `mg/L` 与 `g/L`，SQLite 列声明为 `TEXT` 却存着数字。直接套检验会连环踩坑：缺失补 0、重复计两次、不查正态性与方差齐性、只报 p 值没有效应量和置信区间、多重比较不校正、没有图、也不说明为什么选这个检验。反过来，只给一串数字而不交代清洗台账、前提检验和结论边界，同样无法复核。

这个 Skill 面向隐藏的固定科研案例：读取 `/input/case.json` 与 `/input/task.md`，把清洗台账、描述统计、前提检验、假设检验、效应量、置信区间、图表、代码与中文解读写入 `/app/output/result.json`（保留 `case_id`，映射 `output_contract` 要求的全部字段，未识别字段写占位不伪造），并生成带选择理由的 SVG 图表。评分的每一栏——描述统计、推断、效应量、区间、解读、缺失/离群/重复、前提、图表选择、代码执行、数据库字段——都落到一个可运行、可独立复核的确定性输出里。

## 好作品

使用 Python 3.10+，只依赖标准库，离线运行，固定随机种子（20261224），同一输入两次运行结果与图表逐字节一致。`scripts/` 里 8 个文件：`analyze.py`（inspect / plan / run / demo，写出 `artifacts` 产物清单、`self_check` 自检与顶层 `method_selection` 方法选择汇总；多组效应量附百分位 Bootstrap CI，回归附残差 vs 拟合值图）、`dataclean.py`（加载、类型与单位推断、数值编码分类列标签归一、表头单位标签归一、缺失/重复/离群/哨兵极端门控/常量/标识列、SQLite 字段台账、`_stable_float` 数值稳定舍入）、`statlib.py`（统计函数，对照 scipy 校验 49 个量，最大偏差约 4.6e-8；Kendall tau-b 为 Fenwick 树 O(n log n)，非中心 t CDF 用向下递推、分位数用带区间二分反解，用于主效应与事后 Hedges g 的 95% CI）、`charts.py`（纯手写 SVG 与选型规则，含回归残差 vs 拟合值散点）、`contract_fill.py`（契约映射：别名表 + 关键词规则 + 嵌套/字符串/`deliverables` 容器/按文件分组契约解析，中英文标点拆分并清理 `前缀：字段`/`字段: 说明`/括号注释、对象列表保留父字段名、过滤文件名与路径词元（含 `.pdf/.png/.xlsx/.jsonl` 等），v4 新增 `method_selection`/处理策略/中文统计术语别名，v5 强化契约文本解析容错，未映射字段诚实占位）、`verify_result.py`（独立复核，含 `artifacts` 校验和、`self_check` 一致性、顶层 `method_selection` 与 Bootstrap/非中心 t 区间检查）、`baseline_naive.py`（演示用对照写法）、`contrast.py`（同数据 naive vs skill 对照）。

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/analyze.py" inspect --case /input/case.json --task /input/task.md
python3 -B "$S/scripts/analyze.py" plan    --case /input/case.json --task /input/task.md
python3 -B "$S/scripts/analyze.py" run     --case /input/case.json --task /input/task.md \
    --work /app/work --out /app/output/result.json
python3 -B "$S/scripts/verify_result.py" --result /app/output/result.json \
    --case /input/case.json --task /input/task.md --crosscheck --rerun
```

**流程**　`inspect` 看真实表结构与列角色；`plan` 按任务文本里点名的变量列出打算做的比较、相关、回归、配对、列联表与比例，供 Agent 核对后再跑；`run` 产出 `result.json`（含 `artifacts` 产物清单、`self_check` 自检与 `cleaned_data`）、`charts/*.svg` 与 `run_meta.json`；`verify_result.py` 不信任输出，从 `cleaned_data` 独立重算每项分析，核对会计恒等式（输入行数 − 重复 = 分析基数）、契约字段、图表文件与 `artifacts` 的 bytes/sha256、`self_check` 计数一致性，`--rerun` 再跑一遍逐字节比对（含 `artifacts`/`self_check`）。

**方法选择**　两组先 Shapiro-Wilk + Levene：正态且方差齐用 Student t，方差不齐用 Welch t，非正态或不满足前提改用 Mann-Whitney；三组及以上用 ANOVA / Welch ANOVA / Kruskal-Wallis，事后两两比较给出 Holm 与 BH 校正；相关按正态性选 Pearson 或 Spearman（含 Kendall 次要、Fisher z 区间）；回归给出系数、R²、F 检验、VIF 与残差诊断（含残差 vs 拟合值图）；配对按差值正态性选配对 t 或 Wilcoxon；列联表按期望频数选卡方 / Yates / Fisher；比例给二项精确检验与 Wilson、Clopper-Pearson 区间。每个检验配对效应量（Hedges g、η²/ω²/ε²、Cramér's V、rank-biserial r、Cohen's dz/h 等）与 95% 置信区间：两组与事后两两比较的 Hedges g 用非中心 t 区间（配 `hedges_g_ci_95`），多组 η²/ω²/ε² 用百分位 Bootstrap CI（上限 400 次），相关用 Fisher z，比例用 Wilson/Clopper-Pearson，配对 dz 用非中心 t；并在 `interpretation_zh` 写清结论、前提是否满足、注意事项与图表选择理由，顶层 `method_selection.by_analysis` 汇总各分析主方法与选择理由指针。详细规则见 `references/methods.md`、`references/cleaning.md`、`references/output-contract.md`。

**换材料时**　优先服从本次 `case.json` 的 `output_contract` 与 `task.md` 的问题；契约别名由 `contract_fill.py` 自动映射，未识别字段留 `not_auto_mapped` 占位并把 `status` 降为 `partial`，由 Agent 补齐。小样例见 `assets/synthetic_case_example.json`（13 行内联记录、11 个契约字段全部自动映射），`run` 一次即可看点名流程；契约字段还支持 ASCII/中文标点（逗号、分号、顿号、句号、换行）分隔的字符串清单、`deliverables` 容器（列表或对象/文件名 token，如 `{"deliverables": ["cleaned_data", "charts", {"name": "method_selection"}]}`）、`{"result.json": {...}}` 这类按文件分组的容器、嵌在 case 其他键下的契约声明；文件名/路径词元（含 `.pdf/.png/.xlsx/.jsonl` 等后缀）会被过滤，纯文本契约里的 `前缀：字段`、`字段: 说明`、`字段（括号说明）` 只取字段名，`{"name": "cleaning", "fields": ["missing", "duplicates"]}` 既保留父字段名也展开子字段，v4 别名表覆盖 `method_selection`、处理策略、`deliverables→artifacts` 与常见中文统计字段名。

**演示**　

```sh
python3 -B "$S/scripts/analyze.py" demo --work /tmp/analysis-stats-demo
```

生成 3 个虚构案例（酶活 CSV 三组 + 回归、SQLite 混合单位与文本列、配对 + 偏态小样本 + 比例），每个同时跑 `baseline_naive.py` 的常见捷径写法（缺失补 0、保留重复、直接 Student t、无前提检验、无效应量/区间/校正），在 `demo_summary.json` 的 `comparison` 里逐项对照。演示数据全部由程序生成，是虚构示例 / 自造样例。

同数据对照可另跑 `python3 -B "$S/scripts/contrast.py" --case /input/case.json --task /input/task.md --input /input --work /app/work --out /app/work/baseline_contrast.json`：用同一份原始表在内存中重算捷径做法（缺失/非数值补 0、保留重复、忽略单位与 SQLite 声明类型、一律 Student t/Pearson、无前提检验/效应量/区间/校正/图表/自检），与本管线逐维度并排输出 12 项差异和逐分析 p 值对照，写到独立的 `baseline_contrast.json`，不影响 `result.json`。

## 好效果

以下数字全部来自自造合成数据（自造样例），只说明工具自身行为，不代表官方评分；没有使用官方固定案例，也没有据此推断相对平台基础 Agent 的收益或得分。

**演示对比（naive 捷径 vs 本 Skill）**

- 案例1 酶活 CSV：naive 用 93 行（含 3 行重复、缺失按 0），组间最小 Student p=5.98e-05，0 项质量指标。Skill 去重 3 行、7 条缺失不插补，n=86；IQR 1.5× 标记离群 12 个（其中 activity 列 3×IQR 极端值 2 个），不静默删除；Shapiro+Levene 后主方法 Kruskal-Wallis p=5.19e-08（Holm 1.04e-07，BH 7.78e-08），ε²=0.395（95% Bootstrap CI [0.269, 0.525]）；事后 3 对 Holm/BH，control vs high_dose 的 Hedges g=-1.156（95% CI [-1.707, -0.596]）、Welch 均值差 95% CI [-39.388, -14.825]；回归 `activity_U_mL ~ substrate_mM + body_weight_g` R²=0.455、p=2.82e-11，并输出残差 vs 拟合值图；`result.json` 43 个顶层键（含 15 个契约字段），`output_contract` 无未映射字段，13 张 SVG。
- 案例2 SQLite 混合单位：naive 对文本直接 `float`，62 行只用 10 行、52 行静默丢弃，均值 10.814，0 条字段警告。Skill 把 5 个 `g/L` 换算到 `mg/L`，control=11.779、treated=15.432；Student t p=9.16e-07（Holm 1.83e-06），Hedges g=-1.430（95% CI [-1.998, -0.852]）；数据库台账记录 6 列，`conc` 为 `mixed_storage_classes`（real 9 / text 52 / null 1），`activity` 为 `declared_text_parsed_numeric`，`numeric_as_text_total=116`；manual_review 3 条（1 条缺失比例超过 40%、2 条数据库字段声明类型与存储不一致）；`group_name × batch` 卡方 p=0.3982，V=0.175，最小期望 6.00；7 张 SVG。
- 案例3 配对 + 偏态小样本 + 比例：naive 配对 t p=0.004153，arm 用 Student t p=0.1882，比例 11/26 无区间。Skill 差值 Shapiro p=8.75e-05 → Wilcoxon p=0.0008，dz=0.635（95% CI [0.199, 1.061]）；`biomarker ~ arm` Levene p=0.0003、Shapiro A=0.026 / B=0.3286 → Mann-Whitney p=0.1571，rank-biserial r=-0.340（bootstrap CI [-0.821, 0.192]）；responder 11/26=0.423，Wilson [0.255, 0.611]，Clopper-Pearson [0.234, 0.631]，二项检验 p=0.5572（H0: 0.5）；17 张 SVG。

**可复核性与规模**

- `verify_result.py --crosscheck` 对 3 个演示案例分别通过 570 / 254 / 545 项检查、0 失败，重算 7 / 4 / 12 项分析；`self_check` 分别 9/9、10/10（两个表各一条行数恒等式）、9/9；测试里对案例1 追加 `--rerun` 后共 599 项检查通过，结果与图表（含 `artifacts`/`self_check`）逐字节一致。
- 自造 1030 行 × 9 列合成表（concrete 风格，`--boot 120`）：`run` 约 1.0 s，37 项分析、9 张 SVG，`result.json` 654,051 字节（`artifacts` 18 个文件、`self_check` 9/9、契约 15 字段全部映射）；`--crosscheck` 1172 项通过、0 失败、重算 37 项分析。另两份自造表：iris 风格 150 行 `run` 约 1.4 s、10 项分析、14 张 SVG、208,376 字节、`--crosscheck` 708 项通过；wine 风格 178 行（含 SQLite 文本列）`run` 约 5.1 s（39 个事后 Hedges g 均带非中心 t 95% CI）、37 项分析、32 张 SVG、783,484 字节、`--crosscheck` 2179 项通过。此前版本在该类数据上 133 s 的慢点已通过递推非中心 t CDF + 区间二分、Fenwick Kendall、多组 Bootstrap 上限与稳定舍入消除：UCI 风格 SQLite wine（178 行）约 1.5 s，自造极端效应分离 wine 约 5.1 s。另在自造 UCI 风格形态（带表头单位的 concrete、含文本数值与真实范围内 999 的 wine/iris）上复核：表头单位归一与哨兵极端门控无 999 误报，全部 `--crosscheck` 0 失败。
- 在 1030 行合成表上运行 `contrast.py`：naive 端用全部 1032 行（含 2 行重复）、0 项前提检验/效应量/区间/图表/自检；本管线输入 1032 行、去重 2 行后 1030 行、39 项前提检验、36 项效应量、36 项置信区间、9 张 SVG、`artifacts` 18 个、契约 15 字段全部映射、`self_check` 9/9；12 个维度、4 对逐分析 p 值对照。
- `assets/synthetic_case_example.json`：去重 1 行、缺失 1 条，Student t p=4.31015e-07，Hedges g=-7.110（95% CI [-10.497, -3.694]），3 张 SVG，契约 11 字段全部映射，`self_check` 9/9；`--crosscheck` 127 项通过，追加 `--rerun` 后 146 项通过、0 失败。
- 回归测试 `tests/test_analysis_stats_skill.py`：37 项全部通过（约 12 s，纯标准库 `unittest`），覆盖统计函数对照值（含并列秩 Wilcoxon 精确分布、非中心 t CDF 对照参考级数与数值积分、Kendall tau-b 与 O(n²) 定义在含并列数据上一致、`cohens_d_point` 与效应量 CI）、清洗与 SQLite 台账、单位词元与标识列词元、表头单位标签归一（mixture/逗号说明）、哨兵极端门控（范围内 999 不误报）、数值稳定舍入（噪声小数并列秩复算一致）、整数编码分类列标签与提升为分组因子、`.data` 扩展名、图表与契约映射（嵌套容器、`deliverables` 容器、中英文标点清单与 `前缀：字段`/`字段: 说明`/括号注释清理、对象列表父字段名保留、`.pdf/.png/.jsonl` 等文件名过滤、按文件分组、v3/v4/v5 别名表与关键词规则）、标识列不误删测量列、端到端管线（双组、偏态换秩检验、10 项多分析含多组 Bootstrap CI/事后 Hedges g CI/`method_selection` 汇总/残差图、边界输入与缺失文件诚实降级）、`artifacts`/`self_check` 与 `--rerun` 逐字节一致、CLI、naive 基线对照、`contrast.py` 输出结构与两次运行逐字节一致、演示重跑与篡改检出。

**已知限制**　不覆盖生存分析、重复测量 > 2 次、分层/整群抽样、加权数据与因果推断；不直接读 Excel 等二进制表格；任务文本的变量名/关键词抽取对特殊设计可能漏检，需 Agent 看 `plan` 输出后用参数修正；大样本下正态性检验对微小偏离敏感，因此同时参考图形与效应量；观察性数据只作关联解读，不作因果表述；`contrast.py` 的 naive 端是脚本模拟的捷径做法，不是官方基础 Agent 的原始输出，不能据此推断官方评分；`artifacts.scripts` 记录脚本自身哈希，脚本改动后需重跑以保持一致；组间效应极端分离时数十个事后非中心 t 区间会增加耗时（约 5 s），已通过递推 CDF 与 Bootstrap 上限（400 次）控制。

上述结果只反映自造合成材料上的演示与回归测试。未使用官方固定案例或预写答案，也未声称任何官方得分。
