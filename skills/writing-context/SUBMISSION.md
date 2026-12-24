# writing-context：科研写作｜语境判别：AI 特征是否构成编辑问题

- slug：`writing-context`
- challenge id：`ai-53cb5f80`
- 目录：`skills/writing-context/`（`SKILL.md`、`references/`、`scripts/`、`assets/`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`，共 29 个文件，合计 330407 字节）
- 运行环境：Python 3.10+ 标准库，离线、确定性，无第三方依赖，无网络调用。入口 `SKILL.md` 使用合法 YAML frontmatter（`name: writing-context`、单引号中文 `description`、`keywords` 列表），可被评测器直接解析安装。

## 好任务

**任务是什么。** 给定一篇 Word 稿件（段落列表、纯文本、base64 docx 或文件路径）与脚本标出的候选表达（黄色高亮或候选清单，含 id、原文片段 quote、脚本 trigger），逐一判定它在语境中是否构成编辑问题：严格二选一 `应修改` / `应保留`，并给出观察到的表达特征 features、语境功能 context_function、可回查原文的依据 evidence（含定位与所在句引文）、处理方向 handling（不重写原文）与置信度。输出 `/app/output/result.json`，统一外层字段 `case_id`/`result`/`evidence`/`status`/`uncertainties`，不重写原文，不扩大候选范围。

**为什么值得做。** 论文编辑与作者最常遇到的困境不是“看不出 AI 痕迹”，而是“看得出痕迹却分不清该不该改”：脚本按词表命中的“值得注意的是”“首先…其次…最后”“显著低于”“因此…应当…”“无需伦理审查”，其中相当一部分承载着定义、方法步骤、统计显著、否定对照、条件范围、证据与结论边界、伦理声明或未来研究议程。机械按命中修改会破坏学术信息（严重伤害），一律保留又放过真正的空泛包装与越界处方。本任务把“形式触发 ≠ 清单命中 ≠ 应修改”落成可评分、可复核的二元判定，并强调区分真实编辑问题、可保留的学术表达与需人工确认的边界情形。

**为什么可评。** 输出契约明确（外层五个字段，每条判断含 id、features、verdict、context_function、evidence、handling）；判定只有两个严格取值；依据必须能回查原文；处理方向必须写明保留什么。评分可同时考察二元正确率、语境功能与依据质量、编辑边界保护与结构化交付。

**适用面。** 医学/公共卫生综述、生态与环境横断面研究、社会学定性访谈、英文学术写作；也可复用于导师审稿、期刊编辑初审与写作课程反馈。

## 好作品

**核心设计一句话。** 用“确定性语境工作表 + 可审计规则引擎 wc_auto 自动基线 + 确定性复核工作单（review_packet.md / review_template.json）驱动语境复核 + override 覆盖 + 契约装配 + 交付前自查 + 字节级复算”七段流水线：worksheet 整理 Word 锚点、段落/句级语境与保护功能信号；`wc_auto.py` 按固定规则顺序给出可审计的默认判定（含位置、原文引文、针对本句的语境说明、处理方向、置信度与规则编号）；`wc_review.py` 把每个候选的原句、前句、后句、所在段落、保护信号、触发核对与复核问题排成工作单，迫使复核者（模型或编辑）逐条阅读语境后改写 override；`wc_build.py` 装配带统一外层字段的 `result.json`；`wc_check.py` 与 `verify` 拦截越界与不确定输出。`wctx.py solve /input --out /app/output --work /app/work` 可从输入直接端到端产出结果，判定完全由输入文本推导，不依赖手写 decisions.json；语境复核后用 `/app/work/override.json` 覆盖。

**评测契约对齐。**

- 入口：`SKILL.md` 位于 skill 根目录，安装到 `/skills/weekly-skill` 后可直接执行 `python -B scripts/wctx.py solve /input --out /app/output --work /app/work`。
- 输入：`/input/case.json` + `/input/task.md`，并自动读取可能存在的 `/input/common/output-requirements.md`（含同目录/上级/`environment/common` 与递归兜底）；`case` 参数既可是 JSON 文件、含 `case.json`/`input.json` 的目录，也可只给到环境根目录（递归查找 `*/input.json`、`*/case.json`，最多 4 层，跳过 `common`/`output`/`templates`）；支持嵌套容器与中文键名（`正文段落`/`候选列表`/`编辑范围`/`锁定范围`/`说明`/`输出字段`）、id→quote 字符串映射、自然语言范围（“第1段至第3段”“仅锁定第4段，逐字保留”）。
- 输出：`/app/output/result.json`，统一外层字段固定为 `case_id`、`result`、`evidence`、`status`、`uncertainties`；若输入 `output_contract` 使用 `judgments`/`items` 等不同子字段名，装配时统一映射为 `judgments`+`summary` 并在 `build_report.json` 记录 `contract_fill`；若 `output_contract` 缺失但检测到 `output-requirements.md` 的五个字段与判断字段线索，则按其自动合成契约。
- 只读输入：全程不写入 `/input`；退出码 0 表示无 high 级问题，1 表示 `check` 发现 high 级问题，2 表示参数/文件/JSON 错误并给出可读中文错误。全流程离线，仅用标准库，同一输入重复运行 `result.json`、`review_packet.md`、`review_template.json` 均字节一致。

**工作流。**

1. `wctx.py inspect /input`：概览 case_id、顶层键、稿件来源/段数/高亮数、候选（或高亮回退候选数）、范围、说明、契约与 `requirements_doc`。
2. `wctx.py solve /input --out /app/output --work /app/work`：一步完成 worksheet → auto → build → check，写出 `result.json`、`build_report.json`、`checks.json` 以及 `worksheet.json`、`auto_decisions.json`、`review_packet.md`、`review_template.json`。
3. 语境复核（必做）：逐候选阅读 `review_packet.md` 中自动基线、原句/前句/后句/所在段落/相邻段、观察到的形式、保护性信号、触发核对、范围核对与复核问题，回答五个复核问题，独立判断该短语在本句承担什么功能；把复核后的完整 `decisions` 写入 `/app/work/override.json`（可直接改写 `review_template.json`）。
4. 重新交付：`wctx.py solve /input --out /app/output --work /app/work --decisions /app/work/override.json`；覆盖项标记 `manual_override`，清单外 ID 标记 `manual_extra` 并在装配时被忽略且降级 `部分完成`；只改 verdict 未给依据的部分覆盖会在 `uncertainties` 追加不确定提示。
5. 等价分解：`context` → `auto` → `build --decisions ... --worksheet ... --out ...` 三步与 `solve` 的 `result.json` 字节一致；`context` 定位锚点（精确 → 归一化 → 模糊 → 偏移提示 → 高亮兜底）、切句，列出 AI 形式 F1–F8、保护功能 P1–P13（强/弱、是否落在候选跨度 `overlaps_span` 或同句 `same_sentence`）、`trigger_check`、`scope`（in_scope/locked/out_of_scope）与规则透镜 `lens`；`auto` 输出 `auto_decisions.json`，证据格式为“第 p 段第 s 句「候选原句片段」所在句「所在句片段」：语境理由”。如需自定义体裁/证据类型、作者/编辑范围、锁定范围或指定语境，可加 `--config /app/work/config.json`（模板 `assets/config_template.json`）：`genre`/`study_design`/`observational`（布尔）决定观察性与否，`edit_scope`/`locked`/`author_scope` 决定或追加范围，`focus_notes`/`context_notes`/`terminology` 写入语境说明；同一 quote 多次出现时按 `start`/`paragraph` 提示消歧。
6. 单独生成工作单：`wctx.py review /input [--out /app/work/review_packet.md] [--template /app/work/review_template.json] [--print-packet]`；无输出参数时把工作单打印到 stdout。
7. 交付自查：`wctx.py check /input --result /app/output/result.json --worksheet /app/work/worksheet.json`：20 余项 finding 代码，覆盖契约缺字段、ID 错配、二元 verdict、证据未回原文或跨段、锁定/超范围判修改、受保护功能被判修改、处理方向整段重写风险、未声明保留内容、保留项功能空泛、状态虚报等；high 级存在时退出码 1。
8. 确定性核对：`wctx.py verify /input --decisions /app/work/auto_decisions.json --worksheet /app/work/worksheet.json --out /app/output`（若使用了 override 则 `--decisions` 指向该文件）在临时目录重建并字节比对；`wctx.py demo --out /app/work/demo` 跑合成样例与基线对照。

**自动语境引擎 wc_auto 的规则顺序（命中即止，每个判定都记录 rule 与 certainty）。**

1. `anchor_not_located`：候选无法在原稿定位时保留并标人工复核（低置信）。
2. `scope_locked`：锁定段逐字保留（高）。
3. `scope_out_of_scope`：超出编辑范围的候选保留，不越界修改。
4. `protected_overlap`：强保护功能落在候选跨度内（定义、方法顺序、条件范围、否定对照、证据/结论边界、测量互证、理论框架、命题、伦理、统计显著、比较基线等）→ 保留（高）；`context_function` 按主保护功能写成针对本句的自然语言说明（如“在本句中，「…」交代方法步骤或操作顺序，删改会破坏方法可复现性”）。
5. `packaging_outside_protected`：包装/强调外壳位于候选跨度内，同句另有受保护陈述且不在候选跨度内 → 只清理外壳、必须保留同句受保护内容（中）。
6. `packaging_form`：跨度内仅强调/总结/过渡包装（可伴随价值拔高）→ 仅清理包装，降调不增事实（高/中）。
7. `future_research_agenda`：规范字面命中但主语是未来研究议程 → 保留（高）。
8. `procedural_requirement`：方法/程序性要求中的规范字面 → 保留并标人工复核（中）。
9. `practice_prescription_overreach`：观察性/综述类材料中以实践对象为目标下达指令 → 清理处方（高）。
10. `claim_without_protection`：未绑定条件或证据的规范/价值断言 → 清理（中，标复核）。
11. `enumeration_in_methods`（方法步骤编号保留）/ `decorative_enumeration`（装饰性序数罗列清理，视标题定置信）。
12. `hedge_epistemic`（或然/范围限制语保留）、`degree_with_data`（与统计量/比较基线绑定的程度词保留）/ `degree_inflation`（空泛拔高清理）、`causal_overreach_observational`（观察性证据上的因果动词降调）/ `causal_connective`（常规逻辑连接词保留）、`ai_form_outside_span`（AI 形式在候选跨度外，不扩大候选范围）与 `no_ai_form`（候选跨度内未检测到 AI 形式，脚本触发仅为形式线索，保留）。

标有 `review=True` 的边界项会在 `auto_decisions.json` 与 `result.json` 的 `uncertainties` 中列出需人工确认的事项；`handling` 对应修改项一律要求写明保留什么、禁止重写。

**复核工作单与 override。** `wctx.py review <case> [--out review_packet.md] [--template review_template.json]` 或 `solve --work` 写出两份确定性文件（同一输入字节一致）：`review_packet.md` 逐候选列出自动基线（verdict/rule/certainty）、候选文字与脚本触发、段落/句子/方法/出现次数定位、编辑范围核对、原句/前句/后句/所在段落/相邻段摘录、观察到的形式、保护性信号、触发核对、透镜提示、自动证据/功能/处理与复核问题，顶部附编辑边界、说明、输出契约、override 规则与五个复核问题；`review_template.json` 与 `decisions.json` 同形并预填自动文本（字段 `id`、`verdict`、`features`、`context_function`、`evidence`、`handling`、`certainty`、`auto_rule`、`auto_review`、`quote`、`paragraph`，构建器忽略附加字段）。`merge_decisions` 按 ID 覆盖（`rule=manual_override`）；若只改 `verdict` 而未提供 `features`/`context_function`/`evidence`/`handling`，会沿用自动文本并在 `uncertainties` 追加“人工覆盖了判定但未提供…，已沿用自动文本，需核对语境依据。”，完整覆盖则无此提示。

**模块。** `wc_docx.py`（stdlib 解析/生成 docx 与黄色高亮）、`wc_io.py`（案例读取、中文/嵌套别名与 `iter_boxes`、稿件兜底）、`wc_io_candidates.py`（候选/id→quote 映射/自然语言范围/说明/契约/requirements 文档归一）、`wc_features.py`（双语特征与保护目录、trigger 核对）、`wc_context.py`（定位、分句、范围核对、透镜）、`wc_auto.py`（自动语境引擎与 override 合并）、`wc_review.py`（确定性复核工作单与覆盖模板）、`wc_build.py`（契约装配）、`wc_check.py`（自查）、`wc_demo.py`（演示、多样例评测、docx 往返、纯高亮回退检查）、`wctx.py`（CLI）。规则说明见 `references/rules.md`，结构与 finding 代码见 `references/contract.md`。

**边界与异常处理。**

- 非法 JSON、缺文件、目录内无 `case.json`/`input.json` 一律退出码 2 并给可读错误；只读 `/input` 不被写入。目录只给到环境根目录时按深度递归查找 `*/input.json`、`*/case.json`（最多 4 层，跳过 `common`/`output`/`templates` 等目录），仍无则退出码 2。
- 输入为嵌套容器或中文键名（如 `case_input`/`environment` 内的 `正文段落`/`候选列表`/`编辑范围`/`锁定范围`/`说明`/`输出字段`）时，`iter_boxes` 与中文别名归一照常提取；候选清单可为 id→quote 字符串映射；范围/锁定可为自然语言（“第1段至第3段”“仅锁定第4段，逐字保留”）或 `start_paragraph`/`end_paragraph`/`begin`/`to` 别名。
- 同一 quote 在稿件多处出现时，按 `start`/`offset` 偏移提示优先，其次按 `paragraph`/`para`/`段落`/`段号` 段落提示取该段区间内首次出现，无提示取首次出现；Word 高亮兜底优先匹配同段区间，候选无 quote 时按剩余高亮顺序回退。config 可写在 case 的 `config` 字段或经 `--config` 传入；`config.locked` 与 case 自身锁定合并去重。
- 稿件缺失或解析失败写入 warnings、不编造原文；候选清单缺失但 docx 含黄色高亮时，按高亮在文档中的顺序生成候选（形如 `<case_id>-<n>`）并在 worksheet 记录 `candidate_source=highlights`。
- 重复候选 ID 自动加 `#2` 后缀；`quote` 缺失但有高亮时按高亮定位。
- 锁定段与超范围段落不得判修改，`wc_check` 以 high 级 `LOCK_VIOLATION`/`OUT_OF_SCOPE_REVISE` 拦截。
- 缺候选、非法 verdict、字段不全或清单外 ID 时降级 `status` 为 `部分完成` 并写入 `uncertainties`；`trigger_check.reproduced=false` 在 features 中注明形式误触发；超长或缺失字段不会虚报 `成功`。
- `--decisions` 指向的 override 文件不是合法 JSON 或不可读时，`solve` 不失败退出：退回自动基线继续生成 `result.json`，`uncertainties` 追加“override 文件 <名称> 无法读取（错误类型），结果基于自动基线，需复核”，并打印 warning；消息不含绝对路径。

