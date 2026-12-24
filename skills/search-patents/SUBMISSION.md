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
4. **可复核的证据链与失败诚实性**：每条命中要能回到记录、来源、定位、规则与不确定性标记；输入 `output_contract` 的原有字段必须保留并填规范值，未知字段置空并说明，不能复制示例或补造引用；访问/授权/限流/接口失败要如实记录为未取得结果，不能写成无命中或编造记录。

题目还要求交付可离线、确定性运行、带自查的 Skill，并给出朴素基线对照。这些验收点都可以在自造小语料上明确复现，因此既适合作为独立赛题，也能真实区分“看起来能搜”和“可审计地搜”。

## 好作品

交付：在 `repo/skills/search-patents/` 下，共 20 个 UTF-8 文本文件（无缓存、无二进制、无符号链接；`pipeline = "search-patents/1.2"`）：

- `SKILL.md`：YAML frontmatter（`name: search-patents`、中文描述含英文用途关键词）、版本/依赖/安装/路径/来源与使用条件、工作流、工具入口与命令速查，以及标明“示意输出（示例，非正式结果）”的最小调用示例（输入、调用、示意输出）。
- `references/rules.md`：号码规范化（含前置标签剥离）、可观察同族、法律状态与变更追踪、主题评分、许可门控（绿级 400/600/1200/1000 展示上限）、逐来源许可边界（`license_boundary`）与边界/异常规则（含访问/接口异常与 PDF 文本层），以及输入归一（别名/列表字段/字典号码）与交付前复核清单。
- `references/contract.md`：bundle 输入契约与字段别名、许可边界字段（`license_boundary`）、PDF 附件与访问异常字段、结果字段（含 `case_brief`/`review_queue`/`field_mapping`/`reproduce`）、`output_contract` 映射与自查项 C1–C10 及 1.1/1.2 版兼容规则与精修说明。
- `references/runbook.md`：`inspect`、`auto`、`run`、`verify`、`brief`、`pdf`、`normalize`、`compare`、`demo` 的标准操作流程、结果解读、失败处置（`SP-PDF-*`、`R-ACCESS-BLOCKED`、`SP-LICENSE-BOUNDARY-MISSING` 等）、复现审计与已知限制。
- `references/checklists.md`：输入清点、授权确认（含许可边界逐项核对、访问异常与 PDF 扫描/加密处置）、号码/同族/法律状态口径、交付前自查与人工复核清单。
- `scripts/`（纯 Python 3.10+ 标准库，离线确定性）：
  - `sp_numbers.py`：号码规范化（司法辖区、种类码、类型推断、校验位、`base_key`；先剥离 `Publication No.:`/`Patent No.:`/`Application No.`/`专利号：` 等前置标签再拆国家/组织代码）与诊断码 `SP-NUM-*`。
  - `sp_family.py`：并查集 + 可观察链接归并，输出 `observed_family_id`、链接依据、未解决链接。
  - `sp_legal.py`：状态观察规范化、冲突/过期/受限观察评估与观察时间线/变更追踪、绿/黄/红展示策略与逐来源 `license_boundary`（`build_license_boundary`/`extract_boundary_raw`，未声明项记 `null` 不推断默认许可），绝不把未核验观察当官方结论。
  - `sp_search.py`：可解释词项/分类号/申请人/引证加权评分与日期过滤。
  - `sp_pdf.py`（1.2 新增）：纯标准库离线 PDF 文本层抽取（经典 xref 表与 xref 流、损坏 startxref 顺序回退、FlateDecode、ToUnicode CMap、`/Differences`、Form XObject），输出页/行文本、页级摘要、`文件名#pN-Ln` 定位；扫描件标 `ocr_required: true`、加密件标 `encrypted: true`，不伪造文本、不破解加密。
  - `sp_pipeline.py`：输入校验与可读诊断、字段别名与记录顶层平铺字段归一、列表型 `title`/`abstract`/`claims_text`/`text`/`ocr_note` 连接、`claim_versions[]`/`family_links[]` 别名归一、`numbers[]` 字典回退、扁平法律状态观察归一、许可门控（含红级查询门控）与逐来源 `license_boundary` 传播/缺失告警（`SP-LICENSE-BOUNDARY-MISSING`）、访问/接口异常分类与阻断（`classify_access_error`、`detect_query_access_error`、`_source_access_error`，代码 `U-AUTH-REQUIRED`/`U-RATE-LIMITED`/`U-SOURCE-UNAVAILABLE`/`U-QUERY-NOT-EXECUTED`）、`case_brief` 五问答复（含来源 `license_boundary`）、确定性 `review_queue`（含 `R-ACCESS-BLOCKED`/`R-LICENSE-BOUNDARY-MISSING`）、`field_mapping`（含 `PDF-TEXT`/`ACCESS-ERROR`/`LICENSE-BOUNDARY`）、`reproduce`、`output_contract` 保留映射、稳定的 `(-score, record_id)` 排序与 `brief.md` 紧凑摘要生成（`build_brief_text`，含五问答复摘要与来源边界展示）。
  - `sp_verify.py`：C1–C10 自查（C5 校验绿/黄/红展示上限及截断标记，列表型原文按空格连接核对；C2 定位白名单兼容 `source_locator`/`locator`/`location`/`source_ref` 别名）、确定性重建、`core_sha256` 封印、结果摘要 `RESULT-DIGEST` 与篡改检测。
  - `sp_compare.py`：朴素基线对照（字面号码相等、字面关键词 OR、全并一族、无许可门控、直接复述法律观察）。
  - `patents.py`：CLI 入口（`inspect`/`auto`/`run`/`verify`/`brief`/`pdf`/`normalize`/`compare`/`demo`），支持别名输入与字符串/混合查询；`inspect` 给出被引用本地材料的存在性与 PDF 文本层摘要（`file_reference_details`）；`auto` 自动抽取记录引用的 PDF/文本附件（材料键兼容 `facsimile`/`original_pdf` 等，OCR 标记兼容 `merged cell`/`合并单元格`），透传访问异常字段、许可边界字段与 `meta` 等容器中的 `stale_days`/`min_score`/`synthetic`，未声明边界写 `_todo`，查询支持 `number_value`/`value` 别名；`pdf` 独立抽取 PDF 文本层；`run` 与 `demo` 同时写出 `brief.md`（`brief` 子命令可由任意 `result.json` 重建），内部异常时写出降级 `result.json`（`status: partial`），错误信息可读。
