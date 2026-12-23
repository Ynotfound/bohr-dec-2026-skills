---
name: writing-context
description: 科研写作语境判别 Skill：对 Word 稿件中脚本标出的候选表达逐一判定“应修改”或“应保留”，区分空泛的 AI 包装与承担定义、方法顺序、条件范围、否定对照、证据边界等功能的正常学术表达，并输出可回查的原文依据与处理方向。适用于中英文论文、综述与研究报告的编辑审稿。keywords: writing-context, academic editing, AI-style detection, context judgment, manuscript review, 科研写作, 语境判别, 应修改, 应保留
---

# writing-context：AI 特征是否构成编辑问题

本 Skill 只做一件事：对题面给出的每一个候选表达（Word 黄色高亮或候选清单中的片段），结合它在稿件中的语境，给出严格二元的判定“应修改”或“应保留”，并说明观察到的表达特征、语境功能、可回查依据与处理方向。**不重写原文，不扩大候选范围，不做整段润色。**

核心原则：形式触发 ≠ 清单命中 ≠ 应修改。脚本高亮只是“值得看一眼”的线索；判定必须回到原句、原段、所在章节与全文约束。优先保护承载定义、方法步骤、条件范围、否定对照、证据与结论边界、测量互证、伦理声明等功能的表达；只有不承担这些功能、清理后不损失信息、且能降低模板化/拔高/越界表达时，才判“应修改”。

## 适用输入

- 题面与规则：`/input/task.md`（以题面为唯一权威，冲突时以题面为准）。
- 案例：`/input/case.json`，可能包含：稿件正文（段落列表、纯文本、docx 文件路径或 base64 docx）、候选清单（含 id、quote/highlight、脚本 trigger）、编辑范围（`edit_scope`，支持段落列表或 `start`/`end` 段落区间）、锁定范围（`locked`）、说明/术语（`notes`）、输出契约（`output_contract`）。缺失字段会给出可读 warnings，不编造内容。
- 工作目录：`/app/work`（工作表、决策文件、演示输出）；最终产物写入 `/app/output/result.json`。

## 输出契约

`result.json` 始终保留外层统一字段并带回输入 `case_id`：`case_id`、`result`、`evidence`、`status`、`uncertainties`；若 `case.json` 给出 `output_contract`，`result` 下的子字段（如 `judgments`、`summary`）按契约命名映射，外层字段不丢失。`status` 取值以 `成功`/`部分完成`/`无法判断`/`失败` 开头并附说明；覆盖不全或字段缺失时不会虚报 `成功`。

每条判断（`judgments` 元素）字段：`id`、`verdict`（严格为 `应修改` 或 `应保留`）、`features`（观察到的表达特征）、`context_function`（语境功能）、`evidence`（可回查依据，原文片段用「」引出）、`handling`（处理方向，说明必须保留什么）、`locator`（段落/字符定位）。`evidence` 顶层数组每条对应一个候选，含 `candidate_id`、`verdict`、`locator`、`quote`、`basis`、`source`。

## 映射到工具

所有逻辑在 `/skills/weekly-skill/scripts/` 下，仅用 Python 3.10+ 标准库，离线、确定性、稳定排序、UTF-8 无 BOM：

| 模块 | 作用 |
| --- | --- |
| `wc_docx.py` | 用 zipfile + ElementTree 解析 docx 段落、样式与高亮（`w:highlight` yellow、`w:shd` 黄色底纹）；也提供合成 docx 写入用于自测 |
| `wc_io.py` | 读取 case：键名别名归一、稿件定位（段落/文本/base64 docx/文件路径/邻近文件兜底）、写 JSON/文本 |
| `wc_io_candidates.py` | 候选清单提取与归一（支持内联、json/csv 文件）、编辑范围/锁定段、说明、输出契约 |
| `wc_features.py` | 双语表达特征目录：AI 形式 F1–F8 与保护功能 P1–P13（强/弱）；`match_trigger` 核对脚本 trigger 是否在原段复现 |
| `wc_context.py` | 锚点定位（精确 → 归一化 → 模糊 → 偏移提示 → 高亮兜底）、分句、范围/锁定核对、规则透镜 lens（建议+置信度+依据，仅供参考） |
| `wc_build.py` | 把 `decisions.json` 装配为符合契约的 `result.json`；缺项/非法 verdict/未知 ID 自动降级 `status` 并写入 `uncertainties` |
| `wc_check.py` | 对 `result.json` 做交付前自查，按 high/medium/low 输出 finding 代码 |
| `wc_demo.py` | 合成样例端到端演示、朴素基线对照、docx 高亮往返校验 |
| `wctx.py` | 命令行：`inspect` / `context` / `build` / `check` / `verify` / `demo` |

