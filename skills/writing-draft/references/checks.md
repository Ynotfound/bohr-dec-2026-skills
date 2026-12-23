# 检查项、算法与边界

## 1. finding 码表

| 码 | 级别 | 触发条件 | 处理 |
| --- | --- | --- | --- |
| `UNSOURCED_NUMBER` | high | 稿件数值令牌找不到数值相等的证据卡 | 改回卡片原值或删去；确需该值则说明材料缺失 |
| `UNIT_MISMATCH` | medium | 数值匹配到卡片但单位归一化后不同 | 改成材料单位或核对换算 |
| `EVIDENCE_UNRESOLVED` | high | `[E###]` 不在 cards 中 | 用 `cards --list` 修正 |
| `CITATION_UNRESOLVED` | high | `[@key]` 不在文献卡中 | 修正键或删除；不得虚构文献 |
| `CLAIM_EVIDENCE_MISMATCH` | medium | 含数值句子的证据标记未覆盖句中**全部**数值令牌（纯数值卡只算自身值；stat 卡算自身及原文子数值；段落/笔记/图注/行卡算原文所有数值与 `col=value`；行卡字典值亦计入） | 补标覆盖该数值的卡（如整段笔记卡）或删去无法溯源的值 |
| `CLAIM_UNMARKED` | low | 含数值句子没有 `[E###]` 标记 | 补标记（数字仍须已被某卡覆盖） |
| `SECTION_MISSING` | high | required 章节未出现 | 补写该节或调整 `sections_required` |
| `ABSTRACT_NUMBER_UNSUPPORTED` | medium | 摘要数值在方法/结果/讨论/结论中找不到同值 | 摘要只用正文出现的数值 |
| `SAMPLE_SIZE_VARIANTS` | medium | 稿件出现多个不同 `n = X` | 核对分组/汇总口径，必要时在 GAP 说明 |
| `MATERIAL_CONFLICT` | medium | 材料同语境数值互相矛盾（自动并入 gaps） | 草稿保留分歧并写 `[[GAP: 请确认]]` |
| `REFERENCE_FIELD_MISSING` | low | 文献卡缺 authors/year/title/journal/doi | 照实渲染缺项，不补造 |
| `REFERENCE_UNCITED` | low | 有文献却从未被 `[@key]` 引用 | 引用或说明 |
| `CITATION_TEXT_UNMATCHED` | low | 正文 `(Author, Year)` 与文献卡不符 | 改用 `[@key]` 或核对文献 |
| `CITATION_INDEX_OUT_OF_RANGE` | high | 数字引用 `[n]` 超出文献条目数 | 修正编号 |
| `ABBR_UNDEFINED` | low | 全大写缩写未在稿内定义（忽略常用词表，含常见统计/化学/方法缩写） | 首次出现处写全称（缩写） |
| `CONTRACT_FIELD_MISSING` | high/low | result.json 缺 output_contract 字段（required 为 high，可选为 low） | 补字段 |
| `CONTRACT_FIELD_EMPTY` | high/low | 字段为 null/空串/空列表/空字典（required 为 high，可选为 low） | 用 notes 显式填充或说明 |
| `CASE_ID_MISMATCH` / `CASE_ID_MISSING` | high/medium | case_id 与 case.json 不一致或缺失 | 保留原 case_id |
| `STATUS_INVALID` | medium | status 不在 complete/partial/needs_review/failed | 修正 |
| `MARKER_RESIDUAL` | high | 稿件残留 `[E###]`、`[@...]`、`[[GAP` | 用 build 输出替换 |
| `MANUSCRIPT_UNAVAILABLE` | high | check 找不到稿件文本 | 检查契约字段或 `--manuscript` |

## 2. 数值抽取与匹配

- 数值清洗：先统一 `−/–/—` 为 `-`、全角 `％` 为 `%`、`NBSP` 为空格；带千分位的整数（`1,250`）去掉逗号，欧洲小数逗号（`41,8`）转小数点；科学计数 `1.2 × 10^3`、`4.2 × 10⁴`（上标指数）、`2.5e-3` 规范化为普通十进制字符串（指数绝对值 ≤30）。`p` 值、`n`、SD 等统计量保留原始写法。
- 单元模式优先于通用数字（后加入者不覆盖已覆盖区间）：`x ± s`、`SD 4.7`/`SE`/`SEM`（生成独立 `stat` 卡，单位 `sd`）、`p < / = / > 0.05`（可带 `-values` 复数）、`n = 12`、`12-fold`、科学计数（带单位时）、区间 `10-20%`/`5 to 10 mg/kg`（仅当区间后带单位时拆成两端同单位数值；无单位区间留给通用规则）、固定 `NUM` 组合；最后通用数字须带单位、带小数点或整数位 ≥3 才收录（避免章节号、纯小整数噪声）。
- 单位表覆盖常见 SI、浓度、时间、温度、计数、`%`（含全角）、`mg kg-1` 类复合单位与 `w/w` 等；抽取时把 `％→%`、`℃→°C`、`µ→μ` 规范显示，`norm_unit` 进一步小写、去空格并把 `mg kg-1`/`mg kg−1`/`mg·kg-1` 等归为 `mg/kg`；不自动换算（如 mg/L 与 g/L 视为不同单位并报 `UNIT_MISMATCH`）。
- 句切分：句末 `.!?。！？` 后断句，但 `et al.`、`Fig.`、`Eq.`、`vs.`、`No.`、`Tab.`、`Ref.`、`ca.`、`e.g.`、`i.e.`、`Dr.`、`St.` 等缩写与首字母缩写（`J. Smith`）处不断句；小数点（`41.8%`）不断句。断句用于 evidence_map 逐句定位与 `CLAIM_EVIDENCE_MISMATCH`。
- 匹配：`Decimal` 相等，或卡片值按稿件的小数位数四舍五入（HALF_UP/HALF_EVEN/DOWN）后相等且稿件至少保留 1 位小数。整数舍入（41.8→42）不视为匹配。
- 稿件扫描前屏蔽（等长空格替换）：DOI、URL、行内代码、`[GAP: ...]`、`[n,m]` 数字引用、`Figure/Table/Fig./表/图 N` 标签中的编号、`(Author, Year)` 与 `Author et al. (Year)` 年份。参考文献章节整体跳过。
- 摘要-正文核对：摘要每个数值令牌须在 Methods/Results/Discussion/Conclusion 找到相等或可舍入对齐的值。

