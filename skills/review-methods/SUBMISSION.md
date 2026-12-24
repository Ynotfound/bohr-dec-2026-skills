# Review Methods · 研究方法与统计审查

## 好任务

稿件进入发表流程前，方法学审查最常见的问题不是「没意见」，而是意见落不到原文：作者看不出是第几节哪一句、把「没报告」当成「做错了」、把真正的算术矛盾写成建议。审稿人还常常把 CI 与 p 互相矛盾、百分比或入组流水对不上、配对设计却用了独立样本 t 检验这类可核对的问题漏掉。

本 Skill 把这道题做成一个可复跑的审查流程：从 `/input/case.json` 与 `task.md` 读取稿件，抽取 p 值、检验统计量与自由度、置信区间、样本量、百分比、均值±标准差和设计关键词，用确定性规则复算并检查内部一致性、方法与设计匹配、样本量与报告缺项，输出一份带原文逐字定位、缺陷类型、严重度、修改建议、待复核项和不确定性的结构化审查单。

## 好作品

在本目录使用 Python 3.10 及以上版本，无需第三方库，离线运行。`S` 指向本目录（运行环境为 `/skills/weekly-skill`），命令加 `-B`。

```sh
python3 -B "$S/scripts/msaudit.py" inspect /input/case.json --text /app/work/manuscript.txt
python3 -B "$S/scripts/msaudit.py" run /input/case.json /app/output --text /app/work/manuscript.txt
python3 -B "$S/scripts/msaudit.py" verify /app/output/result.json /input/case.json --text /app/work/manuscript.txt
python3 -B "$S/scripts/msaudit.py" demo /app/work/demo
```

- **读材料**：自动递归收集 `manuscript`/`text`/`paper`/`materials`/`files` 等字段与附件；文本附件直接读入，PDF 尝试 `pdftotext`，失败则如实记为 `material_gap` 并把整体状态标成 `partial`，不编造正文。
- **证据引擎**：32 条规则（[规则表](references/rules.md)），并针对真实全文做了误报/漏报复核（v1.4.0）：单侧检验按单侧 p 复算，CI-p 配对取最近 CI 且要求效应量语境，百分比/构成比 CI 不判 CI 类规则，均值±SD 只与其后的 t 配对，摘要按臂分列的数字不算总数矛盾，叙述式引用 `Author et al. (2020)`、伦理豁免声明、因果推断方法学措辞不算缺陷，自称综述/Meta 分析跳过原始研究设计类规则；章节识别兼容 Patients and Methods / Study design / Design, Setting, and Participants / Ethics / Declarations / 资料与方法 与 `2 Methods`、`II. Methods` 等写法，设计类关键词只取摘要/方法/文末声明与未分节正文（missing data / multiplicity / ethics 另取结果区），参考文献区（含 Bibliography/Reference list）不参与关键词命中，统计量与 p 跨行可配对，配对 df 优先按明确 `X pairs`，流水账取分析前最后一个入组数，p 支持小数逗号，字符串式 `output_contract` 只取字段名 token（常见字段名不区分大小写）。覆盖数值复算（t/χ²/F/z/r 的 p 值、df 与分组 n、CI 中点对称、CI 与 p 对零假设的一致性、百分比、入组-分析-失访流水、均值±SD 复算 Welch t、摘要与方法样本量一致）、设计匹配（配对设计用独立检验、多重比较未校正、随机化无对照/无分组 n）、报告与论证（缺样本量依据/效应量/缺失值处理、p=0.000、只给阈值 p、事后效能、因果措辞、不显著当等效、切点无依据、混合单位、引用表与正文引用不匹配等）。所有 p 值分布在纯标准库实现，并以教科书临界值自检。
- **契约与复核**：`result.json` 保留 `case_id` 与输入 `output_contract` 的全部字段（别名映射或 `null` 占位并记录在 `contract_fields` 与 `uncertainties`）；每条 finding 的 `location.quote` 必须逐字存在于原文，`verify` 重读结果与原文逐项断言。清单覆盖 9 个 facet（研究设计、变量定义、统计方法、样本量、结果报告、事实核验、引用支持、论证链、学术规范）。若分析阶段出现未预期异常，`run` 不崩溃，仍写出合法 `status: partial` 结果（`findings` 为空、9 个 facet `not_checked`、`uncertainties` 记 `tool_error`）。
- **诚实边界**：区分 `fact_error`（可复算矛盾）、`insufficient_evidence`（没报告或设计不足以支撑结论）、`reporting_norm`（规范问题）、`suggestion`（建议）；外部事实、文献、伦理批件、注册记录和原始数据离线不可核验，一律留在 `uncertainties`，脚本做不了的设计-问题匹配、变量定义与引用支持由 Agent 按 [contract.md](references/contract.md) 的人工复核清单补充，新增 finding 也须逐字引原文并通过 `verify`。

