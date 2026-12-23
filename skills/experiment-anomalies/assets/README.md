# 合成示例素材（全部虚构）

本目录所有文件都是**虚构合成样例**，由脚本或人工构造，仅用于演示 `experiment-anomalies` skill 的输入格式与运行方式，
不代表任何真实实验、真实材料或官方评分案例。请勿把它们当作真实测量数据或标准答案。

| 文件 | 用途 | 已知的人工注入特征 |
| --- | --- | --- |
| `sample_case.json` | 旧版最小 case 描述（case_id、inputs、options、output_contract） | 引用 `sample_readings.csv` 与 `sample_curves.json`（series 布局） |
| `sample_readings.csv` | 长表弯曲读数（time_s, sample, batch, channel, strain_ue） | S1/CH2 t=4 尖峰 +120 ue；S2/CH1 t=7,8,9 连续 3 点 800.0 疑似饱和；S2/CH2 t=5 缺测；S1/CH1 t=2 哨兵值 -999 |
| `sample_curves.json` | JSON series 布局（`{unit, series:{name:{x, y, ...}}}`） | C1 在 x=6 之后有 +25 kN 的阶梯变化；C2 只有线性增长与小噪声 |
| `sample_traces.json` | 计算实验风格的嵌套 JSON（多条带 `estimator`/`split` 的曲线轨迹 + 汇总记录 + 一条人工尖峰） | 轨迹 `trace_007` 在 `t=10` 注入 +400 的孤立尖峰；其余轨迹为线性趋势 + 周期噪声 |
| `sample_mixed_case.json` | 混合材料 case（CSV + 嵌套 JSON，含契约别名与未知字段） | 引用 `sample_readings.csv` 与 `sample_traces.json`；`output_contract` 含 `possible_causes`、`follow_up_experiments` 等别名 |

运行方式（把 skill 安装到 `/skills/weekly-skill` 时，全部虚构）：

```bash
# 新版主入口：零参数读 /input/case.json 写 /app/output/result.json；也可显式指定素材
python3 -B /skills/weekly-skill/scripts/analyze.py auto \
  --case /skills/weekly-skill/assets/sample_mixed_case.json \
  --outdir /tmp/ea_demo_out --workdir /tmp/ea_demo_work
python3 -B /skills/weekly-skill/scripts/analyze.py check \
  /tmp/ea_demo_out/result.json /skills/weekly-skill/assets/sample_mixed_case.json

# 旧版入口保持兼容
python3 -B /skills/weekly-skill/scripts/anomaly_audit.py run \
  /skills/weekly-skill/assets/sample_case.json /tmp/ea_legacy_out
python3 -B /skills/weekly-skill/scripts/anomaly_audit.py verify \
  /tmp/ea_legacy_out/result.json /skills/weekly-skill/assets/sample_case.json
```

注意：case 里的 `inputs` 写的是相对文件名，解析器会相对 case 文件所在目录解析它们；`analyze.py` 还会自动发现同目录与 `--workdir` 下的其它材料。
