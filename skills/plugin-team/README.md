# plugin-team · 双人文献筛选协作 Skill

两位成员（A、B）各自独立筛选同一批文献，按记录编号合并，**只展开分歧与漏筛条目**（摘要 + 双方决定与理由）供讨论；讨论后记录最终决定、依据与裁定人；自动核对交接链、分工贡献与产物完整性，并支持材料修订后的失效与复筛。

- 形态：Skill（`SKILL.md` + 协议参考 + 角色引导 + 单个 Python 脚本 + 自造样例与实际协作产物）。
- 运行：Python 3.10+，**仅标准库**，离线、确定性（无时间戳、无随机数），不联网。
- 协议：自定义并有完整文档 `plugin-team/handoff-v1`，见 [references/protocol.md](references/protocol.md)。

## 1. 要解决的科研协作卡点

系统综述、综述或课题初筛常由两位成员分头看同一批文献。现实中的做法是各自维护 Excel/表格，再靠人工对照：谁漏了几条、哪几条意见不同、对方为什么排除、讨论后到底谁改了口、最终清单怎么来的，往往散落在聊天记录里。常见后果：

- 独立判断被过早同化，或合并时把冲突按「后改的覆盖先改的」悄悄压平；
- 分歧条目要在两个表之间来回翻摘要和理由，讨论成本高；
- 换人接手或材料勘误后，旧结论与旧裁定无法判断是否仍然有效；
- 「分工贡献」只能凭印象说。

本插件把这一步做成一个可复用的文件交接流程：成员只提交自己的逐条决定与理由，脚本负责按编号对齐、只列出待讨论项、记录裁定与失效、并让每一步可独立重算核对。

## 2. 目录与文件

```
skills/plugin-team/
  SKILL.md                    技能说明（严格 YAML frontmatter：name / description）
  README.md                   本文件（面向评审与复现）
  SUBMISSION.md               作品说明与自评（好任务 / 好作品 / 好效果）
  LICENSE.txt                 MIT
  references/protocol.md      交接协议：工作区、字段表、命令、9 项校验、修订规则
  agents/co-screener.md       在科学空间里陪一位成员操作时的角色引导
  scripts/cowork.py           唯一脚本：init / screen / merge / resolve / finalize / verify / revise / demo
  assets/green_space/         自造样例材料一（12 条，含补筛、裁定、修订、复筛输入）
  assets/other_domain/        自造样例材料二（6 条，B 用 CSV 提交）
  assets/workshop/            用随附样例实际跑出的协作产物（14 个文件）
```

`assets/` 中全部文献均为**自造脱敏合成样例**（虚构标题、摘要、期刊名与编号，无真实人名或真实文献），仅用于演示格式与流程。

## 3. 测试环境、依赖与诚实的客户端说明

- **测试环境**：Windows x64 + Git Bash，Python 3.11.1（`python -B -X utf8`）。脚本只用了 `argparse`、`copy`、`csv`、`hashlib`、`io`、`json`、`shutil`、`sys`、`pathlib`，不需要安装任何第三方包，不访问网络。
- **未在科学空间桌面客户端内实测。** 本作品的构建环境离线，题面所附飞书插件协议文档链接访问时只返回账号登录跳转，无法读到官方插件清单或协议字段；为避免编造协议接口，本作品以 Skill 形态交付：不含任何自称官方的插件清单或协议文件，也不声称已适配某个具体客户端版本。若在科学空间内使用，需要按贵方实际客户端版本导入 Skill 目录并由 `SKILL.md`、`agents/co-screener.md` 引导，建议先在测试空间复核一次。
- **已验证的入口**：全部功能均通过命令行等价入口 `python -B -X utf8 scripts/cowork.py <子命令>` 在本机实测，行为与 `SKILL.md` 描述一致；`python -B -X utf8 -m unittest discover -s tests -p "test_plugin_team_skill.py" -v` 的 23 个用例全部通过（测试文件在仓库 `tests/` 下）。
- **确定性**：同一输入重跑得到逐字节相同的文件（两次 `demo` 输出 28 个文件逐字节相等，已有测试）；输出中不含本机绝对路径、时间戳或随机数。

## 4. 两位成员之间如何交接

约定一个共享工作区目录 `WS`（同步盘、共享目录或组内 git 仓库中的目录均可）。所有交接都落成普通 UTF-8 文件：