**运行记录（M02）。** `assets/run_record.json`（schema `writing-context-run-record/1`）给出四套合成样例的确定性运行记录：每条含输入文件名/字节数/sha256、配置（无）、命令、流程阶段、退出码、输出文件与 `result.json`/`review_packet.md`/`review_template.json` 的字节数与 sha256、`status`、候选与判定计数（应修改/应保留）、`auto_rule_counts`、`checks.json` 汇总（high/medium/low/total）、与合成标签的逐例核对结果、异常列表（均为空）与局限性说明；每条记录经两次独立运行确认字节一致后写入，不含时间戳、随机数与绝对路径。P01 公开开发样例未随包提供，记录中如实标注 `available: false` 与未运行原因，未编造其输入或结果；取得真实 P01 输入后可按同样字段补记（`inputs`、`config`、`command`、`exit_code`、`outputs`、`checks`、`evaluation`、`exceptions`）。复现：`python -B scripts/wctx.py solve assets/sample_case.json --out /app/output --work /app/work`（其余样例同理）。

**自测。** `tests/test_writing_context_skill.py` 共 52 个用例全部通过：打包与仓库卫生（含严格 frontmatter 解析、四套合成样例/标签一致性、UTF-8 与体积限制）、docx 往返与错误信息、六种稿件形态、候选/范围/说明/契约解析、嵌套容器与中文键输入、id→quote 候选映射、自然语言范围与锁定解析、五种定位方式、特征与 trigger 检测、小案例与样例工作表、自动引擎四例全对与规则编号陷阱对照、天然语境化保护说明、契约变体与默认外层、override 合并与越界忽略、部分覆盖不确定提示、review 工作单与模板结构及确定性、review CLI 与 solve 工作目录产物、损坏 override 回退、递归目录解析（跳过 common）、demo 基线/多样例指标/docx 往返/纯高亮回退、CLI solve 端到端与确定性、auto→build 等价、verify 字节一致、目录输入、纯高亮输入、requirements 文档、坏输入退出码。第 4 轮新增 10 个用例：段落提示消歧重复 quote、高亮同段优先与无 quote 回退、config 切换观察性/非观察性规则、内嵌 config 覆盖范围/锁定/语境说明、author_scope 与 terminology 配置、扩展保护模式（相关性不等于因果/不得将/价值判断/理论视角）、修改类规则的“必须原样保留同句的…”与保留类规则的同句保护说明、run_record 与新鲜 solve 的 `result.json` sha256 一致、M02/配置文档同步。第 5 轮精修 2 个用例：收窄 P3（“仅针对…人群/机构”才算范围限定，避免把“必须针对…人群加强筛查”的实践处方误判为受保护）与 P4（“不应”需带“将/被视为/直接解读/据此/归因”等边界语境，避免把“不应忽视”类价值拔高当作受保护否定），并把“质性/田野”纳入观察性体裁标记；四套样例与 `assets/run_record.json` 的 `result.json` sha256 保持不变。

