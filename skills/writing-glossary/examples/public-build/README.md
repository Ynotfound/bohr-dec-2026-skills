# public-build：公开建表任务（自造样例）

本目录给出一个完整的 build 模式公开建表任务：`input.json` 是运行入口，引用 `brief.json`、`sources.json` 与 `source-cards/S1.md`–`S6.md`；`output/` 是用本 Skill 生成的 8 个输出，可用下方命令与单元测试逐字节复现。

## 任务设定（全部虚构）

- 领域：钠离子电池硬碳负极表征（虚构示例）；目标条数 4
- 6 条原始来源条目（4 篇虚构期刊 + 1 条网页入口 + 1 条实验笔记）按 DOI 去重后为 5 个作品：S2 与 S5 是同一论文的两个入口（S5 仅元数据）
- 证据门槛：collected 词条必须有全文、学术来源的逐字引文与中英对应
- 闭孔：仅一篇全文给出中英对照、无定义线索且无第二篇独立来源 → pending `gloss_without_definition`
- 孔径分布：S6 访问失败且题名包含该概念 → pending `access_failed`（题名只用于说明未取得，不能当引文）
- 钠离子扩散系数：仅有摘要 → pending `abstract_only`
- 比表面积：只在非学术实验笔记中出现 → pending `no_academic_source`

## 复现

    python -B -X utf8 scripts/tg_cli.py build --case examples/public-build/input.json --out examples/public-build/output
    python -B -X utf8 scripts/tg_cli.py verify --case examples/public-build/input.json --out examples/public-build/output

实测：4 collected / 4 pending / 5 sources / 10 evidence / 9 gloss pairs；自检 15/15 通过；naive 基线收录 7 条但仅 4 条有依据、3 条本应待补证。

自造样例，不代表官方评分。
