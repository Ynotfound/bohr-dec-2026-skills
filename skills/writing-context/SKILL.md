---
name: writing-context
description: '科研写作语境判别 Skill：对 Word/稿件中脚本标出的候选表达逐一判定“应修改”或“应保留”，区分空泛的 AI 包装与承担定义、方法顺序、条件范围、否定对照、证据边界等功能的正常学术表达，并输出可回查的原文依据与处理方向。适用于中英文论文、综述与研究报告的编辑审稿。'
keywords:
  - writing-context
  - academic editing
  - AI-style detection
  - context judgment
  - manuscript review
  - 科研写作
  - 语境判别
---

# writing-context：AI 特征是否构成编辑问题

本 Skill 只做一件事：对题面给出的每一个候选表达（Word 黄色高亮或候选清单中的片段），结合它在稿件中的语境，给出严格二元的判定“应修改”或“应保留”，并说明观察到的表达特征、语境功能、可回查依据与处理方向。**不重写原文，不扩大候选范围，不做整段润色。**

核心原则：形式触发 ≠ 清单命中 ≠ 应修改。脚本高亮只是“值得看一眼”的线索；判定必须回到原句、原段、所在章节与全文约束。优先保护承载定义、方法步骤、条件范围、否定对照、证据与结论边界、测量互证、伦理声明等功能的表达；只有不承担这些功能、清理后不损失信息、且能降低模板化/拔高/越界表达时，才判“应修改”。

## 适用输入

- 题面与规则：`/input/task.md`（以题面为唯一权威，冲突时以题面为准）；命令行既接受 case 文件，也接受包含 `case.json`/`input.json` 的目录（如 `/input`），并自动读取同目录或上级的 `common/output-requirements.md` 作为输出契约补充。
- 案例：`/input/case.json`，可能包含：稿件正文（段落列表、纯文本、docx 文件路径或 base64 docx）、候选清单（含 id、quote/highlight、脚本 trigger、可选的段落提示 `paragraph`/`段落` 等）、编辑范围（`edit_scope`，支持段落列表或 `start`/`end` 段落区间）、锁定范围（`locked`）、说明/术语（`notes`）、输出契约（`output_contract`）。若没有显式候选清单但稿件带有 Word 黄色高亮，则按文档顺序把高亮片段自动派生为候选（`candidate_source=highlights`）。缺失字段会给出可读 warnings，不编造内容。
- 工作目录：`/app/work`（工作表、自动决策、演示输出）；最终产物写入 `/app/output/result.json`。

## 输出契约

`result.json` 始终保留外层统一字段并带回输入 `case_id`：`case_id`、`result`、`evidence`、`status`、`uncertainties`；若 `case.json` 给出 `output_contract`（或由 `common/output-requirements.md` 合成），`result` 下的子字段（如 `judgments`/`summary`，或契约自定义的 `items`/`summary`）按契约命名映射，外层字段不丢失。`status` 取值以 `成功`/`部分完成`/`无法判断`/`失败` 开头并附说明；覆盖不全或字段缺失时不会虚报 `成功`。

每条判断（`judgments` 元素）字段：`id`、`verdict`（严格为 `应修改` 或 `应保留`）、`features`（观察到的表达特征）、`context_function`（语境功能）、`evidence`（可回查依据，原文片段用「」引出）、`handling`（处理方向，说明必须保留什么）、`locator`（段落/字符定位）。`evidence` 顶层数组每条对应一个候选，含 `candidate_id`、`verdict`、`locator`、`quote`、`basis`、`source`。

## 映射到工具

所有逻辑在 `/skills/weekly-skill/scripts/` 下，仅用 Python 3.10+ 标准库，离线、确定性、稳定排序、UTF-8 无 BOM：

