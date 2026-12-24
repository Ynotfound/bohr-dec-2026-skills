# 规则参考（writing-hedging-remove）

词表与正则集中在 `scripts/hx_lexicon.py`；文本工具在 `scripts/hx_text.py`；句子判定与改写引擎在 `scripts/hx_analyze.py`；输入解析在 `scripts/hx_case.py`；校验、基线与命令行在 `scripts/hx_cli.py`。下文例句均为自造虚构示例，不代表任何官方样例。

## 1. 填充与空泛铺垫（TRIM_RULES，仅删片段，F01–F26 / C01–C13 + 从句级 V30）

只删除标记片段本身，保留命题、数字、比较与范围，并修正首字母与空格。

- F01：`It is important to note that ...` / `It is worth noting that ...` / `It is also worth noting, however, that ...`（含 `necessary/useful/essential`、`also`、`to note` 不定式与 `, however,` 插入语）
- F02：`It should be noted that ...` / `It should also be noted, however, that ...`（含 `must/may`、`pointed out`、`kept in mind`、`borne in mind` 与 `, however,` 插入语）
- F03–F04：`It could be argued that ...`、`One might argue that ...`
- F05–F06：`to some extent`、`in a certain sense`、`generally speaking`
- F07–F10：`needless to say`、`as is well known`、`it is generally believed that`、`as a matter of fact`
- F11–F15：`somewhat`、`fairly`、`arguably`、`rather`（保留 `rather than`）、`quite`（保留 `quite a`）
- F16：`to the best of our knowledge`、`to our knowledge`、`as far as we know`（含前置逗号；替换为空格并在句首只留空白时重排首字母大写）
- F17：句首 `Please note that ...` / `Note that ...`
- F18：`we would like/wish to note/mention/emphasize/stress/point out that ...`
- F19：`Readers should bear/keep in mind that ...`
- F20：`It is important/necessary/useful/essential/worth/interesting to remember/recall/bear in mind/keep in mind that ...`
- F21：`It should/must/may (also) be remembered/recalled (however,) that ...`
- F22：`It is/seems (also) worth/interesting (also) to emphasize/stress/highlight/point out that ...` 或 `It is/seems (also) worth/interesting emphasizing/stressing/highlighting/pointing out that ...`（补足 F01 未覆盖的 `to stress/highlight/point out` 与 `stressing/highlighting/pointing out`）
- F23：`It is well/widely/generally known that ...`
- F24：`As mentioned/noted/described/discussed/stated/shown above/earlier/previously/before, ...`（含句中前置逗号 `The data, as shown previously, were ...` → `The data were ...`，替换为空格避免词粘连）
- F25：`may/might/could (also) potentially/possibly/perhaps/conceivably/probably/likely` → 保留 `may/might/could (also)`（冗余双限定收回为单条限定，`rep` 用反向引用 `\1`）
- F26：`potentially/possibly/perhaps/conceivably may/might/could` → `may/might/could`
- C01–C08（中文）：`值得注意的是`、`需要指出的是`、`需要强调的是`、`应当指出的是`、`众所周知/毋庸置疑/不可否认`、`某种程度上/一定程度上`、`一般来说`、`可以说`
- C09–C11（中文）：`不难看出/不难发现/不难注意到`、`客观地说/公允地讲`、`需要/必须/应当/应该（补充）说明的是`
- C12–C13（中文）：`值得（关注/强调/一提）的是`、`需要（关注/一提）的是`、`必须/应当/应该指出/强调的是`
- V30（从句级裁剪，仅当前面有逗号或连词时删除该从句；独立成句仍按 V06/V17 整句删除）：`..., (and/so/therefore/thus) these/the/our results/findings/data/estimates should be interpreted/viewed/considered/read/treated with/in caution`