- `assets/sample_case.json`：自造合成样例（6 件虚构专利、3 篇虚构论文、9 个查询、3 个不同许可级别来源，均附自造 `license_boundary` 声明）。
- `assets/query_templates.json`：机器可读的 8 个检索式模板、查询/信息源/记录字段别名、许可词表、17 个复核码（含 `R-ACCESS-BLOCKED`/`R-LICENSE-BOUNDARY-MISSING`）、许可边界元数据、访问异常分类与 PDF 抽取/绿级展示上限说明、11 项自查清单（标明“自造样例，不代表官方评分”）。
- `SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`（MIT）、`agents/openai.yaml`。

核心设计一句话：把“输入归一（别名/扁平字段）→ 号码规范化 → 可观察同族 → 法律状态观察评估与变更追踪 → 可解释主题评分与日期过滤 → 绿/黄/红许可门控、截断标记与逐来源许可边界记录 → 访问异常归类阻断 → PDF 文本层抽取与附件落位 → 契约保留与结构化答复 → 确定性重建自查”串成一条离线流水线，结果日期全部取自输入、不使用系统时钟，并用 `verify` 的 C1–C10 + `RESULT-DIGEST` 与 `core_sha256` 封印让编造、越权、遗漏截断标记与篡改可被发现。

关键取舍：

