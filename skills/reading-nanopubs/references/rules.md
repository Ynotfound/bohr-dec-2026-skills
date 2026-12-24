# 抽取规则（rules）

## 1. 处理流程
1. 输入规范化：解析包装与文本键，折叠空白 `collapse_whitespace`，页标记分页，超长段按句切分（`LONG_PARAGRAPH_SPLIT`），外部材料按格式读取（PDF 内置 `nano_pdf.py` 文本层解析 + 旧版流扫描/可选 `pdftotext` 后备）。`files/materials_files/corpus_files/attachments/resources` 支持字符串、对象或 `{名: 内容或路径}` dict；`materials_dir/corpus_dir/input_dir` 递归加载（最多 60 个文件）。若输入未声明文本材料，自动发现 case 所在目录（深度 1）以及 `materials/`、`input/`、`environment/`、`resources/`、`files/`、`data/`、`attachments/`（深度 2，最多 20 个）中的文本/PDF 文件，并解析 `environment/resources.yaml`（或 `resources.yaml`）中声明的文本/PDF 路径（跳过 case.json、task.md、task.txt、readme.md、resources.yaml、resources.yml、skill.md、license、notice.md 与隐藏文件），记 `MATERIALS_AUTO_DISCOVERED`(info) 与 `ingestion.discovered_files`。标准文本键与外部材料都未命中时，跳过任务/契约/问题/答案/元数据类字段，递归读取嵌套对象中的长文本（≥40 字符、最多 40 段、深度 ≤5）作为段落，记 `DEEP_TEXT_FALLBACK`(info) 与 `ingestion.deep_text_fields`。任务文本缺失时 `task` 回退到输入同目录的 `task.md`/`task.txt`（≤4000 字符，`ingestion.task_source`、`TASK_MD_FALLBACK`(info)）；问题从显式问题字段（含嵌套显式键）、任务说明的疑问句行或同目录 `task.md`/`task.txt` 的疑问句行抽取（见 §8）。
2. 分句：`split_sentences` 处理常见缩写（et al.、Fig.、e.g.、i.e.、vs. 等）、小数点与单位（如 3.5 mg/L、25 °C），保留原始字符偏移。
3. 从句拆分（`split_clauses`，最多 128 个边界）：
   - 分号 `;`、`；`；并列 `, and/but/yet`、`and <主语/动词>`；对比 `whereas/while/however/in contrast/by contrast`；让步 `although/though/even though`（`concessive`）；推断 `, suggesting/indicating/confirming/revealing that`（`inference`）；因果 `therefore/thus/hence/leading to/because`（`causal`）；中文逗号引导的 `并且/并/同时/且`（`coord`）、`而/但是/然而/不过`（`contrast`）、`这表明/结果表明/表明/说明/提示/暗示/推测`（`inference`）、`因此/所以/从而/进而/致使`（`causal`）。短于阈值（英文 12 字符、中文 8 字符）或缺少谓语的片段不拆。
   - 拆分后每段都是独立 claim，`split_kind` 记录 root/semicolon/coord/contrast/concessive/inference/causal；证据片段为该从句在段落中的逐字最小片段（半开偏移）。`as` 从句（如 `As the temperature increased, the size increased`）作为独立 root 处理，不并入后续主句（受 `GLS_SKIP` 约束）。