| 模块 | 作用 |
| --- | --- |
| `wc_docx.py` | 用 zipfile + ElementTree 解析 docx 段落、样式与高亮（`w:highlight` yellow、`w:shd` 黄色底纹）；也提供合成 docx 写入用于自测 |
| `wc_io.py` | 读取 case：键名别名归一（含中文别名）、`iter_boxes` 遍历嵌套容器、稿件定位（段落/文本/base64 docx/文件路径/邻近文件兜底）、写 JSON/文本 |
| `wc_io_candidates.py` | 候选清单提取与归一（支持内联、json/csv 文件、id→quote 映射）、编辑范围/锁定段（支持自然语言范围如“第1段至第3段”“仅锁定第4段，逐字保留”）、说明、输出契约；在嵌套容器与中文别名中查找；`requirements_doc` 读取 `common/output-requirements.md`（含邻近目录与递归兜底）并在缺少 `output_contract` 时合成契约 |
| `wc_features.py` | 双语表达特征目录：AI 形式 F1–F8 与保护功能 P1–P13（强/弱）；`match_trigger` 核对脚本 trigger 是否在原段复现 |
| `wc_context.py` | 锚点定位（精确 → 归一化 → 模糊 → 偏移提示 → 高亮兜底；同一 quote 多处出现时按偏移提示或段落提示消歧，高亮匹配同样优先同段区间）、配置合并（`edit_scope`/`locked`/`author_scope`/语境说明）、分句、范围/锁定核对、规则透镜 lens（建议+置信度+依据，仅供参考）；无候选清单时按 Word 高亮派生候选 |
| `wc_auto.py` | 自动语境引擎：按固定规则顺序由 worksheet 推导每个候选的二元判定、特征、针对本句的语境功能、可回查依据与处理方向（`auto_decisions` / `merge_decisions`） |
| `wc_review.py` | 复核工作单：把自动基线与每个候选的原句/前后句/所在段落/保护信号/触发核对/复核问题排成确定性的 `review_packet.md` 与预填 `review_template.json`，供语境复核后改写为 `override.json` |
| `wc_build.py` | 把 `decisions.json`（或自动决策）装配为符合契约的 `result.json`；缺项/非法 verdict/未知 ID 自动降级 `status` 并写入 `uncertainties` |
| `wc_check.py` | 对 `result.json` 做交付前自查（含受保护功能误判、锁定/超范围违规、证据回查），按 high/medium/low 输出 finding 代码 |
| `wc_demo.py` | 合成样例端到端演示、四个虚构案例的精确率/召回率/F1 与朴素基线对照、docx 高亮往返与纯高亮派生校验 |
| `wctx.py` | 命令行：`inspect` / `context` / `auto` / `review` / `solve` / `build` / `check` / `verify` / `demo` |

特征目录、保护规则、透镜规则与处理方向模板见 `references/rules.md`；输入形态、工作表字段、check 的 finding 代码见 `references/contract.md`。

## 运行步骤

在 `/skills/weekly-skill` 下执行（若题面给出的路径不同，以题面为准）：

1. 通读 `/input/task.md` 与 `/input/case.json`（及可能的 `/input/common/output-requirements.md`），确认候选数或 Word 高亮数、判定标签写法、输出契约与特殊说明（术语、作者立场、锁定段）。
2. 结构检查：`python -B scripts/wctx.py inspect /input`（或 `/input/case.json`），核对稿件段落数、候选数（或高亮派生候选）、范围、契约、requirements_doc 与 warnings。
3. 一键判定并交付：`python -B scripts/wctx.py solve /input --out /app/output --work /app/work`。该命令依次完成：生成语境工作表 → `wc_auto` 按语境规则逐候选推导判定 → 按契约装配 `/app/output/result.json` → 运行自查；写出 `result.json`、`build_report.json`、`checks.json`，并在 `--work` 目录写出 `worksheet.json`、`auto_decisions.json`、`review_packet.md` 与 `review_template.json`。存在 high 级 finding 时退出码为 1。
4. 语境复核（必做，不可只交自动基线）：打开 `/app/work/review_packet.md`（未生成时运行 `python -B scripts/wctx.py review /input --out /app/work/review_packet.md`，同时写出 `review_template.json`），逐候选阅读原句、前句、后句、所在段落、观察到的形式、保护性信号、触发核对与范围核对，回答下节“语境复核五问”，独立判断该短语在本句承担什么功能。把复核后的完整 `decisions` 存为 `/app/work/override.json`（可直接改写 `review_template.json`），再执行 `python -B scripts/wctx.py solve /input --out /app/output --work /app/work --decisions /app/work/override.json`。`merge_decisions` 按 ID 覆盖自动基线（`rule=manual_override`）；若只改 `verdict` 而未提供 `features`/`context_function`/`evidence`/`handling`，会沿用自动文本并追加不确定提示，必须补全针对本句的语境依据。
5. 分步执行（等价）：`context /input --out /app/work/worksheet.json` → `auto /input --out /app/work/auto_decisions.json` → `build /input --decisions /app/work/auto_decisions.json --worksheet /app/work/worksheet.json --out /app/output` → `check ...`（如需自定义体裁/作者范围/指定语境/术语，可加 `--config /app/work/config.json`：`genre`/`study_design` 或布尔 `observational` 指定证据类型，`author_scope`/`edit_scope`/`locked` 指定并追加范围，`focus_notes`/`context_notes`/`terminology` 写入语境说明；模板见 `assets/config_template.json`）。
6. 交付自查：`python -B scripts/wctx.py check /input --result /app/output/result.json --worksheet /app/work/worksheet.json`；存在 high 级 finding 时退出码为 1，必须修正 decisions/override 后重新 build，直到 high=0。
7. 确定性核对：`python -B scripts/wctx.py verify /input --decisions /app/work/auto_decisions.json --worksheet /app/work/worksheet.json --out /app/output`（若使用了 override 则 `--decisions` 指向该文件），确认与重新构建的字节一致。
8. 汇报结果时只陈述判定与依据，不粘贴或改写整段原文。

