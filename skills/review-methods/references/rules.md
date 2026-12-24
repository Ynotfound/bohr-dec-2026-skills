# 规则表与判读标准

所有规则确定性执行、可离线复算；规则编号出现在 finding 的 `rule` 字段。阈值是为了避免把舍入差异判成矛盾，不是评分标准。

## 1. 类型、严重度与状态

- `kind`（缺陷类型）
  - `fact_error`：稿件内部可核对的事实/算术/统计矛盾（p 与统计量不符、百分比算错、区间与 p 冲突、流水数字对不上、方法-设计错配、把不显著说成等效）。
  - `insufficient_evidence`：作者没有报告，或设计不足以支撑结论（缺样本量依据、缺效应量/区间、观察性设计用因果措辞、随机化无对照）。**「没报告」和「做错了」分开记。**
  - `reporting_norm`：报告规范问题（p = 0.000、只给阈值 p、只给事后效能、CI 未写置信水平、多重比较未说明校正、混合单位等）。
  - `suggestion`：建议性意见（如切点缺少依据）。
- `severity`（严重度）
  - `critical`：改变结论方向的可复算矛盾（p/统计量矛盾使 0.05 显著性翻转；CI 与 p 对零假设判断相反）。
  - `major`：明确的算术/统计/设计错误，或关键报告项缺失。
  - `minor`：规范问题、次要缺项、建议。
  - `info`：保留位，仅用于人工补充的纯提示。
- 每个 finding 必须含 `location{source, section, line, quote}`、`evidence`、`revision`、`confidence`(high/medium/low)。`quote` 必须是原文逐字存在的片段，`verify` 会检查。
- 清单状态：`pass`（已检查未发现问题）、`issue`（有 fact_error 或 major 级发现，或仅有轻微规范项）、`to_review`（仅有证据不足/无法离线确认）、`not_checked`（材料不足未检查）。整体 `status`：`issues_found` / `pass` / `to_review` / `partial`（有未解析附件或无正文）。

## 2. 检查面与审查面

`facet` 与题面五类审查面、六类审查面的对应：

| facet | 五类检查面 | 六类审查面 |
| --- | --- | --- |
| design | 研究设计 | 方法设计 |
| variables | 变量定义 | 方法设计 |
| statistics | 统计方法 | 统计报告 |
| sample_size | 样本量与检验效能 | 统计报告 |
| reporting | 结果报告 | 统计报告 |
| fact_check | 事实核验 | 事实核验 |
| citation_support | 引用支持 | 引用支持 |
| argumentation | 论证链 | 论证链 |
| norms | 学术规范 | 学术规范 |

## 3. 确定性规则

### 3.1 数值复算与内部一致性

| 规则 | facet | kind | severity | 触发条件 |
| --- | --- | --- | --- | --- |
| F01 | reporting | reporting_norm | minor | `p = 0.000` 或 p = 0 |
| F02 | fact_check | fact_error | major | p > 1（含 p = 1.5 等写法）或下界为负等非法值；非法 p 不与统计量配对复算，只报 F02 |
| F03 | fact_check | fact_error | major/critical | 统计量+df 复算 p 与报告的 `p =` 相差超过 2.5 倍且绝对差 > 0.02；若 0.05 显著性翻转且差 > 0.015 则 critical；同句标注 one-sided / one-tailed / 单侧时把双侧复算 p 减半后比较，证据注明 `[one-sided]`；同行找不到配对 p 且该行不以句末标点结尾时，允许与下一行行首（≤60 字符、无句末标点、无检验统计量）的 `p =` 配对 |
| F04 | fact_check | fact_error | major | 报告的 `p < X` / `p > X` 被复算 p 否定 |
| F05 | statistics | fact_error | major | t 的 df 与同句两组 n 推出的 `n1+n2-2`（配对设计 `N-1`；句内写明 `X pairs` 按 `X-1`，仅写 matched pairs + participants 不判）相差 ≥ 1；同句注明 Welch / Satterthwaite / unequal variance 或 one-sample t 时不检查 |
| F06 | fact_check | fact_error | major | 点估计偏离 CI 中点超过 max(0.06, 0.15×半宽)，或 CI 上下界颠倒；百分比/构成比 CI（CI 前为 `Z%` 且子句内无 difference/ratio/OR/HR/RR/β 等效应词）不检查 |
| F07 | fact_check | fact_error | critical | 同句 CI 与 p 对零假设判断相反（比值指标 OR/HR/RR 等按对数尺度，零值为 1，其余为 0）；p 只与句内距离最近的 CI 配对，且该 CI 前子句需含效应量词（difference、ratio、OR/HR/RR、β、coefficient 等），否则不判断 |
| F08 | fact_check | fact_error | major | `X of Y (Z%)` 的 Z 与 100X/Y 超过舍入容差（整数百分比 0.55，一位小数 0.12；兼容截断写法），或 X > Y |
| F09 | sample_size | fact_error | major | 同一段落 `分析/完成数 + 失访/排除数 ≠ 入组/随机数`（入组/随机数取分析数之前最后一个，适配筛查→随机→分析流水；`of whom`、`of which`、`of these`、`including`、`其中` 等子集表述不参与） |
| F10 | fact_check | fact_error | major | 同段两组 `均值±SD (n)` 复算 Welch t 与紧随其后的报告 t 相对差 > 25% 且绝对差 > 0.2；均值±SD 之前出现的 t 不参与配对 |
| F11 | fact_check | fact_error | major | 摘要与方法的参与者总数不一致；按「每臂/每组」分列的数字（如随机 120 例干预 + 120 例对照）不参与比较 |
| F32 | fact_check | fact_error | major | 句子写 significant / no significant 与同句精确 p 的 0.05 结论相反（`clinically significant`、`significant adverse/safety risk`、`detect ... significant` 等非判定用法不报） |

