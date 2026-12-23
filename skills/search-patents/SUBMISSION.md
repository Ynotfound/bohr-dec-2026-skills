# search-patents · 专利与技术文献检索

- slug: `search-patents`
- challenge id: `challenge-ad3e9357`
- 题目: 专利与技术文献检索
- 数据说明: 本 Skill 的示例案件、号码、机构、标题、法律状态与测试夹具均为自造虚构数据；**自造样例，不代表官方评分**。

## 好任务

这道题要求在一个有限、只读的材料范围内，把专利与技术文献检索做成一份可复核、可回退到来源定位的结构化结果。它的难点不是“把关键词丢进搜索框”，而是同时守住四条底线：

1. **号码与同族口径**：公开号、申请号、优先权号等变体需要规范化；同族只能按语料中可观察的链接（共享号码、共享优先权、显式 `family_links`、`family_id_observed`）归并，不能把相似主题或同一申请人擅自并族，也不能声称覆盖了完整扩展同族或各成员权利要求范围相同。
2. **法律状态的诚实边界**：语料里的状态只是某来源、某日期的观察值；未核验当前官方登记时必须写 `unknown`，观察冲突时并列保留并交人工复核，不能按多数或时间先后裁决，更不能把观察值当成现行有效/无效结论。
3. **来源许可与可展示性**：绿/黄/红分级决定能引用多少文本；红级来源只能登记受限条目并提示需授权查阅，不能泄漏标题、摘要或原文，也不能把未登记许可的来源当作可自由引用。
4. **可复核的证据链**：每条命中要能回到记录、来源、定位、规则与不确定性标记；输入 `output_contract` 的原有字段必须保留并填规范值，未知字段置空并说明，不能复制示例或补造引用。

题目还要求交付可离线、确定性运行、带自查的 Skill，并给出朴素基线对照。这些验收点都可以在自造小语料上明确复现，因此既适合作为独立赛题，也能真实区分“看起来能搜”和“可审计地搜”。

## 好作品

交付：在 `repo/skills/search-patents/` 下，共 17 个 UTF-8 文本文件（无缓存、无二进制、无符号链接）：

- `SKILL.md`：YAML frontmatter（`name: search-patents`、中文描述含英文用途关键词）、工作流、工具入口与命令速查。
- `references/rules.md`：号码规范化、可观察同族、法律状态、主题评分、许可门控、边界与异常规则。
- `references/contract.md`：bundle 输入契约、结果字段、`output_contract` 映射与自查项 C1–C10。
- `references/runbook.md`：`inspect`、`auto`、`run`、`verify`、`normalize`、`compare`、`demo` 的标准操作流程与失败处置。
- `scripts/`（纯 Python 3.10+ 标准库，离线确定性）：
  - `sp_numbers.py`：号码规范化（司法辖区、种类码、类型推断、校验位、`base_key`）与诊断码 `SP-NUM-*`。
  - `sp_family.py`：并查集 + 可观察链接归并，输出 `observed_family_id`、链接依据、未解决链接。
  - `sp_legal.py`：状态观察规范化、冲突/过期/受限观察评估，绝不把未核验观察当官方结论。
  - `sp_search.py`：可解释词项/分类号/申请人/引证加权评分与日期过滤。
  - `sp_pipeline.py`：输入校验与可读诊断、许可门控展示、证据与候选汇总、`output_contract` 保留映射、稳定的 `(-score, record_id)` 排序。
  - `sp_verify.py`：C1–C10 自查、确定性重建、`core_sha256` 封印与篡改检测。
  - `sp_compare.py`：朴素基线对照（字面号码相等、字面关键词 OR、全并一族、无许可门控、直接复述法律观察）。
  - `patents.py`：CLI 入口（`inspect`/`auto`/`run`/`verify`/`normalize`/`compare`/`demo`），错误信息可读。
- `assets/sample_case.json`：自造合成样例（6 件虚构专利、3 篇虚构论文、9 个查询、3 个不同许可级别来源）。
- `SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`（MIT）、`agents/openai.yaml`。

