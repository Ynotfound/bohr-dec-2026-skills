# experiment-feasibility 提交说明

## 好任务

- 对应赛题：`challenge-2e2c5820` — A Skill for Assessing the Feasibility of Experimental Plans（实验方案可行性评估）。
- 真实需求：科研与工程团队在提交实验方案前，需要判断预算、周期、设备占用、样品可得性、人员工时、参数范围和审批前置是否可行，并在多个候选版本之间判断“是否越改越差”。人工核对容易漏算等待时间、设备冲突和版本回归。
- 为什么适合做成 Skill：输入输出契约清晰，规则可形式化；要求离线、可复现、可核验，并能用确定性的三值逻辑处理“信息不足”；同时必须诚实说明合成样例与真实评分之间的差异。

## 好作品

- 入口：`SKILL.md` 说明触发方式、工作流、裁决定义与限制；`scripts/review.py` 提供 `inspect / run / verify / demo` 四个子命令；`scripts/feas_parse.py` 负责输入归一化与容错解析；`scripts/feas_checks.py` 是确定性审查引擎。
- 核心设计一句话：以输出契约为驱动，用精确有理数核算成本/工时/日历/设备与样品约束，按“阻塞失败 → 重大未知 → 重大失败或条件 → 可行”的顺序给出三值裁决，并比较计划版本间的回归、关联证据、支持篡改检测。
- 关键机制：`Fraction` 精确算术（金额、工时、日历、占用率），`max_n` 与瓶颈键（`budget`、`time_cap`、`sample_availability`、`stock:*`、`equipment:*`）；`latest_submit_day` 反推最晚提交日；版本对比较输出 resolved / introduced / persistent 与回归原因；证据索引与输出契约字段映射完整保留；`verify` 重算引擎并检测裁决、数值、重大发现、`overall_verdict`、`source_gaps` 和契约字段（含引用映射）篡改，同时允许对来源/不确定性/确认项做保留引擎条目的增量补充；同一限定组内重复参数换算后冲突、样本量多处不一致（按组语义除外）记 `X1`；仅明确指向本地却缺失的来源文件记 `source_gaps`，个别缺失不降级（仍为 `complete`），全部来源缺失才降为 `partial`，URL/DOI 与二进制 PDF 不算缺失；重复契约资源冲突记 `contract_conflicts`，超长引文/方案文本截断并告警；顶层 `validation`（`fr.validation.v1`）逐方案汇总预算/工时/截止/样本量/设备/材料/参数约束状态与 `hard_failures`；契约替代料/替代设备触发 `M2`/`E2` 条件并按替代资源复算，不直接阻塞；审批 `required_for`/计划 `required_approvals` 直接匹配并把有效期不足写入确认项；参数域支持 range+step、单位换算与模糊匹配，输出契约支持嵌套字段与扩展映射别名；拆分在 `price_contract`/`booking_contract` 等容器中的价格与预约信息（含 `items` 包装、键值映射、`equipment_id`/`material_id` 别名及 duration/数值时刻）按同名资源合并并保持算术一致。
- 评测预算意识：`result.json` 以紧凑单行 JSON 输出（演示 92,170 字节，约 90 KB，含 `validation` 汇总；较初版约 208 KB 减少约 56%），`output_contract_fields` 改为“契约字段 → 顶层键名”引用映射而不再重复嵌入整份值；`SKILL.md` 要求不要整份读取 `result.json`，改用 `inspect`/`run` 摘要、`run` 输出的 `result_bytes`/`unmapped_fields`、`review_table.md` 与按需字段提取，降低上下文与 token 消耗。
- 资产与文档：`SKILL.md` 含版本（1.3.0）、依赖（Python 3.10+ 标准库）、安装路径 `/skills/weekly-skill`、适用/不适用与维护信息；`references/schema.md`、`references/rules.md` 记录输入别名、发现码（含 X1）/严重度/决策、算术、版本规则、映射优先级（精确同名核心键优先，其次按状态/裁决/审查等顺序与词形屏蔽，含 `validation` 等新增别名）与 verify 复核项（含引用映射与受限增量补充校验）；`assets/case_template.json` 是最小输入模板（虚构酶抑制剂 IC50 案例），`assets/example_output.json` 是标注 `example_only=true` 与“不代表官方评分结果”的示意输出片段；`assets/demo_case.json` 与 `assets/demo_truth.json` 为明确标注“虚构”的水培菠菜镉实验合成样例；另含 `agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`（MIT）。
- 适用条件：组织方提供来源、资源/价格/排期/审批契约、有限参数域与版本化候选方案的结构化案例；不适用于无契约自由文本、实验执行/数据分析/论文写作，也不替代真实询价或伦理审批。
- 运行方式（Harbor 约定路径）：
  - `S=/skills/weekly-skill; python3 -B "$S/scripts/review.py" inspect /input/case.json`
  - `python3 -B "$S/scripts/review.py" run /input/case.json --out /app/output/result.json --work /app/work`
  - `python3 -B "$S/scripts/review.py" verify /app/output/result.json /input/case.json`
  - 演示：`python3 -B /skills/weekly-skill/scripts/review.py demo /tmp/feasibility-demo`