4. 主语继承：并列/对比从句以代词或所有格开头（it/they/its/their/he/she/his/her 或中文“其/它/它们”）时，继承上一从句主语，`subject_inherited=true`，`text=compose_text(主语, 从句片段)`（英文代词替换或加主语前缀；中文加前缀），`context_span` 记录来源片段；证据仍只指向当前从句偏移，`check_claim` 允许 `text` 为组合文本，置信度依据含 `composed_subject_inheritance`。
5. 字段分析（`analyze`）：去除句首连接副词/话语标记（英文/中文，含 herein、here、in this study/work/paper/report、in the present study/work、to this end、in general、taken together、collectively、for example/instance、in turn、as a result、further 等），识别比较/条件引导语（`compared with`、`relative to`、`in contrast to` 等，以及 `mainly due to`/`owing to`/`because of`/`as a result of` 等后置原因引导语）→ 比较引导含比较级时映射 `outperforms`；`find_verb` 定位谓语（过滤 DET/AUX 与 -ing 开头词，`DET` 含 which/who/whom/whose/where 以跳过定语从句中的系动词），切出 subject 与 rest；对 “主语, which/who/…, 谓语” 的非限制性定语从句，先还原为 “主语 谓语” 再分析（如 "The membrane, which was coated with silver, inhibited growth." → subject=The membrane、relation=inhibits、object=growth.）；主语先循环剥离尾部助动词（is/are/was/were/be/been/has/have/had/do/does/did/will/would/can/could/may/might/shall/should/must，如 "The spent catalyst could be" → "The spent catalyst"）与尾部副词/焦点词；中文识别 `_ZH_VB` 谓词表，去掉主语首尾的“在…下/时/中/后/前”介词短语。无谓语的句子不再把整句同时当作主语与宾语（object 置空或由数值/线索单独提取）。被动因果方向（v3.8.0）：当 `rel=causes` 且去引导语后的 `core` 含 be 助动词（is/are/was/were/be/been/being/has been/have been/had been/can be/could be/may be/might be/must be/should be/will be/would be 等）+ 可选副词（mainly/primarily/largely/partly/partially/mostly/also/not 等）+ `attributed/ascribed/credited to`、`due to`、`owing to`、`because of` 或 `caused by`，且主语不是 this/that/these/those/it/they/there/which 时，交换主语与宾语（新主语为原因、新宾语为结果；结果首词为 The/This/These/That/Those/Its/Their/Our/A/An 时改为小写），如 "The high activity was mainly due to the oxygen vacancies." → subject=the oxygen vacancies、relation=causes、object=the high activity；主动语态（"The oxygen vacancies caused the high activity."）与无 be 助动词的 "The catalyst deactivated due to …" 保持原方向。
6. 关系映射（`gf`）：先在各规则的全部匹配中取最早出现的位置；若 `leads_to`/`causes` 出现且其位置不晚于其它规则的最早命中，则优先判定为因果（如 "led to a decrease" → `leads_to`，避免被内层 decrease 截胡）；否则按规则顺序取首个命中（保持 "showed no significant loss" → `no_effect` 等既有优先级）。推断拆分默认 suggests、因果拆分默认 causes；无命中时若含数值单位用 has_value，否则 states。受控动词表 `_VB` 在 3.7.0 扩充学术动词（propose/develop/establish/obtain/fabricate/prepare/synthesize/characterize/quantify/validate/identify/detect/estimate/predict/calculate/simulate/attribute/arise/enable/monitor/track/regulate 等）用于谓语定位与不规则过去式（won/built/brought/drew/drawn/began/begun/went/gone/came/undertook/undertaken/sought）。`decreases` 线索含 degraded/adsorbed/eliminated/inactivated/mineralized/decomposed/destroyed/removed/immobilized/volatilized/hydrolyzed/cleaved/sequestered/shortened/shrunk/scavenged/captured/trapped/consumed/killed/disinfected/sterilized 及中文 降解/吸附/灭活/矿化（刻意不收 degradation/adsorption 等名词与 oxidized，避免把“降解研究/氧化态”误判为减少）；`increases` 含 prolong；`enhances` 含 accelerate；`suggests` 含 infer/deduce。
7. 对象提取（`build_obj`）：has_value 取带单位数值（含 `±`、`%`）；outperforms 取 `than/compared with/relative to/…times that of/优于/高于…` 后的对象，并优先匹配 `outperform(s/ed/ing)` / `surpass(es/ed/ing)` 的宾语（在 in/under/at/when/after/before/by/for 等条件词前截断）；causes 取 `attributed to/due to/because of/owing to/归因于/由于` 后的对象；其余先跳过 rest 开头连续出现的助动词/系动词与纯副词（如 "was significantly enhanced by …" 中的 was + significantly），再剥离开头副词与 `by`/`to` 引导词、截断 `to <受控动词> …` 尾巴（如 "effectively activated peroxymonosulfate to degrade pollutants" → "peroxymonosulfate"；"able to remove 80% …" → "80% …"），再去掉条件/原因/比较尾巴（under/within/after/before/during/when/for/from/using/by/with 等）得到最小对象，截断至 120 字符。
8. 否定、模糊与证据类型：`negation` 由 `gy` 检测（not/no/never/without/fail to/n't/没有/并未/尚未报道/未观察到 等）；`hedges` 由 `gt` 检测（may/might/could/possibly/likely/suggest/proposed/可能/或许/推测 等）；`evidence_type=indirect` 当从句由 inference 拆分或 `ge` 命中（suggest/indicate/likely/may/could/表明/提示/推测/不确定/尚不清楚 等），否则 direct。
9. qualifiers：从原句与从句提取最多 4 个限定条件，类型 `temperature|ph|duration|dose_or_concentration|sample_size|condition|context|comparison|cause`（策展 qualifier 以 `at/under/within/during/after/before/when/in/using` 开头或前文为这些介词时归 `condition`）；`char_start/char_end` 为段落内上下文跨度，且满足 `paragraph.text[char_start:char_end].endswith(q["text"])` 且跨度不超过 `len(text)+30`（含 under/in/at/when 等介词前缀）。
10. 证据与检查：每条 claim 的 `evidence.snippet` 是对应从句的最小逐字片段，`char_start/char_end` 满足 `paragraph.text[start:end]==snippet`；`check_claim` 生成检查代码；重复 claim 归入 `duplicate_groups`；数值冲突只标记不裁决；未报告/不确定句记 `REPORTED_GAP` 并转为 uncertainties 的 `NOT_REPORTED`/`REPORTED_UNCERTAINTY`。
11. 置信度（`confidence_for`）：`level=low` 当文本含证据片段外数值（number_unsupported）或 indirect 且无映射关系/有 hedge；`high` 当 direct+非 states+无 hedge+片段≤220 字符；其余 `medium`。`basis` 逐项记录 direct_evidence/inference_marker、verbatim_evidence/composed_subject_inheritance/restated_evidence/non_verbatim_text、relation_mapped/relation_generic、numeric_supported/numeric_unsupported/no_numeric_values、hedge:*、qualifiers:N（策展追加 agent_curated、curated_quote_exact/normalized）；策展 claim 提供 `confidence` 且无证据外数值时采用该等级。启发式等级非校准概率。
12. 人机协同策展（`candidates` → `curate`，见 `references/example.md`）：
   - `candidates` 输出自动抽取的紧凑候选（paragraph_id、char_start/char_end、quote、text、subject、relation、object、negation、evidence_type、qualifiers、split_kind、confidence）与段落原文，供 Agent 逐条审阅、修正或补充。
   - `curate` 读取策展文件（list 或 `{claims|assertions|items|edits|curated_claims|statements: [...]}`，可带 `include_auto: true`）；每项接受别名键（quote/snippet/evidence_quote/evidence_text/span/quote_text/evidence；paragraph_id/para/paragraph/pid；text/claim/statement/assertion/claim_text；relation/predicate/relation_type；subject/entity；object/obj/value；qualifiers/conditions；rationale/basis/why/note/reason/comment；occurrence；confidence）。
   - 原文绑定（`locate_quote`）：先在指定 paragraph_id（未指定则全段落顺序）内按 `occurrence` 做精确子串匹配；失败时用 `quote_norm`（弯引号/连字符/不间断空格归一、空白折叠、小写、去首尾空白）做规范化匹配并回填**原文切片**（`matched=exact|normalized`）；若 quote 含省略号（`...`/`…`，规范化后至少两段、每段 ≥3 字符），按顺序在各段间允许间隔地匹配并回填首段起点到末段终点的连续原文切片（`matched=ellipsis`，`snippet` 仍是逐字连续切片，`verify` 接受并按同规则复核）；指定 paragraph_id 但只在其它段落找到时记 `paragraph_repaired=true`；仍找不到归入 rejected（`missing_quote` / `quote_not_found`），继续处理其余项。
   - 关系：提供值先做小写/连字符转下划线校验 17 词表，再查别名表（`REL_ALIAS`：increase/raise(s)、decrease/reduce(s)/lower(s)/degrade(s)/remove(s)/adsorb(s)/eliminate(s)/diminish/decline、inhibit/suppress(es)/blocks、activate/catalyze(s)、enhance/improve(s)/promote(s)、noeffect、outperform、associate/correlate(s)/relates/linked、suggest/imply/implies、indicate/reveal(s)/confirm(s)/demonstrate(s)、show/exhibit(s)/display(s)、state、contain/comprises、equal、hasvalue、cause/caused、lead(s)/leads_to/result(s)_in→leads_to；boost 类不自动猜，未识别走线索表），否则按 `gf` 线索表或 `auto_fallback`，并记 `relation_source`；自动映射记 `RELATION_AUTO_MAPPED`(info)。若声明 decreases/increases/no_effect 且文本线索给出相反方向，记 `RELATION_CUE_CONFLICT`(warn) 并保留声明值。
   - 主语/宾语/否定/证据类型/模糊词：缺省时分别由 `analyze`、`build_obj`、`gy`、`ge`、`gt` 补齐；主语/宾语去除首尾标点，object ≤120 字符。
   - 忠实重述：text 不等于 snippet 且非继承时，计算 token 重叠 `restatement_overlap`；无证据外数值且重叠 ≥ 0.5 → `text_mode=restated` 并记 `CLAIM_RESTATED`(info)，置信度依据含 `restated_evidence`；否则保留 `CLAIM_NOT_VERBATIM`(warn) 与 `NUMBER_UNSUPPORTED`(warn)。
   - 组合继承：text 以 snippet 结尾且前缀 ≤80 字符，或显式提供的 `subject` 经 `compose_text(subject, snippet)` 恰好等于 text 时，视为同一句主语补全，`subject_inherited=true`、`text_mode=composed`、`context_span.subject` 与前缀一致，未显式提供 subject 时取该前缀。
   - qualifiers：最多 4 个，逐个在段落文本中查找（先大小写敏感再忽略大小写），计算 `char_start/char_end` 精确切片与类型（`temperature/ph/duration/sample_size/dose_or_concentration/condition/context`）。
   - 去重与合并：策展 claim 与自动补入 claim 一起经同一规范化去重（`duplicate_groups`）；`--include-auto` 只补入与策展证据区间不重叠且文本未重复的自动候选，`extraction_method=auto-fill 3.7.0`。
   - 失败项汇总为 `CURATION_CLAIM_REJECTED`(warn) 与 `ingestion.curation.rejected_items`；策展文件不可读/结构错误时回退自动抽取并记 `CURATION_INPUT_ERROR`(warn)、`run.mode=curation-fallback-auto`、status 至少 `partial`（若本为 success 则降为 partial），`change_log` 记 `curation_fallback`；所有步骤同时写入确定性 `change_log`。