分句：同一段落内被折行的连续文本先合并再分句（标题行、空行、列表/编号/表格行各自断开），偏移对应原文。约束：引号内的片段不作为候选；位置重叠的候选去重；受保护句同样允许做此类纯填充删减（仅删片段）；裁剪位于句首时清理残留的前导 `,;:`；`rep` 含 `\1` 反向引用时按匹配展开（F25/F26）；F16/F24 以单个空格作为替换以保留前后词边界，句首仅剩空白时自动大写后续首字母。

## 2. 无信息防御性套话（VAGUE_RETREAT，V01–V28 + 从句级 V30）

- V01–V03：`it cannot be ruled out that ...`、`cannot be excluded` 类
- V04–V05：`Other unmeasured factors may also have influenced these results.` 类；V05 覆盖 `may/might/could (also) (have been) influenced/affected/contributed to/confounded/biased ... results/findings/outcomes/estimates/conclusions/interpretation`
- V06–V07：`These results should be interpreted with caution.`、`caution is warranted` 类
- V08–V09：`Further research is needed.`、`future studies are needed to confirm ...` 类
- V10–V11：`remains (to be seen/determined/established/confirmed/clarified)`、`remains unclear/uncertain/unknown`、`it is unclear whether`
- V12–V16（中文）：`尚不能排除`、`可能存在其他未测量的因素`、`仍有待进一步研究`、`结果应谨慎解读`、`(可能|或许)(已经|也|还)?(会)对结果/结论/估计产生(一定)(的)(影响|干扰)`
- V17–V18：`These results should be viewed/considered/read/treated with caution.`、`interpreted/viewed cautiously/conservatively`
- V19–V20：`residual/unmeasured/unknown confounding may ...`、`It is possible/plausible/conceivable that ... influenced/affected/confounded/biased/explained/accounted/driven/due to/caused by/result(ed|ing) from/a (direct) result or consequence of ...`
- V21–V22：`caution should be taken/exercised when interpreting ...`、`the findings are preliminary/exploratory ... should/cannot ...`
- V23–V25（中文）：`尚需（开展）更多/进一步研究/试验/验证`、`仍需进一步明确/探讨/验证/确认/研究`、`可能(已经|会|还|也)受(到)(了)(其他|一些)(未测量/未知/混杂)(因素/变量/混杂/偏倚)(的)(影响|干扰)`
- V26：`may/might/could (have been|be|have) attributable to/due to/explained by/driven by/caused by/the result of/a result of/the consequence of/a consequence of/reflect/result(ed) from/stem(med) from ... confounding/confounders/bias/unmeasured/unreported/unknown/chance`
- V27：`further/future/additional/more/larger research/studies/work/trials/... is/are needed/required/warranted/necessary`（如 `Additional studies with larger samples are required.`）
- V28：`results/findings/data/estimates/association may/might/could (have been|be) subject to/affected by/influenced by/limited by/biased by/confounded by (residual/unmeasured/unknown) confounding/confounders/bias`

判定：若句中同时含数字、引用、记录匹配或保护标签（`content_bound`），不整句删除；否则整句删除并记录规则编号与缺位证据 `A#`（absence check）。注意：`confounding` 单独出现不再视为设计局限（避免与 V19/V20 冲突），只有明确局限句式（如 `confounding is/remains a limitation`、`limited by confounding`、`confounding by indication`）才受保护。

## 3. 模糊限定与堆叠（SOFT_HEDGE，S01–S09）

- S01–S03：`may`、`might`、`could`；S04：`likely/probably/possibly/...`；S05：`seems to/appears to`；S06：`suggests that`；S07：`tends to`；S08（中文）：`可能/或许/似乎/倾向于/提示` 等；S09：`potentially`。

单条限定是正常学术表达，标记 `keep_observe` 不删改；堆叠判定按去除 F25/F26 冗余双限定后的文本计算（因此 `may potentially`→`may` 只做 trim、不留下堆叠）：仍有 ≥2 条时，有填充可删则 trim 并标 `review`/不确定性，否则 `review`。相邻句对同一命题各自加限定（词元包含率 ≥0.4 且两句均仅有单条限定）时均标 `repeated_weakening` 并转 `review`，提示人工合并。