- 测试：`repo/tests/test_experiment_feasibility_skill.py` 共 39 个 unittest，覆盖 frontmatter/资产标注/模板与示意输出、CLI 检视、演示指标与确定性、三份候选计划裁决与精确算术、必需发现集合、输出契约完整性与引用映射、字段映射优先级/词形屏蔽与未映射字段、run+verify 往返、契约引用与重算篡改检测、overall_verdict/source_gaps 复核、失败/待输入路径、信息不足与参数范围阻塞、来源 URL/DOI/二进制 PDF/个别缺失/全部缺失、重复契约冲突与长文截断、X1 单位等价/分组限定/样本量矛盾、紧凑单行输出与摘要字段、嵌套契约与扩展映射别名、validation 汇总结构、增量补充 verify 与篡改拦截、映射容器别名/ISO 预约/range+step 单位域、替代料/替代设备条件复算、计划 required_approvals 与审批 valid_days 提示、拆分价格/预约契约合并后的算术一致性；全部通过（Ran 39 tests, OK）。

## 好效果

- 演示命令：`python3 -B /skills/weekly-skill/scripts/review.py demo /tmp/feasibility-demo`，输出 `result.json`、`comparison.json`、`comparison.md` 与 `work/review_table.md`、`work/version_delta.json`、`work/evidence_index.json`；重复运行字节级一致，非空输出目录返回码 2。
- 以下对照均基于自造样例，不代表官方评分。样例为虚构水培菠菜镉实验（`demo-hydroponic-cd-001`，4 个合成来源、13 项资源、6 个参数域、3 份候选计划、11 个输出契约字段），真实结果以官方评测为准。
- 自测对照数字（engine 对照 naive 关键词基线，自造样例）：

| 指标 | engine | naive |
| --- | --- | --- |
| 三份计划裁决正确数 | 3/3 | 1/3 |
| 必需发现命中 | 30/30（recall 1.0，missing 0，unexpected 0） | 1/30（recall 0.0333，missing 29） |
| 选中计划 | `v2-conditional`（正确） | `v3-newer-cheaper`（错误） |
| 版本回归识别 | 1/1（`v2-conditional` → `v3-newer-cheaper`） | 未正确选中 |

- 相对提升：`extra_verdicts_correct=2`，`extra_required_findings=29`，`selected_fixed=true`。
- 三份计划的精确核算：v1-paper 成本 831.8 USD、工时 26.38 h、第 25 天完成、余量 10 天、max_n=72、9 个阻塞键，裁决 `infeasible`；v2-conditional 成本 588.9 USD、工时 16.94 h、第 24 天完成、余量 11 天、max_n=72、无阻塞键，条件为第 11 天前提交，裁决 `conditionally_feasible`；v3-newer-cheaper 成本 731.7 USD、工时 21.66 h、第 37 天完成、余量 -2 天、max_n=0、3 个阻塞键，且因阻塞从 0 增至 3、裁决变差被判为回归，裁决 `infeasible`。
- 结果体积：演示 `result.json` 92,170 字节（紧凑单行 JSON，`output_contract_fields` 为 11 个字段的引用映射，含 `validation` 汇总），v2 为约 208 KB；`verify` 校验引用映射与重算值一致，并允许来源/不确定性/确认项的增量补充。
- 为什么 naive 失败：只匹配少量显式超预算/超时关键词，忽略设备占用、审批等待、库存和参数域越界，也不比较版本回归，因此误选更晚但不可行的版本。
- 测试结果：39 个 unittest 全部通过（`Ran 39 tests ... OK`），包含篡改检测、矛盾/来源缺失/截断处理、替代与审批路径、拆分契约合并、嵌套契约与确定性校验。

## 已知限制

- 样例为合成虚构数据，用于演示与自测，不代表官方评分或真实实验结论；来源为合成条目，不伪造真实引用。
- 解析器支持常见字段别名与数值单位转写，但不做 OCR、PDF 深度抽取或任意长文本语义推理（本地二进制文件只保留定位并标记 `file_binary`，不算缺失）；输出契约字段优先精确匹配同名核心键，其次关键词启发式，仍未识别字段置 null 并附说明，由执行 Agent 补齐。
- 规则引擎只检查可计算的计划约束与版本回归，不评价科学假设、统计功效、伦理或安全审批的真实性；短缺/未提供的参数、库存、报价或审批信息保持“未知”，不臆造数值。
- 实际成本、设备可用工时、采购提前期、审批提前期需由输入方提供；引擎不联网验证供应商报价、设备预约或安全审批状态。
- `result.json` 为紧凑单行 JSON（演示 92,170 字节，约 90 KB，含 `validation` 汇总），输出契约字段通过引用映射指向顶层同名键，不再重复嵌入整份值；`assets/example_output.json` 仅为截取片段，完整结果以实际运行输出为准；工作目录中的 `review_table.md`、`version_delta.json`、`evidence_index.json` 提供更紧凑的人读摘要。
- 仅依赖 Python 3.10+ 标准库，离线确定性运行；演示要求输出目录不存在或为空。
