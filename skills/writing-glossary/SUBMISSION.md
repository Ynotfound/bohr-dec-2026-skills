# writing-glossary 提交说明

- slug: writing-glossary
- challenge id: challenge-4ca18f1d
- 题目: 科研写作｜专业领域中英术语库建设

## 好任务

- 适用对象与场景：面向科研写作、文献综述与术语整理场景，帮助作者、审稿助理和课题组助理在指定专业领域或子方向内建设中英术语库；可做新建表（C02 型）、旧表审计清洗（C01 型）和按请求维护更新（C03 型）。本包声明的示例范围为“电化学表征/多孔与硬碳材料”（虚构样例），技能本体与领域无关，换用同结构材料即可用于其他已冻结领域。
- 典型输入与期望产出：输入为任务简报（领域、子方向、概念范围、数量目标）、离线来源材料（全文摘录/仅摘要/仅元数据/获取失败、来源卡与来源索引）、可选旧术语表与旧证据、可选 provenance 与维护请求；输出为保留原始字段的 `result.json` 以及术语表、待补证表、来源卡、证据表、变更记录、运行日志、摘要共 8 个文件，每条收录术语都可回溯到逐字引文、具体位置与实际阅读范围，拿不到全文或仅关键词出现的条目进入待补证并说明原因，不编造、不凑数。
- 明确不处理的情况：不联网检索、不调用模型、不做跨语言语义推理或词义消歧、不把非学术来源或仅摘要/仅元数据来源当作收录证据、不改写原文定义与边界（无显式定义句即列待补证）、不接收二进制/图片材料、不臆测高度异构的未知字段。
- 为什么值得做：术语误译与“看起来像术语”的无据收录在写作中代价高；把证据门槛、旧表清洗、请求回应和版本记录固化为可复跑的离线 Skill，既能稳定产出可审阅的术语表，也留下逐条可复核的证据链，便于评审与后续人工修订。

## 好作品