核心设计一句话：把“号码规范化 → 可观察同族 → 法律状态观察评估 → 可解释主题评分与日期过滤 → 绿/黄/红许可门控 → 契约保留 → 确定性重建自查”串成一条离线流水线，结果日期全部取自输入、不使用系统时钟，并用 `verify` 的 C1–C10 与 `core_sha256` 封印让编造、越权与篡改可被发现。

关键取舍：

- **号码只做保守规范化**：缺少国家前缀或数字不足 4 位时不给规范号码（`canonical: null`），仅在数字足够时给出 `??:数字` 的 `base_key` 或提示 `needs_review`，避免把不完整输入伪造成“有效号码”。
- **同族只认观察链接**：`scope: observed_links_only`、`exhaustive: false`、`claim_scope_equal: unknown` 贯穿顶层、族条目与每条命中；链接目标不在语料时列入 `unresolved_links` 并标注，不补造成员。
- **法律状态分级诚实**：只有同时满足 `source_type == official_register`、`is_official_register == true` 且观察未过期（相对 `as_of` 不超过 `stale_days`）才记为官方登记观察；否则 `current_official_status: "unknown"`、`official_register_checked: false` 并给 `U-LEGAL-UNVERIFIED`。冲突并列保留并 `needs_human_review: true`；红级来源的法律观察只计数、不展示、不作为依据。
- **许可门控落实到展示长度**：green 摘要 ≤400、权利要求摘录 ≤300；yellow 标题 ≤200、摘要与权利要求摘录 ≤160，附 `truncated`、`fields_withheld` 与 `U-LICENSE-YELLOW`；red 不进入命中/候选，只在 `restricted_items` 登记且不携带文本字段；未登记来源按 yellow 降级为隐式来源并降整体状态为 `partial`。
- **输出契约不缩水**：保留全部规范字段，另按 `output_contract` 键名做别名映射并回填规范值；未知键或嵌套未知键置 `null`，并在 `contract_mapping.unmapped` 列出路径，不复制示例值。
- **自查可证伪**：`verify` 不只检查字段，还按输入 bundle 重建结果比较规范 JSON 摘要（C10），并用 `verification.core_sha256` 检出事后篡改。

## 好效果

以下数字全部来自实际自测（自造样例，不代表官方评分）：

**1) demo 端到端自测**（自造样例 `synthetic-patent-search-001`，`as_of: 2099-12-01`）：

- 输入规模：9 条记录（6 专利 + 3 文献）、9 个查询（7 matched / 1 no_match / 1 restricted_only）、3 个来源（green/yellow/red 各 1）。
- 输出规模：命中 26 条、独立候选 8 条、可观察族 4 个（1 个多成员族）、受限条目 1 条、不确定性记录 64 条、问题 0 项。
- 自查：`verify` 10/10 通过，重算后 `reverify` 11/11 通过，`core_sha256 = f1e35faa0612a3a86a323d191174ccbc4eac35690b15e567d7e195c032d4ecc6`（完整值在 `verify.json`）。

**2) 与朴素基线对照**（同一自造样例与标注；朴素基线仅做字面号码相等、字面关键词 OR 子串匹配、同查询专利全并一族、无许可门控、直接复述首个法律状态观察）：

| 指标 | skill | 朴素基线 |
| --- | --- | --- |
| 命中 micro P / R / F1 | 1.0000 / 1.0000 / 1.0000 | 0.9474 / 0.6923 / 0.8000 |
| 精确命中查询数 | 9 / 9 | 5 / 9 |
| 命中 TP / FP / FN | 26 / 0 / 0 | 18 / 1 / 8 |
| 同族对 P / R / F1 | 1.0000 / 1.0000 / 1.0000 | 0.3000 / 1.0000 / 0.4615 |
| 同族对 TP / FP / FN | 3 / 0 / 0 | 3 / 7 / 0 |
| 证据定位覆盖率 | 1.0000 | 0.0000 |
| 许可违规展示次数 | 0 | 3 |
| 法律状态越权断言次数 | 0 | 13 |
| 不确定性标记召回 | 25 / 25 = 1.0000 | 0 / 25 = 0.0000 |
| 两次重建确定性 | True | True |

