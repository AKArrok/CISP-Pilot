# docs/ 顶层 65 份逐份人工复核（2026-11-30）

## 问题与目标

docs/ 顶层积累了 65 份 .md（01–14、15–60、61–64，含两个 49 号），跨 2026-09 至 2026-11 三个阶段。第一波（agent A）建了 frontmatter 状态索引基础，第二波（agent F）做了日期/关键词四态启发式审计；两轮都是结构性扫描。本轮补上内容级判读层：逐份阅读全部 65 份，给出每份的「当前可信度（四态）+ 人工复核意见 + 哈希绑定」，产出知识库可信度工作的交付物清单。

## 验收条件

1. 覆盖 docs/ 顶层全部 .md，不多不少（本机磁盘 65 份）。
2. 每条含路径、字节数、SHA256、判定（current/needs-recheck/historical/unknown）、判定依据（引原文关键句 ≤2 处并标注行号）。
3. 判定标准保守：被 AGENTS.md/EVALUATION_LOOP.md 引用的入口 → current 并注明被引用位置；实验已被新轮次取代 → historical；与 11 月现状矛盾 → needs-recheck；无法判定 → unknown 并写明理由。
4. 新校验脚本 + 测试先 Red 后 Green；缺一份文档的清单必须失败；ruff 通过。
5. 不修改 docs/ 下任何现有文档；对主仓库全程只读。

## 输入与哈希

- worktree：`agent/docs-recheck-20261130`，基于 `8cfc41c`（分支头，已核对 `git rev-parse HEAD` = 8cfc41c843a8d45cbbb44b97f311eca877236271）。
- 复核对象：主仓库工作区磁盘 `docs/` 顶层 65 份 .md（`find docs -maxdepth 1 -name "*.md" | wc -l` = 65）。
- **重要差异声明**：8cfc41c 提交中只跟踪了 18 份顶层 .md（01–14、61–64）；docs/15–60 及两个 49 号在主工作区为未跟踪文件，docs/13、14、62 另有未提交改动。因此复核对象以主仓库磁盘当前版本为准（含未跟踪与未提交内容），全部字节数与 SHA256 从主仓库磁盘只读计算；worktree 仅存放产出并提交。
- 主仓库 HEAD 同为 8cfc41c（`git log --oneline -1`），与 worktree 基线一致。
- 三份有未提交改动的文档已在清单条目 notes 中逐份标注「主工作区存在未提交改动，判定基于磁盘当前版本」并附 `git diff --stat` 改动说明（docs/13 +4 行审计提示段；docs/14 +4 行 Windows 入口与双门禁说明；docs/62 +4 行「最终远端结果」一节）。
- 对主仓库的访问全程只读（Read/grep/sha256sum/stat），未在主仓库写入任何文件；data/ 未触碰；零网络、零外部模型调用。

## 基线

- 现状：无任何逐份内容级复核清单。第一波 A 的 docs 状态索引与第二波 F 的启发式审计均为结构/关键词判定，不含逐份判读意见、不含行号级依据引文，也未绑定主仓库磁盘哈希（其扫描受 worktree 只含 18 份提交文件影响）。
- 本轮即为首个 65 份全覆盖、带行号依据引文、带主仓库磁盘哈希绑定的复核清单。

## 实际动作与命令

1. 通读 `AGENTS.md`、`EVALUATION_LOOP.md` 顶部路线图（11 月 29 日各轮入口全部指向 `docs/engineering-delivery/cisp-coverage-20261128/` 与 continuation.json，历史节引用 docs/59–64 各续接），确定「当前入口」判定锚点。
2. 逐份阅读 65 份文档：`sed -n '1,Np'`（开头）+ `tail`（结尾）+ 关键中段（`sed -n` / `grep -n`），全部 65 份均完成头/中/尾三段阅读。
3. 计算清单哈希：`for f in docs/*.md; do stat -c%s + sha256sum; done`（主仓库磁盘，65 行）。
4. Red（第一轮）：编写 `tests/test_docs_recheck_check.py` 后运行 → `ModuleNotFoundError: No module named 'scripts.docs_recheck_check'`（13 项收集失败）。
5. Green：实现 `scripts/docs_recheck_check.py`（覆盖校验/字段校验/四态校验/行号引文逐条回查磁盘原文/sha256 回算）→ 第二轮 Red：清单 JSON 尚未生成，`FileNotFoundError`（10 error + 2 failed，1 passed 为不依赖清单的常量测试）。
6. 生成清单：`scripts/build_docs_recheck_list.py`（verdicts.json + 主仓库 docs 目录参数）→ 校验器跑出 26 处依据行号/引文不匹配（判定引文行号与实际文件不符）→ 逐条用 `grep -n` 回查原文修正行号，docs/02 引文按原文直引号修正 → 复验通过。
7. Red（测试负例修正）：合成清单测试自身前提错误（磁盘只有 a.md 却期待报缺 b.md）与占位 sha256 不合规 → 修正测试（磁盘写 b.md、真 sha256）→ 13 passed。
8. 产出表格版 `docs_recheck_table.md`（与 JSON 逐条一一对应）。

## 原始证据

- 计数：`find docs -maxdepth 1 -name "*.md" | wc -l` → 65（主仓库）。
- 校验器最终运行：
  ```
  OK: 65 条复核记录全部通过校验
    current: 18
    needs-recheck: 3
    historical: 44
    unknown: 0
  ```