## 3. 材料矛盾窗口（MATERIAL_CONFLICT）

对每个数值/统计卡，取其所在句子中该数值之前最多 4 个词元，把数字替换为 `#`、小写、附上归一化单位，形成上下文键；要求至少 2 个含字母词元且有一个长度 ≥3（过滤 `n = #` 这类泛化键）；表格行卡的键额外加首列身份（`row:首列=值`）避免把不同处理行当成冲突。同一键下出现多个不同数值即为矛盾。该规则是保守的启发式：它能发现"同一句式同一指标两种数值"（如记录 41.8% 与图注 42.3%），但不会理解语义，其余矛盾需人工阅读。

## 4. 论断追溯率

`evidence_map` 中每句为一条 claim。`factual_sentences` = 带 evidence、带 citations 或含数值令牌的句子；`factual_traced` = 其中带 evidence 或 citations 的句子；`ratio` 为两者之比。`build` 的 `checks.summary.traceability` 与 `demo` 报告使用同一算法。

## 5. 章节规范化与必需章节识别

标题匹配中英文同义词并映射到 canonical 名（abstract/keywords/introduction/methods/results/discussion/conclusion/limitations/data_availability/funding/author_contributions/conflict_of_interest/ethics/acknowledgements/references/supplementary）；`Results and Discussion` 同时覆盖 results 与 discussion；方法类同义词含 `材料和方法/材料与方法/实验方法/研究方法`。`sections_required` 中非 canonical 的词按标题子串匹配。

题面必需章节检测：把 task/instruction/description/契约描述拼成文本并按句/分句切分；某同义词只有出现在带要求线索（包含/包括/含/需/须/要求/附/至少/写明/给出/with/include/includes/contain/requires/must/should/organize/structure/section/format/template/comprise/consist 等）的子句中才计入；英文同义词若在题面中首字母大写（如 `Results`）也直接计入。这样既能识别"需包含 Abstract、Introduction、Methods、Results、Discussion、Limitations 与 References"这类中英文要求，又不会因为题面出现 "method"、"results" 等普通词而误强制章节。未命中时 `required_sections_source = none_detected` 且不强制章节，并在 `uncertainty` 说明。

## 6. 边界与限制

- 抽取是模式驱动的：特殊统计（回归系数、置信区间上限、p 值范围如 `p < 0.001` 只在卡片原样存在时匹配）、图中像素读数、公式推导不在范围内；需要时把推导结果作为文本材料提供或人工核对。
- 科学计数法只支持 `×/x/*/· 10^n`、上标指数与 `e` 记法且指数 ≤30；更复杂的表达式按原样字符串处理。
- 单位不做换算，只做归一化比较；跨币种/跨度量不做推理。
- 作者-年份引用解析使用第一作者姓氏与年份；同名同姓同年的不同文献需人工核对。作者串以 `;`、`and`、`&` 分隔或单个 `姓, 缩写` 形式可正确取姓；其它自定义格式可能只取首段。
- 数值舍入只按小数位，不处理有效数字差异。
- 材料矛盾检测是启发式窗口，可能漏检语义矛盾，也可能把不同指标的同句式误报为 medium（需人工确认，仍保留在 `gaps`）。
- 文档解析是纯标准库实现：PDF 支持常见未加密文本 PDF（Flate/ASCIIHex/ASCII85、ObjStm、ToUnicode、Identity-H），不支持加密 PDF、扫描图像 OCR、LZW/JPEG 流与复杂排版重排；DOCX/XLSX/PPTX 只读正文文本/单元格/幻灯片文本，不读批注、脚注、图表图片与公式；HTML 只做标签剥离，不做 CSS 布局还原。解析失败或无法提取文字时返回 warning，不中断流水线，也不会编造内容。
- `build` 不调用任何模型、不联网、不修改输入文件；所有结果可由相同输入逐字节重现（`verify`）。
