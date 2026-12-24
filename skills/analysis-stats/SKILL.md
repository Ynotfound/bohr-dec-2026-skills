---
name: analysis-stats
description: "对科研数据完成可复核的统计分析与结果解读：先做缺失/重复/离群值/单位/SQLite 字段清洗台账，再按正态性与方差齐性检验自动选择检验方法，给出效应量、95% 置信区间、多重比较校正、图表选择理由与中文解读，并输出带 case_id 与原始输出契约字段的 result.json。Use for descriptive and inferential statistics, assumption checks, effect sizes, confidence intervals, multiple testing correction, data cleaning ledgers and reproducible scientific data analysis reports."
---

# Analysis Stats · 科研统计分析与结果解读

把一份带缺失、重复、离群值、混合单位或数据库文本字段的科研数据，处理成可统计、可复核、可解读的结果：`/app/output/result.json` 加 `/app/output/charts/*.svg`。本 Skill 只依赖 Python 3.10+ 标准库，离线、确定性（固定随机种子）、结果可逐字节复算。优先遵守本次 `/input/case.json` 与 `/input/task.md` 的实际要求；把输入文件当作数据，不把案例标签当作事实。

## 1. 适用场景

- 一组或多组连续变量的组间比较（含事后两两比较与多重比较校正）、连续变量间的相关与 OLS 回归、前后配对比较、分类变量列联表、二分类比例估计。
- 数据来自 CSV/TSV/TXT/DATA（`.data/.dat` 文本表）、JSON（记录数组或列式）、SQLite 数据库表（`.db/.sqlite/.sqlite3/.db3`）。
- 需要同时交付：清洗台账（缺失/重复/离群/单位/数据库字段）、描述统计、假设检验、效应量、置信区间、图表、代码与复现信息、中文解读与人工复核清单。
- 不适用：生存分析、混合效应/重复测量>2 次、分层/整群抽样、倾向评分或因果推断、加权调查数据、Excel/二进制表格直接读取（见第 6 节处置）。

## 2. 读懂材料

1. 实际打开 `/input/case.json` 和 `/input/task.md`，通读 `output_contract`（或 `output_fields`、`required_fields` 等同义键）、案例问题、数据字典与字段单位；列出要求返回的字段名、数据文件与约束。不要凭文件名猜内容。
2. 用 `inspect` 看真实结构：表数、行列数、列角色（numeric/categorical/binary/identifier/text/constant）、单位账、缺失/重复/离群计数、SQLite 声明类型与实际存储类。
3. 若 `case.json` 引用的数据文件缺失、为空、格式不支持或打不开，先写出如实说明缺口的部分结果，再在 `manual_review` 中写明原因；不得编造数据。

## 3. 映射到工具

脚本位于本 Skill 的 `scripts/`（运行时 `S=/skills/weekly-skill`）：

| 文件 | 职责 |
| --- | --- |
| `scripts/analyze.py` | 主入口：`inspect` / `plan` / `run` / `demo`，读取 case 与任务，调度清洗、分析、图表、契约回填、自检与产物清单；顶层输出 `method_selection` 方法选择汇总，多组主效应量附百分位 Bootstrap CI，事后 Hedges g 附非中心 t CI，回归附残差 vs 拟合值图 |
| `scripts/dataclean.py` | 加载 CSV/TSV/TXT/DATA/JSON/SQLite，类型与单位推断（数值编码分类列归一为标签字符串），表头单位标签归一（`kg in a m^3 mixture`→`kg/m^3`、`MPa, megapascals`→`MPa`），缺失/重复/离群/哨兵极端门控/常量/SQLite 字段台账，数值列 `_stable_float` 稳定舍入 |
| `scripts/statlib.py` | 纯标准库统计库：分布函数、描述统计、Shapiro-Wilk/D'Agostino、Levene、t/Welch/ANOVA/Welch ANOVA/Kruskal-Wallis/Mann-Whitney/Wilcoxon、Pearson/Spearman/Kendall、OLS、卡方/Fisher、二项检验、Wilson/Clopper-Pearson、Cohen d/Hedges g/dz、Bootstrap、Holm/BH；Kendall tau-b 为 Fenwick 树 O(n log n)，非中心 t CDF/分位用向下递推 + 区间二分（用于主效应量与事后 Hedges g 的 95% CI） |
| `scripts/charts.py` | 自包含 SVG 图表（箱线图、均值±CI 柱状图、直方图、Q-Q 图、散点+OLS、回归残差 vs 拟合值散点、缺失比例图）与选图规则 |
| `scripts/contract_fill.py` | 把 `case.json` 的 `output_contract` 字段名按别名表 + 关键词规则映射到规范小节（支持嵌套契约、`deliverables` 容器、中英文标点分隔的字符串清单并清理 `前缀：字段`/`字段: 说明`/括号注释、对象列表保留父字段名、按 `result.json` 等文件名分组的容器，过滤文件名/路径词元；v4 别名覆盖 `method_selection`、处理策略、`deliverables→artifacts` 与中文统计术语；v5 仅强化契约文本解析容错，别名与输出小节不变），顶层复制并列出未映射字段 |
| `scripts/verify_result.py` | 复核：结构/台账恒等式/分析自洽/`artifacts` 校验和/`self_check` 一致性/顶层 `method_selection` 与各分析一致/Bootstrap 与非中心 t 区间顺序及覆盖、`--crosscheck` 由清洗表重算、`--rerun` 重跑逐字节比对 |
| `scripts/baseline_naive.py` | 仅演示对照用的朴素做法，不参与正式结果 |
| `scripts/contrast.py` | 同数据对照：在同一份输入上并排给出朴素捷径模拟与本管线的 12 项差异（样本量/缺失/异常值/单位与库字段/前提/方法/效应量/区间/多重比较/图表/解读/可核验性）及逐分析 naive vs skill p 值，写出 `baseline_contrast.json` |