## 2. 受控关系词表（17 项，5 组）
| 组 | 关系 | 典型线索（英/中） |
|---|---|---|
| causal | causes | cause/attributed to/due to/because of；导致/引起/归因于/由于 |
| causal | leads_to | lead to/result in/resulting in；从而/进而/致使 |
| quantitative | increases | increase/higher/greater/rise/gain/rose/prolong；增加/提高/提升/升高/增大/上升/增长/延长 |
| quantitative | decreases | decrease/lower/reduce/decline/drop/remove/loss/degrade/adsorb/eliminate/inactivate/mineralize/decompose/scavenge/immobilize/volatilize/hydrolyze/cleave/sequester/shorten/shrink/capture/trap/consume/kill/disinfect/sterilize；降低/减少/减小/下降/削弱/缩短/去除(非“去除率”)/移除/清除/降解/吸附/灭活/矿化 |
| quantitative | no_effect | no significant change/loss/difference/unchanged/remains stable；无显著…/没有显著…/未见显著/未(观察/发现/检测)到显著/保持不变/保持稳定 |
| quantitative | enhances | enhance/improve/promote/boost/optimize/accelerate；增强/改善/促进/优化/加速 |
| quantitative | inhibits | inhibit/suppress/block；抑制/阻断/阻碍 |
| quantitative | activates | activate/catalyze/catalysis；激活/催化(非“催化剂”) |
| quantitative | has_value | 带单位数值（无更强线索时） |
| comparative | outperforms | outperform/superior to/higher than/more … than/优于/高于/超过/强于/好于；比较引导+比较级 |
| comparative | equals | equals to/matches the；等于/相当于 |
| comparative | associated_with | correlate/associate/related to/linked to；相关/关联 |
| descriptive | contains | contain/consist of/comprise/composed of；含有/包含/组成/构成 |
| descriptive | shows | show/display/exhibit/present a；展示/表现出/呈现 |
| descriptive | indicates | indicate/demonstrate/reveal/confirm/points to；证实/证明/显示/揭示/确认 |
| descriptive | states | 兜底无语义关系；— |
| epistemic | suggests | suggest/imply/infer/deduce/consistent with/likely；表明/提示/暗示/推测 |

