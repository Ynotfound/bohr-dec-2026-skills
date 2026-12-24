# Experiment Plans · 实验方案生成与迭代

[作品和示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/experiment-plans) · [回归测试](https://github.com/Ynotfound/bohr-dec-2026-skills/blob/main/tests/test_experiment_plans_skill.py)

## 好任务

一份实验方案最常见的毛病不是写得太少，而是经不起复算：漏了阳性对照，缺货的底物仍按原装价格计入，参数落在有限域和设备量程之外，样本量把预算翻了两倍，风险条目只写「注意安全」。人工评审能看出部分问题，却很难同时核对六类要素、预算、机时、库存与有限参数域，还要保留可解释的修改依据。

这个 Skill 面向「生成与迭代实验方案」的任务：读取案例中的研究目标、科学来源、组织方前瞻性资源/价格/排期契约、有限参数域和若干版本化候选方案，逐项审计并按证据做确定性修订，输出带变更记录、确认项与不确定性说明的 `result.json`，并映射到题面要求的 `output_contract` 字段。

## 好作品

在 Skill 目录使用 Python 3.10 及以上版本，只依赖标准库，离线、确定性运行。实际案例的用法：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/plan_tool.py" inspect /input/case.json
python3 -B "$S/scripts/plan_tool.py" solve /input/case.json --out /app/output/result.json --work /app/work
python3 -B "$S/scripts/plan_tool.py" verify /app/output/result.json /input/case.json
```

随附合成示例（完全虚构，命令在 Skill 目录运行，输出到不存在的目录）：

```sh
python3 -B scripts/plan_tool.py demo demo-out
```

`demo-out/` 生成 `result.json`、`revision_notes.md`、`comparison.json` 和 `comparison.md`。核心是 `scripts/planlib.py`：递归识别候选方案与契约资源，按六类要素与权重审计（假设与变量 20、对照 15、设备材料 15、时间成本 15、参数范围 20、风险 15），用「固定成本 + 每样本成本 × n」和顺序/并行步骤组复算预算、时长、机时与库存，给出各约束允许的最大样本量及绑定约束。自动修订只在有依据时进行：只用契约声明的 `substitute` 替换缺货材料，只用 `control_role` 资源补对照，按参数名后缀推断缺失单位，参数只吸附到「有限域/`allowed` 列表 ∩ 设备量程」中最近的值，样本量只在约束交集内收缩、在有限域上取整，低于最小样本量时提升到最小可行值并标需确认。无依据的缺陷保留并转入 `confirmations` / `uncertainty`，不把建议写成事实。

**换材料时**　[规则表](references/rules.md)列出全部缺陷码、严重级别、评分口径、算术定义与自动修订顺序；[输出契约](references/schema.md)说明 `case.json` 识别规则、`ep.plan.v1` 规范化结构与 `output_contract` 映射。`inspect` 可先核对实际识别到的资源、参数域与候选；`audit` 可单独审计任意方案文件；映射不到的契约字段写 `null` 并在 `contract_mapping_notes` 记录，只在实际材料给出依据时按 `SKILL.md` 补齐后再 `verify`。

**独立复核**　`verify` 不信任 `changes` 的结论，而是重新加载 `result.json` 与 `case.json`，先按 `ep.plan.v1` 归一化 `revised_plan`（如 `"24 samples"` 解析为 24、`"37 °C"` 与数值域 37 等价），再复算预算、时长、设备机时与可用状态、库存、参数域与 `allowed` 列表、设备量程、样本量有限域与下限、六要素完整性、契约字段齐全、`status` 取值与一致性。改动样本量或参数（含 `allowed` 越界）会触发相应错误与非零退出码；`status=complete` 时若仍有 major 缺陷或样本量低于下限同样失败。判读标准缺失、非数值字符串参数缺域，以及 `partial` 结果在 `validation.infeasible` 中已声明不可行时的预算/时长/机时/库存/样本量下限越界，只记 `advisory=true` 的建议项，不阻断通过，避免把诚实的降级当错误。损坏的输入由 `solve` 写出 `status=failed` 的诊断结果。

## 好效果

合成示例为一个虚构的 CYP3A4 体外抑制案例：预算上限 900 USD、时间上限 30 h，含 3 个候选方案与有限参数域。下表对比「直接照抄第一个候选」与 Skill 的审计修订结果（自造样例，不代表官方评分）：

| 指标 | 第一个候选原样照抄（v1-naive） | Skill 审计并修订（v2-optimized-revised） |
| --- | ---: | ---: |
| 六要素得分（满分 100） | 50 | 100 |
| 达标要素 | 0 / 6 | 6 / 6 |
| major / minor 缺陷 | 11 / 7 | 0 / 0 |
| 成本 vs 预算 900 USD | 3009.25（超 2109.25） | 306.85（不超） |
| 时长 vs 上限 30 h | 28.92 h | 6.52 h |
| 自动修订条数 | — | 2 |

候选排名为 v2-optimized 90 分、v3-long-protocol 82 分、v1-naive 50 分。选中 v2 后，两条修订分别是 `reads_per_well` 5 → 3（有限域 `[1,2,3]` 最近值）与样本量 120 → 96（有限域 `[12,48,96,192,384]` 内满足预算；该方案最大可行样本量为 283，绑定约束是预算）。修订后成本复算为 3.25 + 3.1625 × 96 = 306.85 USD，时长为 55 + 3.5 × 96 = 391 min ≈ 6.52 h；独立 `verify` 通过全部 18 项检查（其中判读标准等建议项均通过）。

对 v1-naive 单独修订时，规则会按契约 `substitute` 把缺货的原装底物换成通用底物，把温度 45 → 37（有限域与设备量程 25-40 °C 的交集），由参数名后缀把 `incubation_time_min` 的单位补为 `min`，按 `control_role` 补入酮康唑阳性对照并把样本量 480 → 192；但变量缺测量方法、风险条目空泛等无法由契约推断的缺陷会如实保留（major 缺陷 V3、K2、K3），不会把该候选强行标成完成。v3 修订后样本量 400 → 96、底物浓度 75 → 50，仅剩一条 minor 缺陷。

回归测试 `tests/test_experiment_plans_skill.py` 共 65 项，全部通过（`Ran 65 tests ... OK`），覆盖示例评分与算术、`verify` 对预算篡改、缺失契约字段、参数越域与 `allowed` 越界的拦截、时间上限/库存/预算绑定与有限域取整、低于最小样本量时的提升与不可行保留、设备不可用、无候选方案、无资源契约、字典映射资源与方案、并行步骤取最大值、单位不匹配提示、步骤时长小时别名及字典/分钟文本折算、判读标准缺失仍保持 `complete`、`output_contract` 不被误判为来源、`comparison` 与 `plan_*` 分支及中文字段名的契约映射、参数式时间键不被误读为时长上限、叙述性预算/日期文本不劫持上限、带修饰或中文键名的上限与字典上限（含 `bookings` 同层契约不漏检）、`output_contract` 不劫持上限与参数域、候选方案 `allowed` 不污染全局域、短判读标准字典保留、仅含定位键的嵌套对象不生成伪来源、来源容器纯字符串条目收作来源、带单位数值字符串与数值域等价比对、资源价格/排期别名表与日费率键、`verify` 归一化 `revised_plan` 别名/单位字符串不误报、CLI 各子命令与确定性/幂等性。以上数字只来自自造合成样例，未使用任何官方固定案例，也不代表官方评分。

工具不做文献真实性核验、安全或伦理审批、供应商询价；启发式键名提取面对完全自定义的字段命名可能漏检，此时按 `inspect` 输出在 `result.json` 中人工补齐并保留原始记录。资源、价格与排期契约始终按组织方前瞻性规划输入处理，结果中保留该边界说明。

作品按 MIT 许可公开；制作记录限于公开题面、本工作台中的实际操作与合成数据，不含私人会话或真实实验数据。
