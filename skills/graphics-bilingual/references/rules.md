# 规则 · 文字、符号、语言与排版

本文件是 `scripts/gb_text.py` 与 `scripts/gb_layout.py` 的规则依据；脚本实现与本表一致。

## 1. 文字权威

- 标签最终文字只取自案例给定的 `required / correct_text / new_text / 替换文字` 或中英对照表的精确条目，逐字符照抄。
- 归一化只用于**比较**，不改变输出：比较键为 Unicode NFC、NBSP/细空格→普通空格、连续空白折叠为单个空格、去首尾空白；涉及 CJK 时再用 `loose_key` 去掉与汉字相邻的空格（换行造成的字间空格不算错）。拉丁词之间的空格是内容，不折叠丢失。
- 不自行翻译、不改写大小写、不缩写、不替换同义词；不为缩短文字删掉数字、单位或限定语。

## 2. 科学符号与单位写法（提示表）

| 检测码 | 典型写法 | 规范建议 | 说明 |
|---|---|---|---|
| `um_ascii` | `0.5 um`、`uM`、`uL`、`ug` | `μm`、`μM`、`μL`、`μg` | 微前缀用希腊小写 mu (U+03BC) |
| `micro_sign_u00b5` | `µm` (U+00B5) | `μm` (U+03BC) | 与案例给定字形保持一致；比较键不把它们视为相同 |
| `celsius_ascii` | `25 oC`、`25 0C` | `25 °C` | 度符号 U+00B0，非字母 o |
| `celsius_ligature` | `25 ℃` (U+2103) | `25 °C` | 若案例给定即为 ℃ 则原样保留 |
| `plus_minus_ascii` | `+/-`、`+-` | `±` (U+00B1) | |
| `mult_x` | `5 x 5`、`2X2` | `5 × 5` | 仅数字之间判定为乘号 |
| `unit_hyphen_exp` | `mV dec-1`、`cm-1` | `mV dec⁻¹`、`cm⁻¹` | 单位负指数用上标 U+207B |
| `unit_digit_exp` | `mA/cm2`、`m2`、`cm3` | `mA cm⁻²`、`m²`、`cm³` | 面积/体积指数用上标 ² ³ |
| `fullwidth_ascii` | `Ａ`、`１` 等全角字母/数字 | 半角对应 | 仅判定全角字母与数字；中文全角标点（，。：；（）等）属正常排版，不提示 |
| `invisible_or_control` | BOM、零宽空格、控制符 | 删除 | 必须清除，否则渲染异常 |

要点：
- 带有上/下标的化学式与单位（如 `H₂SO₄`、`cm⁻²`、`dec⁻¹`、`10⁻³`）必须用给定字符，不得退化为 `H2SO4`、`cm-2`、`dec-1`。
- 原始标签中的符号缺陷由 `inspect` 列出仅作对照；最终采用 required 原文。若 required 自身仍命中提示表，仍原样使用，同时记 `required_notation:*` 不确定项。
- 常见字形：`°` U+00B0、`±` U+00B1、`×` U+00D7、`μ` U+03BC、`−` U+2212、`⁻` U+207B、`²` U+00B2、`³` U+00B3、`₂` U+2082、`₄` U+2084。

## 3. 数字与限定语守恒

- 原文字和对应语言 required 中的数字应一致（浮点等值，如 `0.50` 与 `0.5` 视为相同）；不一致时记 `number_not_carried:<数字>`，提示核对是否抄漏或案例明确改数。
- 英文限定语：not, only, non, without, before, after, control, pristine, fresh, used, spent, initial, final, total, vs, versus, diluted, concentrated, saturated, room；中文限定语：非、仅、只、未、无、不、对照、前、后、原始、初始、最终、总、稀、浓、饱和、室温、高温、低温、单、双。同语言原文字含而 required 不含时记 `qualifier_not_carried:<词>`。
- 跨语言对照不做上述守恒检查（比较对象不同语言时跳过）。

## 4. 语言版本判定