- **号码只做保守规范化**：缺少国家前缀或数字不足 4 位时不给规范号码（`canonical: null`），仅在数字足够时给出 `??:数字` 的 `base_key` 或提示 `needs_review`，避免把不完整输入伪造成“有效号码”。
- **同族只认观察链接**：`scope: observed_links_only`、`exhaustive: false`、`claim_scope_equal: unknown` 贯穿顶层、族条目与每条命中；链接目标不在语料时列入 `unresolved_links` 并标注，不补造成员。
- **法律状态分级诚实**：只有同时满足 `source_type == official_register`、`is_official_register == true` 且观察未过期（相对 `as_of` 不超过 `stale_days`）才记为官方登记观察；否则 `current_official_status: "unknown"`、`official_register_checked: false` 并给 `U-LEGAL-UNVERIFIED`。冲突并列保留并 `needs_human_review: true`；红级来源的法律观察只计数、不展示、不作为依据。
- **许可门控落实到展示长度与截断标记**：green 标题 ≤400、摘要 ≤600、权利要求摘录 ≤1200、权项版本摘录 ≤1000，超长截断并标 `truncated`（title/abstract/claims_excerpt）与 `claim_versions[].text_truncated`；yellow 标题 ≤200、摘要/权利要求/权项版本/法律观察短引 ≤160，附 `truncated`、`fields_withheld` 与 `U-LICENSE-YELLOW`；red 不进入命中/候选，只在 `restricted_items` 登记且不携带文本字段；未登记来源按 yellow 降级为隐式来源并降整体状态为 `partial`。`verify` C5 独立校验上限与截断标记，缺失即失败。每个来源还输出 `license_boundary` 记录 `field_scope_declared`/`display_scope_effective`/`retention`/`confidentiality`/`attribution`/`redistribution`/`declared_missing`/`status`；未声明的留存期限或企业保密要求保持 `null` 并进入 `SP-LICENSE-BOUNDARY-MISSING`/`R-LICENSE-BOUNDARY-MISSING`，不推断默认许可；`permitted_fields: []` 视为明确声明禁止展示。
- **访问与接口失败诚实归类**：来源或查询出现需授权/登录、限流/配额、接口不可用、超时、未执行或执行报错时，归类为 `auth_required`/`rate_limited`/`source_unavailable`/`not_executed`/`execution_error`，查询 `status: "error"`、`hits: []`、`access_error{category,code,label,http_status,matched,field,source_id,message}`，不补造记录、不绕过权限，也不把 0 命中当无命中；受限来源写入 `sources[].access_error`、`summary.sources_blocked`、`run_status.not_completed` 与 `R-ACCESS-BLOCKED`；HTTP 状态码优先于文字消息。
- **PDF 文本层离线读取但不越权伪造**：`sp_pdf.py` 纯标准库解析文本层并给出 `文件名#pN-Ln` 页/行定位；`pdf` 子命令与 `auto` 附件抽取共用；扫描件标 `ocr_required: true`、加密件标 `encrypted: true`、错误返回 `SP-PDF-HEADER/READ/EMPTY/PARSE`，缺失/异常写入 `_todo`，绝不输出伪文本或破解加密。
- **输出契约不缩水**：保留全部规范字段，另按 `output_contract` 键名做别名映射并回填规范值；未知键或嵌套未知键置 `null`，并在 `contract_mapping.unmapped` 列出路径，不复制示例值。
- **自查可证伪**：`verify` 不只检查字段，还按输入 bundle 重建结果比较规范 JSON 摘要（C10），并用 `verification.core_sha256` 检出事后篡改；独立 `verify` 追加 `RESULT-DIGEST`，共 11 项检查。
- **结构化答复与复核清单**：`case_brief.five_questions` 直接回答“保护什么、同族关系、当前法律状态、同主题分布、可展示与引用权利（含逐来源 `license_boundary`）”；`review_queue` 按优先级/范围/代码确定性排序，给出 `locator` 与 `suggested_action`；`field_mapping` 记录输入→bundle→结果字段口径（含 `LICENSE-BOUNDARY` 规则行），`reproduce` 记录 `bundle_sha256` 与复跑命令。
- **法律状态追踪不等于官方历史**：`legal_status[].tracking` 只展示语料观察值按日期的 `timeline`、`status_changes`、`change_detected` 与 `latest_observed_status`；红级来源的观察只计数不进入时间线。
- **大结果可快速阅读**：`run`/`demo` 额外写出 `brief.md`（demo 实测 12,959 字节 / 128 行，仅为 `result.json` 578,269 字节的约 2.2%），`brief` 子命令可由任意 `result.json` 重建；摘要汇总一句话结论、`## 五问答复（case_brief.five_questions 摘要）`、未完成项、查询与前三命中（含 `access_error` 标注）、同族、法律状态、人工复核队列、不确定性代码计数、来源许可（含展示上限、`retention` 与 `confidentiality`）与复现信息，不改变 `core_sha256`，字段证据仍以 `result.json` 为准。
- **异常降级与别名鲁棒**：`auto` 支持扁平号码键、字典或字符串来源、字符串/混合查询、号码查询 `number_value`/`value` 别名，保留输入的 `synthetic` 标记并从 `meta` 等容器读取 `stale_days`/`min_score`/`synthetic`，透传访问异常字段与许可边界字段；直接整理 bundle 时，记录顶层平铺字段（`title`/`abstract`/`claims_text`/`text`/`keywords`/`applicants`/`inventors`/`ipc_cpc`/`citations`/`authors`/`venue`/`language`/日期/`year`/`ocr_note`）在 `fields` 缺键时自动并入，列表型 `title`/`abstract`/`claims_text`/`text`/`ocr_note` 按空格连接为标量，`claim_versions[]`/`family_links[]` 支持别名，`numbers[]` 字典缺 `value`/`number` 时按字段名取号码；`numbers: []` 视为未提供，`locators` 可为字符串（`verify` 同样接受）；`run` 内部异常时仍写出 `status: partial` 的诚实 `result.json` 并记录 `SP-RUNTIME-ERROR`；未知契约键继续置空并列 `unmapped`。