| 步骤 | 谁来做 | 命令（`S` 指向本 Skill 目录） | 产出 |
| --- | --- | --- | --- |
| 0 | 任一人 | `init WS --batch 材料.json --by A` | `batch.json`（固化材料与纳排标准） |
| 1 | A | `screen WS --member A --input A的筛选.json` | `out/01_screened_a.json` |
| 2 | B | `screen WS --member B --input B的筛选.json或.csv` | `out/02_screened_b.json` |
| 3 | 任一成员 | `merge WS --by B` | `out/03_disagreements.json` 与 `.md`（只展开分歧与漏筛条目） |
| 4 | 漏筛的一方 | `screen WS --member B --input 补筛.json --round supplement`，再 `merge` | 更新 02 与 03 |
| 5 | 讨论后一人记录 | `resolve WS --member B --input resolutions.json` | `out/04_final_decisions.json`（最终去向、依据、裁定人、历史） |
| 6 | 任一人 | `finalize WS --by A` | `out/04_final_decisions.json` 更新、`out/05_contribution_report.json` |
| 7 | 任一人 | `verify WS` | `out/06_verify_report.json`（独立重算核对） |

- 交接机制：A 把 `01_screened_a.json` 交给 B（或共享工作区），B 导入自己的独立筛选后把工作区交回；之后每次 `merge`/`resolve`/`finalize`/`revise` 都在 `workshop_log.json` 追加一条交接记录（序号、动作、成员、会话名、输入/输出文件及 sha256）。任何人拿到 `WS` 都能继续操作并复核，不依赖聊天记录。
- **独立性**：`screen` 只接受成员自己给出的决定与理由，未提交的条目记为未筛，脚本不会代填或默认排除；对已达成共识（共同保留/共同排除）的条目调用 `resolve` 会被拒绝，防止覆盖共识。
- **只展开待讨论项**：`03_disagreements.md` 中一致条目只列编号；分歧、双方都待议、漏筛条目逐条给出标题、年份/来源、摘要全文、A 的决定与理由、B 的决定与理由与讨论提示；同时给出整体一致率与 Cohen's kappa（仅用两方均已筛条目，`保留 vs 非保留`）。
- **裁定可追溯**：每条裁定带 `rationale`、裁定人、日志序号，与双方初始决定的比较（`matches_a`/`matches_b`/`matches_both`/`matches_neither`/`deferred`）；重复裁定保留 `history`。
- **材料修订**：`revise` 按修订单更新批次；被更新/撤稿条目的旧决定移入 `stale`/`archived`，失效旧裁定移入 `stale_resolutions`，未变条目沿用原决定与原裁定，改动与新增条目必须复筛并重新走 `merge -> resolve -> finalize -> verify`。
- **分工贡献**：`05_contribution_report.json` 记录双方各自筛选/补筛/改判/复筛次数、裁定条数、结果更接近谁的初始判断，以及完整 `handoff_chain` 与产物哈希。它是流程记录，不是绩效评价。

字段定义、状态语义与校验项见 [references/protocol.md](references/protocol.md)。

## 5. 用随附样例跑通

在仓库根目录（或任意目录，把 `S` 换成实际路径）：

```sh
S=skills/plugin-team
# 一键：依次跑通材料一（含 B 漏筛→补筛→二轮合并）、材料一修订后复筛再裁定、材料二换材料，并逐项 verify
python3 -B "$S/scripts/cowork.py" demo /tmp/pt-demo
```

`demo` 的输出目录必须为空或不存在；它会打印三份材料的汇总指标，并在 `/tmp/pt-demo/` 下生成 28 个文件，其中三份工作区的 `out/06_verify_report.json` 均为 `ok: true`、`passed: 8`、`failed: 0`、`workflow_status: complete`。Windows 上 `python3` 可换成 `python` 或 `py -3`。

逐步手工交接（材料一，可以直接照着敲）：

