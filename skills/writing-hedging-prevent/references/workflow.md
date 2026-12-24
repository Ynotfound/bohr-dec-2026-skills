# 工作流与输入形态说明

## 1. 材料读取与字段发现（`hp_io.load_case`）

- 主输入是题面给出的 case JSON（CLI 位置参数 `CASE`；也可传目录，脚本按 `case.json` -> `input.json` -> 唯一的 `cases/*/input.json`、`environment/cases/*/input.json` -> 深度限定的唯一 JSON 定位，同一目录下有多个案例时报错并列出候选）。case 中指向同目录或 `materials/` 的字符串文件引用（如 `records.md`、`outline.json`）会被读入并替换为对应内容。`--input-dir` 可选，缺省时依次扫描案例目录及其上两级的 `materials/` 子目录（如 `/input/cases/C0X/materials`、`/input/materials`）；目录下的 `.md/.txt/.csv/.tsv/.json` 会作为补充材料进入 `materials_text`（用于数字溯源与语言判断），但会跳过 `task.md`、`case.json`、`input.json`、`output-requirements.md` 以及文件名含 require/instruction/task 的文件；`common/output-requirements.md`（或同级 `output-requirements.md`、`environment/common/output-requirements.md`，向上查找至 4 层）会并入 `requirements_text`。
- `outline` 可为字典（含 items/points/entries/outline/claims/sections 等列表；`sections` 下的 `items`/`points`/`entries` 会展开为条目并保留 `section`）、列表（元素可为字符串或对象）或字符串（按行拆分）；每条提取 `id`（缺失时按 O01、O02... 编号）、`text` 与元数据。
- `research_records` 可为对象、列表或纯文本；`records_text` 由所有字符串值扁平化拼接，`records_raw` 保留对象形态供设计/局限识别。
- `style_requirements` 可为对象或字符串（`style`/`requirements`/`scope`/`constraints`/`brief`/`description`/`notes`/`说明` 等键同样识别；也支持指向同目录文件），扁平化后得到 `requirements_text`，用于提取字数范围、语言、标题与附表要求。
- `output_contract` 支持三种形态（`parse_contract_spec`）：
  1) 列表：`[{"name": "discussion", "type": "string", "required": true}, ...]`；
  2) 字典：`{"discussion": {"type": "string", ...}, ...}`；
  3) JSON Schema 风格：`{"properties": {...}, "required": [...]}`。
  自动跳过 `description`、`required`、`type`、`properties` 等保留键；字段规格统一为 `name/type/required/description`。字符串形态的契约只有整体是一个标识符（如 `discussion`）时才视为单个字段，整句说明文字不再生成伪字段。
  4) 公共说明推断：case 未声明 `output_contract` 而 `output-requirements.md` 含字段表（`| 字段 | 类型 | ...`）、字段清单（`- case_id: ...`）或 JSON 示例/JSON Schema 代码块时，`contract_from_text` 提取顶层字段（最多 12 个，过滤 `field/type/description/json` 等非字段词）并对 `object` 行记录子字段（如 `result` 内的 `discussion`、`word_count`）；`loaded['contract_source']` 记录来源（`case`/`requirements_doc`/`none`），`loaded['status_vocab']` 记录是否检测到中文状态词表（成功/部分完成/无法判断/失败）。字段表或清单中的点号字段（如 `result.discussion`）仅在父字段为 `object` 时归并到父对象子字段；`discussion.md`、`result.json`、`notes.txt` 等文件名 token 的扩展名（md/txt/jsonl/py/yaml/csv 等）在过滤表内，不会被当作点号字段。
- `case_id` 按顶层 `case_id` -> `id` -> `case.id` -> 嵌套字典广度搜索的顺序兜底，找不到则为空串并在 uncertainty 中说明。

## 2. 字数、语言与需求解析