**创新证据（与常见做法的差异，均为可复现的机制差异）**：

| 维度 | 通用搜索/通用 LLM Agent | 商业专利数据库 | 本 Skill |
| --- | --- | --- | --- |
| 输出可核验性 | 给链接/摘要，结论难逐条复算 | 数据强但通常在线、受订阅许可限制 | 每条命中带来源/定位/匹配依据/规则；`verify` 11 项自查 + `core_sha256` 确定性重建，篡改与越权可检出 |
| 同族与法律状态口径 | 易把相似主题并族、把观察写成现行结论 | 提供同族/法律状态但口径封装在平台内 | 强制 `observed_links_only`/`exhaustive:false`/`claim_scope_equal:unknown`；未核验官方登记一律 `current_official_status:"unknown"`，冲突并列保留 |
| 许可门控 | 常不区分来源许可，可能整段复述 | 按订阅授权但无统一绿/黄/红展示上限 | 绿/黄/红分级 + 展示上限（绿 400/600/1200/1000、黄 200/160）+ 截断标记；逐来源 `license_boundary` 记录字段范围/留存期限/企业保密要求，未声明项标 `null` 并复核，`verify` C5 独立强制 |
| 离线可运行与材料读取 | 依赖联网、外部 PDF/OCR 工具或人工粘贴 | 依赖在线账号，离线不可复现 | 纯 Python 标准库（含自研 `sp_pdf.py` 文本层抽取），零第三方依赖、零联网、确定性输出 |
| 失败与缺失诚实性 | 易把检索失败/空结果写成“无命中”或猜测补全 | 受接口限制，失败原因不一定进入结果 | 访问/接口异常分类入 `access_error` 与 `R-ACCESS-BLOCKED`，`status:"error"` 不计 `no_match`、不补造；PDF 扫描/加密/缺失均显式标记 |
| 可复用资产 | 一次性回答，规则不透明 | 报告模板但流程黑盒 | 机器可读 `query_templates.json`（模板/别名/复核码/上限/PDF 说明）、`references/*.md` 规则与清单、`sp_compare.py` 朴素基线对照 |

在自造样例上的实测增益（见“好效果”）：命中与同族 F1 1.0000 对朴素基线 0.8000/0.4615；证据定位覆盖 1.0000 对 0.0000；许可违规 0 对 3；法律状态越权断言 0 对 13；不确定性标记召回 1.0000 对 0.0000；`brief.md` 用 2.2% 体积提供先读后查摘要；44 个离线自测可一键复跑（`python -B -X utf8 -m unittest tests.test_search_patents_skill -q`）。

## 好效果

以下数字全部来自实际自测（自造样例，不代表官方评分）：

**1) demo 端到端自测**（自造样例 `synthetic-patent-search-001`，`as_of: 2099-12-01`）：

- 输入规模：9 条记录（6 专利 + 3 文献）、9 个查询（7 matched / 1 no_match / 1 restricted_only）、3 个来源（green/yellow/red 各 1）。
- 输出规模：`result.json` 578,269 字节、29 个顶层字段；`brief.md` 12,959 字节 / 128 行；命中 26 条、独立候选 8 条、可观察族 4 个（1 个多成员族）、受限条目 1 条、法律状态冲突 1 项、人工复核队列 `review_queue` 15 项、不确定性记录 64 条、`queries_error=0`、`sources_blocked=0`、问题 0 项；3 个来源的 `license_boundary` 均为 `complete`（`declared_missing: []`）。
- 自查：运行内嵌 `verification` 10/10 通过、`reverify_ok: true`；对 `auto` 生成的样例 bundle 执行 `run` 后再用独立 `verify` 复核 11/11 通过（追加 `RESULT-DIGEST`）；demo 的 `core_sha256 = 00e91d044ac9b5e991df1cd743a8c33c81a9e6888594dd18e0d13d6fd7c08be6`（完整值在 `verify.json`）。