### decisions.json 形状

```json
{"case_id": "S01", "status": "成功", "uncertainties": [],
 "decisions": [{"id": "S01-1", "verdict": "应修改", "features": "程度拔高：F1「日益受到关注」", "context_function": "引言背景铺垫，不承载定义或证据边界", "evidence": "第2段「随着人口老龄化加剧，老年人认知功能下降日益受到关注」中…", "handling": "仅清理拔高措辞，保留事实陈述"}]}
```

`status` 可写 `成功`，或写 `成功`/`部分完成`/`无法判断`/`失败及原因` 等完整文本；缺候选、非二元 verdict、字段不全时 `build` 会自动降级为 `部分完成` 并登记不确定点。证据中的原文片段请用「」或“”括起，且必须是稿件中真实出现的文字。

### 自动语境引擎 wc_auto 的规则顺序

`auto_decisions(worksheet, config)` 对每个候选按固定顺序判定，每条都写明 `rule`、`certainty` 并引用原文片段作为可回查依据（`review=true` 的条目会建议人工复核并写入 `uncertainties`）。证据类型优先由 `config` 决定：`observational` 为布尔值时直接生效；否则 `genre`/`study_design`/`focus_notes` 含随机对照/实验/干预试验等标记视为非观察性，含综述/观察性/横断面/定性/质性/访谈/田野/队列/病例对照等标记视为观察性；未配置时回退到 notes 与候选句的体裁标记。同句另有保护陈述时，修改类规则的 `handling` 会追加“必须原样保留同句的<保护功能>（如「…」）”，保留类规则会写明同句保护的功能与片段：

1. 锚点未定位 → 应保留（低，需人工回看：`anchor_not_located`）。
2. 锁定段 → 应保留（高，`scope_locked`）；超出编辑范围 → 应保留（中，`scope_out_of_scope`）。
3. 候选跨度内命中强保护功能（P1–P10、P13）→ 应保留（高，`protected_overlap`）。
4. 候选跨度内是 F3/F4/F5 包装形式 → 应修改（`packaging_outside_protected` 同句有受保护陈述 / `packaging_form`）；同句受保护陈述不在跨度内时，`handling` 必须声明原样保留同句受保护内容。
5. 同句含“未来研究/后续研究/有待进一步…”等研究议程主语且命中 F8/F2/F1/F6/F7 → 应保留（高，`future_research_agenda`）。
6. F8 断言：方法/程序语境 → 应保留（中，`procedural_requirement`）；面向实践对象（部门/社区/政府/机构/municipal governments 等）且材料为观察性/定性/综述类并有实践指令动词 → 应修改（高，`practice_prescription_overreach`）；其余 → 应修改（中，`claim_without_protection`，需复核）。
7. 编号结构 F2：方法章节 → 应保留（`enumeration_in_methods`）；引言/讨论等其他章节 → 应修改（`decorative_enumeration`）。
8. 模糊限制 F6 → 应保留（`hedge_epistemic`）。
9. 程度词 F1：同句有统计量/数据/比较基线 → 应保留（`degree_with_data`）；否则 → 应修改（高，`degree_inflation`）。
10. 因果形式 F7：观察性材料中的因果动词 → 应修改（中，`causal_overreach_observational`，需复核）；常规逻辑连接 → 应保留（`causal_connective`）。
11. 仅同句其他位置有 AI 形式 → 应保留（中，`ai_form_outside_span`，需复核）。
12. 未检测到 AI 形式 → 应保留（`no_ai_form`）。

