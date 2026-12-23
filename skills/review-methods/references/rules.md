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
| F02 | fact_check | fact_error | major | p > 1 或下界为负等非法值 |
| F03 | fact_check | fact_error | major/critical | 统计量+df 复算 p 与报告的 `p =` 相差超过 2.5 倍且绝对差 > 0.02；若 0.05 显著性翻转且差 > 0.015 则 critical |
| F04 | fact_check | fact_error | major | 报告的 `p < X` / `p > X` 被复算 p 否定 |
| F05 | statistics | fact_error | major | t 的 df 与同句两组 n 推出的 `n1+n2-2`（配对设计 `N-1`）相差 ≥ 1 |
| F06 | fact_check | fact_error | major | 点估计偏离 CI 中点超过 max(0.06, 0.15×半宽)，或 CI 上下界颠倒 |
| F07 | fact_check | fact_error | critical | 同句 CI 与 p 对零假设判断相反（比值指标 OR/HR/RR 零值为 1，其余为 0） |
| F08 | fact_check | fact_error | major | `X of Y (Z%)` 的 Z 与 100X/Y 超过舍入容差（整数百分比 0.55，一位小数 0.08），或 X > Y |
| F09 | sample_size | fact_error | major | 同一段落 `分析/完成数 + 失访/排除数 ≠ 入组/随机数` |
| F10 | fact_check | fact_error | major | 同段两组 `均值±SD (n)` 复算 Welch t 与报告 t 相对差 > 25% 且绝对差 > 0.2 |
| F11 | fact_check | fact_error | major | 摘要与方法的参与者总数不一致 |
| F32 | fact_check | fact_error | major | 句子写 significant / no significant 与同句精确 p 的 0.05 结论相反 |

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
| F12 | design | fact_error | major | 全文出现配对/重复测量设计词（paired、pre-post、crossover、重复测量、配对），分析却写 independent/unpaired/two-sample/Student t-test |
| F13 | statistics | reporting_norm | major | 带 p 的检验数（统计量+p 的配对及独立精确 p）≥ 3，全文无任何多重比较校正或说明词 |
| F14 | sample_size | insufficient_evidence | major | 有统计推断但全文没有样本量/效能依据词 |
| F17 | design | insufficient_evidence | major | 提到随机化但全文没有对照/比较组词 |
| F18 | sample_size | insufficient_evidence | major | 提到随机化但找不到分组样本量（`n = X` 对、`X and Y participants`、`X in each group`） |
| F27 | design | insufficient_evidence | minor | 有统计推断但未指明主要终点 |
| F20 | sample_size | reporting_norm | minor | 所有效能表述都只是 post-hoc/observed power |

### 3.3 报告规范、变量与论证

| 规则 | facet | kind | severity | 触发条件 |
| --- | --- | --- | --- | --- |
| F15 | reporting | insufficient_evidence | major | 报告了精确 p 但全文无效应量词且无 CI |
| F16 | argumentation | insufficient_evidence | major | 观察性设计（无随机化）却在摘要/引言/结果/讨论/结论使用因果措辞（排除「不能推断因果」类句子） |
| F19 | argumentation | fact_error | major | 把不显著解释为证明无差异/等效（含「absence of evidence」） |
| F21 | reporting | insufficient_evidence | minor | 有统计推断但未报告缺失值/失访/剔除处理 |
| F22 | variables | suggestion | minor | 使用二分类/切点（dichotomize、cutoff、median split、tertile 等）而邻近无既定依据词 |
| F23 | reporting | reporting_norm | minor | CI 未写明置信水平 |
| F24 | reporting | reporting_norm | minor | 只有阈值 p（`p < 0.05` 等）而无任何精确 p |
| F25 | reporting | reporting_norm | major/minor | 有统计量无任何 p；或有精确 p 而全文无检验统计量 |
| F26 | variables | reporting_norm | minor | 同一材料混用两套单位（kg/lb、cm/inch、mmol/L 与 mg/dL） |
| F28 | citation_support | reporting_norm / insufficient_evidence | minor | 有参考文献表却无正文引用标记；或有正文引用标记却无参考文献表 |
| F29 | citation_support | insufficient_evidence | minor | 无引用也无参考文献表，却出现 prove/首次/填补空白等强主张（已排除 F19 句） |
| F30 | reporting | reporting_norm | minor | 「trend toward significance」「marginally significant」等措辞 |

## 4. 阈值与误报控制

- 统计量通常只保留 2–3 位小数，因此 F03 同时要求倍数 > 2.5 与绝对差 > 0.02；边界附近不做判断。
- CI 对称性设 15% 半宽容差；点估计取 CI 前紧邻数值，`N = ...` 前的数字会被排除以免误当点估计。
- df 检查只在同句能明确读出两组 n 或配对 N 时执行；配对设计按句内关键词判断，不受全文其他句子影响。
- 关键词类规则只保留首个命中位置，避免同一问题刷屏；finding 按（严重度、来源、行号、规则）排序并顺序编号 `F-01…`。
- 规则未覆盖的内容（引用是否真正支持原句、研究问题与设计是否匹配、变量定义是否合理、外部事实）一律写入 `uncertainties`，不得由规则猜测。
