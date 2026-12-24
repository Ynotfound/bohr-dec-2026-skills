# writing-glossary 提交说明

- slug: writing-glossary
- challenge id: challenge-4ca18f1d
- 题目: 科研写作｜专业领域中英术语库建设

## 好任务

科研写作与综述整理常需要可追溯的中英术语库：术语必须有原文定义与使用边界支撑，旧表要能清洗纠错，维护请求要逐条回应，拿不到全文的条目不能硬编。本题输入包含任务简报、多来源离线材料（全文/摘要/仅元数据/获取失败）、旧术语表与旧证据、若干维护请求，要求输出保留原始字段的 `result.json` 以及术语表、待补证表、来源卡、变更记录等可复核产物，天然适合做成确定性离线工具。

## 好作品

- 交付内容：`SKILL.md`、`references/rules.md`、`references/contract.md`、8 个仅依赖 Python 3.10+ 标准库的脚本模块（`tg_cli.py`、`tg_engine.py`、`tg_sources.py`、`tg_terms.py`、`tg_audit.py`、`tg_ops.py`、`tg_verify.py`、`tg_util.py`）、完全虚构的自测样例 `assets/synthetic_case.json`、由该虚构样例生成的可复核产物示例 `examples/synthetic-demo/`（8 个产物 + `README.md`）、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`。
- 核心设计一句话：以“逐字引文 + 实际阅读范围 + 学术来源”三重证据门槛决定收录或待补证，旧表清洗与维护请求全部落成可追溯变更记录，并用 V01–V15 自检锁定输出契约。
- 演示命令：`python -B -X utf8 skills/writing-glossary/scripts/tg_cli.py run`（默认读 `/input/case.json`、`/input/task.md` 并写 `/app/output`）；自测：`python -B -X utf8 skills/writing-glossary/scripts/tg_cli.py demo --case skills/writing-glossary/assets/synthetic_case.json --out /tmp/tg-demo`
- 测试命令：`python -B -X utf8 -m unittest discover -s tests -p test_writing_glossary_skill.py -v`

## 好效果

以下数字均来自内置虚构样例的实际自测运行（自造样例，不代表官方评分）：

- 输出规模：7 条 collected 术语、3 条待补证、7 张去重来源卡（8 个原始入口合并，S7 作为 S1 的路由）、19 条证据、10 条变更记录、3 条审计问题；`verify` 的 V01–V15 共 15 项检查全部通过。
- 朴素基线对照（同一输入、同一口径重算）：

| 指标 | 朴素基线 | 本技能 |
| --- | --- | --- |
| collected 收录数 | 10 | 7 |
| grounded 可核验定义数 | 6 | 7 |
| old_ids_retained 保留旧 ID 数 | 4 | 7 |
| sources_counted 计入来源数 | 8 | 7 |
| pending 待补证数 | 0 | 3 |
| pending_items_wrongly_collected 误收录数 | 3 | 0 |
| verifiable_quotes_with_locator 可核验引文数 | 0 | 7 |
| changes_recorded 变更记录数 | — | 10 |

- 旧表 7 行全部有归宿：T-005 中英错配修正为 `discharge plateau`；T-002 合并入 T-001；T-004 失效旧引文替换为可核验全文引文；T-006 自放电因仅来自非学术旧笔记转入待补证（`no_academic_source`）；容量保持率仅有摘要（`abstract_only`）；锚定基团因 S6 获取失败列为待补证（`access_failed`）且不引用任何证据。
- 6 个维护请求 R1–R6 均有对应变更记录与结果（confirmed / already_merged / merged / confirmed / pending_only / reported）；重复构建产物逐字节一致（确定性）。
- 测试：`repo/tests/test_writing_glossary_skill.py` 共 30 个用例全部通过，覆盖正常流程、边界（空材料、仅关键词提及、缩写与连字符术语、未知请求、非学术/摘要来源不进入 collected 证据与边界）、嵌套路径/Markdown 来源卡/中文字段别名、请求类型同义词与结构化 pairs、内部异常的诚实 partial 兜底、`run` 一键入口，以及 `examples/synthetic-demo/` 与最新 build 产物逐字节一致。
- 局限与失败条件（诚实声明）：
  - 官方环境包不在本仓库内，未对官方 C01–C03 实际数据运行；全部示例数字均来自虚构样例。
  - 仅读取给定离线材料，不联网、不调用模型；非学术来源、仅有摘要/元数据、未读或获取失败的来源不能支撑 collected 术语，只能作为线索或待补证。
  - 定义与边界只做原文子句抽取或旧表继承，不改写；材料没有显式定义句时只列入待补证（`keyword_only_no_definition`/`gloss_without_definition` 等），没有显式边界时标记 `boundary_unspecified=true` 交人工复核。
  - 字段别名覆盖常见命名变体，但无法识别的高度异构输入会表现为诊断、`unknown` 请求或待补证原因，不会猜测填补。
  - 不做词义消歧或跨语言语义推理，配对只依据显式对照写法与归一化字符串。
  - 内部异常时退出码 1 并写出 `status=partial` 的空结果（`verification.ok=false`、原因写入 `uncertainty.unfinished`），不会伪造术语或引文。

自造样例，不代表官方评分。