## 3. 检查代码（claim.checks 与 result.checks）
- `EMPTY_EVIDENCE`(error)：证据片段为空。
- `EVIDENCE_NOT_AT_OFFSETS`(error)：段落文本在偏移处不等于 snippet。
- `CLAIM_NOT_VERBATIM`(warn)：claim 文本非逐字且非合法主语继承组合。
- `NUMBER_UNSUPPORTED`(warn)：claim 中数值未出现在证据片段（或继承上下文）。
- `RELATION_GENERIC`(info)：映射到 states 兜底。
- `INFERENCE_INDIRECT`(info)：推断/模糊句标为 indirect。
- `SUBJECT_INHERITED`(info)：从句继承主语。
- `OVERBROAD_CLAIM`(info)：claim 超过 260 字符；`EVIDENCE_TOO_LONG`(info)：证据片段超过 320 字符。
- `HEDGE_PRESENT`(info)：存在模糊词；`REPORTED_GAP`(info)：文本报告不确定或未报告。
- `DUPLICATE_CLAIM`(info)：与已保留 claim 规范化后相同，重复位置记 duplicate_groups。
- 仅策展 claim：`CLAIM_RESTATED`(info)、`RELATION_AUTO_MAPPED`(info)、`PARAGRAPH_REPAIRED`(info)、`RELATION_CUE_CONFLICT`(warn)。
- `NUMERIC_CONFLICT`(info)：同一规范化主语+关系的单数值 claim 出现不同数值（仅标记，不裁决）。