- 字数范围（`parse_word_range`）识别“250–400 字”“250 到 400 字”“250 汉字”“字数：300-500”“不少于 300 字”“300 字以上”“不超过 500 字”“500 字以下”“约 400 字”“300 字左右”“between 300 and 500 words”“at least 800 words”“no more than 1000 words”等写法（数量词后可带“个”），返回 `{lo, hi, kind, raw}`；同时出现上下界（如“不少于 400 字，不超过 600 字”）会合并为 `{lo: 400, hi: 600, kind: 'bounds'}`，不会只取第一条；优先级为区间 > 上下界 > 约数 > 精确值。没有要求时 lo/hi 为空（不作硬性范围）。
- 字数单位（`count_units`）：中日韩字符逐字计数，连续的拉丁字母/数字串（含 `7.1`、`95%` 等）计为一个单位，标点与空白不计。
- 语言（`detect_language`）：需求文本显式声明优先，否则按正文 CJK 字符占比判定 zh/en；`LANGUAGE_MISMATCH` 在正文与要求语言明显不符时给出。
- 需求文本中的“不使用小标题/不要使用小标题/不设小标题/禁止任何小标题/无小标题/no headings”等写法（`hp_lexicon.NO_HEADINGS_RE`）“不附来源表/自评表/核对表”等约束映射为 `plan.no_headings`、`plan.no_appendix_tables`。

## 3. 推荐流程（CLI：`scripts/hedging.py`）

1. `inspect CASE [--input-dir DIR]`：查看 case 摘要（case_id、提纲条数、字数范围、语言、输出字段）。
2. `ledger CASE --out work/ledger.json`：生成材料台账，含每条提纲状态/角色/主题/数字、记录中的边界句（RLxx）与阴性句（RNxx）、设计判断（`causal_allowed`）与 `licensed_topics`。
3. `plan CASE --ledger work/ledger.json --out work/plan.json`：生成写作计划（角色、必需项、许可主题、标记模式、字数范围）。可按需修订计划（如显式 `contract_values`、`allow_caution_generic`）。
4. 按计划起草带标记草稿（`[O01:F]`、`[C]` 等），保存为 md/txt。
5. `lint CASE --ledger ... --plan ... --draft DRAFT.md [--out work/lint_report.json]`：迭代修正 high/medium；可加 `--plan PLAN.json` 校验计划本身。待核实问句若已写成明确的疑问/未知框架（见 `rules.md` 第 3 节 `open_ok`），不会因“混杂/局限”等词被误报为缺陷。
6. `build CASE --ledger ... --plan ... --draft ... --out out/ [--report-dir work/]`：编译正文、执行 lint、写出 `out/result.json` 与 `out/discussion.md`，并把 `lint_report.json`、`plan_used.json`、`ledger_used.json` 与含两输出文件 sha256 的 `run_summary.json` 写入 report-dir（默认 `work/`）。
7. `verify ...`：在临时目录按同样输入重建并逐字节比较 `result.json` 与 `discussion.md`，输出两者 sha256 前 16 位；不一致退出码 1。
8. 交付与回复：最终回复先逐字放入成品正文（与 `result.json` 的 discussion 一致、无标记），正文内不附来源表、自评表或 lint 计数；正文后另起一段用 2–3 行客观列出运行记录：case_id、status、字数/要求区间、必需条目覆盖（如 4/4）、high/medium/low 计数、verify 是否一致、已写文件与两输出 sha256 前 16 位（见 `work/run_summary.json`）、主要 uncertainty；过程明细留在 `work/`（`lint_report.json`、`plan_used.json`、`ledger_used.json`）供执行器回查。

`demo OUTDIR` 使用 `assets/` 的虚构样例一键跑完 build/verify/evaluate。
`evaluate CASE --naive NAIVE.md --curated CURATED.md [--out work/eval.json]` 对比朴素草稿与成品在 high/medium 计数、防御套话数量、必需条目覆盖、字数等指标上的差异。

## 4. 输出契约映射（`hp_io.build_result`）