特征目录、保护规则、透镜规则与处理方向模板见 `references/rules.md`；输入形态、工作表字段、check 的 finding 代码见 `references/contract.md`。

## 运行步骤

在 `/skills/weekly-skill` 下执行（若题面给出的路径不同，以题面为准）：

1. 通读 `/input/task.md` 与 `/input/case.json`，确认候选数、判定标签写法、输出契约与特殊说明（术语、作者立场、锁定段）。
2. 结构检查：`python -B scripts/wctx.py inspect /input/case.json`，核对稿件段落数、候选数、范围与 warnings。
3. 生成语境工作表：`python -B scripts/wctx.py context /input/case.json --out /app/work/worksheet.json --print digest`（如需自定义学科/术语，可加 `--config /app/work/config.json`，模板见 `assets/config_template.json`）。逐条阅读 digest 或 `worksheet.json` 中每个候选的 `sentence`、`prev_sentence`、`next_sentence`、`paragraph`、`heading`、`observed_features`、`protective_signals`、`trigger_check`、`scope`、`lens`、`questions`。
4. **语境复核并写决策文件** `/app/work/decisions.json`（核心人工/模型判断，见下节）：每候选一条，`verdict` 只能取 `应修改` 或 `应保留`；不确定时仍须二选一并把不确定点写入顶层 `uncertainties`。
5. 装配结果：`python -B scripts/wctx.py build /input/case.json --decisions /app/work/decisions.json --worksheet /app/work/worksheet.json --out /app/output`，生成 `/app/output/result.json` 与 `build_report.json`。
6. 交付自查：`python -B scripts/wctx.py check /input/case.json --result /app/output/result.json --worksheet /app/work/worksheet.json`；存在 high 级 finding 时退出码为 1，必须修正 decisions 后重新 build，直到 high=0。
7. 确定性核对：`python -B scripts/wctx.py verify /input/case.json --decisions /app/work/decisions.json --worksheet /app/work/worksheet.json --out /app/output`，确认与重新构建的字节一致。
8. 汇报结果时只陈述判定与依据，不粘贴或改写整段原文。

### decisions.json 形状

```json
{"case_id": "S01", "status": "成功", "uncertainties": [],
 "decisions": [{"id": "S01-1", "verdict": "应修改", "features": "程度拔高：F1「日益受到关注」", "context_function": "引言背景铺垫，不承载定义或证据边界", "evidence": "第2段「随着人口老龄化加剧，老年人认知功能下降日益受到关注」中…", "handling": "仅清理拔高措辞，保留事实陈述"}]}
```

`status` 可写 `成功`，或写 `成功`/`部分完成`/`无法判断`/`失败及原因` 等完整文本；缺候选、非二元 verdict、字段不全时 `build` 会自动降级为 `部分完成` 并登记不确定点。证据中的原文片段请用「」或“”括起，且必须是稿件中真实出现的文字。

### 每个候选的语境复核五问

1. **它在这句话里干什么？** 是定义/命名、方法顺序、条件与适用边界、否定/对照、证据与结论强度、测量互证、理论框架、研究命题、伦理声明，还是过渡、强调、总结、价值拔高、因果外推、处方建议？
2. **删掉或弱化它，会损失什么？** 若损失命题、步骤、条件、否定或证据边界，偏“应保留”；若只损失语气或模板痕迹，偏“应修改”。
3. **保护内容是否在同一候选跨度内？** 同句有受保护内容但不在候选跨度内（如句首“值得注意的是”+ 后文“并非…”“可能…”）时，可判“应修改”，但 `handling` 必须写明原样保留同句的否定、或然与证据边界，不得借清理之名改动受保护陈述。
4. **脚本 trigger 在原段复现了吗？** `trigger_check.reproduced` 为 false 表示形式触发未在原段复现（如“绝对化程度词”规则命中了“仅纳入”），不得仅凭 trigger 判“应修改”。
5. **它在范围内吗？** `scope.status` 为 `locked`（锁定段）或 `out_of_scope`（超范围）时不得判“应修改”；`unknown`（未能定位锚点）时保守处理并在 `uncertainties` 说明，不臆造原文。

