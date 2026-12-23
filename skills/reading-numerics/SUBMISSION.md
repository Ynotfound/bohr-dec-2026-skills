# Reading Numerics · 论文数值方法复现与验证

[作品与示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-numerics) · [回归测试](https://github.com/Ynotfound/bohr-dec-2026-skills/blob/main/tests/test_reading_numerics_skill.py)

## 好任务

论文正文写 `n_panels = 64`，附录表写 128，作者仓库配置写 256，代码默认 32：复现同一组报告数值时到底该用哪个？即使参数选对，论文把实测的 `0.6321205588285578` 印成 `0.63212055883`（11 位小数），与实测只差约 `1.4e-12`——在 `1e-12` 容差下，这是超差、是论文四舍五入，还是 float64 噪声？另一条上界声明「绝对误差 ≤ 1e-12」，朴素四舍五入却会把它判成不匹配。

「运行并验证论文数值方法」的真正难点不是把脚本跑起来，而是逐条给出**可复核的判定**：参数来源怎么裁定、单位怎么换算、容差以什么为准、论文显示位数带来多大不确定区间、不一致该归因于谁。本 Skill 把这一套流程做成离线、确定性的标准库工具，并把最终结论写回保留全部题面字段的 `result.json`。

## 好作品

Python 3.10 及以上，无需第三方库，离线运行。在技能根目录（容器中通常为 `/skills/weekly-skill`）执行，首次演示请选不存在的输出目录：

```sh
python -B scripts/numrepro.py demo demo-out
python -B scripts/numrepro.py verify assets/demo_case.json demo-out
python -B scripts/numrepro.py baseline assets/demo_case.json

# 实际题面用法
python -B scripts/numrepro.py inspect /input/case.json --json
python -B scripts/numrepro.py run /input/case.json /app/work/out --result /app/work/draft_result.json
python -B scripts/numrepro.py verify /input/case.json /app/work/out
```

**算法核心**

- 参数溯源：每个条目保留来源与位置，`paper_body(40) > appendix(30) > repo_config(20) > code_default(10) > assumption(0)` 决定裁定；同优先级冲突记为 `unresolved_conflict` 并阻塞运行，绝不私选。单位换算（时间/长度/内存/比例/计数）与冲突判定用精确有理数；未知单位保留原值并诊断。
- 预注册容差比较：声称值取 `value_text` 的显示位数算半 ulp；容差 `abs`/`rel`、`mode=sum|max`、`direction=two_sided|upper_bound|lower_bound` 全部用 `Fraction` 精确计算，落界算 match；超出容差但落在半 ulp 内记 `indeterminate_within_paper_rounding`（`paper_rounding`），不硬判；容差低于 float64 噪声下限 `max(1,|ref|,|meas|)·2^-47` 时归因 `floating_point_noise`。
- 归因与敏感性：不一致先做反事实重跑（整个 case 最多 6 次，每个冲突参数最多 3 个备选值），备选参数值能复现则归因 `parameter_conflict_sensitive`；否则依次检查环境差异、实现版本差异、论文欠指定参数，最后才是 `unexplained`（open），不断言论文有错。
- 结论：`reproduced` / `partially_reproduced` / `not_reproduced` / `cannot_determine`，置信度 `high` / `medium` / `low`，并列出条件（环境不一致、未决参数、阻塞性材料缺失）。
- 确定性运行器：子进程命令 `python -B script input.json output.json`，固定最小环境（`PYTHONUTF8=1`、`PYTHONHASHSEED=0`、`PYTHONDONTWRITEBYTECODE=1`、`TMP=<workdir>`），超时 0–300 秒，报告内路径替换为 `<case>`/`<work>`/`<python>`，指标做规范化哈希。
- 契约与自查：`run` 写出 `result.json`（在草稿或原 case 的全部字段上追加 `case_id`、`status`、`verdict`、`reproduction`、`uncertainty`、`sources`、`change_log`）、`report.json`、`report.md`；`verify` 做 11 项检查（文件齐全、schema、case_id、原始字段保留、嵌入报告一致、计数一致、指标哈希、sources、确定性重放逐字节一致）。

**换材料时**　按 [references/contract.md](references/contract.md) 组织 case JSON：参数逐条写 `source` 与 `locator`，声称值保留 `value_text` 原文并写预注册容差；规则细节见 [references/rules.md](references/rules.md)。

## 好效果

以下全部数字来自对**自造合成样例**的实际运行：虚构案例 `SYN-QUAD-001`（复合 Simpson 与 3 点 Gauss-Legendre 求 `exp(-x)` 与 `sin(10x)` 在 `[0,1]` 上的积分），含 9 条参数条目（`n_panels` 有 4 个来源值 64/128/256/32）与 6 条声称值 C1–C6。**自造样例，不代表官方评分。**

`demo` 实测（`python -B scripts/numrepro.py demo <新目录>`）：

- 结论 `partially_reproduced`，置信度 `medium`；summary：`claims_total=6`，`match=3`（C2、C3、C4），`mismatch=1`（C1），`indeterminate_within_paper_rounding=1`（C5），`missing_measurement=1`（C6），`attributed_confirmed=3`、`suspected=0`、`open=0`。
- C1：A 方法在 `n_panels=64` 下超差；敏感性重跑 6 次（A、B 各试 128/256/32），只有 A 在 128 与 256 时 C1 变为 match → `parameter_conflict_sensitive`（confirmed）。
- C4：上界 `abs_error ≤ 1e-12`，实测约 `1e-15` → match。
- C5：论文值 0.63212055883（11 位小数，半 ulp `5e-12`），容差 `1e-12`，超出容差但落入舍入区间 → `indeterminate_within_paper_rounding` / `paper_rounding`。
- C6：候选方法未输出 `iterations_to_converge` → `missing_measurement` / `missing_implementation_output`。
- 参数冲突：`n_panels` 裁定取论文正文 64（resolved），其余 128/256/32 作为备选；`domain` 的 `"[0, 1]"` 与 `"[0,1]"` 归一后不冲突。
- 环境：`python` match（要求 `>=3.10,<3.12`，观测 3.11.9）、`float_mode` match、`packages.numpy` mismatch（要求 `==1.26.4`，观测 2.1.0，high）、`seed` unknown（medium）；条件 `environment_mismatch:packages.numpy=mismatch`。
- `verify`：`ok=true`，11 项检查全部通过（含 `deterministic_rerun`）。

朴素基线 vs 本方法（`python -B scripts/numrepro.py baseline assets/demo_case.json`，期望标注由同一自造样例给出）：

| 方法 | status 正确 | 归因正确 | 总体结论 | 符合标注 | 过度声称 | 归因错误 |
| --- | --- | --- | --- | --- | --- | --- |
| 朴素：四舍五入到论文位数后判等 | 4/6 | 2/6 | `not_reproduced` | 否 | C5 | C1、C5、C6 |
| 本方法：预注册容差 + 半 ulp + 噪声下限 + 敏感性重跑 | 6/6 | 6/6 | `partially_reproduced` | 是 | 无 | 无 |

差异来源：朴素法把 C4 的上界声明误判为 mismatch（把 0 当作必须精确相等），把 C5 因显示舍入巧合判为 match（过度声称复现成功），把 C1 的不一致只写成 mismatch 而无原因；本方法给出全部正确状态与归因。

其它边界自测（`repo/tests/test_reading_numerics_skill.py`，25 个 unittest 用例全部通过）：参数别名与单位归并（90 s 与 1.5 min 无冲突；60000 ms 备选值换算为 60 s）、未知单位与缺失/未知来源诊断、同优先级冲突 `unresolved_conflict`、缺失必需参数阻塞方法并给 `missing_required_parameter`、方法非零退出（exit 3）/超时（1 s）/NaN 指标/缺失脚本各自落状态而不崩溃、容差 `sum`/`max` 与 `upper_bound`/`lower_bound` 精确边界、`tolerance_missing` 与 `tolerance_invalid`、浮点噪声归因、环境规格 `==`/`!=`/`>=`/`<=`/`~=`/通配/非法规格、结论规则与条件、BOM+CRLF 输入与自定义顶层字段保留、`--result` 草稿增补、`--no-exec` 静态模式、重复 claim id 自动后缀与非法声称值、默认容差策略、`verify` 篡改检测与确定性重放。

**已知限制**　不下载或抓取论文与数据；不评判论文方法本身的数学正确性；半 ulp 与 float64 噪声判定以十进制显示字面量和 IEEE binary64 为前提；`demo` 与 `baseline` 只适用于带 `audit_expected` 标注的自造合成样例；未解释的不一致只记为 `unexplained`，需人工复核。
