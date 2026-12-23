# research-trends 提交说明

本目录是一个面向研究前沿与趋势分析的可提交 Skill：把跨年份文献语料整理成可复算的时间趋势、主题演化、分阶段代表作、研究前沿、冲突证据、限定研究方案与有证据支撑的研究空白，并严格按输入输出契约写出带 case_id 的 result.json。

## 好任务
- 题目要求对研究语料做前沿与趋势分析，同时给出输出契约与运行预算；评价同时看内容质量、使用增益、创新性、可靠体验与生态贡献。
- 本题天然适合做成确定性、可复核的工具型 Skill：文献年份口径不一、主题别名多、代表作容易被高被引综述垄断、研究空白容易凭“语料里没看到”臆测，这些都是可规则化、可自查的痛点。
- 交付同时提供可执行核心、verify 重算自检、朴素基线对照与合成样例，任何读者都能离线复现并检验结果是否自洽。

## 好作品
- 目录结构：SKILL.md（YAML frontmatter：name、中文 description、English keywords）、references/methods.md（算法与阈值）、references/contract.md（契约与退出码）、scripts/、assets/、SUBMISSION.md、GITHUB_URL.txt、LICENSE.txt、agents/openai.yaml。
- 算法核心（仅 Python 3.10+ 标准库、离线、无第三方依赖）：多格式语料摄取（json/jsonl/csv、md/txt/rst/tex 文本分篇抽取、PDF 经 pdftotext/pypdf/fitz/pdfminer 或标准库 zlib+文本算子兜底解析、记录 path 文件展开、无内联记录时自动发现同目录材料、同一显式 id 合并元数据与全文）；年份口径优先级（stated→print→online→preprint）与口径敏感性；DOI/标题并查集去重；别名表 + 词表 + 歧义标注的主题规范化，以及无关键词记录的确定性自动短语主题（df≥2，标题/摘要优先，标记 topics_auto_derived）；窗口状态机（emerging/growing/declining/stable/sparse_evidence/undetermined_short_span）与术语漂移；去尖峰后的 2 年对 2 年拐点判定（ratio、最小增幅、sustained、贪心非相邻、置信度）；按拐点与主题周转划分阶段；40/20/20/20 加权代表作评分（阶段被引百分位、方法首创、主题首篇、阶段新主题），先覆盖后补分并保留方法首创名额；仅从显式局限/未决/冲突陈述聚类的空白判定（gap 需 ≥2 条独立文献，否则只算 single_source_lead）；研究前沿排序（emerging 权重 1.0、growing 0.8 + 占比变化）、冲突证据（仅从 unresolved_conflict gap 派生，reported_conflict 不裁决）、限定研究方案（bounded=true、executed=false、basis_ids 全部回链、显式约束或默认边界、not_claimed 列表）；claims 全部回链证据 id 与数字。
- 契约与可靠性：输出保留 case_id 及契约字段（原生/英文别名/中文契约字段别名/case 复制/not_computed 均可查，例如 研究前沿→research_frontier、冲突证据→conflict_evidence、研究方案→research_proposal、年度产出→time_trends）；`run`/`verify` 省略位置参数时默认 `/input/case.json` 与 `/app/output/result.json`；状态 complete/partial/insufficient_input 与 issues 明确；坏输入（缺文件、坏 JSON、标量顶层、缺配置）返回退出码 2 与可读 JSON 诊断而非 traceback；所有排序与舍入确定，UTF-8 无 BOM，两次运行字节级一致；SKILL.md frontmatter 的 description 以双引号包裹，可被严格 YAML 解析。
- 合成样例：assets/case.json 为自造虚构语料（文件内标注 SYNTHETIC FICTIONAL DEMO CORPUS，论文、期刊、DOI、被引数、局限陈述均为虚构），仅用于自测与演示；不代表任何真实文献或官方数据。