**换材料时**　先 `inspect` 核对章节、关键词与抽取到的数值是否落在真实句子上；对 PDF/扫描件先抽取文本再 `--text` 传入（可重复）；运行 `run` 后逐条复核严重度与类型，补充脚本无法判断的发现，再 `verify`。输出字段与异常处理见 [contract.md](references/contract.md)，字段含义与阈值见 [rules.md](references/rules.md)。

## 好效果

随附两份**虚构合成稿件**（`assets/demo-case.json`、`assets/clean-case.json`），仅用于自测，不代表官方案例或官方评分。第一份植入 18 类可核对问题（其中 9 类必须复算才能发现），第二份是完整报告的对照稿件（预期零发现）。对照基线是脚本内置的「表面关键词扫描」：只检测 `p = 0.000`、配对词 + independent t-test、缺 power/missing/CI 字样，不做任何数值复算，也不产出原文定位。

| 核查方法 | 定位到原文的发现 | 命中植入规则（18） | 命中需复算规则（9） | 对照稿件误报 |
| --- | ---: | ---: | ---: | ---: |
| 表面关键词扫描 | 0 | 4 | 0 | 0 |
| 本 Skill 规则引擎 | 18 | 18 | 9 | 0 |

本 Skill 在合成稿件上输出 18 条发现（critical 2、major 10、minor 6；fact_error 11、insufficient_evidence 3、reporting_norm 4），全部带逐字引文并通过 `verify`；对照稿件输出 0 条发现、`status: pass`，仅 `fact_check` 因外部事实不可离线核验保持 `to_review`。两次独立运行 `demo` 生成的 `result.json` 与 `compare.json` 逐字节一致。

`python -B -m unittest discover -s tests -p test_review_methods_skill.py -v` 的 40 项测试全部通过，覆盖分布函数与教科书临界值、规则触发（显著性翻转判 critical、CI 与 p 冲突、百分比与流水、均值±SD 复算、设计与报告缺项、中英文稿件）、真实稿件精度（单侧检验、组间变化比较、截断百分比、构成比 CI 与最近 CI 配对、基线可比性措辞与因果推断方法学、摘要每臂数字、叙述式引用、F19 语义、χ² 无括号写法、非法 p、综述稿件豁免、参考文献区不参与关键词命中、跨行 p 配对、配对 df 显式 pairs、流水账取分析前最后入组数、p 小数逗号、Bibliography 标题、字符串式契约字段、方法标题变体与文末声明区、字符串契约大写字段名）、异常降级 `tool_error` 诚实 partial 结果、契约字段映射、`--text` 覆盖、空输入/坏 JSON/缺失附件/缺失 case 文件、篡改检测与字节级确定性。

上述数字只来自自造样例，没有使用官方固定案例、白板或预写答案，也没有据此推断相对平台基础 Agent 的收益。真实稿件的 OCR 质量、表格图注、领域性变量定义、引用是否支持原句以及外部事实仍需人工复核；纯 PDF 无文本层时需要环境提供的抽取工具。

作品按 MIT 许可公开。制作记录仅含本题公开说明、实际操作和自造材料，路径使用占位符，不含私人会话或真实论文数据。