## 4. 不确定性代码（result.uncertainties）
- 输入/抽取：`INPUT_ERROR`、`INTERNAL_ERROR`、`NO_TEXT_MATERIAL`、`SOURCE_FIELD_MISSING`（title/authors/year 缺失为 warn，其余来源字段为 info）、`MATERIAL_SKIPPED`、`MATERIAL_TRUNCATED`（超长或超预算）、`NEEDS_TEXT_EXTRACTION`（PDF 无文本层/不可解析）、`LONG_PARAGRAPH_SPLIT`、`CLAIM_LIMIT_REACHED`（超过 400 条或结果超 1.2MB 截断）、`MATERIALS_AUTO_DISCOVERED`（info，自动发现同目录材料）、`DEEP_TEXT_FALLBACK`（info，标准文本键未命中时使用深层嵌套文本）、`QUESTION_NOT_REPORTED`（info，问题未被任何句子以足够覆盖度回答）。
- 策展：`CURATION_CLAIM_REJECTED`（策展项缺少 quote 或原文找不到）、`CURATION_INPUT_ERROR`（策展文件缺失/非法 JSON/结构错误，已回退自动抽取）。
- 语义：`NOT_REPORTED`（文本明示未报道/未测定：not reported/not measured/not determined 等或 “尚未报道/未测定/未评估”）、`REPORTED_UNCERTAINTY`（其余不确定表述：remains uncertain/不清楚/可能 等）、`DUPLICATE_CLAIM`、`POSSIBLE_NUMERIC_CONFLICT`（跨 claim 数值冲突，不裁决）。
- 严重度计数见 `summary.uncertainties{info,warn,error}`。

## 5. 状态（status）
- `success`：有 claim 且无 warn/error 级检查与不确定性。
- `partial`：有 claim，但存在 warn 级项（如必需来源字段缺失、材料截断、超长段切分、解析跳过、策展项被拒绝、方向线索冲突、策展文件回退）或 `curate` 回退自动抽取（`command=curate-fallback`）时即使无 warning 也保持 partial。
- `cannot_determine`：无可用 claim（无文本、输入错误、PDF 无文本层等）。
- `failed`：存在 error 级检查（如证据偏移回读失败）。

## 6. 中文材料支持范围与边界
- 支持中文标点分句/并列/对比/推断/因果拆分、中文谓词定位、中文关系线索、中文否定/模糊/未报告线索、基础中文限定条件（温度、pH、时长、条件）。
- 中文按字符匹配、无分词与依存句法：主语/宾语切分较英文粗（如宾语可能含“了”前缀），仅作保守抽取；如需更高精度，建议在调用前提供英文段落或人工复核 claim。测试 `ChineseSupportTests` 覆盖 8 条中文 claim 的偏移、关系、否定、模糊与未报告标记。

