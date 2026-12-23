# 规则参考（writing-hedging-remove）

词表与正则集中在 `scripts/hx_lexicon.py`；文本工具在 `scripts/hx_text.py`；句子判定与改写引擎在 `scripts/hx_analyze.py`；输入解析在 `scripts/hx_case.py`；校验、基线与命令行在 `scripts/hx_cli.py`。下文例句均为自造虚构示例，不代表任何官方样例。

## 1. 填充与空泛铺垫（TRIM_RULES，仅删片段，F01–F15 / C01–C08）

只删除标记片段本身，保留命题、数字、比较与范围，并修正首字母与空格。

- F01：`It is important to note that ...` / `It is worth noting that ...`
- F02：`It should be noted that ...`
- F03–F04：`It could be argued that ...`、`One might argue that ...`
- F05–F06：`to some extent`、`in a certain sense`、`generally speaking`
- F07–F10：`needless to say`、`as is well known`、`it is generally believed that`、`as a matter of fact`
- F11–F15：`somewhat`、`fairly`、`arguably`、`rather`（保留 `rather than`）、`quite`（保留 `quite a`）
- C01–C08（中文）：`值得注意的是`、`需要指出的是`、`需要强调的是`、`应当指出的是`、`众所周知/毋庸置疑/不可否认`、`某种程度上/一定程度上`、`一般来说`、`可以说`

约束：引号内的片段不作为候选；位置重叠的候选去重；受保护句同样允许做此类纯填充删减（仅删片段）。

## 2. 无信息防御性套话（VAGUE_RETREAT，V01–V16）

- V01–V03：`it cannot be ruled out that ...`、`cannot be excluded` 类
- V04–V05：`Other unmeasured factors may also have influenced these results.` 类
- V06–V07：`These results should be interpreted with caution.`、`caution is warranted` 类
- V08–V09：`Further research is needed.`、`future studies are needed to confirm ...` 类
- V10–V11：`remains to be seen`、`it is unclear whether`
- V12–V16（中文）：`尚不能排除`、`可能存在其他未测量的因素`、`仍有待进一步研究`、`结果应谨慎解读`、`可能会对结果产生一定影响`

判定：若句中同时含数字、引用、记录匹配或保护标签（`content_bound`），不整句删除；否则整句删除并记录规则编号与缺位证据 `A#`（absence check）。

## 3. 模糊限定与堆叠（SOFT_HEDGE，S01–S08）

- S01–S03：`may`、`might`、`could`；S04：`likely/probably/possibly/...`；S05：`seems to/appears to`；S06：`suggests that`；S07：`tends to`；S08（中文）：`可能/或许/似乎/倾向于/提示` 等。

单条限定是正常学术表达，标记 `keep_observe` 不删改；同句 ≥2 条视为堆叠：有填充可删则 trim 并标 `review`/不确定性，否则 `review`。相邻句对同一命题各自加限定（词元包含率 ≥0.4 且两句均仅有单条限定）时均标 `repeated_weakening` 并转 `review`，提示人工合并。

## 4. 夸大后撤回与绝对断言（OC1 / OC2 / OC3）

- OC1：同句存在绝对断言且带撤回从句，如 `These findings prove that ...; however, this may not hold in all settings.`
- OC2：同句仅有强绝对断言，如 `... proves ...`、`for all patients`、`completely eliminates`。
- 收窄流程 `resolve_overclaim`：
  1. 若句尾存在 `; however/but/yet/although/...` 且含否定撤回（DENIAL，如 `may not`、`cannot`、`did not`），删除该撤回从句；
  2. 按 `SOFTEN_MAP` 定向收窄：`proves`→`indicates`、`prove`→`indicate`、`proved`→`indicated`、`proven`→`shown`、`conclusively/definitively/without exception` 删除、`universally/invariably` 删除、`completely eliminates`→`reduces`、`in all X`→`in the X analyzed`、`for all X`→`for the X analyzed`、`all X`→`the X analyzed`、`in every X`→`in each X analyzed`；
  3. 若结果仍命中 `SOFTEN_UNSAFE`（仍有绝对化词），或句中有数字/引用/记录匹配（`content_bound`），或文本未变化，则不改写，转为 `review` 并写入 `uncertainties`。
- OC3：紧邻夸大句之后的 `However/Although/... + 否定` 撤回句，且无保护标签、无数字引用记录时，可整句删除（`retraction_tail`）。

## 5. 保护层（优先于删改）

- 保护标签：`negative_result`（NEGATIVE，如 `no significant difference`、`did not ...`）、`limitation_design`（LIMITATION，如 `non-randomized`、`pilot study`、`single center`、`small sample size`）、`recommendation`（RECOMMEND，如 `the authors recommend`、`should be validated`）。
- 记录匹配：`best_record_match` 用内容词元包含率加数字重叠评分（`shared/len(draft_tokens) + 0.15 * number_overlap`，要求共享词元 ≥2 或共享数字 ≥1），阈值 0.45；记录标签由文本线索与字段名提示（`negative`、`limitation`、`recommendation`、`fact`、`note`）决定。
- 命中保护的句子：不做改写或删除，仅在存在填充时删除填充片段（`trim`），否则 `keep_protected`。

## 6. 结构与范围保护

- 标题行（Markdown `#`、编号标题、常见章节名）→ `keep_structural`。
- 锁定章节（如 `Keep the Funding section verbatim.`）→ `keep_locked`；引号锁定（如 `Do not alter the quotations in the Limitations paragraph.`）→ 引号所在句 `keep_locked`。
- 授权范围（如 `Revise only the Discussion section; keep all other sections unchanged.`）→ 仅授权章节可改，其余句子 `keep_out_of_scope`。
