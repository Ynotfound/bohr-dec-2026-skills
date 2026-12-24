# Reading Numerics · 论文数值方法复现与验证

[作品与示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-numerics) · [回归测试](https://github.com/Ynotfound/bohr-dec-2026-skills/blob/main/tests/test_reading_numerics_skill.py)

## 好任务

论文正文写 `n_panels = 64`，附录表写 128，作者仓库配置写 256，代码默认 32：复现同一组报告数值时到底该用哪个？即使参数选对，论文把实测的 `0.6321205588285578` 印成 `0.63212055883`（11 位小数），与实测只差约 `1.4e-12`——在 `1e-12` 容差下，这是超差、是论文四舍五入，还是 float64 噪声？另一条上界声明「绝对误差 ≤ 1e-12」，朴素四舍五入却会把它判成不匹配。再看收敛阶：论文表 3 声称复合 Simpson 4 阶、3 点 Gauss-Legendre 6 阶，加密网格实测 `sin(10x)` 的阶是 6.06 而非 4，这是论文写错、实现用错格式，还是最细网格误差 `4e-16` 已低于 float64 噪声下限 `7.1e-15` 而根本无法判阶？

「运行并验证论文数值方法」的真正难点不是把脚本跑起来，而是逐条给出**可复核的判定**：参数来源怎么裁定、单位怎么换算、容差以什么为准、论文显示位数带来多大不确定区间、收敛阶与稳定性是否有数值证据、不一致该归因于谁。本 Skill 把这一套流程做成离线、确定性的标准库工具，并把最终结论写回保留全部题面字段与输出契约字段的 `result.json`。

## 好作品

Python 3.10 及以上，无需第三方库，离线运行。在技能根目录（容器中通常为 `/skills/weekly-skill`）执行，首次演示请选不存在的输出目录：

```sh
python -B scripts/numrepro.py demo demo-out
python -B scripts/numrepro.py verify assets/demo_case.json demo-out
python -B scripts/numrepro.py baseline assets/demo_case.json

# 实际题面用法（输入包布局陌生时先跑 intake 生成草稿并人工核对 _intake）
python -B scripts/numrepro.py intake /input /app/work/intake-out
python -B scripts/numrepro.py inspect /input/case.json --json
python -B scripts/numrepro.py run /input/case.json /app/work/out --result /app/work/draft_result.json --publish /app/output
python -B scripts/numrepro.py verify /input/case.json /app/work/out
python -B scripts/numrepro.py publish /app/work/out /app/output   # 也可事后单独发布到最终目录
```

**算法核心**

- 参数溯源：每个条目保留来源与位置，`paper_body(40) > appendix(30) > repo_config(20) > code_default(10) > assumption(0)` 决定裁定；同优先级冲突记为 `unresolved_conflict` 并阻塞运行，绝不私选。单位换算（时间/长度/内存/比例/计数）与冲突判定用精确有理数；未知单位保留原值并诊断。
- 预注册容差比较：声称值取 `value_text` 的显示位数算半 ulp；容差 `abs`/`rel`、`mode=sum|max`、`direction=two_sided|upper_bound|lower_bound` 全部用 `Fraction` 精确计算，落界算 match；超出容差但落在半 ulp 内记 `indeterminate_within_paper_rounding`（`paper_rounding`），不硬判；容差低于 float64 噪声下限 `max(1,|ref|,|meas|)·2^-47` 时归因 `floating_point_noise`。
- 收敛研究与稳定性：`studies` 声明 `method`/`parameter`/`metric`/`values`/`reference`/`claimed_order`/`order_tolerance`；每个网格层作为独立 `method_runs` 记录（`run_tag=conv_<study>_L<k>`，全局预算 16 次，最多 6 层）。误差 `|metric - reference|` 用精确分数，噪声下限 `max(1,|ref|,|val|)·2^-47`；相邻层观测阶 `ln(e_prev/e_cur)/ln(ratio)`，拟合阶为 `ln(error)` 对 `ln(parameter)` 的最小二乘斜率；判定用最细可用观测阶：`|obs - claimed| <= tol` 记 `match`，否则 `mismatch`（`order_outside_tolerance`）；最细层落入噪声下限记 `indeterminate_roundoff_limited`（`floating_point_noise`）；误差非单调记 `mismatch`（`non_monotonic_error`）；缺少 `order_tolerance` 记 `tolerance_missing`，容差非法记 `tolerance_invalid`，规格不全记 `invalid_study`，缺层/方法失败/预算耗尽记 `missing_measurement`。必需研究的 `match`/`mismatch` 写入 `conditions`（`convergence_match:...`/`convergence_mismatch:...`），`mismatch` 把 `reproduced` 降为 `partially_reproduced`，弱状态把 `high` 置信度降为 `medium`；逐层结果写入 `report.json.convergence` 与 `convergence.csv`。
- 归因与敏感性：不一致先做反事实重跑（整个 case 最多 6 次，每个冲突参数最多 3 个备选值），备选参数值能复现则归因 `parameter_conflict_sensitive`；否则依次检查环境差异、实现版本差异、论文欠指定参数，最后才是 `unexplained`（open），不断言论文有错。
- 结论：`reproduced` / `partially_reproduced` / `not_reproduced` / `cannot_determine`，置信度 `high` / `medium` / `low`，并列出条件（环境不一致、未决参数、阻塞性材料缺失、收敛研究匹配/不符）。
- 确定性运行器：子进程命令 `python -B script input.json output.json`，固定最小环境（`PYTHONUTF8=1`、`PYTHONHASHSEED=0`、`PYTHONDONTWRITEBYTECODE=1`、`TMP=<workdir>`），超时 0–300 秒，报告内路径替换为 `<case>`/`<work>`/`<python>`，指标做规范化哈希；运行期异常（奇异矩阵除零等）只记状态与 `stderr_tail`，CLI 不打印堆栈。候选指标中的十进制数字字符串（如 `"4.0"`）按有限 float64 接受；超出 float64 范围的指标值（如超大整数）记 `metric_not_numeric` 并跳过。
- 输入包适配：`intake` 不执行候选代码、不改写论文数值；映射常见别名（如 `reported_results→claims`、`candidate_methods→methods`、`contract→output_contract`、`convergence_studies→convergence`），登记输入包 `materials` 的 `path`/`sha256`/`bytes`，探测候选脚本并嗅探参数名与 `argparse` 旗标（`--params/--out` 类旗标生成 `command`；已声明但缺 `command` 的脚本同样补全接口与参数名，并把方法 `path` 改写为相对草稿目录、记录 `package_path`），补全 `environment.observed`，改动全部记在 `_intake` 块，需人工核对后再 `run`。
- 最终落盘与输入归一：`run ... --publish <目录>`（或独立 `publish`）把 `result.json`/`report.json`/`report.md`/`convergence.csv` 复制到题面要求的最终输出目录（常见 `/app/output`），允许目标目录非空并保留其中其它已有文件；`parameters`/`claims` 写成映射时确定性展开为条目列表（诊断 `parameters_coerced`/`claims_coerced`），标量容差、`abs_tol`/`atol`/`abs_error`、`rel_tol`/`rtol`、方向别名 `upper`/`<=`/`lower`/`>=`/`abs` 与 claim 顶层 `abs`/`rel` 均归一；`run`/`verify` 接受目录输入，case 缺 `methods` 段时自动探测同包候选脚本并生成调用命令（记录在 `_recovery`）；claim 的 `quote`/`evidence_quote` 原文引用保留在 `claims[].quote`；已声明的候选脚本自动恢复 `argparse` 接口/参数名并按 `script_sha256` 记录脚本哈希，输入 JSON 同时提供 `params` 与同名顶层扁平键；case 未提供的 `params.get(name, default)` 记入 `implicit_defaults` 与诊断 `method_default_used`；缺失的必需环境观测值由实际运行时补测并在 findings 标 `observed_source=runtime_probe`；`--force` 允许复用非空输出目录（保留其它文件并清理过期 CSV）。
- 契约与自查：`run` 写出 `result.json`（在草稿或原 case 的全部字段上追加 `case_id`、`status`/`run_status`、`verdict`、`confidence`、`summary`、`limitations`、`reproduction`、`uncertainty`、`sources`、`change_log`、`convergence`；若输入自带非同名的 `status`/`verdict`/`sources` 等非空字段，原值保存在 `input_preserved` 中并由 `verify` 核对，并把题面 `output_contract` 声明的缺失字段按映射从报告回填（支持字符串/列表对象写法与 `conclusion`/`attribution`/`claim_comparisons`/`parameter_provenance` 等别名；契约字段与原始同名段冲突时报告值写入、原值转入 `input_preserved`），固定提供 `claim_results`/`attributions`/`reproduce`，未知字段写 `not_produced` 占位而不伪造）
、`report.json`、`report.md`（含 `## Reproduce`），有收敛研究时写 `convergence.csv`；`verify` 做最多 16 项检查（文件齐全、schema、case_id、原始字段保留、契约字段齐全、嵌入报告一致、claim 计数、收敛计数与 `convergence.csv`、指标哈希、sources、确定性重放逐字节一致）。
- 数值越界与内部异常兜底：超出 float64 范围的数值字面量（如 `1e400`、`10**400`）不会使工具崩溃——声称值记 `invalid_claim`/`paper_value_out_of_range`（open），容差记 `tolerance_invalid`，收敛研究的越界层级/参考值/声称阶分别落 `invalid_study`（`level_value_out_of_range`/`reference_out_of_range`/`claimed_order_out_of_range`）、越界阶容差落 `tolerance_invalid`；若流水线仍遇未预期的内部异常，`run`/`demo` 不打印堆栈，在空目录或 `--force` 时写出降级的 `result.json`/`report.json`/`report.md`（`status`/`run_status`=`cannot_determine`、`confidence`=`low`、`error` 块、`internal_error` 诊断，`claims`/`method_runs` 为空、不编造测量），CLI 以退出码 2 结束；`verify` 对重放异常记 `rerun failed: ...` 并返回 3。

**换材料时**　按 [references/contract.md](references/contract.md) 组织 case JSON：参数逐条写 `source` 与 `locator`，声称值保留 `value_text` 原文并写预注册容差，收敛研究显式给出 `reference` 与 `order_tolerance`；规则细节见 [references/rules.md](references/rules.md)。

## 好效果

以下全部数字来自对**自造合成样例**的实际运行：虚构案例 `SYN-QUAD-001`（复合 Simpson 与 3 点 Gauss-Legendre 求 `exp(-x)` 与 `sin(10x)` 在 `[0,1]` 上的积分），含 9 条参数条目（`n_panels` 有 4 个来源值 64/128/256/32）、6 条声称值 C1–C6 与 4 个收敛研究 S1–S4。**自造样例，不代表官方评分。**

`demo` 实测（`python -B scripts/numrepro.py demo <新目录>`）：

- 结论 `partially_reproduced`，置信度 `medium`；条件 `environment_mismatch:packages.numpy=mismatch`、`convergence_match:S1,S2`、`convergence_mismatch:S4`；summary：`claims_total=6`，`match=3`（C2、C3、C4），`mismatch=1`（C1），`indeterminate_within_paper_rounding=1`（C5），`missing_measurement=1`（C6），`attributed_confirmed=3`、`suspected=0`、`open=0`；`convergence_total=4`，`convergence_match=2`，`convergence_mismatch=1`，`convergence_indeterminate=1`，`convergence_missing=0`；`method_runs=20`（含 12 次收敛层运行），`sensitivity=6`。
- C1：A 方法在 `n_panels=64` 下超差；敏感性重跑 6 次（A、B 各试 128/256/32），只有 A 在 128 与 256 时 C1 变为 match → `parameter_conflict_sensitive`（confirmed）。
- C4：上界 `abs_error ≤ 1e-12`，实测约 `1e-15` → match。
- C5：论文值 0.63212055883（11 位小数，半 ulp `5e-12`），容差 `1e-12`，超出容差但落入舍入区间 → `indeterminate_within_paper_rounding` / `paper_rounding`。
- C6：候选方法未输出 `iterations_to_converge` → `missing_measurement` / `missing_implementation_output`。
- 参数冲突：`n_panels` 裁定取论文正文 64（resolved），其余 128/256/32 作为备选；`domain` 的 `"[0, 1]"` 与 `"[0,1]"` 归一后不冲突。
- 环境：`python` match（要求 `>=3.10,<3.12`，观测 3.11.9）、`float_mode` match、`packages.numpy` mismatch（要求 `==1.26.4`，观测 2.1.0，high）、`seed` unknown（medium）。

收敛研究实测（参考值 `exp(-x)` 积分 `0.6321205588285577`，`sin(10x)` 积分 `0.18390715290764525`，噪声下限均为 `7.105e-15`）：

| 研究 | 方法/指标 | 网格 | 各层误差 | 观测阶（最细可用） | 拟合阶 | 声称阶±容差 | 状态/原因 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | A / `integral_exp` | 8,16,32,64 | 8.56e-7→5.36e-8→3.35e-9→2.09e-10 | 3.99987（3.99799/3.99950/3.99987） | 3.99916 | 4±0.1 | `match` |
| S2 | B / `integral_exp` | 4,8,16 | 7.64e-11→1.20e-12→1.86e-14 | 6.00617（5.99767/6.00617） | 6.00192 | 6±0.15 | `match` |
| S3 | B / `integral_exp` | 16,32 | 1.86e-14→4.0e-16（≤噪声下限，`roundoff_limited`） | 无可用阶（5.539 的层对被标不可用） | 无 | 6±0.15 | `indeterminate_roundoff_limited` / `floating_point_noise` |
| S4 | B / `integral_sin10` | 4,8,16 | 2.80e-5→3.67e-7→5.51e-9 | 6.05870（6.25046/6.05870） | 6.15458 | 4±0.2 | `mismatch` / `order_outside_tolerance`（差 +2.05870） |

S3、S4 写入 `uncertainty`（`kind=convergence`）与 `limitations`；S1、S2 的 `match` 与 S4 的 `mismatch` 写入 `verdict.conditions`。`convergence.csv` 共 13 行（1 行表头 + 12 行逐层记录），列为 `study_id,method,parameter,metric,level,parameter_value,run_status,metric_value,error,error_ratio,observed_order,noise_floor,roundoff_limited,study_status,cause`。`verify`：`ok=true`，13 项检查全部通过（含 `convergence_counts`、`convergence_table`、`deterministic_rerun`），无失败无警告。

朴素基线 vs 本方法（`python -B scripts/numrepro.py baseline assets/demo_case.json`，期望标注由同一自造样例给出）：

| 对照对象 | 方法 | 状态正确 | 归因正确 | 总体结论 | 过度声称 | 归因错误 |
| --- | --- | --- | --- | --- | --- | --- |
| 声称值 C1–C6 | 朴素：四舍五入到论文位数后判等 | 4/6 | 2/6 | `not_reproduced`（不符合标注） | C5 | C1、C5、C6 |
| 声称值 C1–C6 | 本方法：预注册容差 + 半 ulp + 噪声下限 + 敏感性重跑 | 6/6 | 6/6 | `partially_reproduced`（符合） | 无 | 无 |
| 收敛研究 S1–S4 | 朴素：各层误差严格递减即判 match，不比对声称阶与噪声下限 | 2/4 | 2/4 | — | S3、S4 | S3、S4 |
| 收敛研究 S1–S4 | 本方法：噪声下限 + 观测阶 + 预注册阶容差 | 4/4 | 4/4 | — | 无 | 无 |

差异来源：朴素法把 C4 的上界声明误判为 mismatch（把 0 当作必须精确相等），把 C5 因显示舍入巧合判为 match（过度声称复现成功），把 C1 的不一致只写成 mismatch 而无原因；对收敛研究，它把已落入 float64 噪声下限的 S3 与真实阶为 6.06 的 S4 都因「误差在下降」判成 match。本方法给出全部正确状态与归因。

其它边界自测（`repo/tests/test_reading_numerics_skill.py`，55 个 unittest 用例全部通过，单次全量运行约 155 秒（实测 155.1 s））：收敛研究（`h` 下降方向的步长研究、噪声受限、非单调误差、失败/指标缺失/被阻塞层、16 次预算截断与 CSV）、`intake`（含空格与中文的目录、别名映射与包内相对路径、候选脚本探测、`--force` 与非空目录报错）、`output_contract` 字符串/列表/对象三种写法回填与 `not_produced` 占位、中文参数名/指标名/路径、奇异矩阵运行失败不打印堆栈、空 case `{}` 优雅降级、参数别名与单位归并（90 s 与 1.5 min 无冲突；60000 ms 备选值换算为 60 s）、未知单位与缺失/未知来源诊断、同优先级冲突 `unresolved_conflict`、缺失必需参数阻塞方法并给 `missing_required_parameter`、方法非零退出（exit 3）/超时（1 s）/NaN 指标/缺失脚本各自落状态而不崩溃、容差 `sum`/`max` 与 `upper_bound`/`lower_bound` 精确边界、`tolerance_missing` 与 `tolerance_invalid`、浮点噪声归因、环境规格 `==`/`!=`/`>=`/`<=`/`~=`/通配/非法规格、结论规则与条件、BOM+CRLF 输入与自定义顶层字段保留、`--result` 草稿增补、`--no-exec` 静态模式、重复 claim id 自动后缀与非法声称值、默认容差策略、`verify` 篡改检测与确定性重放；新增参数/声称值映射展开、标量容差与方向别名、`--publish`/`publish` 向非空最终目录落盘、目录输入与缺 `methods` 时的候选脚本恢复及 argparse 旗标嗅探、同名输入字段在 `input_preserved` 中保留；已声明方法接口/参数恢复与扁平参数 payload、方法参数默认值审计与 `missing_optional` 台账、运行时环境补测与 `observed_source`、列表对象写法的 `output_contract` 与同名段覆盖保留、`--force` 非空目录复用与过期 CSV 清理、`intake` 对已声明方法路径改写与接口恢复；新增 float64 越界安全（`1e400`/超长整数声称值 → `invalid_claim`/`paper_value_out_of_range`，越界容差 → `tolerance_invalid`，收敛研究越界层级/参考值/声称阶/阶容差 → `invalid_study`/`tolerance_invalid` 且不崩溃）、数值字符串与超大整数指标（`"4.0"` 接受、`10**400` 记 `metric_not_numeric` 并跳过）、方法 `params` 映射声明参数名、内部异常兜底（降级的 `cannot_determine` 结果与报告、`verify` 返回 3）。

**已知限制**　不下载或抓取论文与数据；不评判论文方法本身的数学正确性；半 ulp 与 float64 噪声判定以十进制显示字面量和 IEEE binary64 为前提，声称值、容差与收敛层级/参考值/声称阶必须落在 float64 可表示范围内，越界字面量按无效输入落 `invalid_claim`/`tolerance_invalid`/`invalid_study`；省略 `reference` 时以最细层实测值为自身参考（误差为 0 落入噪声下限），声明 `claimed_order` 时只能落 `indeterminate_roundoff_limited`，判阶需显式给出 `reference`；收敛研究全局预算 16 次运行、每研究最多 6 层；`output_contract` 未映射字段只写 `not_produced` 占位；`intake` 只做结构适配、不猜论文数值，草稿必须人工核对；`demo` 与 `baseline` 只适用于带 `audit_expected` 标注的自造合成样例；环境探测仅覆盖运行时键与常见包版本元数据，参数/默认值嗅探为正则启发式、`implicit_defaults` 仅作提示不参与参数裁定；未解释的不一致只记为 `unexplained`，需人工复核。