## 7. PDF 处理
- 主解析器 `scripts/nano_pdf.py`（v3.7.0，仅标准库）：扫描 `N G obj` 对象（上限 20000 对象），展开 `/ObjStm` 压缩对象流（`/N`、`/First`）；解码流过滤器链 FlateDecode/ASCIIHexDecode/ASCII85Decode/RunLengthDecode 与 PNG/TIFF 预测器（`DecodeParms`）；按 Catalog→Pages→Kids→Page 遍历页树并继承 `/Resources`，无 Catalog 时直接扫描 `/Type /Page`；字体解码支持 `/ToUnicode` CMap（codespacerange 定码长、bfchar/bfrange）、`/Encoding /Differences` 字形名（内置 ASCII/拉丁/希腊/连字/数学字形表与 `uniXXXX` 解析）、WinAnsi/MacRoman/Latin-1 基础编码、Type0 双字节与 `/Widths`/`/DW`；内容流解释 BT/ET/Tf/Tm/Td/TD/T*/TL/Tc/Tw/Tz/Tj/'/"/TJ（数值调整换算为间距）/Do（Form XObject，最多 3 层）；行段重建按 y 容差合并同行的块、按字宽与实际 x 间隙补空格、按行距/缩进（句末后缩进）/标题字号分段、行尾连字符断词合并（保留 `left-to-right` 等连字复合词与破折号/斜杠后直接连接、标点前不补空格）、连字 U+FB00–U+FB06 归一为 ff/fi/fl/ffi/ffl/st；≥3 页时按数字归一签名去除出现在 ≥60% 页面首两行/末两行的重复页眉页脚；页间以 `\f` 分隔交给 `split_text_blocks` 赋页码。上限 300 页、3000 流、单流 8MB、总解码 64MB。
- 后备与降级：`nano_pdf` 结果为空或未通过 `pdf_text_clean`（可打印字符比例 ≥0.75 且 ≥30 字符）时回退旧版 500 流/2MB 的直接流扫描（兼容非标准最小 PDF）；仍无效且 PATH 有 `pdftotext` 时作为可选后备；仍无文本则记 `pdf_text_unavailable` → uncertainty `NEEDS_TEXT_EXTRACTION`，不伪造段落。沙箱若提供 OCR 工具，可先 OCR 后把文本作为 paragraphs 输入，本技能负责原子拆分与偏移核验。

## 8. 问答规则（v3.7.0）
- 问题抽取（`extract_questions`）：先读显式问题字段（`questions/question_list/question_items/question_set/queries/evaluation_questions/query_list`，字符串或对象）与单数 `question`，来源记 `explicit`；再扫任务说明行（去编号、长度 6–300、含 `?`/`？`/什么/哪些/如何/是否/多少/为何/为什么 等线索，排除以 `：`/`:`/`。` 结尾的陈述行），来源记 `task_lines`；按问题文本小写去重，最多 `defaults.max_questions`（默认 40）。
- 抽取式回答（`answer_questions`）：候选为 `split_sentences` 切出、去首尾空白后长度 ≥12 字符的句子；问题与句子词项均做小写、停用词过滤、轻量词干（去复数 `-s`、`-ing`/`-ed`/`-ly`、词尾 `-e`）与中文虚词过滤；问题词项集合 Q 与句子词项集合 S 的覆盖度 `|Q∩S|/|Q|`。每个问题取覆盖度首次严格最大的句子；覆盖度 ≥ `defaults.answer_min_coverage`（默认 0.5）且有命中词项时回答该句原文（`answer`=该句切片、`evidence` 半开偏移、`answer_type` 由问句线索判定、关联同句区间内有证据起点的 claim 到 `linked_claim_ids`），否则 `status=not_reported`、`answer=null`、`evidence=[]` 并记 `QUESTION_NOT_REPORTED`(info)。回答置信度：全覆盖且有 claim 关联 high，覆盖 ≥0.75 medium，其余 low；全部为启发式依据，不生成、不推断、不补写原文没有的内容。
- 派生汇总：`confidence_summary` 统计 claims/answers 各等级数量与 claims 的 basis 前缀计数；`identifiers` 汇总 source_id/title/doi/url/paper_identifier 与 claim/nanopub/answer ID 列表；`summary` 增加 questions/answered/not_reported_questions；`change_log` 增加 `answer/answer_questions` 步骤。