- 结果对象字段顺序：`case_id` 在最前，随后依次填入 `output_contract` 中的每个字段（保持契约声明顺序），最后补充 `status`、`uncertainty`、`needs_human_review` 等控制字段（若契约已包含则复用）。
- 字段取值优先级：`plan.contract_values[name]`（显式覆盖）> 自动映射 > 按类型默认值并在 `uncertainty` 中声明未映射。
- 自动映射启发式（字段名小写后匹配）：
  - `case_id`/`caseid` -> 输入 case_id；
  - 含 `discussion`/`正文`/`讨论`/`text`/`body`/`content`/`manuscript`/`draft`/`answer`/`output`/`response`/`full_text` -> 编译后的干净正文；
  - 含 `word_count`/`字数`/`length`/`char_count` -> `count_units` 结果（整数）；
  - 含 `lang` -> 语言代码；含 `title`/`heading` -> 标题；
  - 含 `status`/`state` -> 状态（默认 complete/partial/needs_review；`status_vocab=='zh'` 时输出 成功/部分完成）；
  - 含 `evidence`/`provenance`/`checks` -> 自检摘要列表（lint 计数、字数与区间、条目覆盖、许可/未许可限定数）；字段名恰为 `result` 且无子字段时 -> 编译后的干净正文；
  - 含 `human`/`review` -> `needs_human_review`（布尔）；含 `uncertain`/`open_question`/`limitation`/`risk`/`note` -> 不确定说明字符串或列表。
  - 带子字段的 `object` 字段（如 `result` 的 `discussion`/`word_count`）：逐个子字段按上述规则自动映射后组装为嵌套字典；若子字段全部未映射则记入 `uncertainty`。`plan.contract_values` 可用 `字段.子字段` 覆盖；公共说明字段表中 `result.discussion` 这类点号写法仅在父字段为 `object` 时归并到父对象子字段（字符串父字段忽略子字段），文件名 `discussion.md`/`result.json` 不会生成嵌套字段。
- 未匹配的必填字段：若为字符串填 `null` 并在 `uncertainty` 追加说明；数值/布尔/列表按类型给空值，绝不臆造正文内容。
- `status` 与复核：`finalize_report` 汇总 high/medium/low；high>0 -> `needs_review`；仅有 medium -> `partial`；全 0 -> `complete`。`needs_human_review` 在构建时确定（`hp_build._status_and_flags`）：状态不是 complete、存在 ambiguous 条目或计划显式设 `needs_human_review=True` 时为 true。计划中显式 `status` 可覆盖推导（但 high>0 时强制降级为 `needs_review` 并在 uncertainty 说明）。

## 5. 异常处理与退出码

- 文件/目录不存在、目录下无 case 文件、目录下存在多个 case 文件、JSON 解析失败、JSON 顶层不是对象、计划/台账/参数格式错误等均以 `ValueError`/`OSError` 抛出，CLI 捕获后在 stderr 打印 `error: <原因>` 并以退出码 2 结束；不会写出半成品。若 case 可解析但缺少提纲或研究记录，`inspect` 仍会正常输出诊断，后续构建不崩溃，并应由人工按 `uncertainty`/`needs_human_review` 复核。
- `lint` 在存在 high 问题时退出码 1（仍会输出报告）；`verify` 不一致退出码 1；`demo` 仅在成品 high=0 且 verify 一致时退出码 0。
- 所有输出为 UTF-8 无 BOM；JSON 用 `ensure_ascii=False`、两空格缩进、结尾换行，排序稳定（列表按输入/编号顺序，字典键按写入顺序固定），因此重复运行逐字节一致。

## 6. 已知限制

- 状态、缺陷、套话与因果识别基于中英文正则与词表（`hp_lexicon.py`），不是语义理解；反讽、复杂从句或新式措辞可能漏检或误报，high 项应由人工确认。
- 提纲扫描与条目匹配使用字符二元组/词元重合（不依赖分词库），短句或高度改写时匹配分数会下降，建议按计划显式打标记而非依赖自动推断。
- 仅支持中文与英文材料；不解析 PDF、DOCX、图片或表格附件，这类输入请先转成文本放入输入目录。
- 数字校验只判断正文数字是否在材料中出现过（`FABRICATED_NUMBER`），不做数值一致性或单位换算核对。
- 从 `output-requirements.md` 推断契约字段依赖常见写法（字段表/JSON 示例/字段清单），自然语言长句或非标准排版可能识别不全；`plan.contract_values` 可显式补齐。
- 未在本地接触官方评测用例；`assets/` 中的 case、朴素草稿与成品草稿均为虚构合成示例，不代表官方评分。