**1b) 样例 `inspect` / `auto` 预览**：

- `inspect assets/sample_case.json` 输出 `contract_alias_preview`、`records_preview`、`file_reference_details`、`sample_query_keys` 与 `sample_record_keys` 等只读预览，不写入案件文件。
- `auto assets/sample_case.json <bundle>` 抽取 9 条记录、9 个查询、3 个来源，并列出 `todo_count = 11` 项待人工核对项（其中 4 项为样例中引用的本地材料 `P4-ocr.txt`/`L1.md`/`L2.md`/`L3.md` 不存在，`auto` 如实提示未抽取文本而非补造）。
- 对 `auto` 生成的样例 bundle 执行 `run`（输出 `result.json` 578,269 字节、`status: ok`）后再独立 `verify`：11/11 通过，`core_sha256 = b8d8e421226cc77ad8c9981aa9ee28945b0c0b87118d7931e18fc62ce6337c13`。

**1c) 1.2 新增能力的离线实测（自造夹具）**：

- PDF 文本层抽取：2 页含 FlateDecode 文本层 PDF 抽取 2 页、`total_chars` 与逐行文本正确，`format_text` 输出 `[p1 L1] ...`，`locate("doc.pdf", 2, 14) == "doc.pdf#p2-L14"`；`page_limit=1` 时 `pages_extracted=1` 且 `page_limit_applied=true`；`--page 2` 只取第 2 页；xref 流 PDF 与损坏 startxref PDF 仍可恢复文本；ToUnicode CMap 输出 `abcXYZ`、`/Differences` 输出 `AB’•`、Form XObject 嵌套行按序输出；扫描件 `text_layer=false`、`ocr_required=true`、`likely_scanned=true`、`image_xobjects=1`、无伪文本；加密 PDF `encrypted=true`、`note` 含 `encrypted`；非 PDF/空文件/缺失文件分别返回 `SP-PDF-HEADER`/`SP-PDF-EMPTY`/`SP-PDF-READ`。
- 访问/接口异常：含 1 个受限来源与 5 个异常查询（429、403、受限来源引用、`executed: false`、`HTTP 503`）的 bundle 运行后 `verify` 10/10、独立 `verify` 11/11；异常查询全部 `status: "error"`、`hits: []`、`access_error` 分类与代码正确（`U-RATE-LIMITED`/`U-AUTH-REQUIRED`/`U-QUERY-NOT-EXECUTED`/`U-SOURCE-UNAVAILABLE`），正常查询仍命中；`summary.queries_error=5`、`summary.sources_blocked=1`；`review_queue` 产生 6 条 `R-ACCESS-BLOCKED`（5 查询 + 1 来源）；`case_brief.completeness` 列出 `error_queries`/`blocked_sources`，`brief.md` 标注 `[access_error=rate_limited, http_status=429]` 与 `访问受限来源: s_block(auth_required)`。
- 绿级展示上限与截断：450 字符标题截为 400、650 字符摘要截为 600、1300 字符权利要求截为 1200、1100 字符权项版本截为 1000 且带 `truncated`/`text_truncated`，短字段不误标；删去截断标记会被 `verify` C5 检出失败。
- `auto` PDF 附件抽取：本地 `doc.pdf` 附件自动写入 `fields.text`（含 `[p1 L1] Hello Patent World` 与 `[p2 L1] Second page claim text`）、`source_locator=doc.pdf#p1-L1`、`locators` 与 `material_extraction`，`run` 后主题/号码查询命中该记录且 `verify` 11/11；扫描件与缺失附件不产生 `fields.text`，并在 `_todo` 提示无文本层/未找到。
- 许可边界与鲁棒对齐：4 来源夹具（完整 green / 缺保密 yellow / 全缺 green / 明确空 `permitted_fields` red）运行后 `verify` 10/10、独立 `verify` 11/11；完整来源 `status=complete`，缺失项在 `declared_missing` 列出并产生 `SP-LICENSE-BOUNDARY-MISSING` 与 `R-LICENSE-BOUNDARY-MISSING`（不重复 `R-DATA-*`），红级空数组不判缺失且 `display_allowed=false`；`case_brief`、`brief.md`、`field_mapping` 同步含边界信息；列表型标题/摘要/权利要求与 `claim_versions`/`family_links` 别名归一后 `verify` 11/11；`auto` 透传嵌套边界与 `meta` 选项（`stale_days=90`/`min_score=2.0`/`synthetic=true`）、接受号码查询 `value` 别名，并对缺失边界来源写 `_todo` 与 `R-LICENSE-BOUNDARY-MISSING`。