```sh
S=skills/plugin-team
A=$S/assets/green_space
WS=/tmp/pt-ws
python3 -B "$S/scripts/cowork.py" init "$WS" --batch "$A/batch.json" --by A --session 0-setup
python3 -B "$S/scripts/cowork.py" screen "$WS" --member A --input "$A/screen_a.json" --session 1-round1
python3 -B "$S/scripts/cowork.py" screen "$WS" --member B --input "$A/screen_b.json" --session 1-round1
python3 -B "$S/scripts/cowork.py" merge "$WS" --by B --session 1-round1
# 此时 out/03_disagreements.md 列出 GS-004、GS-008 分歧与 GS-012（B 未筛）；B 补筛后重新合并
python3 -B "$S/scripts/cowork.py" screen "$WS" --member B --input "$A/screen_b_supplement.json" --round supplement --session 2-supplement
python3 -B "$S/scripts/cowork.py" merge "$WS" --by B --session 2-after-supplement
python3 -B "$S/scripts/cowork.py" resolve "$WS" --member B --input "$A/resolutions.json" --session 3-discuss
python3 -B "$S/scripts/cowork.py" finalize "$WS" --by A --session 4-confirm
python3 -B "$S/scripts/cowork.py" verify "$WS"
# 修订材料（版本 1 -> 2），旧决定与旧裁定按变更字段失效，复筛后再裁定
python3 -B "$S/scripts/cowork.py" revise "$WS" --input "$A/patch_v2.json" --by A --session 5-revise
python3 -B "$S/scripts/cowork.py" screen "$WS" --member A --input "$A/screen_a_rescreen_v2.json" --round supplement --session 6-rescreen
python3 -B "$S/scripts/cowork.py" screen "$WS" --member B --input "$A/screen_b_rescreen_v2.json" --round supplement --session 6-rescreen
python3 -B "$S/scripts/cowork.py" merge "$WS" --by B --session 6-merge
python3 -B "$S/scripts/cowork.py" resolve "$WS" --member B --input "$A/resolutions_v2.json" --session 7-adjudicate
python3 -B "$S/scripts/cowork.py" finalize "$WS" --by A --session 8-confirm
python3 -B "$S/scripts/cowork.py" verify "$WS"
```

换成 `assets/other_domain` 里的文件（`batch.json`、`screen_a.json`、`screen_b.csv`、`resolutions.json`），走 `init -> screen A -> screen B -> merge -> resolve -> finalize -> verify` 即可验证另一份材料和 CSV 输入。

成员筛选输入可以直接手写。JSON：

```json
{"member": "A", "batch_id": "GS-2026-v1", "decisions": [
  {"id": "GS-001", "decision": "include", "reason": "有2020年春季出入口计数并与2019年同期对比，符合纳入标准1、2"},
  {"id": "GS-004", "decision": "exclude", "reason": "仅用手机信令推算，未包含实地使用调查，按排除标准3排除"}
]}
```

或 CSV：表头 `id,decision,reason`（UTF-8，可带 BOM），决定值可写 `include`/`exclude`/`uncertain` 或 `保留`/`纳入`、`排除`、`待议`/`不确定`。所有命令向标准输出打印 JSON，退出码 0 成功、1 核对未通过、2 输入或流程错误。

## 6. 去哪里核对结果

**直接可读的协作产物**在 `skills/plugin-team/assets/workshop/`（由随附样例经上面的 `demo` 实际生成，与重新运行 `demo` 的输出逐字节一致，已有测试断言）：

| 文件 | 内容 |
| --- | --- |
| `demo_summary.json` | 三份材料的汇总指标与流程说明 |
| `handoff_01_a_screened.json` | A 的筛选交接文件（12 条在效决定） |
| `handoff_02_b_screened_supplemented.json` | B 的筛选交接文件（首轮 11 条 + 补筛 GS-012 后的 12 条，含两轮记录） |
| `handoff_03_disagreements.json` / `.md` | 补筛后第二轮合并的分歧清单（仅 GS-004、GS-008 两条，含摘要与双方理由；一致条目只列编号） |
| `handoff_04_final_decisions.json` | v1 定稿清单：逐条最终去向、来源、裁定人、依据、与初始决定的关系 |
| `handoff_05_contribution_report.json` | v1 分工贡献报告：双方计数、轮次、裁定、结果归属、8 步交接链与产物哈希 |
| `handoff_06_verify_report.json` | v1 核对报告：8 项关键检查全部通过，`workflow_status: complete` |
| `workshop_log_v1.json` / `workshop_log_v2.json` | 修订前（8 条）与修订后（14 条）的交接日志 |
| `v2_04_final_decisions.json` | 材料修订（v2）后的定稿清单：GS-004 旧裁定进入 `stale_resolutions`，GS-002 重新裁定 |
| `v2_05_contribution_report.json` / `v2_06_verify_report.json` | v2 的贡献报告与核对报告（含修订记录 `revisions`） |
| `other_05_contribution_report.json` | 换材料样例（土壤微塑料/蚯蚓，B 用 CSV）的贡献报告 |

实测汇总（`demo_summary.json`，全部为自造样例）：

| 材料 | 记录 | 一致率 | Cohen's kappa | 分歧/待讨论 | 已裁定 | 最终 保留:排除 | 交接步数 | verify |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 材料一 v1（12 条） | 12 | 0.8333 | 0.625 | 2 / 2 | 2 | 9 : 3 | 8 | ok（8/8） |
| 材料一 v2（修订后） | 12 | 0.8333 | 0.6571 | 2 / 2 | 2（另有 1 条旧裁定失效） | 7 : 5 | 14 | ok（8/8） |
| 材料二（6 条，CSV） | 6 | 0.8333 | 0.6667 | 1 / 1 | 1 | 4 : 2 | 6 | ok（8/8） |

