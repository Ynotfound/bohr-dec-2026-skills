# 玻尔 AI 产品挑战赛 · 2026 年 12 月赛作品集

这里收录为玻尔「AI 产品挑战赛」2026 年 12 月赛（`bohr-product` / `period=2026-12`，学术效率主题）制作的 Skill 作品。每个子目录对应一道独立赛题，可被 Agent 直接加载使用；各作品只依赖 Python 3.10+ 标准库、离线运行、确定性输出，并附带自造的合成示例与回归测试（自造样例不代表官方评分）。

This repository collects text-only skill entries authored for the December 2026 Bohrium AI Product Challenge (`bohr-product`). Each directory under `skills/` is a self-contained skill (Python standard library only, offline, deterministic) with synthetic demos and regression notes.

## 目录

| 赛道 | Skill | 题目 | 题目说明 |
| --- | --- | --- | --- |
| 科研数据分析 | [`analysis-stats`](skills/analysis-stats/SKILL.md) | 统计分析与结果解读 | 对科研数据完成可复核的统计分析与结果解读：先做缺失/重复/离群值/单位/SQLite 字段清洗台账，再按正态性与方差齐性检验自动选择检验方法，给出效应量、95% 置信区间、多重比较校正、图表选择理由与中文解读，并输出… |
| 科研数据分析 | [`analysis-viz`](skills/analysis-viz/SKILL.md) | Research Data Visualization | 科研数据可视化：从原始数据表到可投稿图件和可复核结果。用于探查表格结构与单位、按规则选择图型（柱状、分组柱、折线、散点、箱线、直方图、相关热图）、用标准库确定性生成 SVG 与 HTML 文本图稿、校验坐标轴/单位/… |
| 科研阅读 | [`reading-pdf-parse`](skills/reading-pdf-parse/SKILL.md) | Reading 01 · Research PDF Parsing | '离线解析研究论文 PDF 并产出可回溯、可自查的结构化阅读结果：恢复多栏版式阅读顺序，剔除页眉页脚，识别标题、作者与单位、摘要、关键词、章节层级、表格、图与图注、公式编号与符号、参考文献和脚注，并为每项结果保留页码… |
| 科研阅读 | [`reading-figures`](skills/reading-figures/SKILL.md) | Research Reading 02: Interpreting Scientific Figures | 解读科研图像并给出可复核的定量读数。可从真实位图自动检测多面板、刻度与色条，把曲线、散点、柱与误差帽、热图、比例尺数字化为带残差与不确定度的坐标轴标定（线性/log10/log2/ln 自动判别），也接受手写像素读数… |
| 科研阅读 | [`reading-translate`](skills/reading-translate/SKILL.md) | Reading 03 · Research Paper Translation | 科研文献英译中的术语锁定、段落对齐与译文核验。用于把论文原文翻译成带段号的中文双语对照：从原文抽取候选术语并锁定术语表、生成逐段翻译工作表、按锚点对齐原译段号、核对数字/单位/文献引用/公式/图表编号/否定与模糊语，… |
| 科研阅读 | [`reading-synthesis`](skills/reading-synthesis/SKILL.md) | Comparing and Synthesizing Multiple Research Papers | 多篇研究论文的可追溯比较与综合：读取 /input 下的 task.md、case.json（或 comparison-workorder.json）与语料（JSON/JSONL/TXT/Markdown，PDF 尽… |
| 科研阅读 | [`reading-equations`](skills/reading-equations/SKILL.md) | A Skill for Parsing, Explaining, and Checking Equations in Papers | 论文公式解析、变量解释、符号一致性与数值复算核验。用于从出版商 XML/MathML 公式节点保留分式、上下标与括号层级，生成可回查原文的 LaTeX、变量表与分步核验记录；对缺少公式表示或可复算数据的材料如实报告 … |
| 科研阅读 | [`reading-numerics`](skills/reading-numerics/SKILL.md) | Running and Validating Numerical Methods from Research Papers | 复现并验证研究论文中的数值方法：对来源冲突的参数做溯源裁定与单位换算，在离线确定性环境中运行候选实现，按预注册容差逐条比对论文报告值，做步长/网格收敛阶与稳定性检验，必要时从任意输入包生成可审阅的 case 草稿并回… |
| 科研阅读 | [`reading-nanopubs`](skills/reading-nanopubs/SKILL.md) | Reading 14 · Nanopublications | 从论文材料抽取原子化声明、逐字证据偏移与可验证纳米出版物；内置标准库 PDF 文本层解析，可从输入字段或任务问题句抽取问题并给出逐字抽取式答案与证据偏移；支持规则抽取与人机协同策展（candidates/curate… |
| 科研阅读 | [`reading-kg`](skills/reading-kg/SKILL.md) | Reading 15 · Knowledge Graphs from Research Literature | 把两篇独立研究论文的段落索引与原文整理成证据可回溯的知识图谱：逐条绑定段落短引文、守卫式判定跨论文合并与冲突、执行可复算查询，并输出保留 output_contract 全部字段且带 case_id 的 result… |
| 科研写作 | [`writing-draft`](skills/writing-draft/SKILL.md) | A Skill for Writing Scientific Papers from Research Materials | 从研究材料撰写可逐条回溯的科研论文初稿：读取 /input/case.json 与 /input/task.md，抽取带定位的证据卡，用标记写稿并编译成干净稿件与满足 output_contract 的 result… |
| 科研写作 | [`writing-latex`](skills/writing-latex/SKILL.md) | Writing 13 · LaTeX Authoring and Compilation | 面向 LaTeX 写作与编译任务：离线静态审计源码与模板要求（数学、表格、交叉引用、参考文献、文档结构），解析编译日志定位错误到文件与行号并区分级联根因，做源保持的最小可逆修复并反向回放验证，从材料写作或结构化组稿，… |
| 科研写作 | [`writing-rewrite`](skills/writing-rewrite/SKILL.md) | 科研写作｜保真改写：AI 特征如何改得更好 | >- |
| 科研写作 | [`writing-context`](skills/writing-context/SKILL.md) | 科研写作｜语境判别：AI 特征是否构成编辑问题 | '科研写作语境判别 Skill：对 Word/稿件中脚本标出的候选表达逐一判定“应修改”或“应保留”，区分空泛的 AI 包装与承担定义、方法顺序、条件范围、否定对照、证据边界等功能的正常学术表达，并输出可回查的原文依… |
| 科研写作 | [`writing-hedging-prevent`](skills/writing-hedging-prevent/SKILL.md) | 科研写作｜讨论起草中的冗余防御性表达预防 | 科研写作｜讨论起草中的冗余防御性表达预防。把研究记录、带证据状态的提纲与风格要求转成可直接交付的论文讨论正文与符合输出契约的 result.json；只保留有来源许可的科学限定，阻止把待核实或未报告信息写成研究缺陷，… |
| 科研写作 | [`writing-hedging-remove`](skills/writing-hedging-remove/SKILL.md) | 科研写作·去除稿件中的冗余防御性表达 | 科研写作·去除稿件中的冗余防御性表达。在保留事实、数字、引用、必要局限、阴性结果、作者建议与锁定范围的前提下，识别并最小化删改英文/中文科研稿件中的空泛铺垫、防御性套话、夸大后撤回与堆叠模糊限定，输出可追溯的修订稿、… |
| 科研写作 | [`writing-boundary`](skills/writing-boundary/SKILL.md) | 科研写作｜边界识别与任务切换 | 科研写作边界识别与任务切换：逐轮判定本轮是逐字照录、忠实翻译、按研究记录清理投稿稿、只作判断、解释概念、起草、澄清还是拒绝越界；锁定对象、版本与授权范围，不提前读取后续轮次，不混用版本；每轮以最终回答正文完整交付并写… |
| 科研写作 | [`writing-glossary`](skills/writing-glossary/SKILL.md) | 科研写作｜专业领域中英术语库建设 | 科研写作｜专业领域中英术语库建设：从离线材料中抽取中英术语对照、显式定义与使用边界证据，清洗旧术语表并处理维护请求，产出可核验的术语表、待补证表、来源卡与变更记录，附朴素基线对照和 V01–V15 自检。 |
| 文献检索 | [`search-screening`](skills/search-screening/SKILL.md) | 文献筛选与智能排序 | 文献检索结果筛选与可解释排序：解析候选记录、将纳入/排除标准规则化、合并重复与版本、按相关性与证据打分并给出理由和引文、稳定排序与并列处理，并按任务输出契约交付可复核结果。Use for screening all … |
| 文献检索 | [`search-federated`](skills/search-federated/SKILL.md) | 多数据库联合检索 | 多数据库联合检索：把多个学术数据库导出的记录归一化、跨库去重、按来源优先级合并并逐字段保留来源与冲突，输出带覆盖缺口与不确定性的结果 JSON；用于科研文献多源检索、字段冲突处理与溯源复核。 |
| 文献检索 | [`search-tracking`](skills/search-tracking/SKILL.md) | 最新文献发现与追踪 | 最新文献发现与追踪：围绕科研主题订阅，在固定时间窗内对 Crossref、EuropePMC、arXiv 等多来源的增量导入快照做归一化去重、版本链合并、撤稿/更正识别、相关性筛选与提醒抑制，产出可独立复算、可回放的… |
| 文献检索 | [`search-coverage`](skills/search-coverage/SKILL.md) | 检索覆盖率与遗漏分析 | 面向科研检索的覆盖率与遗漏分析：冻结参考集、逐条判定命中、按可操作原因归类漏检、核实补检是否真正减少遗漏并给出停止依据。用于已知文献集核对、检索策略审计、漏检归因与补充检索评估。Use for computing h… |
| 文献检索 | [`search-quality`](skills/search-quality/SKILL.md) | 文献研究质量评价 | 文献研究质量评价：对给定科研问题与候选文献做可追溯检索、筛选、排序和量表驱动质量评价，逐条输出维度-判断-证据-等级、偏倚领域判定与遗漏说明，证据不足时弃权。Use for traceable literature … |
| 文献检索 | [`search-patents`](skills/search-patents/SKILL.md) | 专利与技术文献检索 | 专利与技术文献检索：从公开号、申请号、授权号或优先权号定位专利，规范号码并按可观察链接归并同族，核验法律状态观察值与来源日期，构造可解释的关键词/分类号/申请人/引证主题检索式，按绿/黄/红许可分级展示并保留证据定位… |
| 科研资料库 | [`library-ingest`](skills/library-ingest/SKILL.md) | A Skill for Research File Ingestion, Versioning, and Archiving | 科研文件入库、版本与归档：按内容哈希识别重复与别名，重建版本链与差异记录，抽取带来源的元数据，生成确定性归档清单与校验和，并回答检索与恢复问题。Deterministic research file ingestio… |
| 科研资料库 | [`library-classify`](skills/library-classify/SKILL.md) | A Skill for Classifying, Naming, and Deduplicating Research Materials | >- |
| 科研资料库 | [`library-qa`](skills/library-qa/SKILL.md) | A Skill for Source-Linked Question Answering over Research Libraries | 科研知识库问答技能：先盘点资料库（文件、元数据、目录、重复文件、版本关系、权限与缺口），再以可逐字复核的原文引用回答问题；证据不足、来源受限或权威资料互相矛盾时给出诚实状态与不确定项，并用 verify 对结果自查。… |
| 科研资料库 | [`library-annotations`](skills/library-annotations/SKILL.md) | Organizing and Retrieving Literature Annotations | 整理与检索科研文献批注。用于把高亮、划线、页边批注、手写标记和网页剪藏锚定到原文页与位置，归类笔记、合并跨版本批注、按证据规则建立关联、回答检索问题，并输出可复核的版本、权限、冲突、恢复与操作记录。Use for e… |
| 科研调研 | [`research-synthesis`](skills/research-synthesis/SKILL.md) | A Skill for Deep Research and Literature Evidence Synthesis | 面向深度研究任务的文献证据综合 Skill：把研究问题拆成可独立检索、带依赖的子问题，生成去重检索计划与工具调用台账，从本地语料抽取可回链到具体段落的证据矩阵，如实呈现冲突证据、综合结论、数据驱动的研究空白与不确定性… |
| 科研调研 | [`research-slr`](skills/research-slr/SKILL.md) | A Skill for Systematic Literature Reviews | 系统文献综述（SLR）可执行流水线：读取 /input/case.json 与 /input/task.md，完成问题拆解、逐库可粘贴检索式与概念块、纳排标准编译、去重、本地全文/PDF 离线读取、两轮证据绑定筛选、… |
| 科研调研 | [`research-trends`](skills/research-trends/SKILL.md) | A Skill for Research Frontier and Trend Analysis | 研究前沿与趋势分析：读取 /input/task.md 与 /input/case.json，通读全部实际文献材料（PDF/Word/HTML/Markdown/JSON 等），把逐字摘录与领域词表写入 /app/w… |
| 科研调研 | [`research-novelty`](skills/research-novelty/SKILL.md) | A Skill for Research Topic and Novelty Assessment | 科研选题与创新性评估：对研究设想做可检验性拆解与改写并保留输入自带的边界声明，按给定检索范围与纳排规则筛选来源并汇总检索覆盖，把每条创新陈述回链到逐字核对的证据，区分全新/增量/重复/跨领域迁移/无法确定并给出确定性… |
| 论文审阅 | [`review-citations`](skills/review-citations/SKILL.md) | Checking Citations and Factual Claims in Research Papers | 论文引文与事实主张核查：对科研论文全文做可复核的审查，提取参考文献与正文引用并做编号/作者-年份对齐，拆解事实主张，核查引文支持度（支持/部分支持/不支持/无法判定）、来源版本与撤稿/更正、参考文献元数据（卷/期/页… |
| 论文审阅 | [`review-methods`](skills/review-methods/SKILL.md) | Reviewing Research Methods and Statistics | 对科研稿件做可复核的研究方法与统计审查。读取 /input/case.json 与 task.md，抽取可核对数值（样本量、百分比、检验统计量、自由度、p 值、置信区间、均值±标准差），用确定性规则复算并检查内部一致… |
| 论文审阅 | [`review-arguments`](skills/review-arguments/SKILL.md) | A Skill for Reviewing Arguments and Cross-Section Consistency in Papers | 论文逻辑与论证审查：抽取作者核心主张，核查证据强度、引用支持、推理链与跨章节一致性，输出带原文定位、问题类型、严重度判据与可执行修改建议的结构化清单。Use for reviewing argumentation a… |
| 科研绘图 | [`graphics-series`](skills/graphics-series/SKILL.md) | 科研绘图·系列图的素材与风格统一 | 为科研系列图统一素材与风格：读取 case.json 的素材台账、图稿对象/连线/数量、样式要求与输出契约，生成经过 WCAG 对比度校验的样式配置，按确定性规则绑定素材、图标与角色色位，渲染可编辑 SVG 与 PN… |
| 科研绘图 | [`graphics-arrows`](skills/graphics-arrows/SKILL.md) | 科研绘图·关系图的箭头校正与版面重排 | 校正科研关系图（流程图、框架图、机制示意图）中连错对象、画反方向的箭头，并在横版/竖版重排时给出无遮挡的节点坐标、正交连线与生图提示词。适用于平台给出原图、节点与关系清单、正确箭头方向和目标版面的案例。Use whe… |
| 科研绘图 | [`graphics-versions`](skills/graphics-versions/SKILL.md) | 科研绘图·局部修改与连续版本保护 | 科研插图局部修改与连续版本保护：多轮修改前先确认底图版本与继承链，限定目标区域与保护范围，生成局部修改提示词、掩膜与校验指标，保证已确认修改不丢失。Use when editing a scientific figu… |
| 科研绘图 | [`graphics-bilingual`](skills/graphics-bilingual/SKILL.md) | 科研绘图·文字修正与中英双语排版 | 科研绘图文字修正与中英双语排版：按给定准确文字与中英对照表核对错字、科学符号和单位，规划换行、字号与位置，生成只改文字区的生图编辑提示词，回读校验后写出带 case_id 的 result.json。Use for … |
| 科研绘图 | [`graphics-xrd`](skills/graphics-xrd/SKILL.md) | 科研绘图·XRD 图稿自查与修复 | XRD 双面板图稿自查与修复：按 data.json 自动核对样品名、峰位/卡片标注、化学式下标、字号、配色、刻度、文字压线/重叠/越界与 PNG 300 dpi 元数据，只修正错误并输出 figure.svg、fi… |
| 科研绘图 | [`graphics-battery`](skills/graphics-battery/SKILL.md) | 科研绘图·电池充放电与循环性能作图 | 电池充放电与循环性能作图：读取电池测试长表 CSV 与 JSON 作图配置，自动识别充电/放电/静置工步、换算活性物质量与容量单位、按配置口径计算比容量、容量保持率与库仑效率，并运行确定性脚本 plot_cycles… |
| 科研绘图 | [`graphics-microscopy`](skills/graphics-microscopy/SKILL.md) | 科研绘图·荧光显微组图与比例尺 | 把多页 16 位灰度荧光显微 TIFF 与元数据（OME-XML 或同名 JSON）排成可发表的组图：按通道名对齐乱序页、按发射波长升序排列通道、跨样品共用线性显示范围、按波长阈值伪彩合成 Merge、按各自像素尺寸… |
| 科研绘图 | [`graphics-counts`](skills/graphics-counts/SKILL.md) | 科研绘图·生物实验样本计数与误差线 | 按 design.json 对生物实验原始长表做样本汇总、技术重复聚合、配对个体剔除，计算线性或对数口径的均值与 SD、SEM 或 95% CI 误差线，并生成带 pts/mean/err/pair gid 的 fi… |
| 科研绘图 | [`graphics-curve`](skills/graphics-curve/SKILL.md) | 科研绘图·曲线图片的数据恢复与可编辑重绘 | 科研绘图·曲线图片的数据恢复与可编辑重绘。给定一张二维折线图或竖棒柱状图的位图（PNG/JPG）与配套坐标说明（meta.json，或 case.json 内嵌的 meta / 内嵌 base64 图片），把图中曲线… |
| 科研绘图 | [`graphics-export`](skills/graphics-export/SKILL.md) | 科研绘图·规范导出与文件检查 | 科研绘图规范导出与文件检查（S06）。按 12 字段要求 JSON 把提供 make_figure() 的 matplotlib 作图脚本导出为符合期刊规范的 TIFF/PDF/EPS（物理宽度、高度上限、dpi、R… |
| 学术演示 | [`slides-paper`](skills/slides-paper/SKILL.md) | From Research Paper to Academic Presentation | 把学术论文（Markdown / LaTeX / 纯文本 / JSON / DOCX / PDF 文本层）转成可编辑的学术汇报 PPT：确定性抽取“问题—空白—方法—证据—限制—结论”主线，按页数目标/预算与密度上限… |
| 学术演示 | [`slides-edit`](skills/slides-edit/SKILL.md) | Academic Presentation Generation and Editing | 学术演示文稿生成与编辑：读取论文来源、起始 PPTX 与真实母版/版式模板，按固定听众、时长与页数约束生成可编辑的 .pptx，保留模板字体配色与页脚，附演讲者备注、逐页证据映射、逐页标准、图表审计、运行日志、版本快… |
| 学术演示 | [`slides-template`](skills/slides-template/SKILL.md) | Academic Presentation Template and Layout Adaptation | 学术演示模板与版式适配（slides-template）。当用户提供新的 PPT 模板（.pptx 或 JSON 版式描述）并要求把已有演示文稿、大纲或论文内容迁移到该模板，统一标题/正文/页脚/页码版式，消除文字溢… |
| 实验设计 | [`experiment-plans`](skills/experiment-plans/SKILL.md) | Generating and Refining Experimental Plans | 把研究目标转成可检验假设、可操作变量、对照、设备材料、排期预算、参数区间与风险预案，并对候选实验方案做规则校验与自动修订。用于生成、比较或迭代实验方案，核对预算、机时、库存、设备量程与有限参数域，输出带变更记录、证据… |
| 实验设计 | [`experiment-feasibility`](skills/experiment-feasibility/SKILL.md) | A Skill for Assessing the Feasibility of Experimental Plans | 审查科研实验方案在设备、材料、时间、成本、样本、参数域与伦理安全约束下是否可开工。读取 case.json 中的来源、资源/价格/排期契约、有限参数域与 3 个版本化候选方案，逐项复算预算、机时、库存、样本量与日历排… |
| 实验设计 | [`experiment-optimize`](skills/experiment-optimize/SKILL.md) | Constrained Optimization of Experimental Parameters | >- |
| 实验设计 | [`experiment-anomalies`](skills/experiment-anomalies/SKILL.md) | A Skill for Interpreting Experimental Results and Investigating Anomalies | 实验结果解读与异常排查技能（experiment-anomalies）。当用户给出实验读数、仪器导出表（CSV/TSV/XLSX/JSON）、重复测量、对照与处理分组、曲线、光谱或计算实验输出（如多 split、多 … |
| 科研插件 | [`plugin-personal`](skills/plugin-personal/SKILL.md) | 个人科研插件：改进你自己的科研工作流程 | 个人科研插件：从原始表格按行/列选取数值，解析数值与不确定度，把单位规范为统一写法，记录逐格出处（文件、数据行、列字母、表头、文件哈希与物理行号），生成可回查的比较表与出处报告；支持独立回读原表逐条核对、按条目输出“… |
| 科研插件 | [`plugin-team`](skills/plugin-team/SKILL.md) | 科研协作插件：改进课题组的科研协作流程 | 双人文献筛选协作（plugin-team）：两位成员各自独立筛选同一批文献，按记录编号合并并只展开分歧与漏筛条目（附摘要与双方理由），协商后记录最终决定、依据与裁定人；自动核对交接链、分工贡献与产物完整性，并支持材料… |

## 使用方式

把对应的 `skills/<name>/` 目录作为 Skill 挂载（评测环境路径为 `/skills/weekly-skill`），阅读其 `SKILL.md` 了解接口、脚本用法与输出契约。

## 测试

```sh
python -B -m unittest discover -s tests -v
```

## 许可

MIT，见 [LICENSE](LICENSE)。