**2) 与朴素基线对照**（同一自造样例与标注；朴素基线仅做字面号码相等、字面关键词 OR 子串匹配、同查询专利全并一族、无许可门控、直接复述首个法律状态观察；自造样例，不代表官方评分）：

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

**3) 自动测试**：`repo/tests/test_search_patents_skill.py` 共 44 个 unittest 用例，实际运行全部通过（`Ran 44 tests ... OK`），覆盖：

- 元数据与打包卫生（frontmatter、章节、`SUBMISSION.md` 三个小节、GitHub 地址、MIT 许可、UTF-8 无 BOM、文件数与体积上限、无缓存/二进制）；
- 号码规范化（US/EP/WO/CN/JP/KR/DE、申请号/优先权号/PCT、空/无数字/过短/无国家前缀/未知国家前缀，及 `is_valid_canonical`）；
- 样例查询（号码直配、同族扩展、种类码不一致降分与 `U-KIND-NOT-MATCHED`、数字相同他国近似项 `near_misses`、`family_id_observed`、非法号码与空主题查询的 `invalid` 状态与诊断）；
- 可观察同族（共享优先权/共享号码/显式 continuation、同标题同申请人但不并族、缺失链接目标进入 `unresolved_links` 且不补造）；
- 法律状态（官方登记新鲜观察、过期降级、来源类型不符、官方观察与其他观察冲突、无观察、仅红级受限观察）；
- 许可门控（green 标题 400/摘要 600/权利要求 1200/权项版本 1000 截断与标记、yellow 标题 200/摘要与权利要求 160、red 文本不泄漏、未登记来源隐式 yellow 降级与 `partial`）；
- 主题评分与日期过滤（标题/分类号精确与子组前缀、低于阈值进入 `screened_out`、申请人 exact/token_subset、引证种子、日期范围外与缺失日期标记）；
- 输入校验与可读诊断（文件不存在、坏 JSON 行列号、非对象顶层、非 UTF-8、缺 `records`/空记录/坏 `queries`、告警与问题区分、缺失 `case_id` 占位）；
- 契约保留（别名映射、未知顶层键与嵌套未知键置空并列入 `unmapped`）；
- `verify` 篡改检测与 C1–C10 单项破坏检出（改状态、黄级超长、红级泄漏、非法 base_key、族过度声明、排名错乱、去掉 OCR 标记、错误 `case_id`、删除契约键、幽灵候选）；
- 朴素基线对照指标与 Markdown/JSON 报告、CLI 端到端（`demo`/`run`/`verify`/`inspect`/`auto`/`normalize`/`--help`/未知命令/缺文件）、双次运行字节级确定性与无 `__pycache__` 卫生检查；
- 1.1 版行为：号码标签前缀剥离与 `U.S.` 归一、扩展日期格式与状态关键词、法律状态 `tracking` 时间线/变更/冲突（含黄级截断与红级非泄漏）、扁平法律状态别名观察与告警、字典/字符串来源及扁平号码别名归一、`case_brief`/`review_queue`/`field_mapping`/`reproduce` 的字段与确定性、红级号码/同族查询门控、`inspect` 别名预览、`auto` 字符串与混合查询、`run` 内部异常降级（`status: partial`、`RUN-FAILED`、退出码 1）、`checklists.md` 与 `query_templates.json` 资产一致性、独立 `verify` 11 项检查与摘要校验；记录顶层平铺字段并入、`numbers: []` 回退平铺号码抽取、字符串 `locators` 通过 C2、红级平铺法律观察计数、`auto` 保留 `synthetic`、`brief.md`/`brief` 子命令输出与双次运行确定性；
- 1.2 版行为：PDF 文本层/页行定位/`page_limit`/`page_number`/xref 流/损坏 startxref/无压缩、ToUnicode CMap/`/Differences`/Form XObject、扫描件 `ocr_required`/加密识别/`SP-PDF-*` 错误码、`pdf` 子命令（摘要 JSON、文本输出、`--page`、缺文件退出码 1、非法页码退出码 2、扫描件 OCR 标记）；`inspect` 的 `file_reference_details` 与 `auto` 的 PDF 附件抽取/扫描件/缺失文件处理、`auto` 透传访问异常字段；访问异常分类单元（HTTP/数字/中英文关键字/布尔标志/成功词返回空）与流水线（5 类异常查询、受限来源、`R-ACCESS-BLOCKED`、`completeness`/`summary`/`brief`/`uncertainties`/`limitations`/`not_completed`、`verify` 11/11）；绿级上限与权项版本截断标记及 C5 篡改检出；五问答复摘要小节与确定性；`SKILL.md`/`references`/`SUBMISSION.md`/`query_templates.json` 文档与资产同步检查；
- 1.2 精修行为：号码前置标签（`Publication No.:`/`Patent No.:`/`Application No.`/`专利号：` 等）剥离与 `Appl. No.:` 无国家码诊断；逐来源 `license_boundary` 完整性/缺失告警/红级空字段、`auto` 边界透传与缺失提示；列表型正文字段连接、`claim_versions[]`/`family_links[]` 别名、`numbers[]` 字典回退、`meta` 嵌套选项与号码查询 `value` 别名的端到端验证。