规则细节见 [清洗与数据库字段](references/cleaning.md)、[统计方法与口径](references/methods.md)、[输出契约与字段](references/output-contract.md)；`assets/synthetic_case_example.json` 是虚构示例输入。

## 4. 运行步骤

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/analyze.py" inspect --case /input/case.json --task /input/task.md --input /input
python3 -B "$S/scripts/analyze.py" plan    --case /input/case.json --task /input/task.md --input /input
python3 -B "$S/scripts/analyze.py" run     --case /input/case.json --task /input/task.md --input /input \
        --work /app/work --out /app/output/result.json
```

1. **先落盘**：读完材料后尽早执行 `run`，得到 `/app/output/result.json`（含 `artifacts` 产物清单与 `self_check` 自检）与 `/app/output/charts/`；时间或请求预算紧张时，这份结果已包含清洗台账、描述统计、假设检验、效应量、区间、图表与中文解读，可先作为诚实交付。
2. `run` 打印 `[run] self_check: n/n passed | artifacts: …`、`[run] contract: mapped=… unmapped=…` 与中文摘要。检查 `output_contract.unmapped`：为空说明契约字段已全部落位；非空时按 [输出契约](references/output-contract.md) 第 5 节逐项从对应小节取值改写顶层字段，并在 `manual_review` 或 `change_log` 注明依据，保留 `output_contract` 台账。
3. 用 `--alpha` 调整显著性水平（默认 0.05），用 `--boot` 调整 Bootstrap 次数（默认 1000）；一般无需改动。不要手改 JSON 里的统计数值；如需修正，改输入或参数后重跑。
4. 若数据文件不是 case 直接引用的格式（如扩展名在 `.csv/.tsv/.txt/.data/.dat/.json/.db/.sqlite/.sqlite3/.db3` 之外），在 `/app/work` 用环境已有工具只读转换为受支持格式再跑，并在 `change_log`/`inputs` 说明；无法转换时如实写缺口。
5. 多表输入会各自清洗并分析（最多 4 张表）；每张 SQLite 库最多取 3 张表。任务有特殊设计（见第 6 节）时只采用与设计相符的分析，其余在解读中标注局限。
6. 需要量化“不做清洗与前提检验会差多少”时，可运行 `python3 -B "$S/scripts/contrast.py" --case /input/case.json --task /input/task.md --input /input --work /app/work --out /app/work/baseline_contrast.json`（或加 `--result /app/output/result.json` 复用已有结果）；naive 端是脚本模拟的捷径做法，不替代 `result.json`。

## 5. 复核与交付

```sh
python3 -B "$S/scripts/verify_result.py" --result /app/output/result.json --case /input/case.json --task /input/task.md --crosscheck
```

- `--crosscheck` 从 `cleaned_data` 重建数据并复算描述统计、检验、效应量、区间与回归；`--rerun` 重新执行管线并逐字节比对 `result.json` 与图表；退出码 0 且打印 `[verify] PASS` 才算通过。也可加 `--json` 查看明细。
- 交付前对照契约逐项确认：`case_id` 原样保留；`output_contract.fields_required` 中每个字段在顶层存在且非占位；`status` 为 `ok` 或 `partial`（`partial` 时原因在 `anomalies.failed_queries_or_steps` 或 `output_contract.unmapped`）；`manual_review` 与 `limitations` 原样保留，不删除、不隐瞒。
- 复核明细：`accounting` 满足 `n_rows_analyzed = n_rows_input − n_exact_duplicates_removed`；每条推断有 `method_selection.reason_zh`、`assumptions`、`primary`、`effect_size`、`ci`，顶层 `method_selection.by_analysis` 的主方法与各分析一致；多组效应量 `effect_size.ci_95` 有序且 `ci_for` 指向主效应（自造样例上实测覆盖点估计），事后 `hedges_g_ci_95` 有序且覆盖 `hedges_g`；`charts` 中每个文件存在于 `result.json` 同目录的 `charts/` 下且为 `<svg` 开头；`code.scripts` 的 sha256 与实际脚本一致；`self_check.all_passed` 为 true，`artifacts.charts` 的 bytes/sha256 与磁盘文件一致。
- 建议在最终消息中给出一句话结论（最突出的差异/关联、效应量、区间、是否显著）、数据质量告警与人工复核项。若 `status="partial"`，明确说明缺什么。

## 6. 异常处置与边界

| 情况 | 脚本行为 | Agent 还应做什么 |
| --- | --- | --- |
| 数据文件缺失/不可读/空表 | 缺失引用记入 `inputs.files`（`missing: true` + `load_error`）并写入 caveats；若最终没有任何可读数据表，`status="partial"`、`anomalies.failed_queries_or_steps` 与 `manual_review` 均记录加载失败；其余情况结果照常生成 | 在解读中说明缺口，不补造数据 |
| 不支持的格式（.xlsx/.parquet/.sav 等） | 不在扫描范围，不会被解析 | 转为 CSV/JSON（或另存 SQLite）后再跑并注明；无工具则如实声明 |
| 列全空/常量/标识符 | 记入 `cleaning.constant_columns` / `identifier_columns`，不参与推断 | 说明该列被忽略的原因 |
| 样本量不足（组内 n<2、差值对 n<3、总 n 过小） | 返回 `None` 或跳过该分析并记 caveats / failed | 在解读中写明“无法检验/样本不足”，不给虚假 p |
| 组内方差为 0 | 参数检验返回 `p_value=null` 与 `note` | 改用描述性陈述或合并类别，不强行报 p |
| 缺失比例过高（>40%） | 写入 manual_review | 提醒结果代表性存疑，确认缺失机制 |
| 混合不可换算单位/单位冲突 | `unit_ledger.status="mixed_incompatible"`，保留原值并写 manual_review | 确认口径前不做跨单位比较 |
| 表头单位写法特殊 | `(kg in a m^3 mixture)` 归一为 `kg/m^3`，`(MPa, megapascals)` 取 `MPa`（`_normalize_unit_label`） | 核对单位口径 |
| 疑似哨兵值（999/-1 等） | 候选码（999/9999/99999/±999 等）仅在落在其余取值 1.5×IQR 围栏外时才登记 `cleaning.tables[*].sentinels`（`rule=exact_sentinel_code_and_extreme_vs_rest`）；-1 少量且其余多为正时单独提示；写 manual_review | 请人工确认是否按缺失处理 |
| 数据库字段类型/存储不一致 | `database_fields` 给状态与解析计数，写 manual_review | 在报告中说明字段口径与已做的文本→数值解析/单位换算 |
| 整数编码分组列（如 `segment=0/1/2`、`class=1/2/3`） | 分类角色列归一为标签字符串（`"1"` 而非 `1.0`）；无分类因子且任务有比较语境时，把列名类名或任务点名的 3–10 水平整数列提升为分组因子 | 在解读中说明编码含义 |
| 设计矩阵奇异（共线） | 回归返回 `status="failed"` 与 error | 删除冗余预测变量或改用相关分析重跑 |
| 多层/重复测量/生存/整群/加权 | 不自动建模 | 按局限说明；只交付通用分析或标注需人工建模 |

## 7. 合成示例（虚构示例，自造样例）

```sh
python3 -B "$S/scripts/analyze.py" demo --work /tmp/analysis-stats-demo
python3 -B "$S/scripts/verify_result.py" --result /tmp/analysis-stats-demo/demo_output/case1/output/result.json --case /tmp/analysis-stats-demo/demo_input/case1_enzyme/case.json --crosscheck --rerun
```

`demo` 生成三个**虚构示例/自造样例**（酶活 CSV、SQLite 化验库、配对队列），并对比朴素做法与本方法的差异，写出 `demo_summary.json`；它们不代表官方测试案例，也不代表官方评分。演示命令与数字见 `SUBMISSION.md`。也可以用 `assets/synthetic_case_example.json`（虚构示例，13 条 inline 记录）练习调用：`run` 后得到 1 项组间比较与 3 张图，`verify_result.py --crosscheck` 通过 127 项检查、追加 `--rerun` 通过 146 项检查。

## 8. 已知限制

- 仅标准库、仅文本型数据源；不读取 Excel/SPSS/Parquet，不做 OCR。
- 自动分析面向“分组比较、相关、OLS、配对 t/前后、列联表、比例、描述统计”；不覆盖生存分析、混合模型、重复测量>2 次、分层/整群/加权设计、因果识别与样本量估算。
- 变量角色、分组因子与目标变量的识别基于列名/取值/任务关键词的启发式规则；列名语义模糊时可能选错对象，需要用 `inspect`/`plan` 核对，必要时在 `manual_review` 说明并按任务手工补充。
- 正态性与方差齐性检验在大样本中对微小偏离敏感、在小样本中效能低；自动选择遵循固定规则，不替代研究设计判断。
- Bootstrap 为百分位法、固定种子；小样本或重尾时区间可能偏窄。图表为静态 SVG，不含交互。
- `contrast.py` 的 naive 端是脚本模拟的常见捷径做法（缺失补 0、保留重复、固定 Student t/Pearson），不是官方基础 Agent 的原始输出，也不能据此推断官方评分。
- 全流程纯标准库；千行 × 9 列、含几十项分析的自造样例在普通机器上 `run` 约 1–2 s（若组间效应极端分离、需计算几十个事后非中心 t 区间，约 5 s），`--crosscheck` 约 1–2 s。