## 好效果

以下数字全部来自本仓库合成样例的实际自测（`python -B scripts/wctx.py demo --out /app/work/demo` 与 unittest）。**自造样例，不代表官方评分。**

**四套虚构样例（全部内容与标签均为虚构，仅用于演示与自测）。**

| 样例 | 体裁（虚构） | 段数 | 候选 | 应修改:应保留 | 契约 | 主要陷阱 |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | 医学/公共卫生叙述性综述《午睡时长与老年人认知功能》 | 18 | 12 | 4:8 | 标准 `judgments`/`summary` | 锁定声明段、研究议程、强调外壳、统计显著/否定对照、社区处方 |
| S02 | 生态学/环境科学横断面观察研究《城市湿地鸟类群落与夜间光污染》 | 18 | 12 | 4:8 | 标准 | 方法步骤编号、测量互证、证据边界、研究议程、熄灯政策处方、锁定段 |
| S03 | 社会学定性访谈《平台劳动与职业认同》 | 19 | 12 | 5:7 | 无 `output_contract`（测试默认外层与契约合成） | 编码步骤编号、定义与理论视角、装饰性编号、研究议程、平台罚款规定处方、锁定段 |
| S04 | 英文学术横断面调查《城市树冠与夏季地表温度》 | 18 | 14 | 6:8 | `items`/`summary` 变体 | 英文强调外壳、对比/条件范围、统计比较、研究议程、市政府规定处方、两条总结包装、锁定段 |

