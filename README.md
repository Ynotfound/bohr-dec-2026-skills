# 玻尔 AI 产品挑战赛 · 2026 年 12 月赛作品集

这里收录为玻尔「AI 产品挑战赛」2026 年 12 月赛（`bohr-product` / `period=2026-12`，学术效率主题）制作的 Skill 作品。每个子目录对应一道独立赛题，可被 Agent 直接加载使用；各作品只依赖 Python 3.10+ 标准库、离线运行、确定性输出，并附带自造的合成示例与回归测试（自造样例不代表官方评分）。

This repository collects text-only skill entries authored for the December 2026 Bohrium AI Product Challenge (`bohr-product`). Each directory under `skills/` is a self-contained skill (Python standard library only, offline, deterministic) with synthetic demos and regression notes.

## 目录

| 赛道 | Skill | 题目 | 题目说明 |
| --- | --- | --- | --- |
| 实验设计 | [`experiment-plans`](skills/experiment-plans/SKILL.md) | Generating and Refining Experimental Plans | 把研究目标转成可检验假设、可操作变量、对照、设备材料、排期预算、参数区间与风险预案，并对候选实验方案做规则校验与自动修订。用于生成、比较或迭代实验方案，核对预算、机时、库存、设备量程与有限参数域，输出带变更记录、证据… |

## 使用方式

把对应的 `skills/<name>/` 目录作为 Skill 挂载（评测环境路径为 `/skills/weekly-skill`），阅读其 `SKILL.md` 了解接口、脚本用法与输出契约。

## 测试

```sh
python -B -m unittest discover -s tests -v
```

## 许可

MIT，见 [LICENSE](LICENSE)。