- 交付内容：`SKILL.md`（入口与流程规则）、`references/rules.md`（判断规则）、`references/contract.md`（输入输出契约）、8 个仅依赖 Python 3.10+ 标准库的脚本模块（`tg_cli.py` 命令行入口、`tg_engine.py` 主编排、`tg_sources.py` 来源卡与去重、`tg_terms.py` 候选与证据门槛、`tg_audit.py` 旧表审计、`tg_ops.py` 维护请求、`tg_verify.py` V01–V15 自检、`tg_util.py` 路径与解析工具）、完全虚构的自测样例 `assets/synthetic_case.json`、旧表维护样例 `examples/synthetic-demo/`（8 个产物 + `README.md`）、公开建表样例 `examples/public-build/`（`input.json`、`brief.json`、`sources.json`、6 张 Markdown 来源卡、生成产物与 `README.md`）、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`。共 44 个文件、435,624 字节（约 425 KB）。
- 主要步骤与判断规则：解析案例（文件/目录发现、嵌套与外部引用展开）→ 读取来源索引与来源卡并去重（work_key 合并、routes/raw_ids 保留、访问级别推断与降级）→ 抽取候选对照写法 → 证据门槛判定（逐字引文 + `read_scope=full_text` + 学术来源三者齐备才收录；否则按 `access_failed`/`missing_source`/`unread_source`/`metadata_only`/`abstract_only`/`no_academic_source`/`gloss_without_definition`/`unpaired_concept` 等进入待补证）→ 旧表逐行复核（保留旧 ID 或移入待补证并保留原 ID）→ 逐条处理维护请求并写入 `changes.json` → 生成 `result.json`（含 `library_info` 原有行快照/摘要/内容区分）与 `summary.md`（含“既有词库资源说明”章节）→ V01–V15 自检并写出 `verification`。
- 核心设计一句话：以“逐字引文 + 实际阅读范围 + 学术来源”三重证据门槛决定收录或待补证，旧表清洗与维护请求全部落成可追溯变更记录，旧表按资源说明（版次/来源/用途、原表快照与逐行 provenance、内容区分统计）完整保留。
- 关键实现点：
  - 案例定位：`--case` 可为文件或目录，目录下按 `input.json`/`case.json` 递归发现；无参数时按 `/input`、`environment/cases` 等常见根目录寻找，支持 `environment/cases/C0X/input.json` 布局；`run`/`build` 给目录且发现多个案例（含 `run --case <目录>`）时，主案例写输出根，其余写 `out/cases/<标签>/` 并在 stdout 的 `extra_cases` 列出；`build`/`audit`/`verify`/`baseline` 的 `--case` 均可省略（按 `run` 顺序自动发现），`demo` 省略 `--case` 用包内 `assets/synthetic_case.json`，`verify` 省略 `--case` 且找不到 case 时只做结构与分文件一致性检查、显式坏路径仍报 `case_missing` 退出 2。
  - 资源引用：`sources`、`existing_library`、`existing_evidence`、`change_requests`、`provenance` 均支持 `{path/file: ...}` 外部文件与内联两种写法；`sources` 另接受包装描述 `{index/sources_file: "sources.json", cards_dir: "source-cards"}` 与 `{cards: ["S1.md", ...]}`（指向缺失时记诊断并视为空来源，不生成伪来源）；`provenance` 逐行记录并入既有词条 `source_note`，`result.json` 输出 `library_info`（版次、来源、用途、`original_rows` 快照与 `rows_digest`、保留/转待补证/合并/新增统计），`summary.md` 单列“既有词库资源说明”章节。
  - 证据与待补证：受限来源（获取失败/缺失/未读/仅元数据）按类型映射为 `access_failed`/`missing_source`/`unread_source`/`metadata_only`；简报或请求仅凭题名命中的受限来源也列为 `access_failed` 待补证并给出 `source_refs`，不引用题名或元数据。
  - 维护请求：`add_term` 支持无结构裸术语文本（如“尝试新增回滞环”），解析后按证据门槛落入已有词条、待补证（`unpaired_concept`/`gloss_without_definition`）或 `unresolved`，变更记录如实写 `pending_only`；无显式 ID 的合并请求若审计阶段已完成合并，记为 `already_merged` 并引用审计合并明细，请求分类优先识别“同一论文/入口”来源去重。
  - 旧表审计稳健性：中英分别命中不同概念的旧行按全文唯一有效配对修正并归并到正确概念（记录 `correct_mapping` 与 `duplicate_word_form`，不产生重复待补证）；引用了缺失来源的旧证据保留为 `source_missing`，待补证 `source_refs` 可记录缺失来源而不触发自检误报；额外兼容 `task`/`sources_file` 等输入别名与概念对象键别名。
- 如何调用与复用：`python -B -X utf8 skills/writing-glossary/scripts/tg_cli.py run`（默认读 `/input/case.json` 或自动发现案例、`/input/task.md` 并写 `/app/output`），亦可 `build`/`audit`/`verify`/`baseline`/`demo` 子命令指定 `--case` 与 `--out`；复用新领域只需按 `references/contract.md` 提供新的 `input.json`、简报、`sources.json` 与来源卡材料，无需改代码。自测：`python -B -X utf8 skills/writing-glossary/scripts/tg_cli.py demo --out /tmp/tg-demo`（省略 `--case` 默认用包内虚构样例）；公开建表复跑：`python -B -X utf8 skills/writing-glossary/scripts/tg_cli.py build --case skills/writing-glossary/examples/public-build --out /tmp/tg-public`。
- 测试命令：`python -B -X utf8 -m unittest discover -s tests -p test_writing_glossary_skill.py -v`

## 好效果

以下数字均来自内置虚构样例的实际自测运行（自造样例，不代表官方评分）：

- 旧表维护样例（`examples/synthetic-demo/`，7 行旧表 + 6 个维护请求）：7 条 collected 术语、3 条待补证、7 张去重来源卡（8 个原始入口合并，S7 作为 S1 的路由）、19 条证据、10 条变更记录、3 条审计问题；`library_info` 记录原表 7 行快照与摘要、2 条逐行 provenance，区分为保留旧表 5 条、旧表转待补证 1 条、合并旧表行 1 条、新增 2 条、请求新增 0 条、新建待补证 2 条；`verify` 的 V01–V15 共 15 项检查全部通过。
- 公开建表样例（`examples/public-build/`，6 个来源入口、7 个概念）：4 条 collected 术语、4 条待补证、5 张来源卡（S5 作为 S2 元数据路由并入）、10 条证据、9 组对照写法；平台区带显式边界引文，首次库仑效率保留缩写别名 `ICE`；受限来源 S6 进入待补证且零引用；`verify` 15/15 通过，逐字节等于仓库内产物。
- 朴素脚本基线对照（同一输入、同一口径重算；由 `baseline` 子命令实现的简化规则基线，不是相同模型/工具/预算下的基础 Agent 对照，因此不据此声称增益分数）：

旧表维护样例：

| 指标 | 简化脚本基线 | 本技能 |
| --- | --- | --- |
| collected 收录数 | 10 | 7 |
| grounded 可核验定义数 | 6 | 7 |
| old_ids_retained 保留旧 ID 数 | 4 | 7 |
| sources_counted 计入来源数 | 8 | 7 |
| pending 待补证数 | 0 | 3 |
| pending_items_wrongly_collected 误收录数 | 3 | 0 |
| verifiable_quotes_with_locator 可核验引文数 | 0 | 7 |
| changes_recorded 变更记录数 | — | 10 |

公开建表样例：

| 指标 | 简化脚本基线 | 本技能 |
| --- | --- | --- |
| collected 收录数 | 7 | 4 |
| grounded 可核验定义数 | 4 | 4 |
| sources_counted 计入来源数 | 6 | 5 |
| pending 待补证数 | 0 | 4 |
| pending_items_wrongly_collected 误收录数 | 3 | 0 |
| verifiable_quotes_with_locator 可核验引文数 | 0 | 4 |

- 验证过的正确性案例：
  - 旧表 7 行全部有归宿：T-005 中英错配修正为 `discharge plateau`；T-002 合并入 T-001；T-004 失效旧引文替换为可核验全文引文；T-006 自放电因仅来自非学术旧笔记转入待补证（`no_academic_source`）；容量保持率仅有摘要（`abstract_only`）；锚定基团因 S6 获取失败列为待补证（`access_failed`）且不引用任何证据。
  - 6 个维护请求 R1–R6 均有对应变更记录与结果（confirmed / already_merged / merged / confirmed / pending_only / reported）；两个样例的重复构建产物逐字节一致（确定性，测试内校验）。
  - 受限来源的待补证原因按访问状态精确映射（获取失败/缺失/未读/仅元数据），题名仅命中受限来源时不引用任何题名或元数据；维护请求中的裸术语文本会进入待补证或已有词条，不静默丢弃。
  - 新增回归用例覆盖：中英分别命中不同概念的旧行修正、归并与无显式 ID 合并请求的 `already_merged`；缺失来源旧证据的 `source_missing`/`source_refs` 记录与自检通过；“合并同一论文的两个入口”归为来源去重；`task` 嵌套简报、`sources_file` 与概念对象键别名解析。
- 实测效率（本机含 Python 启动的子进程计时）：旧表维护样例整轮构建约 0.5 秒，公开建表样例约 0.5 秒，单次 `run` 含自检在同一量级；全部 42 个测试约 31 秒（含十余次子进程启动）。耗时仅取决于输入规模，不联网、不调用模型。
- 测试：`repo/tests/test_writing_glossary_skill.py` 共 42 个用例全部通过，覆盖正常流程、边界（空材料、仅关键词提及、缩写与连字符术语、未知请求、非学术/摘要来源不进入 collected 证据与边界）、嵌套路径/Markdown 来源卡/中文字段别名、请求类型同义词与结构化 pairs、内部异常的诚实 partial 兜底、`run` 一键入口、`examples/synthetic-demo/` 与 `examples/public-build/` 逐字节一致、受限来源到待补证原因的精确映射、题名命中受限来源的 `access_failed` 待补证、`add_term` 裸术语文本的诚实解析、目录案例发现与多案例输出、`provenance` 读取与 `library_info`/摘要章节，以及本轮新增：`run --case <目录>` 多案例输出、`sources` 包装描述（索引文件/卡片目录/卡片列表）解析与缺失诊断、`demo` 省略 `--case` 默认内置样例、`verify` 省略 `--case` 的结构检查与显式坏路径 `case_missing`；以及最终轮新增：桥接错配旧行的修正/合并与无显式 ID 合并请求的 `already_merged`、缺失来源旧证据的 `source_missing` 容忍与待补证记录、`task`/`sources_file`/概念对象键别名解析、`合并同一论文的两个入口` 归类为来源去重。
- 局限与失败条件（诚实声明）：
  - 官方环境包不在本仓库内，未对官方 C01–C03 实际数据运行；全部示例数字均来自虚构样例，且未做相同模型/工具/预算下的基础 Agent 对照。
  - 仅读取给定离线材料，不联网、不调用模型；非学术来源、仅有摘要/元数据、未读或获取失败的来源不能支撑 collected 术语，只能作为线索或待补证。
  - 定义与边界只做原文子句抽取或旧表继承，不改写；材料没有显式定义句时只列入待补证（`keyword_only_no_definition`/`gloss_without_definition` 等），没有显式边界时标记 `boundary_unspecified=true` 交人工复核。
  - 字段别名覆盖常见命名变体，但无法识别的高度异构输入会表现为诊断、`unknown` 请求或待补证原因，不会猜测填补。
  - 不做词义消歧或跨语言语义推理，配对只依据显式对照写法与归一化字符串；题名匹配受限来源仅用于生成待补证线索，不会据此引用或收录。
  - 多案例输出以路径排序首个为主案例，其余案例标签取目录名；`run` 自动发现依赖标准目录布局，找不到时按 `case_missing` 诚实报错。
  - 内部异常时退出码 1 并写出 `status=partial` 的空结果（`verification.ok=false`、原因写入 `uncertainty.unfinished`），不会伪造术语或引文。

### 评分维度自查对照（自评，非官方评分）

| 维度（题面概要） | 本包对应实现与可核查证据 |
| --- | --- |
| R01 任务完成度 | 三种业务（建表/审计/维护）统一入口，输出 8 文件契约；`examples/public-build/input.json` 与 `examples/synthetic-demo/` 均可复跑；`result.json` 保留全部原始字段 |
| R02 结果正确性 | 三重证据门槛；受限来源原因精确映射；题名不引用；不编造、不凑数；测试覆盖边界与误收录防护 |
| R03 结果完整性 | 术语表含 ID/中英/子方向/定义/边界/别名/证据 ID/状态；证据含引文/位置/阅读范围/条目关联；变更含前后值；待补证含原因与来源引用 |
| R04 结果可核验性 | 每条收录有逐字引文与定位；`verify` V01–V15 独立复核；重复构建逐字节一致 |
| R05 质量增益 | 见上表两样例对照：误收录 3→0、可核验引文 0→7/4、旧 ID 保留 4→7（简化脚本基线，非 Agent 对照，不声称增益分值） |
| R06 效率增益 | 单样例整轮构建约 0.5 秒内（含解释器启动），纯离线标准库，无人工逐条查证步骤 |
| R07 增益可验证性 | 基线由 `baseline` 子命令在同一输入上实算，指标定义与口径写入 `references/contract.md` 与示例 README |
| R08 新增能力 | 目录/自动案例发现与多案例输出（`run --case <目录>` 同样输出 `extra_cases`）、各子命令 `--case` 可省略与 `demo` 默认内置样例、`sources` 包装描述解析、外部引用材料、provenance/library_info 资源说明、受限来源题名线索、裸术语请求解析 |
| R09 方法改进 | 从“规则硬编码”改为可配置规则+逐条依据：证据门槛、访问级别推断/降级、work_key 路由合并、审计问题代码化 |
| R10 创新证据 | 旧表原行快照+摘要+逐行 provenance 的 library_info 设计；待补证原因与来源引用绑定；诚实 partial 兜底 |
| R11 调用与易用性 | `run` 零参数默认路径；`build/audit/verify/baseline/demo` 子命令；`--case` 支持文件或目录且各子命令可省略；`demo` 无需参数即可跑通；SKILL.md + references 说明 |
| R12 运行稳定性 | 确定性输出、V01–V15 自检、仅标准库、cwd 无关；42 个测试全部通过 |
| R13 异常处理 | 空材料、缺失/受限来源、未知请求、内部异常 partial 兜底均写出诚实结果与 `uncertainty` |
| R14 文档完整性 | `SKILL.md`、`references/rules.md`、`references/contract.md`、两份示例 README、`SUBMISSION.md` 与实现同步 |
| R15 资源可复用性 | 示例 `input.json` 与材料结构即契约样例；新领域仅换材料无需改代码；8 模块职责分离便于扩展 |
| R16 分享推广价值 | 术语证据门槛与旧表维护流程可迁移到其他科研写作领域；虚构样例可直接作演示与教学材料 |

自造样例，不代表官方评分。