**S01 上各方法二元判定正确数（12 候选）。**

| 方法 | 正确数 | 错误候选 | 说明 |
| --- | --- | --- | --- |
| 朴素：脚本命中即判应修改（all_revise） | 4/12 | S01-3…S01-8、S01-9、S01-12 | 把方法顺序、样本量门槛、统计显著、测量互证、证据边界、研究议程、锁定声明全部误伤（受保护候选误改 7/7） |
| 朴素：一律应保留（all_keep） | 8/12 | S01-1、S01-2、S01-10、S01-11 | 放过引言拔高、强调外壳、总结包装与社区处方 |
| 仅按同段保护词判保留（paragraph_protect） | 10/12 | S01-2、S01-9 | 同句否定不在候选跨度内时误判；把未来研究议程句误判保留 |
| 规则透镜 lens（未经语境复核） | 11/12 | S01-9 | F8 规范字面命中“未来研究应优先采用纵向设计…”，实为研究议程 |
| 自动语境引擎 wc_auto（本 Skill 端到端） | 12/12 | 无 | S01 规则：1 程度拔高、2 包装外壳＋同句保护、3–8 跨度内保护重叠、9 未来研究议程、10 包装形式、11 实践处方越界、12 锁定段 |

**四套样例汇总（50 个候选：应修改 19、应保留 31；受保护候选 26 个）。**