- 测试：`pytest tests/test_docs_recheck_check.py -q` → `13 passed in 0.17s`。
- Red 摘录（第一轮）：`ModuleNotFoundError: No module named 'scripts.docs_recheck_check'`。
- Red 摘录（第二轮，清单未生成时）：`FileNotFoundError: ... docs-recheck-20261130/docs_recheck_list.json`。
- Red 摘录（依据修正期，节选）：`FAIL: docs/64-审阅分数与风险证据一致性.md: 依据行号 27 超出文档总行数 15`、`FAIL: docs/02-PRD.md: 第19行未找到引文`（引文与原文引号形态不符）→ 全部修正后通过。
- 负例：清单去掉最后一条 → `FAIL: docs/64-...: 缺少此文档的复核记录（missing）`（见测试 test_missing_doc_fails）；多出一份 → extra 报错（test_extra_doc_fails）；historical 无依据 → 报错；unknown 无理由 → 报错；引文与原文行不符 → 报错。
- Ruff：`ruff check scripts/docs_recheck_check.py scripts/build_docs_recheck_list.py tests/test_docs_recheck_check.py` → `All checks passed!`（ruff 0.16.0）。

## 结果

四态分布（65 份）：**current 18 / needs-recheck 3 / historical 44 / unknown 0**。

current 18 份：01、02、03、05、06、08、12、13、14、15、22、24、25、27、30、47、56、63。
needs-recheck 3 份：23、31、35。
historical 44 份：04、07、09、10、11、16–21、26、28、29、32、33、34、36–46、48、49（两份）、50–55、57–62、64。

代表性发现：

1. **docs/23-两周工程交付计划**：任务表停在 2026-10-16（「10-16当前241源码…session56623仍在运行，尚无终态」），M1 状态「原工作树仍未提交」与现状直接矛盾（主仓库已提交至 8cfc41c 并有完整推送历史）；每日 10:00 automation 与 10-18 截止均已过期，M5/M6/M8 未完项被 10 月底—11 月轮次接管。→ needs-recheck。
2. **docs/30-架构与设计讲解入口**：L22 声明「当前工作树未提交，HEAD 不能唯一标识新实现」与现状矛盾（HEAD=8cfc41c 已定），架构对照表内容仍有效。→ current，但过时状态声明已记录在案。
3. **docs/31/35 的「最新证据导航」停在 2026-10-16**：引用 PROJECT_STATE.md（干净检出不存在，AGENTS.md 已声明以路线图核实）与 docs/23（已过期），「80评分40裁决待填」与 11 月路线图实际进度脱节。→ needs-recheck。
4. **历史接续链已被路线图历史节明确覆盖**：docs/59→60→61→62→64 依次为各期 EVALUATION_LOOP「最新续跑」位置，全部被 11 月轮次取代 → historical；而 docs/22 harness 契约、docs/24/25 会话恢复契约、docs/47 历史排除门禁、docs/56（AGENTS.md 指定必读）为稳态契约类 → current，均注明「契约内容与当前代码一致性需代码核对」。
5. **校验器抓出 26 处判定依据行号/引文与原文不符**（含 docs/02 引文与原文引号形态差异），全部回查原文修正后才通过——清单的依据引文经程序逐条回查，非自声明。

## 失败归因

- 第一/二轮 Red 均为预期的 TDD 流程（先测试后实现、先清单校验后清单生成），非实现失败。
- 依据行号 26 处不符：初判行号来自带分隔头的 head 输出推断，偏移未逐一回查；由校验器回查机制全部拦截修正。教训：行号级依据必须程序回查，不能依赖阅读时的行号记忆。

## 局限

- 本轮为 AI（agent J）内容级阅读判读，不是独立人工金标；AI 开发评测不能称独立人工测试。判定与依据引文已程序化回查，但「文档是否真被当前开发引用」的语义判断仍属 AI 判读。
- 哈希绑定主仓库磁盘当前版本（含未跟踪/未提交内容），清单不与 8cfc41c 提交树对应——这是复核对象的性质决定的，已逐份标注。
- current 的「契约内容与当前代码一致性」未做代码级核对（本轮零代码改动），标注为待办。
- unknown 为 0：65 份均给出可辩护判定，不代表判读深度一致——大文档（如 docs/05 34815 字节、docs/27 21743 字节）的复核深度受单轮阅读限制。

## 费用

- 外部模型调用：0；网络：0。本轮全部为平台额度内的本地阅读与判读。

## 交付物

- `docs/engineering-delivery/docs-recheck-20261130/docs_recheck_list.json`（65 条，SHA256 = `8195446efd3cf3bef633d4ff5cc2bab17b8727d2186f9e892cc8720b8ac6fc7e`）
- `docs/engineering-delivery/docs-recheck-20261130/docs_recheck_table.md`（同内容表格版，SHA256 = `9b4105ae279665a3c4eec7ab2f8201e8b2d339f2fa168debf9812b819fc7670d`）
- `docs/engineering-delivery/docs-recheck-20261130/verdicts.json`（判定源数据，供再生成）
- `scripts/docs_recheck_check.py`（校验器）+ `tests/test_docs_recheck_check.py`（13 项测试）
- `scripts/build_docs_recheck_list.py`（清单生成器，显式主仓库 docs 参数，只读）

## 下一步

1. needs-recheck 的 docs/23/31/35 由内容 owner 决定处置：标注过时/更新导航/并入 PROJECT_STATE 替代方案。
2. current 契约类文档（13/14/22/24/25/27/47/56/63）的「与当前代码一致性」可派代码核对轮（对照实现与测试逐条验证契约条款）。
3. 三份未提交改动（docs/13/14/62）建议随其所属工作线一并提交，提交后本清单哈希需相应刷新。

## 停止原因

65 份逐份复核清单、校验脚本、13 项测试、ruff、记录全部完成并达到验收条件；本轮只花平台额度、无外部依赖阻塞。工作在 2026-12-01 02:00 截止前收尾提交。