### 每个候选的语境复核五问

1. **它在这句话里干什么？** 是定义/命名、方法顺序、条件与适用边界、否定/对照、证据与结论强度、测量互证、理论框架、研究命题、伦理声明，还是过渡、强调、总结、价值拔高、因果外推、处方建议？
2. **删掉或弱化它，会损失什么？** 若损失命题、步骤、条件、否定或证据边界，偏“应保留”；若只损失语气或模板痕迹，偏“应修改”。
3. **保护内容是否在同一候选跨度内？** 同句有受保护内容但不在候选跨度内（如句首“值得注意的是”+ 后文“并非…”“可能…”）时，可判“应修改”，但 `handling` 必须写明原样保留同句的否定、或然与证据边界，不得借清理之名改动受保护陈述。
4. **脚本 trigger 在原段复现了吗？** `trigger_check.reproduced` 为 false 表示形式触发未在原段复现（如“绝对化程度词”规则命中了“仅纳入”），不得仅凭 trigger 判“应修改”。
5. **它在范围内吗？** `scope.status` 为 `locked`（锁定段）或 `out_of_scope`（超范围）时不得判“应修改”；`unknown`（未能定位锚点）时保守处理并在 `uncertainties` 说明，不臆造原文。

`lens` 是透明规则给出的参考建议（`suggested`/`confidence`/`basis`/`note`），**不是最终判定**。典型需覆盖情形：面向未来研究的方法学建议（如“未来研究应优先采用纵向设计”命中 F8 规范断言，但属于研究议程而非实践处方，应保留）；同段有保护内容但不在候选跨度内的包装语（应修改，并声明保留同句受保护内容）。

### 复核工作单 review packet 与 override 规则

- `python -B scripts/wctx.py review /input` 将工作单打印到 stdout；加 `--out /app/work/review_packet.md` 写出工作单与同目录 `review_template.json`（`--template` 可指定模板路径）；`solve --work` 会自动写这两份文件。
- 工作单逐候选给出：自动基线（verdict/rule/certainty）、候选文字与脚本触发、段落与句子定位、编辑范围核对、原句/前句/后句/所在段落/相邻段摘录、观察到的形式、保护性信号、触发核对、自动证据与处理，以及本候选复核问题。
- `review_template.json` 预填自动文本，字段为 `id`、`verdict`、`features`、`context_function`、`evidence`、`handling`、`certainty`、`auto_rule`、`auto_review`、`quote`、`paragraph`；构建器忽略附加字段，可直接作为 `override.json` 输入。
- 覆盖时 `context_function` 要写成针对本句的自然语言说明（该短语在句中做什么），`evidence` 要写明段落号并引用原句字词；锁定段与超范围候选一律“应保留”；锚点未定位时保留自动基线并在 `uncertainties` 说明，不臆测语境。

## 复核与红线

- 严禁把承担定义、方法顺序、条件范围、否定对照、证据或结论边界的表达判为“应修改”并主张删除/削弱其功能（严重伤害）。
- 严禁把无信息量的包装、拔高、越界处方判为“应保留”。
- 处理方向（`handling`）只写“清理什么、保留什么、不得引入什么”，不得整段重写、不得给出改写稿、不得超出候选范围。
- 判“应保留”时写明保留理由与被保护的功能；判“应修改”时写明必须原样保留的内容。
- 计数与 `status` 必须与 `judgments` 一致；`check` 报 high 时不得提交。

## 异常处置

