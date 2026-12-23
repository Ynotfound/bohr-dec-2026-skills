# graphics-bilingual · 科研绘图文字修正与中英双语排版

- slug：`graphics-bilingual`
- challenge id：`challenge-f2630d48`（G04）
- 自造样例，不代表官方评分。以下全部数字来自本目录脚本在 `assets/` 合成样例上的实际运行与 23 个单元测试。

## 好任务

- 场景真实：科研示意图标签常带错字与不规范符号（`oC`、`+/-`、`um`、`m2`、`s-1` 等），还需交付中文版、英文版或中英双语（含上下顺序）版本，同时不得改动曲线、坐标轴与引线。
- 边界清楚：案例给定的“准确文字 / 中英对照表 / 目标语言版本”是唯一权威；只改目标文字区；不自行翻译、不为排版删数字或限定语。
- 可客观检查：文字逐字符比对（含 `°`、`±`、`×`、`μ`、`⁻¹`、`₂` 等码位）、语言缺失/泄漏/顺序、框内换行/字号/避让，都能由确定性脚本给出通过或失败原因；最终写出含 `case_id` 与契约字段的 `/app/output/result.json`。

## 好作品

- 形式：`SKILL.md` + `references/`（规则、契约、提示词）+ 3 个纯标准库确定性脚本 + `assets/` 合成样例（均标注“虚构”）；含本文件共 14 个文件，约 0.13 MB。
- `scripts/gb_text.py`：NFC 规范化、宽松比较键、符号/单位提示表、数字与限定语守恒、`check_rendered` 语言与顺序校验。
- `scripts/gb_layout.py`：字宽表分词（CJK 逐字、数量与单位粘连、标点禁则）、贪心换行、字号搜索、扩框/平移候选、障碍/锚点/已放置标签互斥、`naive` 基线对照。
- `scripts/gb_plan.py`：`inspect / plan / prompt / preview / verify / result / demo` 七个子命令；组装 `result.json` 时透传 `output_contract` 字段并报告未填项。
- 测试：`tests/test_graphics_bilingual_skill.py` 23 个 unittest 全部通过（约 4.3 s），覆盖排版、文字与语言校验、CLI 全流程、确定性与卫生检查。

## 好效果

演示命令（Skill 安装于 `/skills/weekly-skill` 时）：

```
python -B scripts/gb_plan.py demo /tmp/gb-demo
```

自造样例 `synth-g04-001`（1200x800，5 个标签，双语中文在上，1 个障碍区，2 个引线锚点）实际运行结果（自造样例，不代表官方评分）：

| 指标 | naive 基线 | 本 Skill 规划 |
|---|---|---|
| 问题标签数 | 5 / 5 | 0（violations=0） |
| 宽度溢出标签 | 5 | 0 |
| 高度溢出标签 | 4 | 0 |
| 严重不可读（溢出 >1.5 倍） | 3 | 0 |
| 最大溢出比 | 2.338 | 全部在框内 |

- 排版动作：换行 2、缩小 4、扩框 3、移动 3、低于下限字号 0；最小字号比 0.667（下限 0.65）。
- 文字核对：原始标签 4 个共含 8 处不规范符号，准确文字 0 处；数字/限定语/缺失告警 0。
- 回读校验：缺陷回读 5 项中仅 1 项通过（失败为 `L1 order_violation`、`L3 en_text_differs_from_required`、`L4 en_text_differs_from_required`、`L5 missing_en_text`，verify 退出码 2）；修正回读 5/5 通过（退出码 0）。
- 结果状态：草稿 `partial`（`verify_not_run; no_artifact`）、未修正 `partial`（`verify_failed:4; no_artifact`）、修正但仅有 SVG 预览 `partial`（`no_raster_image_artifact_only_preview_or_other`）；只有真实图像产物存在且 verify 通过才为 `completed`（由 CLI 测试中的临时 PNG 验证）。

已知限制：

- 字宽为确定性 em 估算，不替代真实渲染，回读报告才是最终依据。
- 图形保持（曲线、颜色、箭头等）无法自动校验，需人工比对原图。
- 仅用案例给定文字与对照表精确匹配补全，不做机器翻译。
- 不直接修复图像，只生成编辑提示词并校验回读；不同生图模型对上下标字符的还原能力不同。
