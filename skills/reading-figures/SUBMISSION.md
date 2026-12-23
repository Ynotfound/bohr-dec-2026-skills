# Reading Figures · 科研图像定量解读

[作品和示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-figures) · [回归测试](https://github.com/Ynotfound/bohr-dec-2026-skills/blob/main/tests/test_reading_figures_skill.py)

## 好任务

同一张图，y 轴刻度 0.1、1、10 等距排开。按线性内插读，峰高 8.53 a.u. 会被读成约 43 a.u.；只有比较刻度间距，才能认出这是对数轴。柱状图也有类似陷阱：柱顶在 36 mV，基线却在 4 mV，真正柱高是 32 mV；误差帽全宽 6 mV，单侧误差只有 3 mV。把全宽当误差会把不确定度放大一倍。读错轴类型、忘记减基线、混用左右轴，都会让后续计算整体偏移，而图上看起来一切正常。

这个 Skill 针对科研图像的定量解读。输入是从图上读出的像素读数表（刻度像素、曲线像素、柱顶与误差帽、比例尺）以及题注信息。输出包括：带残差与不确定度的标定报告、区分 direct/inferred/undetermined 的逐题答案、缺口清单，以及保留原始输出契约字段与 `case_id` 的 `result.json`。另有一个纯标准库 PNG 解码与扫描器，可对干净 L 形坐标轴位图自动标定并提取单条曲线；没有给出像素的面板只列为缺口，不构造数据。

## 好作品

在本目录使用 Python 3.10 及以上版本，无需安装第三方库，脚本离线运行。首次演示选择一个不存在的输出目录：

```sh
python -B scripts/figure_skill.py demo sample-demo
python -B scripts/figure_skill.py audit sample-demo/result.json --case assets/example_case.json --sheet assets/example_reading.json
```

打开 `sample-demo/result.json`：Q6 因面板 E 只有两个 y 刻度锚点而保持 `undetermined` 并写明原因；Q2a/Q2b 给出对数轴上的峰位 471.65 nm 与峰高 8.532 a.u.；Q3a 是减基线后的 32 mV；Q4 用 2 um 比例尺把 84 px 换成 1680 nm；Q7 明确读右轴得到 1.0 uA。`report.json` 列出每个面板的规范代码（`legend_missing`、`baseline_nonzero`、`scale_discriminated`、`ambiguous_scale`、`series_unusable`）；`baseline.json` 保存朴素捷径对照与合成图扫描指标；`audit.json` 记录逐条重算结果。

**换材料时**　复制 [读数表示例](assets/example_reading.json)，按[规则与判据](references/rules.md)填入原始像素读数、刻度标签、轴类型、图例、误差类型和定位。先跑 `read` 查看规范代码与面板状态，再按[输出契约](references/contract.md)写 `result.json`，最后按[复核流程](references/verification.md)运行 `audit` 直到 `ok=True`。脚本分工：`figio.py` 数字与单位换算，`figcal.py` 轴标定与误差棒，`figread.py` 曲线、峰值、趋势，`figaudit.py` 契约与重算审计，`figscan.py` PNG 解码与干净图扫描，`figure_skill.py` 统一命令行（`read`、`synth`、`scan`、`baseline`、`audit`、`demo`）。扫描器不做 OCR，带网格线、多曲线或抗锯齿的位图会被拒绝，此时改用读数表。

## 好效果

随附一个虚构 Fig. S1 样例（5 个面板、5 条系列、3 根柱、1 项显微测量）和一张 640×420 合成光谱 PNG。以下数字来自实际自测运行，全部为自造样例，不代表官方评分：

- 读数表报告 `status=partial`，3 条 warning、1 条 error（面板 E 为 `unable`）；`legend_missing`、`baseline_nonzero`、`scale_discriminated`、`ambiguous_scale`、`series_unusable` 均按设计触发。
- 审计 `ok=True`：9 条答案、9 条有证据、8 条被独立重算、0 error、0 warning；不可判定的 Q6 没有填数字。
- 朴素捷径对照：8 项比较全部超过 5% 相对误差（柱顶当柱高 12.5%–25%，误差帽全宽当误差 100%，对数轴按线性内插 405%，峰高误读 12.97%）。
- 合成图扫描：标定后相对 RMSE 0.00729，峰位 531.01 nm（误差 0.99 nm），峰高 44.779 a.u.（误差 0.721 a.u.）；朴素框边线性映射的相对 RMSE 47.7266，峰高误差 36.518 a.u.。
- 新回归测试 20 项全部通过，覆盖数字与单位、轴标定边界、误差棒、峰值趋势、乱序外推、PNG 错误诊断、审计变异、CLI 退出码，以及两次 `demo` 的 7 个输出文件逐字节一致。

上述结果只反映自造材料，不代表官方评分，也没有据此推断相对平台基础 Agent 的收益。真实论文图像的 OCR、矢量图提取、旋转坐标轴与多曲线分离仍由使用者和材料本身决定。

作品由 AI 编程助手协助制作，按 MIT 许可公开。制作记录限于本题公开说明与独立工作台中的实际操作。