## 4. 夸大后撤回与绝对断言（OC1 / OC2 / OC3）

- OC1：同句存在绝对断言且带撤回从句，如 `These findings prove that ...; however, this may not hold in all settings.`
- OC2：同句仅有绝对断言。绝对断言分层判定（`detect_overclaim`）：`ABSOLUTE_STRONG`（proves/proved/proven/conclusively/definitively/without exception/in all cases/universally/invariably/always/never）直接触发（`completely/entirely/totally/fully` 等副词不再单独触发，`Data were fully anonymized...` 保持原样）；`ABSOLUTE_SCOPE`（`in/for/across/to/within/throughout all X`、`... every X`）与 `ABSOLUTE_SUBJECT`（`all X`/`every X`）只在同句出现主张谓词 `CLAIM_PRED`（effective/efficacious/beneficial/works/improves/reduces/prevents/eliminates/cures/protects/applicable/applies/apply/generalizable/holds/true/valid/reliable/recommended/warranted/justified/supported/equivalent/noninferior/outperforms/demonstrates/confirms/establishes/safe/feasible/preferred/indicated 等）或同句含撤回时才视为强主张；纯事实句（如 `Weight was measured in all participants at baseline.`、`Serum samples were collected from every participant on day one.`）保持原样；弱范围短语后紧跟 `FACTUAL_PROCEDURE`（`was/were measured/collected/enrolled/randomized/...`）或 `FACTUAL_ACTIVE`（` completed/received/underwent/...`）时按事实句处理（如 `All participants completed the 12-week follow-up and reported improved mobility.`、`In all patients, weight was measured and blood was drawn.` 不改写），真正的弱范围主张（如 `All patients improved over time.`、`Treatment was effective for all patients.`）仍按 OC2 收窄。收窄覆盖名词：cases/patients/participants/samples/subjects/settings/conditions/populations/contexts/groups/clinics/hospitals/centers/centres/sites。
- 收窄流程 `resolve_overclaim`：
  1. 若句尾存在 `; however/but/yet/although/...` 且同时含否定撤回（DENIAL，如 `may not`、`cannot`、`did not`、`has not`）与撤回语义提示 `RETRACT_CLAUSE_HINT`（hold/apply/generalize/true/always/every/all/prove/suggest/mean/confirm/replicate/verify/validate/reproduce 等），删除该撤回从句（如 `... works for every clinic; however, this has not been confirmed in randomized trials.` → `... works for each clinic analyzed.`）；若句首为 `Although/Though/While/Whereas ...,` 且该从句同时含 DENIAL 与 `RETRACT_CLAUSE_HINT`，删除句首撤回从句并将剩余句首大写；
  2. 按 `SOFTEN_MAP` 定向收窄：`proves`→`indicates`、`prove`→`indicate`、`proved`→`indicated`、`proven`→`shown`、`conclusively/definitively/without exception` 删除、`universally/invariably` 删除、`completely eliminates`→`reduces`、`in all X`→`in the X analyzed`、`for all X`→`for the X analyzed`、`all X`→`the X analyzed`、`in every X`→`in each X analyzed`、`for every X`→`for each X analyzed`（X 见上列名词）；
  3. 若结果仍命中 `SOFTEN_UNSAFE`（仍有绝对化词），或收窄后丢失了原句数字/引用（`facts_kept` 不成立），或整句匹配研究事实记录（`record_fact`），或文本未变化，则不改写，转为 `review` 并写入 `uncertainties`；含数字/引用但全部保留的句子允许改写（如 `... reduces fatigue by 12.4% in all patients; however, this may not hold in all settings.` → `... reduces fatigue by 12.4% in the patients analyzed.`）。