| 情况 | 处置 |
| --- | --- |
| case 不是合法 JSON / 文件不存在 | `wctx.py` 以退出码 2 结束并给出可读错误；检查题面与实际挂载路径，不猜测内容 |
| 稿件缺失或格式无法解析 | `worksheet` 的 `manuscript.warnings` 给出原因；候选 `located=false`、`scope=unknown`；在 `uncertainties` 说明，不编造原文，`status` 用 `部分完成`/`无法判断` |
| 候选 quote 无法精确匹配 | 归一化（全半角/标点/空白）与模糊定位会给出 `method`、`matched_text`、`fuzzy_ratio`；仍无法定位时借助高亮或偏移提示；均失败则不臆测 |
| 候选 quote 在稿件中多次出现 | 优先按 `start`/`offset` 偏移提示取最近一次；否则按 `paragraph`/`para`/`段落`/`段号` 段落提示取落在该段区间内的首次出现；无提示取首次出现；高亮兜底同样优先同段区间；`occurrences` 记录出现次数 |
| 候选没有 quote、只有 Word 高亮 | 候选清单须按文档顺序给出，按高亮顺序一一对应定位（`method=highlight`） |
| 没有候选清单，只有 Word 黄色高亮 | `context`/`auto`/`solve` 自动按文档顺序把高亮片段派生为候选（`candidate_source=highlights`，ID 为 `{case_id}-{序号}`），再逐条判定 |
| 题面用 `/input/common/output-requirements.md` 说明输出字段 | 自动读取该文档（含邻近目录与递归兜底）并在缺少 `output_contract` 时合成契约（`case_id`/`result`/`evidence`/`status`/`uncertainties`）；`inspect` 会显示 `requirements_doc` |
| 目录只给到环境根目录（如 `environment/cases/C01/input.json`） | `_resolve_case` 在目录下按深度递归查找 `*/input.json`、`*/case.json`（最多 4 层，跳过 `common`/`output`/`templates` 等目录），找到即加载；仍无则退出码 2 |
| 输入用嵌套容器或中文键名 | `iter_boxes` 遍历常见嵌套（如 `case_input`、`input`、`environment`、`material` 等）与中文别名（正文/候选列表/编辑范围/锁定范围/说明/输出要求），提取稿件、候选、范围、说明与契约 |
| 范围或锁定用自然语言描述 | 解析“第1段至第3段”“3-6 段”为范围，解析“仅锁定第4段，逐字保留”等为锁定段落集合；无法解析时回退结构化条目 |
| `override.json` 不是合法 JSON 或路径错误 | `solve` 退回自动基线继续生成 `result.json`，`uncertainties` 追加“override 文件…无法读取（错误类型），结果基于自动基线，需复核”，并在输出打印 warning；不会因覆盖文件损坏而丢失交付 |
| 候选重复 ID / 未知 ID | 重复 ID 自动加 `#n` 后缀并告警；决策中的清单外 ID 被忽略并写入 `uncertainties`，不越出候选范围 |
| 输出契约含改写稿字段 | 映射为 null 并记录“任务禁止改写原文”，不产出改写稿 |
| check 报 high | 按 finding 消息修正 decisions 或补全字段后重跑 build/check/verify |

## 合成示例（自造样例，不代表官方评分）

`assets/` 提供 4 个虚构案例与各自合成标签（`sample_labels.json`、`sample_*_labels.json`，均注明“自造合成标签，不代表官方评分”；所有研究、数据、机构、规则编号与结论均为虚构）：

| 案例 | 文件 | 学科/体裁 | 段落 | 候选 | 应修改/应保留 |
| --- | --- | --- | --- | --- | --- |
| S01 | `sample_case.json` | 医学/公共卫生叙述性综述（含 `output_contract`） | 18（锁定 1） | 12 | 4 / 8 |
| S02 | `sample_ecology_case.json` | 生态学横断面观察研究（含 `output_contract`） | 18（锁定 1） | 12 | 4 / 8 |
| S03 | `sample_sociology_case.json` | 社会学定性访谈（无 `output_contract`，用默认外层字段） | 19（锁定 1） | 12 | 5 / 7 |
| S04 | `sample_english_case.json` | 英文学术写作 cross-sectional survey（`result.items/summary` 变体契约） | 18（锁定 1） | 14 | 6 / 8 |