复算公式（`scripts/msstats.py`，与教科书临界值对照自检）：

- t 双侧 p：`p = I_{df/(df+t²)}(df/2, 1/2)`（正则化不完全 Beta）
- χ² 上侧 p：`p = Q(df/2, x/2)`（正则化上不完全 Gamma）
- F 上侧 p：`p = I_{d2/(d2+d1·F)}(d2/2, d1/2)`
- z 双侧 p：`erfc(|z|/√2)`；相关 r 换算 `t = r·√(df/(1−r²))`
- Welch t：`(m1−m2)/√(s1²/n1+s2²/n2)`，df 用 Welch–Satterthwaite
- CI 中点 `(lo+hi)/2` 与半宽 `(hi−lo)/2`

### 3.2 方法与设计匹配

| 规则 | facet | kind | severity | 触发条件 |
| --- | --- | --- | --- | --- |
| F12 | design | fact_error | major | 全文出现配对/重复测量设计词（paired、pre-post、crossover、重复测量、配对），分析却写 independent/unpaired/two-sample/Student t-test；句内注明 between-group / change from baseline 等组间比较时不报 |
| F13 | statistics | reporting_norm | minor | 带 p 的检验数（统计量+p 的配对及独立精确 p）≥ 3，全文无任何多重比较校正或说明词；confidence 记 low |
| F14 | sample_size | insufficient_evidence | major | 有统计推断但全文没有样本量/效能依据词 |
| F17 | design | insufficient_evidence | major | 提到随机化但全文没有对照/比较组词 |
| F18 | sample_size | insufficient_evidence | major | 提到随机化但找不到分组样本量（`n = X` 对、`X and Y participants`、`X in each group`） |
| F27 | design | insufficient_evidence | minor | 有统计推断但未指明主要终点（primary outcome/endpoint/objective/aim/hypothesis 均可） |
| F20 | sample_size | reporting_norm | minor | 所有效能表述都只是 post-hoc/observed power |

综述/Meta 分析（自称综述、we searched/screened、we pooled N studies/trials 或标题含综述/Meta 分析字样）按综述稿件处理：F12、F14、F17、F18、F20、F21、F27 与 F31 跳过；仅在引言/讨论里引用提到「a recent systematic review」的原始研究不豁免。

### 3.3 报告规范、变量与论证

