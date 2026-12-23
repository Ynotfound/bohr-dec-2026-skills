# writing-context：科研写作｜语境判别：AI 特征是否构成编辑问题

- slug：`writing-context`
- challenge id：`ai-53cb5f80`
- 目录：`skills/writing-context/`（`SKILL.md`、`references/`、`scripts/`、`assets/`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`，共 20 个文件）
- 运行环境：Python 3.10+ 标准库，离线、确定性，无第三方依赖，无网络调用

## 好任务

**任务是什么。** 给定一篇 Word 稿件和脚本标出的候选表达（黄色高亮或候选清单，含 id、原文片段、脚本 trigger），逐一判定它在语境中是否构成编辑问题：`应修改` 还是 `应保留`，并给出观察到的表达特征、语境功能、可回查的原文依据与处理方向。不重写原文，不扩大候选范围。

**为什么值得做。** 论文编辑与作者最常遇到的困境不是“看不出 AI 痕迹”，而是“看得出痕迹却分不清该不该改”：脚本按词表命中“值得注意的是”“首先…其次…最后”“显著低于”“因此…应当…”“无需伦理审查”，但其中相当一部分承载着定义、方法顺序、统计显著、否定对照、证据与结论边界、伦理声明。机械按命中修改会破坏学术信息（严重伤害），一律保留又放过真正的空泛包装与越界处方。这个任务把“形式触发 ≠ 清单命中 ≠ 应修改”落成可评分、可复核的二元判定。

**为什么可评。** 输出契约明确（外层 `case_id`/`result`/`evidence`/`status`/`uncertainties`，每条判断含特征、功能、依据、处理方向）；判定只有两个严格取值；依据可回查原文；处理方向必须写明保留什么。评分可同时考察二元正确率、语境功能与依据质量、编辑边界保护与结构化交付。

**适用面。** 医学/公共卫生综述、生态与环境论文、社会学与人文学论证、英文学术写作；也可复用于导师审稿、期刊编辑初审与写作课程反馈。

## 好作品

**核心设计一句话。** 用“确定性语境工作表 + 透明规则透镜 + 语境复核决策 + 契约装配 + 交付前自查”五段流水线，把 Word 锚点、段落/句级语境与保护功能信号整理成可审计的 worksheet，由模型或编辑在其中做最终二元判定，再由脚本装配带 `case_id` 的 `result.json` 并用 `check`/`verify` 拦截越界与不确定输出。

**工作流。**

1. `wctx.py inspect <case.json>`：概览稿件、候选、范围、说明、契约。
2. `wctx.py context <case.json> --out /app/work/worksheet.json`：定位锚点（精确 → 归一化 → 模糊 → 偏移提示 → 高亮兜底），切句，列出 AI 形式 F1–F8、保护功能 P1–P13（强/弱、是否落在候选跨度或同句）、`trigger_check`、`scope`（in_scope/locked/out_of_scope）、规则透镜 `lens`（建议 + 置信度 + 依据 + 提示）。
3. 语境复核并写 `decisions.json`：回答“它在句中干什么 / 删了会损失什么 / 保护内容是否在跨度内 / trigger 是否复现 / 是否在范围内”，覆盖 lens 的不当建议。
4. `wctx.py build`：按 `output_contract` 映射到 `result.json`，自动补齐统一外层字段；缺候选、非法 verdict、字段不全或清单外 ID 时降级 `status` 为 `部分完成` 并写入 `uncertainties`；改写稿字段置 null。
5. `wctx.py check`：20 余项 finding 代码（high/medium/low），覆盖契约缺字段、ID 错配、二元 verdict、证据未回原文或跨段、锁定/超范围判修改、受保护功能被判修改、处理方向整段重写风险、未声明保留内容、保留项功能空泛、状态虚报等；存在 high 时退出码 1。
6. `wctx.py verify`：重新构建并与 `result.json` 做字节比对。

**模块。** `wc_docx.py`（stdlib 解析/生成 docx 与黄色高亮）、`wc_io.py`（案例读取与稿件兜底）、`wc_io_candidates.py`（候选/范围/说明/契约归一）、`wc_features.py`（双语特征与保护目录、trigger 核对）、`wc_context.py`（定位、分句、范围核对、透镜）、`wc_build.py`（契约装配）、`wc_check.py`（自查）、`wc_demo.py`（演示与基线）、`wctx.py`（CLI）。规则说明见 `references/rules.md`，结构与 finding 代码见 `references/contract.md`。

**边界与异常处理。** 非法 JSON/缺文件以退出码 2 给可读错误；稿件缺失或解析失败给 warnings，不编造原文；候选无 quote 仅有高亮时按高亮顺序定位（要求候选清单按文档顺序）；重复 ID 自动加后缀；锁定段与超范围段落不得判修改；`trigger_check.reproduced=false` 提示形式误触发；超长或缺失字段不会虚报 `成功`。

**自测。** `tests/test_writing_context_skill.py` 共 21 个用例（打包与仓库卫生、docx 往返与错误信息、六种稿件形态、候选/范围/说明/契约解析、五种定位方式、特征与 trigger 检测、小案例透镜规则、样例工作表、契约装配、缺失降级、非法/未知/重复/字段不全、clean check、五组违规检出、CLI build/check/verify 往返与退出码、坏输入、demo 基线），全部通过。

## 好效果

以下数字全部来自本仓库合成样例的实际自测（`python -B scripts/wctx.py demo --out <dir>` 与 unittest）。**自造样例，不代表官方评分。**

样例 S01（虚构的医学/公共卫生叙述性综述《午睡时长与老年人认知功能》，18 段、12 个候选、其中 1 段锁定声明）上各方法的二元判定正确数：

| 方法 | 正确数 | 错误候选 | 说明 |
| --- | --- | --- | --- |
| 朴素：脚本命中即判应修改 | 4/12 | S01-3、S01-4、S01-5、S01-6、S01-7、S01-8、S01-9、S01-12 | 把方法顺序、样本量门槛、统计显著、测量互证、证据边界、研究议程、锁定声明全部误伤 |
| 朴素：一律应保留 | 8/12 | S01-1、S01-2、S01-10、S01-11 | 放过引言拔高、强调外壳、总结包装与社区处方 |
| 仅按同段保护词判保留 | 10/12 | S01-2、S01-9 | 保护词不在候选跨度内但同句有否定时误判保留；把未来研究议程句误判保留 |
| 规则透镜 lens（规则输出，未经语境复核） | 11/12 | S01-9 | F8 规范断言字面命中“未来研究应优先采用纵向设计…”，但实为研究议程，需语境复核改判保留 |
| 本 Skill 决策流程（语境复核后 decisions） | 12/12 | 无 | 覆盖 lens 的 S01-9；处理方向均声明必须保留的受保护内容 |

其他自测指标：

- 交付自查 `check`：`high=0 medium=0 low=0 total=0`；`result.status` 为“成功：12/12 候选已判断（应修改 4，应保留 8）”；`verify` 与重新构建的 `result.json` 字节一致。
- docx 往返：用候选跨度生成 12 处黄色高亮，解析回读 12/12 与候选原文一致；只含 base64 docx 与高亮顺序、没有 quote 的 docx-only 案例 12/12 定位，lens 建议与文本版 12/12 一致。
- 样例中体现的语境要点：S01-2 只改强调外壳“值得注意的是”，必须原样保留同句“并非越长越好”“可能呈倒U形”；S01-4 的 trigger 为程度拔高词但同段未复现，实际是纳入范围与样本量门槛；S01-6 高亮不含句首“此外，”，不扩大候选；S01-12 位于锁定声明段。

**复现命令**（在 skill 目录下）：

```bash
python -B scripts/wctx.py demo --out /app/work/demo
python -B -m unittest discover -s tests -p "test_writing_context_skill.py" -v
```

（unittest 命令在包含 `tests/` 与 `skills/writing-context/` 的仓库根目录执行；本仓库自测时由 `tests/test_writing_context_skill.py` 通过 `sys.path` 定位 `skills/writing-context/scripts`。）

**已知限制与未决点。**

1. 特征目录与 lens 是透明启发式，不替代语境判断：lens 在合成样例上仍有 1 处误判（研究议程 vs 实践处方）；跨学科术语、反讽或高度领域化的表达可能需要通过 `--config` 的 `extra_protected`/`extra_flags` 增补。
2. 仅解析 `.docx`（`w:highlight` 黄色与 `w:shd` 黄色底纹）、段落列表、纯文本、json/csv 候选清单；不解析 PDF、修订跟踪、批注或图片中的文字。无 quote 而仅靠高亮顺序定位时，假设候选清单按 Word 文档顺序排列。
3. 合成样例 S01 为虚构且规模小（12 候选），标签由作者自定，只用于演示方法差异与回归测试，不代表官方评分或真实稿件分布。
4. 语境复核由调用方模型或编辑完成，本 Skill 不含训练模型，不保证不同模型给出相同 `decisions.json`；脚本层（worksheet、build、check、verify、demo）完全确定性。
5. 规则目录以中英文常见学术表达为主，少数边界（如跨句指代、引文内的反讽）无法仅靠正则识别，遇到时应在 `uncertainties` 中标注并人工复核。