`assets/sample_decisions.json` 为 S01 语境复核后的完整决策参考。

`assets/run_record.json` 是四套样例的真实运行记录（schema `writing-context-run-record/1`：输入/输出 sha256、命令、退出码、`checks` 汇总、规则分布、与合成标签逐例核对、异常与局限；每条经两次独立运行确认字节一致）。P01 公开开发样例未随包提供，记录中如实标注 `available: false`，未编造其输入或结果。

```bash
python -B scripts/wctx.py demo --out /app/work/demo
```

演示会写出 `worksheet.json`、`auto_decisions.json`、`result.json`、`build_report.json`、`checks.json`、`evaluation.json`、`demo_digest.txt`，并报告（全部为自造样例，不代表官方评分）：

- S01 上：朴素“脚本命中即应修改”4/12；“一律应保留”8/12；“仅按同段保护词判保留”10/12（误伤 S01-2 强调外壳与 S01-9 未来研究议程）；规则透镜 lens 11/12（唯一误判 S01-9）；`wc_auto` 自动引擎 12/12；语境复核 decisions 12/12；`check` 0 条 finding；`status` 为“成功：12/12 候选已判断（应修改 4，应保留 8）”。
- 四案例合计 50 个候选（应修改 19 / 应保留 31）：`wc_auto` 50/50，precision=recall=F1=1.000，受保护跨度误判 0/26；基线：脚本命中即修改 19/50（precision 0.380、recall 1.000、F1 0.551，受保护误判 26/26）；一律保留 31/50（F1 0.000）；仅同段保护词 40/50（precision/recall/F1=0.737）；规则透镜 lens 45/50（precision 0.792、recall 1.000、F1 0.884）。
- docx 往返：由候选跨度生成 12 处高亮，解析回读 12/12 与候选原文一致；仅按高亮、无候选清单的 docx 案例自动派生 12 个候选，12/12 定位且 `wc_auto` 12/12 与标签一致、`check` high=0。
- 示例要点：S01-2 强调外壳（应修改，必须保留同句「并非越长越好」「可能呈倒U形」）；S01-4 形式误触发（trigger 为程度拔高词但同段未复现）；S02-5 方法清单编号属方法步骤（应保留）而 S03-7 引言中的编号罗列属装饰性（应修改）；S02-11 与 S03-11 是观察性/定性证据外推为部门处方（应修改）；S04-10 英文 Future research 属研究议程（应保留）而 S04-12 municipal governments must require 属越界处方（应修改）；S02-12、S03-12、S04-14 位于锁定声明段（应保留）。

## 模型与随机性

脚本层不含随机数、时间戳或哈希遍历：`wc_auto` 完全由输入文本与固定规则推导，同一输入的 `solve`/`auto` 输出字节一致（可用 `verify` 核对）。`review_packet.md` 与 `review_template.json` 同样是输入的确定性函数（同一输入字节一致）；`merge_decisions` 对“只改判定未给依据”的部分覆盖追加不确定提示。自动引擎无法覆盖的边界（反讽、跨句指代、学科专有表达）可通过 `--decisions` 写 `override.json` 人工覆盖，`merge_decisions` 保留覆盖来源（`rule=manual_override`）；若调用了模型复核，请在该次运行记录中注明模型名/版本与采样设置。本 Skill 不依赖特定模型，所有判定都落盘在可审计的 `auto_decisions.json`/override 与 `result.json` 中。

## 文件清单

- `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`
- `scripts/`：`wctx.py`、`wc_docx.py`、`wc_io.py`、`wc_io_candidates.py`、`wc_features.py`、`wc_context.py`、`wc_auto.py`、`wc_review.py`、`wc_build.py`、`wc_check.py`、`wc_demo.py`
- `references/`：`rules.md`、`contract.md`
- `assets/`：`sample_case.json`、`sample_decisions.json`、`sample_labels.json`、`sample_ecology_case.json`、`sample_ecology_labels.json`、`sample_sociology_case.json`、`sample_sociology_labels.json`、`sample_english_case.json`、`sample_english_labels.json`、`config_template.json`、`run_record.json`