- OC3：紧邻夸大句之后（锚点链：可跨段落、可在已删除的撤回尾句后连续删除多句）、或以 `However/Although/...` 开头且仅含否定撤回（无独立事实承载）的句子，如 `However, these findings may not apply to every clinical setting.`，在无保护标签、无数字/引用/记录匹配时整句删除（`retraction_tail`）；若句中有数字/引用/记录匹配则保留并转 `review`。
- `action=review` 的句子文本保持原样，同时列入 `result.kept[]`（`action: keep_review`，`reason` 说明待人工复核），保证 changes ∪ kept 恰好划分全部非标题句；`evidence` 记录对应 `RULE-*`。
- 受保护句（局限/阴性/建议）中若含强绝对断言或撤回结构，不改写，仅在 `uncertainties` 中提示人工核对证据强度。

## 5. 保护层（优先于删改）

- 保护标签：
  - `negative_result`：NEGATIVE，如 `no significant difference`、`not (statistically) significant`、`no meaningful difference`、`absence of effect/difference`、`comparable between groups`、`similar between/across groups`、`was similar in both groups`、`did not ...`、`无统计学差异/未见明显差异/差异无统计学意义` 等；另含 `not significantly different/changed/improved/reduced/increased/associated/higher/lower`、`was/were not significantly`、`no (clear/apparent/meaningful/marked/detectable/observable) (statistically significant) difference/effect/change/association/improvement/benefit/reduction/increase/decrease`、`no adverse/serious/treatment-related events/effects`、`did/does/do not reach/show/detect/improve/reduce/differ/change/increase/decrease/affect/alter/yield/demonstrate/confirm`、`无明显差异/变化/改善`、`无显著改善`。
  - `limitation_design`：LIMITATION，如 `non-randomized`、`pilot study`、`single center`（含 `single hospital/clinic/site/institution`、`one center`）、`small sample/cohort`、`underpowered`、`post hoc`、`only N patients`、`no control group`、`short-term follow-up`、`single-arm`、`open-label`、`exploratory study/analysis`、`the study was exploratory`、`hypothesis-generating`、`feasibility study`、`proof-of-concept`、`limited generalizability`、`external validity`、局限句式下的 `confounding`（`confounding is/remains a limitation`、`limited by confounding`、`confounding by indication`）及中文对应表达；另含 `single (academic/...) center/centre/hospital/clinic/site/institution`、`one ... center/...`、`no/without randomization`、`not randomized`、`not blinded`、`no blinding`、`self-selected`、`limited sample/patient population`。
  - `recommendation`：RECOMMEND，如 `the authors recommend`、`we recommend/suggest`、`future studies ... should ...`、`should be validated in larger ...`、`larger trials are warranted/needed`、`future work should ...` 及中文 `建议进一步/建议开展/未来研究应/未来应...` 等。
- 记录匹配：`best_record_match` 用内容词元包含率加数字重叠评分（`shared/len(draft_tokens) + 0.15 * number_overlap`，要求共享词元 ≥2 或共享数字 ≥1），阈值 0.45；记录标签由文本线索与字段名/标题提示（`negative`、`limitation`、`recommendation`、`fact`、`note` 及中文 `阴性/局限/建议/事实/备注`）决定。
- 命中保护的句子：不做改写或删除，仅在存在填充时删除填充片段（`trim`），否则 `keep_protected`；保护证据写入 `evidence`（记录 `R*` 或编辑要求 `E*`）。

## 6. 结构与范围保护