**3) 自动测试**：`repo/tests/test_search_patents_skill.py` 共 19 个 unittest 用例，实际运行全部通过，覆盖：

- 元数据与打包卫生（frontmatter、章节、`SUBMISSION.md` 三个小节、GitHub 地址、MIT 许可、UTF-8 无 BOM、文件数与体积上限、无缓存/二进制）；
- 号码规范化（US/EP/WO/CN/JP/KR/DE、申请号/优先权号/PCT、空/无数字/过短/无国家前缀/未知国家前缀，及 `is_valid_canonical`）；
- 样例查询（号码直配、同族扩展、种类码不一致降分与 `U-KIND-NOT-MATCHED`、数字相同他国近似项 `near_misses`、`family_id_observed`、非法号码与空主题查询的 `invalid` 状态与诊断）；
- 可观察同族（共享优先权/共享号码/显式 continuation、同标题同申请人但不并族、缺失链接目标进入 `unresolved_links` 且不补造）；
- 法律状态（官方登记新鲜观察、过期降级、来源类型不符、官方观察与其他观察冲突、无观察、仅红级受限观察）；
- 许可门控（green 截断、yellow 标题 200/摘要与权利要求 160、red 文本不泄漏、未登记来源隐式 yellow 降级与 `partial`）；
- 主题评分与日期过滤（标题/分类号精确与子组前缀、低于阈值进入 `screened_out`、申请人 exact/token_subset、引证种子、日期范围外与缺失日期标记）；
- 输入校验与可读诊断（文件不存在、坏 JSON 行列号、非对象顶层、非 UTF-8、缺 `records`/空记录/坏 `queries`、告警与问题区分、缺失 `case_id` 占位）；
- 契约保留（别名映射、未知顶层键与嵌套未知键置空并列入 `unmapped`）；
- `verify` 篡改检测与 C1–C10 单项破坏检出（改状态、黄级超长、红级泄漏、非法 base_key、族过度声明、排名错乱、去掉 OCR 标记、错误 `case_id`、删除契约键、幽灵候选）；
- 朴素基线对照指标与 Markdown/JSON 报告、CLI 端到端（`demo`/`run`/`verify`/`inspect`/`auto`/`normalize`/`--help`/未知命令/缺文件）、双次运行字节级确定性与无 `__pycache__` 卫生检查。

**4) 运行方式（Skill 安装后）**：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/patents.py" inspect /input/case.json
python3 -B "$S/scripts/patents.py" auto /input/case.json /app/work/bundle.json   # 核对 _todo 后使用
python3 -B "$S/scripts/patents.py" run /app/work/bundle.json /app/output
python3 -B "$S/scripts/patents.py" verify /app/output/result.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" demo /tmp/sp-demo
python3 -B "$S/scripts/patents.py" compare "$S/assets/sample_case.json" /tmp/sp-compare
```

**已知限制与未决点**：

- 仅处理输入 bundle 中登记的有限语料，不联网、不抓取真实专利数据库，也不判断侵权、有效性或自由实施；未收录不等于不存在。
- 官方登记核验取决于输入是否提供 `official_register` 观察与 `as_of`/`stale_days`；缺失或过期时一律标 `unknown`，不尝试外推。
- 法律状态冲突不自动裁决，交人工复核；同族不保证完整简单族/扩展族，也不判断权利要求范围是否等同。
- 主题检索是可解释的词项/分类号/申请人/引证加权评分，不做语义向量检索；同义词与跨语言召回依赖查询关键词与分类号。
- OCR 边界文本只标注并提醒回看原件，不保证逐字准确；样例为自造合成数据，指标只用于自测对照，不代表官方评分，也不能直接外推到真实案件。
