# 合成示例素材（全部虚构）

本目录所有文件都是**虚构合成样例**，由脚本或人工构造，仅用于演示 `experiment-anomalies` skill 的输入格式与运行方式，
不代表任何真实实验、真实材料或官方评分案例。请勿把它们当作真实测量数据或标准答案。

| 文件 | 用途 | 已知的人工注入特征 |
| --- | --- | --- |
| `sample_case.json` | 一个最小 case 描述（case_id、inputs、options、output_contract） | 引用同目录的两个数据文件 |
| `sample_readings.csv` | 宽表式弯曲读数（长表：time_s, sample, batch, channel, strain_ue） | S1/CH2 t=4 尖峰 +120 ue；S2/CH1 t=7,8,9 连续 3 点 800.0 疑似饱和；S2/CH2 t=5 缺测；S1/CH1 t=2 哨兵值 -999 |
| `sample_curves.json` | JSON series 布局（{unit, series:{name:{x, y, ...}}}） | C1 在 x=6 之后有 +25 kN 的阶梯变化；C2 只有线性增长与小噪声 |

运行方式（把 skill 安装到 `/skills/weekly-skill` 时）：

```bash
python3 -B /skills/weekly-skill/scripts/anomaly_audit.py run \
  /skills/weekly-skill/assets/sample_case.json /tmp/ea_demo_out
python3 -B /skills/weekly-skill/scripts/anomaly_audit.py verify \
  /tmp/ea_demo_out/result.json /skills/weekly-skill/assets/sample_case.json
```

注意：`sample_case.json` 中 `inputs` 写的是相对文件名，`run` 会相对 case 文件所在目录解析它们。