| 方法 | 正确 | 准确率 | 精确率 | 召回率 | F1 | 受保护被误改 | 错误候选 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all_revise | 19/50 | 0.380 | 0.380 | 1.000 | 0.5507 | 26/26 | 31 个受保护候选全误改 |
| all_keep | 31/50 | 0.620 | 0.000 | 0.000 | 0.000 | 0/26 | 放过 19 个真实问题 |
| paragraph_protect | 40/50 | 0.800 | 0.7368 | 0.7368 | 0.7368 | 0/26 | 10 处（含 S02-5 方法编号、S04-1 英文外壳） |
| lens | 45/50 | 0.900 | 0.7917 | 1.000 | 0.8837 | 0/26 | S01-9、S02-5、S02-9、S03-9、S04-10 |
| wc_auto（本 Skill） | 50/50 | 1.000 | 1.000 | 1.000 | 1.000 | 0/26 | 无；四例 `auto_review_flags` 均为 0 |

**其他自测结果。**

- 四套样例经 `solve` 后 `checks.json` 均为 `high=0 medium=0 low=0 total=0`；`status` 分别为“成功：12/12 候选已判断（应修改 4，应保留 8）”“成功：12/12 候选已判断（应修改 4，应保留 8）”“成功：12/12 候选已判断（应修改 5，应保留 7）”“成功：14/14 候选已判断（应修改 6，应保留 8）”；`uncertainties` 均为空；S03 无契约时由默认外层装配补齐，S04 的 `items` 契约映射为 `judgments`+`summary` 且 `build_report.contract_fill` 记录映射。
- 确定性：同一输入连续两次 `solve` 的 `result.json` 字节完全相同；`auto`+`build --worksheet` 与 `solve` 字节一致；`verify` 重建字节一致；`review` 两次生成的 `review_packet.md` 与 `review_template.json` 字节一致。
- 复核工作单：对 S01 `review` 写出 12 候选的工作单与模板（14754 字符），模板可直接作为 `--decisions` 输入重建 `result.json`（缺项 0，verdict 与自动基线一致，不产生“人工覆盖”提示）；`solve --work` 自动写出 `review_packet.md` 与 `review_template.json`。
- 部分覆盖：只给 `verdict` 的覆盖按 `manual_override` 生效并追加“人工覆盖了判定但未提供…，已沿用自动文本，需核对语境依据”；同 verdict 的完整覆盖不追加提示。
- override 容错：损坏 JSON 的 `--decisions` 经 `solve` 仍生成 `result.json`（`status` 成功，`uncertainties` 1 条，仅含覆盖文件名不含绝对路径），退出码按 check 结果。
- 输入兼容：嵌套容器 + 中文键名 + id→quote 映射的合成输入经 `build_worksheet` 正常定位（需求句在锁定段判“应保留”）；`environment/cases/C07/input.json` 只给 `environment` 目录也能解析，`common/input.json` 被跳过；自然语言范围“第1段至第3段”“仅锁定第4段，逐字保留”解析为 `[{"start":1,"end":3}]` 与 `[{"paragraphs":[4]}]`。
- docx 往返：用候选跨度生成 12 处黄色高亮，docx 2198 字节、18 段，回读 12/12 与候选原文一致；只含 base64 docx 与高亮顺序、没有 quote 的 docx-only 案例 12/12 定位，lens 建议与文本版 12/12 一致。
- 纯高亮回退：仅含 `docx_base64`、无候选清单的目录输入经 `inspect` 识别“candidates fallback: 12 Word highlights”，`solve` 从高亮生成候选 `S01-hl-1` 起共 12 个（`candidate_source=highlights`），自动判定 12/12 与标签一致，`check` high=0。
- requirements 文档：无 `output_contract` 的 case 目录若含 `common/output-requirements.md`（列出五个外层字段与 id/features/verdict/context_function/evidence/handling 线索），`inspect` 显示 `requirements_doc` 与 `contract: found=True`，`solve` 按默认外层产出 `status` 为“成功：4/4 候选已判断（应修改 1，应保留 3）”，`check` high=0。
- override：对 S02-10 人工覆盖为 `应保留` 后重新 `solve`，`status` 变为“成功：12/12 候选已判断（应修改 3，应保留 9）”，high=0；若 override 含清单外 ID（如 S01-99），`merge_decisions` 标为 `manual_extra`，装配时忽略并降级为 `部分完成`，`uncertainties` 列出该 ID，结果仍为 12 条判断。
- 样例体现的语境要点：S01-2 只改强调外壳“值得注意的是”，必须原样保留同句“并非越长越好”“可能呈倒U形”；S01-4 的 trigger 为程度拔高词但同段未复现，实际是纳入范围与样本量门槛；S01-6 高亮不含句首“此外，”，不扩大候选；S01-12 位于锁定声明段；S02-5 是方法步骤中的编号；S02-9 与 S03-9 是以“未来研究”为主语的议程句；S04-12 是“Therefore, municipal governments must require…”式的市政府规定处方（应修改），S04-13 是 Overall 总结包装（应修改）；S04-2 的 rather than 对比与 S04-6 的 Only plots… 条件范围落在候选跨度内，受保护（应保留）。