| 规则 | facet | kind | severity | 触发条件 |
| --- | --- | --- | --- | --- |
| F15 | reporting | insufficient_evidence | major | 报告了精确 p 但全文无效应量词且无 CI |
| F16 | argumentation | insufficient_evidence | major | 观察性设计（无随机化）却在摘要/结果/讨论/结论使用因果措辞（排除「不能推断因果」类句子；因果推断方法学词（target trial、propensity score、inverse probability weighting、causal inference 等）与 logistics 语境（led to exclusion/missing）不报） |
| F19 | argumentation | fact_error | major | 把不显著解释为证明无差异/等效（含「absence of evidence」）；要求 prove/confirm/demonstrate/indicate 等后接无差异/等效类宾语，句内带 not/never/cannot/does not 等否定或在否定该推断时不报 |
| F21 | reporting | insufficient_evidence | minor | 有统计推断但未报告缺失值/失访/剔除处理 |
| F22 | variables | suggestion | minor | 使用二分类/切点（dichotomize、cutoff、median split、tertile 等）而邻近无既定依据词 |
| F23 | reporting | reporting_norm | minor | CI 未写明置信水平 |
| F24 | reporting | reporting_norm | minor | 只有阈值 p（`p < 0.05` 等）而无任何精确 p |
| F25 | reporting | reporting_norm | major/minor | 有统计量无任何 p；或有精确 p 而全文无检验统计量（全文已给效应量/区间如 HR 与 95% CI 时，p 无统计量不报） |
| F26 | variables | reporting_norm | minor | 同一材料混用两套单位（kg/lb、cm/inch、mmol/L 与 mg/dL） |
| F28 | citation_support | reporting_norm / insufficient_evidence | minor | 有参考文献表却无正文引用标记（`Author et al. (2020)` 叙述式引用算正文引用）；或有正文引用标记却无参考文献表 |
| F29 | citation_support | insufficient_evidence | minor | 无引用也无参考文献表，却出现 prove/首次/填补空白等强主张（已排除 F19 句） |
| F30 | reporting | reporting_norm | minor | 「trend toward significance」「marginally significant」等措辞 |
| F31 | norms | reporting_norm | minor | 有统计推断却找不到伦理审批或知情同意说明（waiver/exempt、de-identified、公开数据声明也算；综述或模拟研究不报） |

## 4. 阈值与误报控制

- 统计量通常只保留 2–3 位小数，因此 F03 同时要求倍数 > 2.5 与绝对差 > 0.02；边界附近不做判断。
- CI 对称性设 15% 半宽容差；点估计取 CI 前紧邻数值，`N = ...` 前的数字会被排除以免误当点估计。
- df 检查只在同句能明确读出两组 n 或配对 N 时执行；配对设计按句内关键词判断，不受全文其他句子影响。
- 关键词类规则只保留首个命中位置，避免同一问题刷屏；finding 按（严重度、来源、行号、规则）排序并顺序编号 `F-01…`。
- 规则未覆盖的内容（引用是否真正支持原句、研究问题与设计是否匹配、变量定义是否合理、外部事实）一律写入 `uncertainties`，不得由规则猜测。
- 面向真实全文的误报控制：单侧检验（one-sided/one-tailed/单侧）按单侧 p 复算；非法 p（> 1）只报 F02；CI-p 配对取最近 CI 且要求效应量语境；百分比/构成比 CI 不判 F06/F07；均值±SD 只与其后的 t 配对；组间变化比较不触发 F12；摘要按臂分列的数字不触发 F11；子集流水不触发 F09；叙述式引用（Author et al. (2020)）算正文引用；伦理豁免/去标识/公开数据声明算伦理说明；`primary objective/aim/hypothesis` 算主要终点；F19 只在「不显著被当作无差异/等效的证据」时触发，句内否定（does not prove equivalence）不报；F32 不把 detect ... significant、clinically significant、significant adverse/safety risk 当成显著性判定。
- 综述/Meta 分析识别取保守写法：自称 this/our systematic review、we searched/screened、we pooled N studies/trials、systematic review was conducted 或标题首行含 systematic review / meta-analysis；普通原始研究引用提到「a recent systematic review」不会触发豁免。
- 真实全文防误报（v1.4.0）：randomized / paired / observational / control / power / primary outcome / dichotomize 等设计类关键词只从摘要、方法区与未分节/文末声明正文（body、other）取词，不取引言、结果、讨论与参考文献，missing data / multiplicity / ethics 另取结果区；章节识别兼容 Patients and Methods、Study design、Design, Setting, and Participants、Study population、Sample size、Methodology、Ethics、Declarations、Acknowledgements、Funding 与「资料与方法」「对象与方法」「材料与方法」等标题，以及 `2 Methods`、`II. Methods` 这类编号，方法区标题写法不同时不会因漏识别而误报 F14/F21/F27/F31；参考文献区（含 References / Bibliography / Reference list / Works cited / Literature cited）与 `[n]` 开头的条目行不参与任何关键词命中，也不作为跨行 p 配对来源。仅在前言引用 RCT 或 paired 的观察性研究不会误触发 F17/F18/F12，也不会吞掉 F16；参考文献标题里的 power/missing 字样不会掩盖 F14/F21。
- p 值支持小数逗号写法（`p = 0,20` 解析为 0.20）；字符串式 `output_contract` 只提取字段名式 token（含下划线或常见字段名，常见字段名不区分首字母大小写，`Case ID` 按 `case_id` 识别），不把说明性英文单词当字段。