`lens` 是透明规则给出的参考建议（`suggested`/`confidence`/`basis`/`note`），**不是最终判定**。典型需覆盖情形：面向未来研究的方法学建议（如“未来研究应优先采用纵向设计”命中 F8 规范断言，但属于研究议程而非实践处方，应保留）；同段有保护内容但不在候选跨度内的包装语（应修改，并声明保留同句受保护内容）。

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
| 候选没有 quote、只有 Word 高亮 | 候选清单须按文档顺序给出，按高亮顺序一一对应定位（`method=highlight`） |
| 候选重复 ID / 未知 ID | 重复 ID 自动加 `#n` 后缀并告警；决策中的清单外 ID 被忽略并写入 `uncertainties`，不越出候选范围 |
| 输出契约含改写稿字段 | 映射为 null 并记录“任务禁止改写原文”，不产出改写稿 |
| check 报 high | 按 finding 消息修正 decisions 或补全字段后重跑 build/check/verify |

## 合成示例（自造样例，不代表官方评分）

`assets/sample_case.json` 是虚构案例 S01（医学/公共卫生叙述性综述《午睡时长与老年人认知功能》，所有研究、数据、数据库、规则编号与结论均为虚构），含 18 段正文（第 18 段为锁定声明段）、12 个候选（S01-1…S01-12）与简化输出契约。`assets/sample_decisions.json` 为语境复核后的完整决策，`assets/sample_labels.json` 为合成标签。

```bash
python -B scripts/wctx.py demo --out /app/work/demo
```

演示会写出 `worksheet.json`、`result.json`、`checks.json`、`evaluation.json`、`demo_digest.txt`，并报告：

- 朴素基线“脚本命中即应修改”4/12；“一律应保留”8/12；“仅按同段保护词判保留”10/12（误伤 S01-2 强调外壳与 S01-9 未来研究议程）。
- 规则透镜 lens 11/12（唯一误判 S01-9：F8 命中的研究议程句需语境复核改判应保留）。
- 本 Skill 决策流程（语境复核后 decisions）12/12；`check` 0 条 finding；`status` 为“成功：12/12 候选已判断（应修改 4，应保留 8）”。
- docx 往返：由候选跨度生成 12 处高亮，解析回读 12/12 与候选原文一致；仅有高亮、无 quote 的 docx-only 案例 12/12 定位且 lens 建议与文本版 12/12 一致。
- 示例要点：S01-2 强调外壳（应修改，必须保留同句「并非越长越好」「可能呈倒U形」）；S01-4 形式误触发（trigger 为程度拔高词，但同段未复现，实际是纳入范围与样本量门槛，应保留）；S01-6 高亮不含句首「此外，」（应保留测量互证，不扩大候选）；S01-12 位于锁定声明段（应保留）。

## 模型与随机性

脚本层不含随机数、时间戳或哈希遍历：同一输入与同一 `decisions.json` 的 `build` 输出字节一致（可用 `verify` 核对）。语境复核由模型或编辑完成时，请在该次运行记录中注明模型名/版本与采样设置；本 Skill 不依赖特定模型，所有判定都落盘在可审计的 `decisions.json` 中。

## 文件清单

- `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`
- `scripts/`：`wctx.py`、`wc_docx.py`、`wc_io.py`、`wc_io_candidates.py`、`wc_features.py`、`wc_context.py`、`wc_build.py`、`wc_check.py`、`wc_demo.py`
- `references/`：`rules.md`、`contract.md`
- `assets/`：`sample_case.json`、`sample_decisions.json`、`sample_labels.json`、`config_template.json`