**复现命令**（在仓库根目录或 skill 目录下）：

```bash
python -B scripts/wctx.py demo --out /app/work/demo
python -B scripts/wctx.py review assets/sample_case.json --out /app/work/review_packet.md
python -B -X utf8 -m unittest discover -s tests -p "test_writing_context_skill.py" -v
```

（`demo`/`review` 命令在 skill 目录执行；unittest 命令在包含 `tests/` 与 `skills/writing-context/` 的仓库根目录执行；测试通过 `sys.path` 定位 `skills/writing-context/scripts`。）

**已知限制与未决点。**

1. 特征目录、透镜与 `wc_auto` 规则是透明启发式：优势是确定、可审计、可复算，但不等同于通用语义理解；跨学科术语、反讽、跨句指代或高度领域化表达可能误判，应通过 `--config` 的 `observational`/`genre`、`edit_scope`/`locked`/`author_scope`、`focus_notes`/`context_notes`、`extra_protected`/`extra_flags` 增补，或在 `uncertainties` 标注人工复核。
2. 仅解析 `.docx`（`w:highlight` 黄色与 `w:shd` 黄色底纹）、段落列表、纯文本、json/csv 候选清单；不解析 PDF、修订跟踪、批注或图片中的文字。无 quote 而仅靠高亮顺序定位时，假设候选清单/高亮按 Word 文档顺序排列。
3. 合成样例 S01–S04 均为虚构且规模小（合计 50 个候选），标签由作者自定，只用于演示方法差异与回归测试，不代表官方评分或真实稿件分布；自造样例指标为 1.000 仅说明规则与自定标签一致，不能推断官方隐藏样例的得分。
4. 语境复核由调用方模型或编辑完成：工作单、模板与脚本层（worksheet、auto、review、build、check、verify、demo）完全确定性，但最终判定质量取决于复核者是否真正逐条阅读语境并填写针对本句的 `context_function`/`evidence`；只改 verdict 的部分覆盖会被 `merge_decisions` 标为不确定，需补全依据。
5. 工作单中每候选摘录做了长度限制（原句 240、所在段落 420、前后句 160 字符等），超长段落需结合 `worksheet.json` 全文查看；`review` 不调用任何模型，复核推理由运行环境的模型完成。
6. 规则目录以中英文常见学术表达为主；若官方样例的候选表达形式超出 F1–F8/P1–P13 覆盖范围，规则可能退回 `no_ai_form`（保留）或 `claim_without_protection`，需要在规则表中补充模式。
7. 未在官方评测环境中实际运行（按任务约束不运行 playground、不提交）；以上自测均在本地临时目录以与评测一致的命令行方式完成。
8. M02 运行记录（`assets/run_record.json`）仅覆盖随包的四套自造合成样例；P01 公开开发样例未随包提供，未在本地运行，记录中如实标注缺失，待有真实输入时按相同字段补记。