- 目标语言取值：`zh`（中文/中文版/Chinese）、`en`（英文/英文版/English）、`bilingual`（中英双语/双语/中英对照/zh_en/zh+en/both）。
- 双语顺序 `order`：默认 `zh_first`（中文在上、英文在下）；案例若写 `en_first / en-zh / en_zh / 英上中下 / English first` 则为 `en_first`。双语分隔只允许换行或 `/ | ; · —` 等分隔符。
- 合规判定（`check_rendered` / `verify`）：
  - `zh`：回读文字须等于给定中文；若包含英文对照全文记 `partner_language_leak`；出现给定中文里没有的拉丁词（长度≥2，单位白名单除外）记 `foreign_latin_words`。
  - `en`：回读文字须等于给定英文；出现任何汉字记 `chinese_characters_in_english_target`。
  - `bilingual`：两半文字都须作为子串出现（按 loose_key），顺序须符合 `order`（否则 `order_violation`），去掉两半和分隔符后的剩余字符记 `extra_text`。缺任一半时：完全无汉字记 `missing_zh_text`；有汉字但不匹配记 `zh_text_differs_from_required`；无其余英文记 `missing_en_text`；有英文但不匹配记 `en_text_differs_from_required`。
  - 案例要求的语言没有给定文字时记 `missing_required_translation`，绝不自行翻译。
- 字形近似差异（`diagnose_mismatch` 提示）：`minus_vs_hyphen`、`case_only`、`micro_sign_mu_vs_micro`、`sub_superscript_changed`、`fullwidth_vs_halfwidth`、`whitespace_only`；其余为 `text_content`。

## 5. 排版规则

字宽估算（em，乘字号与 `width_scale`）：汉字/全角 1.0；窄字符 `iljtfIr.,:;'!|` 0.30；括号/斜杠/连字符 0.36；宽字符 `mwMW@` 0.86；空格 0.30；数字 0.56；大写 0.68；小写 0.52；上下标 0.40；`° ± × μ µ ·` 0.62；其余 0.58。

换行与组合：
- 汉字逐字可断；拉丁词不可拆；数字与其后的单位（如 `120 mV`、`10 mA`、`25 °C`）作为一个不可断单元；`±` 与左括号粘住后项；行首禁排标点 `, . ; : ! ? ) ] } % ％ 、 。 ， ； ： ！ ？ ） 】 》 」 』 ” ’` 粘到前一个单元；行尾禁排开括号 `( [ { （ 【 《 「 『 “ ‘` 粘住后项。
- 双语标签按 `order` 排列两组行，`line_groups` 分别记录 zh/en 的字体、字号与行；行距 `line_height` 默认 1.25，双语组间距 `gap_ratio` 默认 0.25×字号。
- 字号搜索：从 `base_font_size` 逐 1px 递减到 `hard_min_ratio`（默认 0.55×base，最低 8px），取能同时满足“总行数 ≤ max_lines、所有行宽 ≤ 框宽、总高 ≤ 框高”的最大字号；首选 ≥ `min_ratio`（默认 0.65×base），低于者仅为回退。
- 调整顺序（每步都要求不越出画布、不碰障碍框、不碰已放置标签框、不覆盖任何引线端点 anchor）：① 原框内换行/缩小（质量达标即用）→ ② 逐级扩展框（宽 1.25/1.5/1.8 倍，高 1.5/2.2/2.8 倍，优先保持靠引线一侧边不动，也试左/右/居中变体）→ ③ 平移（沿远离引线方向优先，步长为框高的 30%）→ ④ 接受低于 `min_ratio` 的结果并告警 → ⑤ 实在放不下时给出溢出告警并在 `violations` 报告，人工处理。
- 标签按原始框面积从小到大依次放置（小框选择少，先占位），输出仍按输入顺序排列。
- `violations` 检测码：`out_of_canvas`、`covers_obstacle`、`covers_anchor`、`size_ratio_low`、`text_overflow_width`、`text_overflow_height`、`label_overlap`。合格计划应为空。
- `naive` 基线：不换行、不缩字号、框不变、双语各占一整行——用于对照，不计入交付。

## 6. 不确定性与告警码

`language_not_specified_assumed_original`、`canvas_inferred`、`no_replacement_text_assumed_unchanged`、`translation_from_glossary_exact:<lang>`、`rotated_label_manual_check`、`number_not_carried:*`、`qualifier_not_carried:*`、`required_notation:*`、`missing_required_translation`、`below_min_ratio`、`crowded_text_overflow`、`contract_field_unfilled:<字段>`、`contract_fields_not_declared_used_superset`、`plan_missing`、`missing_artifact:<路径>`、`verify_not_run`、`no_artifact`、`no_raster_image_artifact_only_preview_or_other`、`verify_failed_labels:<ids>`。
