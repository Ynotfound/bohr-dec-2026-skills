# 提示词与重试策略

`gb_plan.py prompt plan.json --out prompt.md` 生成可直接交给图像编辑模型的指令文件；`plan.json` 是唯一事实来源（文字、框、字号、换行都来自它）。

## 1. 生成文件的结构

1. **任务**：只修改列出的编号标签文字区；其余像素（曲线、坐标轴、刻度、图例、数据点、颜色、箭头/引线、背景、版式）保持原样。
2. **全局规则**：目标语言版本（仅渲染清单内文字，不添加其他文字/翻译/水印/签名）；逐字符复制含上下标与科学符号；文字必须留在对应框内、按清单换行、用建议字号；旧字完全移除并用底色自然补全；无法精确渲染时保持原样并说明，不用近似符号替代。
3. **特殊字形表**：从计划文字中提取 `° ± × μ µ − ⁻ ² ³ ₂` 等字符，逐个给出码位与 Unicode 名称（如 `⁻ (U+207B SUPERSCRIPT MINUS)`、`₂ (U+2082 SUBSCRIPT TWO)`、`° (U+00B0 DEGREE SIGN)`）。
4. **标签编辑清单**：每个标签包含 id、框坐标与尺寸、对齐、`font_size`、每语言字号与换行后的逐行文字（代码块内原样）、原文字（需完全移除）、`anchor` 坐标（若存在）与“不得移动或遮挡引线端点”的说明、`actions/warnings` 备注。
5. **负向约束**：extra text, watermark, signature, changed axes, moved curves, new legend items, altered colors, misspelled symbols, missing subscripts/superscripts, translation not listed, text outside boxes, leftover old glyphs。
6. **编辑后自检**：逐标签核对文字与符号；检查框内换行与字号；确认未要求的语言未出现；确认非目标区域无变化。

## 2. 单标签局部编辑模板（重试时使用）

    Edit ONLY the text label {id} located at box (x={x}, y={y}, w={w}, h={h}).
    Remove the existing text completely and inpaint that area with the surrounding background.
    Render EXACTLY the following {n} line(s), centered horizontally inside the box,
    top line at y≈{y0}, line height {lh}px, font size {size}px, sans-serif, color matching the original label:
      line 1: <exact characters of line 1>
      line 2: <exact characters of line 2>
    Copy every character exactly, including case, spaces, punctuation and Unicode symbols
    ({glyph hints}). Do not add any other text, translation, label, border, shadow or watermark.
    Do NOT modify any graphics, curves, axes, ticks, legends, arrows or leader lines outside this box.
    The leader endpoint at ({ax}, {ay}) must remain visible and untouched.

## 3. 双语版本要点

- `order=zh_first` 时中文组在上、英文组在下；`en_first` 相反。两组同框、居中、组间间距约 0.25×字号。
- 每个语言组内部行序与 `line_groups[i].lines` 完全一致；中文行内可断字，英文只在词边界断行。
- 为 zh 或 en 时不得顺带保留另一语言；不得出现未要求的版本。

## 4. 工作循环与预算

1. 首次：整图编辑（`prompt.md` 全文）。
2. 回读 → 写成 `render_report.json` → `verify`。失败项若是 1–2 个标签的文字/符号问题，改用单标签局部编辑提示词重试，只动该框。
3. 整图重试 ≤4 次、`verify` 轮 ≤3；总模型请求预算 64 次、900 秒内完成，超时前必须落盘当前的 `plan.json`、`verify.json` 与诚实 `result.json`。
4. 每次编辑后都重新回读整份标签清单（防止修一个坏另一个），不要沿用旧回读结果。

## 5. 字形兜底（程序化贴字）

仅当模型连续 2 次仍渲染错特殊符号/中文时使用（需要环境中已有 Pillow 与可显示中文的字体）：

1. 用 Pillow 打开原图转 RGB；
2. 以框邻近背景色或采样中值色填充 box 区域，完全覆盖旧字；
3. 按 `line_groups` 顺序、`font_size`、`align` 逐行绘制（可用字体的 anchor 参数居中）；
4. 保存到 `/app/output/figure_<lang>.png`，重新回读并 `verify`。

没有 Pillow/字体/工具时：保留原图不改，`result.json` 写 `status: partial` 或 `blocked`，在 uncertainties 写明无法生成精确文字图稿；不得用错误文字的图片冒充完成。

## 6. 回读抄录规则

- 只抄实际看到的字符，包括错误；`°` 与 `o`、`⁻¹` 与 `-1`、`₂` 与 `2`、`μ` 与 `u` 等逐码位核对。
- 多行文字用换行连接；双语按图中上下顺序抄录。
- 可估测文字占据的矩形填 `observed_box`（像素坐标，相对整图左上角）；不确定时省略，并在 uncertainties 说明未量框。