**4) 运行方式（Skill 安装后）**：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/patents.py" inspect /input/case.json
python3 -B "$S/scripts/patents.py" pdf /app/work/doc.pdf /app/work/doc.txt --page 2   # 可选：离线读取 PDF 文本层
python3 -B "$S/scripts/patents.py" auto /input/case.json /app/work/bundle.json   # 核对 _todo 后使用
python3 -B "$S/scripts/patents.py" run /app/work/bundle.json /app/output
python3 -B "$S/scripts/patents.py" verify /app/output/result.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" brief /app/output/result.json /app/output/brief.md
python3 -B "$S/scripts/patents.py" demo /tmp/sp-demo
python3 -B "$S/scripts/patents.py" compare "$S/assets/sample_case.json" /tmp/sp-compare
```

**已知限制与未决点**：

- 仅处理输入 bundle 中登记的有限语料，不联网、不抓取真实专利数据库，也不判断侵权、有效性或自由实施；未收录不等于不存在。
- 官方登记核验取决于输入是否提供 `official_register` 观察与 `as_of`/`stale_days`；缺失或过期时一律标 `unknown`，不尝试外推。
- 法律状态冲突不自动裁决，交人工复核；同族不保证完整简单族/扩展族，也不判断权利要求范围是否等同。
- 主题检索是可解释的词项/分类号/申请人/引证加权评分，不做语义向量检索；同义词与跨语言召回依赖查询关键词与分类号。
- `run` 的 `partial` 降级结果只保证契约字段与错误记录诚实可读，不代表检索完成；修复输入后必须重跑。
- OCR 边界文本只标注并提醒回看原件，不保证逐字准确；样例为自造合成数据，指标只用于自测对照，不代表官方评分，也不能直接外推到真实案件。
- PDF 抽取仅读取可解析文本层，不做 OCR、不解密、不解析复杂版面/表格；扫描件与加密件只标记 `ocr_required`/`encrypted` 并提示人工或环境工具处理，不伪造文本。
- 访问/接口异常仅按输入字段与消息归类记录并阻断该查询/来源的检索，不自动重试、不绕过登录/限流/付费墙；需在外部解决访问后更新 bundle 重跑，未取得结果不代表语料中不存在相关记录。
- 绿/黄/红展示上限会截断超长字段，`result.json` 只保留上限内文本与截断标记；完整原文需回看授权来源或原始材料。
- 许可边界字段（`license_boundary`）仅记录输入声明并按 `license_level` 校验展示上限；未声明的留存期限或企业保密要求保持 `null` 并提示复核，不推断真实合同条款，实际合规仍须以授权协议为准。
