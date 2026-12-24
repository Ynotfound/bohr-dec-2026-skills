# Reading Figures · 科研图像定量解读

[作品和示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-figures) · [回归测试](https://github.com/Ynotfound/bohr-dec-2026-skills/blob/main/tests/test_reading_figures_skill.py)

## 好任务

同一张图，y 轴刻度 0.1、1、10 等距排开。按线性内插读，峰高 8.53 a.u. 会被读成约 43 a.u.；只有比较刻度间距，才能认出这是对数轴。柱状图也有类似陷阱：柱顶在 36 mV，基线却在 4 mV，真正柱高是 32 mV；误差帽全宽 6 mV，单侧误差只有 3 mV，把全宽当误差会把不确定度放大一倍。新样例还加入更多常见误读：全角刻度 `０` 与中文单位 `微米` 需要先归一；箱线图的中位、四分位、须和离群点必须分开读数；热图要用色条标定并与印刷值交叉核对，缺失格不能补造；散点图应报告相关与拟合而不是强行找峰；双轴右轴曲线不能借用左轴刻度；题注未覆盖或低分辨率裁剪的面板要如实降级。若材料给的是真实位图与表格，还需要从像素中找出面板边框、刻度线、渐变或实心色条与比例尺条，把人工读出的刻度标签与工具检测到的像素位置对齐，并把表格单元格当作 `direct` 证据与图内像素读数交叉核对。

这个 Skill 针对科研图像的定量解读。输入是从图上读出的像素读数表（刻度像素、曲线/散点像素、柱顶与误差帽、箱线分位、热图色条与单元格、比例尺）以及题注信息。输出包括：带残差与不确定度的标定报告、区分 direct/inferred/undetermined 的逐题答案、缺口清单，以及保留原始输出契约字段与 `case_id` 的 `result.json`。另有一个纯标准库 PNG 解码与扫描器，可对干净 L 形坐标轴位图自动标定并提取单条曲线；没有给出像素的面板只列为缺口，不构造数据。另有可选的只读盘点入口 `case`：容错读取任意形状的 `/input/case.json`，盘点全部图片/PDF/表格并探测可解码图片的面板矩形，只往工作目录写 `case_probe.json` 与 `result_skeleton.json`（仅字段清单，回显 `output_contract` 与 `case_id`，从不写 `/app/output`）；示意图/流程图等无坐标轴面板用 `texts`（direct）与 `elements`（inferred）记录，面板带 `source` 与 `bbox_px` 定位；PDF 内嵌位图可导出为 PNG，全部读数可导出为 CSV。

## 好作品

在本目录使用 Python 3.10 及以上版本，无需安装第三方库，脚本离线运行。首次演示选择不存在的输出目录：

```sh
python -B scripts/figure_skill.py demo sample-demo
python -B scripts/figure_skill.py audit sample-demo/result.json --case assets/example_case.json --sheet assets/example_reading.json
python -B scripts/figure_skill.py demo2 sample-demo2
python -B scripts/figure_skill.py demo3 sample-demo3
python -B scripts/figure_skill.py case            # 可选只读盘点：默认 --input /input --work /app/work
python -B scripts/figure_skill.py extract sample-demo3/scale_panel.png --out sample-demo3/conv
python -B scripts/figure_skill.py export sample-demo2/report_b.json --out sample-demo2/readings.csv
```

打开 `sample-demo/result.json`：Q6 因面板 E 只有两个 y 刻度锚点而保持 `undetermined` 并写明原因；Q2a/Q2b 给出对数轴上的峰位 471.65 nm 与峰高 8.532 a.u.；Q3a 是减基线后的 32 mV；Q4 用 2 um 比例尺把 84 px 换成 1680 nm；Q7 明确读右轴得到 1.0 uA。`report.json` 列出每个面板的规范代码（`legend_missing`、`baseline_nonzero`、`scale_discriminated`、`ambiguous_scale`、`series_unusable`）；`baseline.json` 保存朴素捷径对照与合成图扫描指标；`audit.json` 记录逐条重算结果。

`demo2` 演示虚构 Fig. 2（散点、箱线、热图、柱状、显微图）。`result_b.json` 对 11 道题给出可复核答案：对数轴尺度、Pearson 相关、箱线中位数与 IQR、热图印刷格（direct）与缺失格（undetermined）、热图最大值、减基线柱高与不对称 CI 上误差、题注中的显著性定义，以及用 5 微米比例尺换算的 2250 nm 粒径；`report_b.json` 记录 5 个面板的规范代码与计数，`audit_b.json` 为 0 error、0 warning，`baseline_b.json` 给 6 项捷径对照。

`demo3` 演示真实位图路径：`scripts/figsynth.py` 虚构一张 640×480 四面板图（双色曲线、带 SD 误差帽的柱、8 点散点、2×3 热图加渐变 colorbar）、一张 240×140 深底比例尺图与 `table_demo.csv`。`probe`/`ticks`/`digitize` 自动检测 4 个面板、刻度与色条并写入 `sheet.json`（5 面板），`read` 产出 `report.json`，`result.json` 对 8 道题给出答案（含复合单位 `mV/s`、`uM/mM`、`nm` 换算与表格 `direct` 格），`audit --tables table_demo=...` 逐条重算并由 `figaudit` 回填 `verification`。

**换材料时**　复制 [读数表示例](assets/example_reading.json) 或 [Fig. 2 读数表示例](assets/example_reading_b.json)，按[规则与判据](references/rules.md)填入原始像素读数、刻度标签、轴类型、图例、误差类型、箱线/热图与定位。先跑 `read` 查看规范代码与面板状态，再按[输出契约](references/contract.md)写 `result.json`，最后按[复核流程](references/verification.md)运行 `audit` 直到 `ok=True`。脚本分工：`figio.py` 数字、全角归一、中英文与复合比值单位换算，`figcal.py` 轴标定与误差棒，`figread.py` 曲线、峰值、趋势、柱与面板汇总，`figextra.py` 散点相关、箱线图、热图、题注覆盖、质量标记与 Fig. 2 构建，`figimage.py` 真实位图几何（蒙版、面板边框、刻度、曲线/散点/柱/箱线/热图/比例尺数字化与读数表追加），`figsynth.py` 虚构样例图生成器，`figtable.py` 表格解析与单元格取值，`figaudit.py` 契约与重算审计，`figscan.py` PNG 解码与干净图扫描，`figcmds.py` 位图/表格/`demo3` 子命令，`figcase.py` 只读案例盘点与结果骨架、PDF 内嵌位图导出与图片转 PNG，`figure_skill.py` 统一命令行（`read`、`synth`、`scan`、`baseline`、`audit`、`probe`、`frames`、`ticks`、`crop`、`ascii`、`digitize`、`tables`、`tablecell`、`case`、`extract`、`export`、`demo`、`demo2`、`demo3`）。所有命令拒绝未知选项与非有限或非正 `--px-sigma`，路径可含空格与中文。扫描器不做 OCR，带网格线、多曲线或抗锯齿的位图会被拒绝，此时改用读数表。

## 好效果

随附三个虚构样例（Fig. S1、Fig. 2 与 Fig. D3）和一张 640×420 合成光谱 PNG。以下数字来自实际自测运行，全部为自造样例，不代表官方评分：

- **Fig. S1（`demo`）**：读数表报告 `status=partial`，5 面板、5 系列、3 柱、1 测量，3 条 warning、1 条 error（面板 E 为 `unable`）；`legend_missing`、`baseline_nonzero`、`scale_discriminated`、`ambiguous_scale`、`series_unusable` 均按设计触发。审计 `ok=True`：9 条答案、9 条有证据、8 条被独立重算、0 error、0 warning；不可判定的 Q6 没有填数字。
- **Fig. S1 捷径对照**：8 项比较全部超过 5% 相对误差（柱顶当柱高 12.5%–25%，误差帽全宽当误差 100%，对数轴按线性内插 405%，峰高误读 12.97%）。
- **合成图扫描**：标定后相对 RMSE 0.00729，峰位 531.01 nm（误差 0.99 nm），峰高 44.779 a.u.（误差 0.721 a.u.）；朴素框边线性映射的相对 RMSE 47.7266，峰高误差 36.518 a.u.。
- **Fig. 2（`demo2`）**：读数表报告 `status=partial`，5 面板、5 可用面板、2 系列、3 柱、3 箱、3 热图格、1 测量、4 题注，5 条 warning、0 条 error；`outliers_present`、`heatmap_missing_cells`、`asymmetric_error`、`low_resolution`、`panel_clipped`、`caption_missing` 按设计触发。审计 `ok=True`：11 条答案、11 条有证据、9 条被独立重算（direct 2、inferred 8、undetermined 1），0 error、0 warning。实测答案：R2 Pearson r 0.90846；R3 中位数 40.0 mV（σ 0.25）；R4 IQR 20.0 mV（σ 0.35）；R5 印刷格 1.0 a.u.（direct，σ 0.0115129）；R6 缺失格 `undetermined`；R7 最大值 3.162 a.u.（σ 0.036）；R8 柱高 36.0 mV（σ 0.14）；R9 上误差 4.0 mV；R10 `p<0.05, 双侧 t 检验`；R11 2250.0 nm（σ 14.0）。
- **Fig. 2 捷径对照**：6 项比较全部超过 5%，相对误差为 0.1111、0.2222、0.25、0.5、1.0、32.4；其中对数轴按线性内插误差 32.4（px=250 处 0.1 被读成 3.34），误差帽全宽误用为 1.0/0.5。
- **Fig. D3（`demo3`）**：`figsynth.py` 虚构 640×480 四面板图 + 240×140 深底比例尺图 + `table_demo.csv`。`probe` 自动检测 4 个 `box` 面板（含共享顶边 y=40 的双面板与实心热图），`ticks` 检出底/左各 5 个主刻度，`digitize` 写入 5 个面板：曲线 A/B 各 197 点（拟合斜率 5.99974 与 −5.0 真值）、柱 ctrl/drugA/drugB（顶 152/104/128 px，误差帽 144/160、92/116、122/134 px，SD）、散点 8 点与 Pearson r 0.995475、渐变 colorbar 自动识别（`source=gradient`，3 刻度）6 格热图（R1C2=7.45833 a.u.）、80 px 比例尺条把 40 px 物体换算为 5.0 um。真值核对 32/32 通过；`report.json` 为 `status=success`（5 面板、0 warning、0 error）；审计 `ok=True`：8 答案、8 有证据（direct 1、inferred 7）、8 条全部重算、0 issues，`verification` 回填 checked=8/recomputed=8；Q6 以 5000 nm 申报并按单位换算回 5.0 um 通过，其余重算值 Q1 6.0 mV/s（5.99974）、Q2 12.0 mV、Q3 3.0 mV、Q4 0.995、Q5 7.46 a.u.、Q7 12.0 mV（表格 direct）、Q8 8.869 uM/mM。两次运行 `sheet.json`/`report.json`/`result.json`/`audit.json`/`case.json`/`truth.json` 与 PNG 逐字节一致。
- **只读盘点与导出（`case`/`extract`/`export`）**：自造混合输入（1 张可解码 40×30 PNG + 1 张损坏 PNG + `data.csv` + `task.md` + 含必填字段与必答 ID 的 `case.json`）实测：`case` 只写工作目录并打印 `/app/output is untouched`，`status=partial`，损坏图片记 `decoded=False` 并给出净化后的错误信息，可解码图片探测到面板矩形；工作目录骨架 `result_skeleton.json` 的 2 条答案全部为 `undetermined`（value 为 null，带 reason 与 locator），`audit` 为 `ok=True`、0 error、0 warning；第二次运行 `case_probe.json` 与 `result_skeleton.json` 逐字节一致；`--out` 为未知选项退出码 2。`export sample-demo2/report_b.json --out readings.csv` 导出 42 行、17 列（含 `source` 与 `bbox_px`，LF 无 CR，两次字节一致）；`extract` 从自造 Flate RGB/Gray PDF 导出 2 张 3×2 PNG，PPM 转 PNG 成功；`read` 对 `kind=diagram` 面板的 2 条文本（direct）与 2 个部件（默认 inferred）给出 `status=success`、0 warning，普通面板未提供 `source`/`bbox_px` 时报告不含这些键，`texts`/`elements` 为空时省略，保持既有输出结构。
- **回归测试**：65 项 unittest 全部通过（约 45–50 秒），覆盖数字与复合比值单位、全角/中文、轴标定边界、误差棒别名与印刷核对、散点/箱线/热图、题注与质量、审计重算种类（含 `table_cell` 与 `--tables`）与一致性检查、CLI 退出码、真实位图蒙版/面板/刻度/曲线/散点/柱误差帽/渐变色条/比例尺数字化、表格解析与单元格取值、`probe/frames/ticks/crop/ascii/digitize/tables/tablecell` 子命令，以及 `demo`、`demo2`、`demo3` 的输出文件在两次独立运行中逐字节一致；新增 8 项覆盖 `case` 只读盘点（多形状 case.json、损坏 PNG 容错、不写输出目录与 `--out` 退出码 2、工作目录骨架 audit 0 error 0 warning、两次运行字节一致、缺目录退出码 2）、误差帽不全时的印刷误差回退（`errorbar_printed_fallback`）、diagram/texts/elements 与普通面板空键省略、PDF 内嵌位图导出与 17 列 CSV 导出。

上述结果只反映自造材料，不代表官方评分，也没有据此推断相对平台基础 Agent 的收益。已知边界：不做 OCR，不解析 PDF 矢量图（`extract` 只导出内嵌 JPEG 与 8 位 Flate RGB/Gray 位图流），不支持旋转轴、极坐标、三维图；`digitize` 的自动检测面向干净合成位图与接近的期刊位图，强抗锯齿、网格线或复杂纹理图需放大核对后显式给像素或手写读数表，同色重叠曲线无法自动分离；像素级不确定度不含抽样或统计不确定度；散点相关不等于因果；箱线图与热图仍可只靠手写像素表读取。

作品由 AI 编程助手协助制作，按 MIT 许可公开。制作记录限于本题公开说明与独立工作台中的实际操作。