## 好效果
以下数字全部来自本机对合成样例的实际自测（自造样例，不代表官方评分）：
- 去重与口径：30 条原始记录 → 29 条唯一（合并 1 组重复，S030 并入 S005，被引取最大 180）；28 条有可用年份，S029 缺年份进入 issues 与 uncertainty，S012/S020 由 print 口径补年；2 条记录跨口径相差 1 年，跨口径拐点判定不同（stated 口径有 2020 拐点，online/print 仅 2 条记录判 insufficient_span）。
- 趋势：检出 2020 年上升拐点（前两年均值 2.00 → 后两年 5.50 篇/年，ratio 2.75，sustained，high）；2017 年（4 篇，邻年 1/2）判为单年波动，不升级为拐点。
- 主题：7 个规范主题。machine learning=emerging（3 篇全在后段窗口），heterojunction=declining（6 篇），photocatalysis=declining（7 篇），co2 reduction=stable（27 篇，术语漂移），single-atom catalyst=stable（28 篇，术语漂移），interface（被标为歧义词）与 computational screening 各 1 篇为 sparse_evidence。
- 阶段与代表作：3 个阶段（S1 2016–2018 7 篇；S2 2019–2021 13 篇；S3 2022–2023 8 篇），每阶段 3 篇共 9 篇。S1 中 S002（被引排名 7/7、12 次被引、方法首创）靠方法首创名额替换最弱入选者进入；S2 中 S014 同样以方法首创名额入选（长尾）；S3 的 S026 以方法首创 + 新主题首篇 + 阶段新主题居首且为长尾；统计上方法首创代表作 3 篇，朴素基线为 0。
- 研究空白：15 条显式局限/未决候选句 → 3 项 gap（stability 主题 5 条独立文献，high；operando/data_scarcity 3 条，high；selectivity_conflict 2 条，medium）+ 5 条 single_source_lead（各 1 条文献，low）；“absence from the corpus is never a gap”写入规则、结果与报告。
- 研究前沿：machine learning（emerging，权重 1.0，score 1.025，3 篇全在后段窗口）列为候选；其余稳定/衰退主题进入 leading_non_frontier 对照。
- 冲突证据：CF01 来自 unresolved_conflict 空白 G03（支持 S011、S018），状态 reported_conflict，报告中逐句列出冲突线索词，明确未裁决。
- 限定研究方案：P01，status=proposed、bounded=true、executed=false、constraints_supplied=false（使用 5 条默认边界），basis_frontier_topics=[machine learning]、basis_gap_ids=[G01,G02,G03]、basis_conflict_ids=[CF01]，basis_ids 共 7 条记录且全部回链证据矩阵；not_claimed 明确不声明全球完整性、全球新颖性、已完成实验，不裁决冲突。
- 结论回链：17 条 claims（拐点、波动、口径敏感性、主题演化、术语漂移、代表作、空白、研究前沿、冲突证据、限定方案，共 10 类 kind），全部带 ≥2 个证据 id 与可核对数字。
- 自检：verify 共 25 项重算核对全部通过；篡改拐点年份、case_id、前沿主题或把 proposal 的 executed 改为 true 后 verify 返回退出码 1 并给出失败项名称；空语料 case 输出 insufficient_input 且契约字段齐全。
- 多格式与真实由输入推导自测（虚构合成输入，均与 demo 输出明显不同）：① notes.md（3 篇）+ paper.pdf（标准库 zlib 解析 FlateDecode 流）+ extra.json（doc_id/published_year/times_cited/tldr/caveats 别名字段）+ snippet.txt（记录 path 展开）→ 6 条证据 id J1/R1/notes-doc01..03/paper-doc01，PDF 记录年份 2020、主题含 photocatalysis 与 co2 reduction、limitations 被抽出，同一局限句在 ≥3 条独立文献聚类为 gap，同目录无内联记录的 case 自动发现 papers.md 并纳入 2 篇；② 5 条无关键词记录 → 全部获得自动短语主题（T3=[synthetic]，词表 df 均 ≥2），unclassified_ids=[]，标 topics_auto_derived 并进入 uncertainty；③ 中文契约字段 + constraints → 研究前沿/冲突证据/研究方案/年度产出/证据矩阵/摘要/不确定性 均 alias_zh 解析，自定义指标 not_computed，constraints_supplied=true 且约束写入 proposal 与 screening criteria。
- 朴素基线对照（同一语料 12 项指标，朴素/本方法）：turning_points 0/1；gap_claims_with_ge2_support 0/3；claims_total 5/17；claims_with_ge2_supports 0/17；distinct_records 30/29；duplicates_merged 0/1；stages_with_representatives 1/3；method_first_representatives 0/3；representative_topic_coverage 0.2308/0.8462；year_coverage 0.9/0.9655；keyword_terms 21/7。
- 单元测试：27 个 unittest 用例（正常 / 边界 / 错误 / 确定性 / 多格式摄取 / 自动主题 / 中文契约与约束）全部通过；两次 demo 运行的 result.json、naive.json、compare.json、report.md 字节级一致。

## 演示与复现
```
python -B /skills/weekly-skill/scripts/research_trends.py inspect /input/case.json
python -B /skills/weekly-skill/scripts/research_trends.py run /input/case.json --out /app/output/result.json --report /app/output/report.md
python -B /skills/weekly-skill/scripts/research_trends.py verify /input/case.json /app/output/result.json
python -B /skills/weekly-skill/scripts/research_trends.py demo /tmp/rt-demo
```
`demo` 会在新目录写出 result.json、naive.json、compare.json、verify.json、report.md 并打印摘要（ok=true 表示 verify 通过）。

## 已知限制
- 所有结论仅来自提供的语料与配置，不做外部检索；缺少年份或主题关键词的记录会被列入 issues/uncertainty 并在相应统计中降级处理。
- 主题归并与空白归类依赖 assets/config.json 的别名表、词表与 gap_themes；未列出的近义表达会保持为独立主题或单源线索（可显式改写配置，不会被猜测合并）。自动短语主题是确定性的表面词组归并，不等同于权威分类法。
- PDF 文本抽取是尽力而为：优先外部工具或常见 PDF 库，均不可用时使用标准库 zlib + 文本算子解析未加密、文本型 PDF（扫描件/加密/复杂编码可能为空并列入 skipped_materials）。
- 研究前沿只表示所给语料内的近期相对增长，不宣称全球新颖性；冲突证据只转述语料陈述不裁决；限定方案未执行且受输入约束或默认边界限制。
- 拐点与状态规则对窗口长度、样本量与阈值敏感，小语料只给出规则内结论并标注 insufficient_span/undetermined_short_span；合成样例的数字仅用于自测，不代表任何真实领域判断或官方评分。
