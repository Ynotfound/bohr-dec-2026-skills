# reading-nanopubs 提交说明

## 好任务
论文阅读常把整段话当作结论，难以核对原文与数值。本技能把论文材料拆成原子声明，
绑定逐字证据偏移并导出结构化纳米出版物；本地可复现，不依赖网络。

## 好作品
- 结构精简：SKILL.md、SUBMISSION.md、references（rules、contract）、assets（虚构样例
  与期望投影）、scripts 三个脚本（nano_io、nano_core、nanopubs），仅用标准库，可从
  任意目录离线运行。
- 能力完整：inspect / prepare / run / verify / compare / demo 六个子命令，17 个受控
  关系；检查覆盖逐字证据、偏移、数值支撑、主语继承、模糊限定、重复与报告空白。
- 可复核：verify 重算并对比声明、计数、契约字段与纳米出版物关联；demo 拒绝覆盖非空
  目录；输入错误返回可读 error 信息且不暴露 traceback。

## 好效果
自造样例，不代表官方评分。
- 单元测试 25 项全部通过（tests/test_reading_nanopubs_skill.py）。
- 虚构样例 demo 实测：Skill 12 条原子声明（朴素基线 4 条）；atomic_ratio 1.0 对 0.0；
  median_evidence_ratio 0.2824 对 1.0；evidence_verbatim_ratio 1.0；
  source_completeness_ratio 1.0；qualifier_bearing_ratio 0.6667 对 0.0；verify_ok 与
  gold_match 均为 true。
- 确定性：重复运行输出逐字节一致（UTF-8、无 BOM）。