- 材料一 v1：B 首轮漏筛 GS-012，补筛后并入；两条分歧 GS-004（A 保留 / B 排除）与 GS-008（A 排除 / B 保留）均由 B 记录裁定，`outcome_vs_initial` 分别为 `matches_a` 与 `matches_b`，即各有一方的初始判断被采纳。
- 材料一 v2：修订新增 GS-013、更新 GS-002（年份勘误）与 GS-004（补作者勘误说明）、撤稿 GS-009；GS-002、GS-004 的旧决定失效并复筛，GS-004 的旧裁定移入 `stale_resolutions`，GS-009 旧决定归档（双方各归档 1 条），未变的 GS-008 裁定沿用；GS-002 复筛后再裁定为排除（`matches_b`）。

**在自己的工作区核对**：

1. `WS/out/06_verify_report.json`：`ok`、`passed`/`failed`、逐项 `checks`（含差异说明 `detail`）与产物 sha256。`verify` 会从头重算：两份筛选记录完整性、分歧清单、裁定合法性、最终清单、贡献报告、产物哈希与交接日志（8 项关键检查），另有 `workflow_complete` 提示是否仍有未决/暂缓/待重筛。
2. `WS/out/04_final_decisions.json`：逐条最终去向；`resolved_items` 含裁定与 `history`，`stale_resolutions` 保留因修订失效的旧裁定。
3. `WS/out/05_contribution_report.json`：双方贡献统计、`handoff_chain`（等于交接日志）、`artifacts` 哈希。
4. `WS/workshop_log.json`：每一步交接的成员、会话与文件哈希。篡改任何产物后 `verify` 会失败（退出码 1），已有测试覆盖。

## 7. 测试

仓库 `tests/test_plugin_team_skill.py` 共 23 个 unittest 用例（函数级临时目录，不写仓库；仅用标准库），覆盖：

- 打包规范：`SKILL.md` 严格 frontmatter（`name=plugin-team`、中文 `description` 可 JSON 解析）、`SUBMISSION.md` 标题与诚实说明、README 必含要点、包内文件数/后缀/大小/UTF-8、非脚本文件无反斜杠；
- 端到端：`demo` 三份材料指标与关键 id、两次 `demo` 逐字节确定性、随附 `assets/workshop/` 与新鲜 `demo` 输出逐字节一致、输出目录非空拒绝；
- 协议语义：只展开非共识条目、md 含摘要与双方理由且一致条目仅列编号、B 漏筛与补筛、`screen` 幂等与 `replace` 历史、裁定守卫（共识/漏筛/空理由/非法 token/未知 id/重复 id）、`defer` 与再裁定 `history`、`agree_uncertain` 的 `matches_neither`、带 BOM 的中文 CSV、空材料流程；
- 贡献核算：双方计数、轮次、裁定人、结果归属、交接链、产物哈希、修订后的归档/失效统计；
- 修订：`patch_v2` 全流程（失效、复筛、合并、再裁定、定稿、verify），以及 8 类非法补丁不写入；
- 核对与 CLI：三类篡改各触发对应检查失败、`--no-write`、从无关目录调用 CLI 全流程、18 种非法输入退出码 2 且无 Traceback、材料校验错误。

## 8. 复用方式与限制

- **换材料**：准备新的批次 JSON（`batch_id`、`criteria`、`records`，每条记录至少唯一 `id`），从 `init` 开始即可；B 可以用 CSV 提交决定。
- **材料修订**：勘误、撤稿或补检时用 `revise` 提交 `added`/`updated`/`withdrawn` 补丁，不要手改 `batch.json`。
- **科学空间内使用**：把本目录作为 Skill 导入，由 `SKILL.md` 第 4 节与 `agents/co-screener.md` 引导两位成员各自操作。注意本环境未能在客户端内实测，也未取得官方插件协议文档，不提供官方协议清单。
- **限制**：一次只处理一个批次、两位成员（A/B）、逐条 `include`/`exclude`/`uncertain` 或 `defer` 决定；不包含检索、去重、全文获取、数据抽取或多人投票；贡献报告只记录文件层操作，无法证明 A/B 是两个真人（脚本在报告中如实注明这一点，`assets/workshop/` 中的 A/B 角色均为作者按剧本自测，不是真实合作者的使用记录）；样例为自造，不代表真实文献或官方评分。
