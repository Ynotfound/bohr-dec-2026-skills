# writing-glossary 提交说明

- slug: writing-glossary
- challenge id: challenge-4ca18f1d
- 题目: 科研写作｜专业领域中英术语库建设

## 好任务

科研写作与综述整理常需要可追溯的中英术语库：术语必须有原文定义与使用边界支撑，旧表要能清洗纠错，维护请求要逐条回应，拿不到全文的条目不能硬编。本题输入包含任务简报、多来源离线材料（全文/摘要/仅元数据/获取失败）、旧术语表与旧证据、若干维护请求，要求输出保留原始字段的 `result.json` 以及术语表、待补证表、来源卡、变更记录等可复核产物，天然适合做成确定性离线工具。

## 好作品

- 交付内容：`SKILL.md`、`references/rules.md`、`references/contract.md`、8 个仅依赖 Python 3.10+ 标准库的脚本模块（`tg_cli.py`、`tg_engine.py`、`tg_sources.py`、`tg_terms.py`、`tg_audit.py`、`tg_ops.py`、`tg_verify.py`、`tg_util.py`）、完全虚构的自测样例 `assets/synthetic_case.json`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`。
- 核心设计一句话：以“逐字引文 + 实际阅读范围 + 学术来源”三重证据门槛决定收录或待补证，旧表清洗与维护请求全部落成可追溯变更记录，并用 V01–V15 自检锁定输出契约。
- 演示命令：`python -B -X utf8 skills/writing-glossary/scripts/tg_cli.py demo --case skills/writing-glossary/assets/synthetic_case.json --out /tmp/tg-demo`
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
- 测试：`repo/tests/test_writing_glossary_skill.py` 共 23 个用例全部通过，覆盖正常流程、边界（空材料、仅关键词提及、缩写与连字符术语、未知请求）、错误输入诊断与确定性。

自造样例，不代表官方评分。