- 标题行（Markdown `#`、编号标题、常见章节名，含 `method`、`appendix`、`statistical analysis`、`figure legends`、`背景/方法学/统计方法/附录` 等变体）→ `keep_structural`；章节匹配使用规范键并兼容别名（如 `Discussion` ↔ `讨论`、`Methods` ↔ `方法/方法学`、`Funding` ↔ `基金`）。
- 锁定章节（如 `Keep the Funding section verbatim.`）→ `keep_locked`；引号锁定（如 `Do not alter the quotations in the Limitations paragraph.`）→ 引号与锁定片段所在句 `keep_locked`；编辑要求中的锁定引文/章节记录为 `E*` 证据（`editorial_requirement`）。
- 授权范围（如 `Revise only the Discussion section; keep all other sections unchanged.`、`Revise the Discussion only.`、`Revise the Discussion section, but leave the Introduction as-is.`、`Do not change anything outside the Discussion section.`、`除讨论部分外，其余章节保持原样。`）→ 仅授权章节可改，其余句子 `keep_out_of_scope`；`outside/except/other than the X` 表示 X 之外不可改（即仅 X 可改），并与 `only X`、`except X` 等语义合并；编辑要求中的范围外说明记录为 `E*` 证据；另支持 `You are allowed to edit the Discussion`（`allowed/permitted to edit`）、`Only the discussion section may be edited`（`may/can/should (only) revise`）、`The Discussion is editable`（`editable`），以及无 `only` 的普通修改动词+点名章节（`Please revise the Discussion ...`、`修改讨论部分`）：当句内无否定（`do not revise`、`without changing`、`不修改`）、无锁定/保留提示且未指向整篇（`Edit the entire manuscript`、`修改论文`、`请修改全文` 等，`GLOBAL_EDIT`）时授权该章节为可改范围。
- 编辑要求解析：支持编号与项目符号（`1.`、`-`、`*`、`•`）、中英文混写与多行条目；每条要求经 `split_editorial_clauses` 切分——句号后接指令词（Keep/Leave/Do not/Revise/Update/Only/All other/... 或中文 保持/保留/不要/其余/仅/只/修改/...）即拆句，中文句号同样处理；`and/while/whilst/but/whereas + 指令动词` 与中文 `并/并且/且/同时 + 指令词` 也拆为独立指令（如 `Keep the Results section as written and only edit the Discussion.`、`Revise the Discussion and keep the Methods and Results unchanged.`、`修改讨论部分，并保持方法部分不变。`）；再按分号切分，最后按逗号切分（同一片段同时含范围与锁定提示，或后续片段以指令词开头，如 `Revise only the Discussion, keep all other sections unchanged.`；逗号切分对成对引号内的逗号免疫）；「其余/其他章节/rest of/remaining/all other/everything else」记入 `lock_rest`，含 LOCK_HINT 时只置 `lock_rest` 而不锁定被点名的章节；若未授权任何章节且 `lock_rest` 为真则整稿锁定并在 notes 说明。范围限定另支持 `Changes are limited to the X` / `Edits are restricted to the X`（`limit(?:ed|s)? to`、`restrict...to`）、中文 `仅对X进行修改`（`仅/只 + 对/在/针对 + 章节 + 进行/做 + 修改/编辑/改动/...`）与 `X以外的内容保持不变`（`OUTSIDE_ZH_TAIL`，捕获 `以外/之外` 前的章节名并记为授权章节）。锁定/保留片段若不含引号，则取冒号后的尾串 `colon_tail`（≥15 字符、单行、逐字出现在稿件中且不含章节名）记为逐字锁定文本；章节别名支持反向匹配（如中文要求 `只修改讨论部分` 命中英文稿件 `discussion` 章节）；每条要求独立判定锁定/引号/保留/范围语义，并绑定到对应章节或引号片段；`load_case` 同时支持 `case.json` 内 `materials` 列表与不带 `draft` 字段的唯一材料兜底；`materials` 列表元素可为文本、对象或指向文件的路径（字符串路径或 `{path, name}` 对象，相对 `case.json` 所在目录读取，按 `name`/文件名线索归类）。锁定提示另含 `word for word`、`exact wording`、`keep/leave/preserve ... exactly`、`preserve ... unchanged/verbatim/intact/as written`、`leave ... alone`；`preserve/keep ... : <原文>` 冒号尾串同样按 `colon_tail` 逐字锁定。
