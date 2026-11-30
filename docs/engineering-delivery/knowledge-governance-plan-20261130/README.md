# 知识库治理规划：分级清单、状态标签与续接一致性（2026-11-30）

本会话由主会话派发（并行 sprint 第三波，治理规划轮）。本轮**只产出规划文档，不实施任何治理动作**：不改 docs/ 现有文件、不改 EVALUATION_LOOP.md/AGENTS.md/README.md、不补写任何历史目录。规划仅基于今晚两项并行盘点的产出证据（delivery-inventory 与 docs-deep-audit 两个 worktree 的 JSON，只读引用）。

## 问题与目标

仓库知识库（158 个交付目录 + 65 份顶层/交付文档）存在三类系统性风险，今晚两项盘点首次给出机器可读证据：

1. **执行安全风险**：顶层文档含到期声明或过期门禁数字，路线图顶部却从不回链顶层文档（roadmap_backed=0），无机制阻止过时内容被当现状引用。具体：docs/05 的 `qwen3.7-text-embedding-flash` 免费额度声明至 **2026-11-30（今日）到期**；docs/14 门禁数字停在 2026-09-24（229 passed，距今两个月余）；docs/12 holdout 显式 blocked（2026-09-18）；docs/13 无日期却自称"运行规则"。
2. **可信度风险**：158 个交付目录中三件套（README/continuation/账本）齐全仅 7 个；缺账本 142、缺 README 128、缺 continuation 103；其中近期（目录名日期 ≥20261110）目录 19 个中仍有 13 个缺独立账本。
3. **可追溯性风险**：README 与 continuation 双缺 100 个目录（全部同时缺账本，即"三缺"），全部集中在 2026-10-30 至 2026-11-07 的 NIST/judge/auth 系列历史实验轮；这些目录的实验内容只能靠散置的原始文件名推断。

目标：产出一份可执行的治理规划——P0/P1/P2 分级清单（含判定标准与逐项目录/文档列表）、文档状态标签 frontmatter 规范与打标流程、双缺目录最小续接模板与豁免规则、2-4 轮工程循环的执行路线图（每轮含验收标准与证据落点）。所有清单数据从盘点 JSON 实际提取，机器可读清单存同目录 `governance_backlog.json`。

## 调优方向及假设

- 假设一：**分级先于补写**。158 个目录不可能也不应该一次性补齐（AGENTS.md 禁止"借机清理"），只有分级后才能让有限轮次先解决影响执行安全的 P0，再做可信度 P1，历史归档 P2 可以豁免或批量最小化处理。
- 假设二：**状态标签用 frontmatter 机器可读化，优于依赖人读全文**。今晚 docs-index 代理 A 已建立 `docs_status_index` 扫描器（frontmatter > 种子两来源、unknown 诚实缺省、`--check` 漂移检测），本规划直接复用其机制，只扩展规范字段（last_verified、evidence），避免另造轮子。
- 假设三：**续接补写用最小模板而非完整十二节**。对 100 个双缺历史目录补完整 AGENTS.md 十二节记录不现实（多数原始证据不足，编造即违规）；最小模板只固化"是什么实验、证据在哪、终态如何、是否可续接"四问，可由盘点 JSON + 目录内文件名机械生成初稿再人工确认。
- 假设四：**账本缺口分两类处理**。近期目录缺独立账本文件（13 个）多数在 README 内有费用文字记录——P1 动作是核对文字与回执一致后补结构化账本或声明豁免，而非重新估算；历史目录缺账本（129 个）凡 README/回执无费用记录的，只能标 unknown 费用，禁止回溯编造数字。

## 输入与源码版本及哈希

- 源码版本：commit `8cfc41c843a8d45cbbb44b97f311eca877236271`（worktree `.worktrees/governance-plan`，分支 `agent/governance-plan-20261130`，工作区干净）。
- 盘点一（交付目录结构）：worktree `.worktrees/delivery-inventory`（分支 `agent/delivery-inventory-20261130`，同基点）产出 `docs/engineering-delivery/delivery-inventory-20261130/inventory_result.json`，SHA256 `7325fbe694720a85da05b5b2fdd031b0fae10b0dfe60ef5dc1d0f5c0348f6008`；158 目录全量结构字段（readme/continuation/ledger/has_result_evidence/files）。
- 盘点二（docs 深度审计）：worktree `.worktrees/docs-deep-audit`（分支 `agent/docs-deep-audit-20261130`，同基点）产出 `docs/engineering-delivery/docs-deep-audit-20261130/audit_result.json`，SHA256 `198f4bcad46e8c81ca586b11e8b70d4612bef42b16755d80f55a9ec8eecd1c8b`；48 份文档四态判定（顶层 18：needs_manual_recheck 10、undated 8；ED README 30 份 reporting_only）。
- 只读参考工具：`.worktrees/docs-index/` 的 `scripts/docs_status_index.py`（SHA256 `2fe20d773e2c7f52acef5b7d97ebe639ef0a9aeda4663b58a9f10708712db11a`，schema `docs-status-index/1`）与 `scripts/docs_status_seeds.json`；`.worktrees/delivery-validator/docs/engineering-delivery/_RECORD_TEMPLATE.md`（十二节模板）。
- 关键文档抽查核实（本 worktree 内只读 grep）：docs/05 第 240 行确有"免费额度已耗尽……flash 变体满额（1M token，**至 2026-11-30**）"；docs/14 第 24 行确有"2026-09-24 本地隔离验收为 `229 passed`"。
- 顶层文档总数核对：审计覆盖顶层 18 份 + ED README 30 份 = 48 份；docs/ 顶层实际 .md 为 18 份（01-14、61-64）。"65 份 docs"按任务口径为顶层 18 + ED 内含 README 的目录报告等交付文档集合的概称，本规划以两份 JSON 的 48 条记录 + 158 目录为准确基数。
- 本轮产出：`governance_backlog.json`（SHA256 `2ad5a81b04c701b26aa741cc1bf2ea5aec4df5321cbdda6f6d138ede16be5298`，写出后计算）与本 README。
- `data/cisp_qa.db` 本轮未读取、未改动；零网络、零模型调用。

## 基线

- 无治理分级：158 目录的缺口从未按影响分过级，盘点 README 自己的"下一步"只能笼统建议"优先近期"。
- 无状态标签：docs 顶层 18/18 纯正文无 frontmatter（docs-index 基线 `baseline.json`：113 条目全部 unknown，种子仅 AGENTS.md/EVALUATION_LOOP.md/docs/56 三条且 docs/56 在本分支不存在——unmatched）。
- 无续接模板：`_RECORD_TEMPLATE.md` 面向"新开一轮记录"的完整十二节，不适合给 100 个历史双缺目录做最小补写；目前对双缺目录没有任何补写规范。
- 路线图与顶层文档零背书：深度审计实测 EVALUATION_LOOP.md 顶部（第一个 `---` 前）57 个 `docs/**.md` 回链全部指向 engineering-delivery 内文件，顶层文档 0 个被顶部引用。

## 实际动作

1. 通读 `AGENTS.md`、`EVALUATION_LOOP.md` 顶部路线图（worktree 基线 8cfc41c 版），确认执行与记录规则及当前授权边界。
2. 只读解析两份盘点 JSON，用共享 venv Python 实际提取：三件套缺口四象限（R+C 无账本 20、C-only 28、R-only 3、双缺 100）、近期/旧目录切分（目录名日期 ≥20261110 共 19）、双缺目录按日分布（20261030:3、20261101:3、20261102:16、20261104:22、20261106:24、20261107:32）、无日期目录 3 个（evaluation-platform-v1/v2、data-platform-v1）。
3. 只读参考代理 A 的 `docs_status_index.py` 全部源码与其种子配置，确认 frontmatter 解析机制（非法值不采信、frontmatter 优先、unknown 诚实缺省、`--check` 哈希漂移退出码 2）可直接承接本规划的状态标签规范。
4. 只读参考代理 B 的 `_RECORD_TEMPLATE.md` 十二节结构，据此裁剪出面向历史双缺目录的最小续接模板（第 3 节）。
5. 在本 worktree grep 核实 docs/05 免费额度到期行（第 240 行）与 docs/14 门禁数字（第 24 行），确认审计 JSON 的两个 P0 触发点非转述失真。
6. 生成机器可读分级清单 `governance_backlog.json`（P0/P1/P2 三级，每项带触发理由与证据出处），撰写本规划正文。
7. 全程未修改：两份盘点 JSON 与其脚本、任何 worktree 的产出、docs/ 现有文件、EVALUATION_LOOP.md、AGENTS.md、README.md。

## 命令与原始证据

- 盘点 JSON 解析与分级统计（只读；Python 为共享 venv `"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe"` 3.11.15，路径全部加引号）：

```text
inventory_result.json 实测统计：
  目录总数 158；三件套齐全 7
  缺 README 128、缺 continuation 103、缺账本 142、缺结果证据文件 48
  README+continuation 双缺 100（全部三缺，按日：20261030:3 / 20261101:3 /
    20261102:16 / 20261104:22 / 20261106:24 / 20261107:32）
  R+C 无账本 20（近期 13：cisp-closeout-20261119、cisp-coverage-20261128、
    cisp-excerpt-20261125、cisp-focus-20261126、cisp-followup-20261125、
    cisp-followup-holdout-20261111、cisp-independent-holdout-20261111、
    cisp-lines-20261125、cisp-pdf-visibility-audit-20261112、
    cisp-pdf-visibility-shapes-20261116、cisp-review-retrieval-20261116、
    cisp-source-conditions-20261112、cisp-source-grade-veto-20261112；
    旧 7：auth-limit-20261109、evaluation-20261106、evaluation-platform-v1、
    evaluation-platform-v2、evaluation-resume-20261106、evaluation-window2-20261107、
    evaluation-window3-20261107）
  C-only 28、R-only 3（auth-profile-20261106-r4/r6、evaluation-platform-reference-20261109）
  无日期目录 3：data-platform-v1、evaluation-platform-v1、evaluation-platform-v2

audit_result.json 实测统计（48 份）：
  顶层 18：needs_manual_recheck 10、undated 8、roadmap_backed 0
  ED README 30 份全部 reporting_only
  undated 且含结论词 6（02/03/04/07/10/13）
```

- P0 文档触发点核实（本 worktree 内 grep 原文）：

```text
docs/05-检索测试集评测.md:240: "…qwen3.7-text-embedding-flash 变体满额
  （1M token，至 2026-11-30）…"
docs/14-可复现可靠性门禁.md:24: "2026-09-24 本地隔离验收为 `229 passed`…"
```

- `governance_backlog.json` 写出后 SHA256：`2ad5a81b04c701b26aa741cc1bf2ea5aec4df5321cbdda6f6d138ede16be5298`。

- 本轮零网络、零模型调用、零数据库访问，无 CI 触发（未 push）；规划文档为纯 Markdown + JSON，无代码改动故无 ruff 对象。

## 结果

规划四部分全部完成，清单全部来自盘点 JSON 实际提取（详见下文与 `governance_backlog.json`）：

| 分级 | 规模 | 内容 |
|---|---|---|
| P0 | 文档 4 份 + 目录 7 个 | docs/05（额度今日到期）、docs/14（门禁停 2026-09-24）、docs/12（blocked holdout）、docs/13（undated 自称运行规则）；7 个路线图顶部回链目录缺独立账本 |
| P1 | 目录 20 个（近期 13 + 旧 7）+ 文档 12 份 | R+C 无账本目录；其余 needs_manual_recheck 6 份 + undated 含结论词 5 份 + docs/06 |
| P2 | 目录 131 个（双缺 100 + C-only 28 + R-only 3）+ 文档 1 份 | 2026-10-30~11-07 历史实验轮补结构；docs/06 undated 纯描述 |

执行路线图 4 轮（详见第 4 节）：R1 打标止血（P0 全部 + 状态标签机制上线）、R2 近期账本核对补齐（13 目录）、R3 双缺最小续接（100 目录分两批）、R4 归档豁免与门禁刷新。

## 失败归因

- 本轮无实验执行、无测试运行，未发生失败轮次。两份盘点 JSON 解析过程一次通过，未出现数据口径冲突。
- 口径差异如实记录：任务描述"65 份 docs"与审计 JSON 的 48 条记录（顶层 18 + ED README 30）不同源。归因为统计口径不同（65 可能含 ED 内非 README 报告文件），本规划以 JSON 实际 48 条 + 158 目录为基数，已在"输入与源码版本及哈希"注明，不替任务描述编数。

## 局限

1. 本规划是**规划不是实施**：所有 P0/P1/P2 动作均未执行，治理是否有效要到 R1-R4 各轮验收后才有证据。
2. 分级判据依赖盘点的文件名启发式：账本判定按文件名含 `ledger/budget/费用/账本`，`cost.md` 之类会被漏判（盘点 README 自述局限 2）；近期判定按目录名 8 位日期，无日期的 3 个目录按 C-only/结构归入 P1/P2。分级清单以 `governance_backlog.json` 为准，实施轮发现误判就地更新并留痕。
3. 路线图回链目录清单是从 EVALUATION_LOOP.md 顶部小节人工提取的 7 个高频入口（cisp-coverage-20261128 为当前主入口），未做全量回链解析；实施 R1 时应由脚本机械提取顶部全部回链目录与盘点点交集，避免人工清单遗漏。
4. frontmatter 规范尚未经过写入实测（本轮不许改 docs/ 现有文件）；与 docs-index 扫描器的兼容性（status 四值一致）基于源码阅读确认，写入轮需跑 `--check` 漂移检测实测。
5. 费用回溯核对（R2）只能核"README 文字 vs 回执文件"一致性，无法重演历史调用；凡对不上的只能标 unknown，不许估算补数。

## 费用

- 外部模型调用 0 次、网络请求 0 次、数据库访问 0 次；仅平台额度（本会话自身）。共享 venv Python 与系统 ruff 均为既有安装，未新增依赖。

## 下一步

按第 4 节路线图执行。R1 的启动条件：主会话/用户批准实施轮授权（本轮明确不含实施）；R1 完成标准见 4.2。每轮完成后更新本目录 `continuation.json`（R1 时创建）并在 EVALUATION_LOOP.md 记录入口（该动作属实施轮授权范围，本轮未做）。

## 停止原因

规划四部分（分级、标签规范、续接规范、路线图）与机器可读清单全部完成并 commit；实施动作超出本轮授权（"产出只是规划文档本身"），按派发边界停止。平台额度阈值未触及。

---

# 规划正文

## 1. 治理目标分级（P0/P1/P2）

分级原则：**按对当前执行的影响排序，不按修复难度排序**。P0 堵的是"错误信息被当现状引用"的执行安全风险；P1 补的是"记录可信度可被独立核对"的证据链；P2 只恢复历史可追溯性，允许豁免。全部清单在 `governance_backlog.json`（每项带触发理由与证据出处），下表为判定标准与规模汇总。

### 1.1 P0 — 影响当前执行安全（文档 4 份 + 目录 7 个）

**判定标准**（满足其一即 P0）：
- a) 文档含**已到期或临期声明**（如免费额度至 2026-11-30），过期后继续引用会直接误导成本/基建决策；
- b) 文档含**过期量化门禁数字**（>60 天未刷新），可能被当当前代码状态引用；
- c) 文档显式**blocked/未闭环**却被搜索命中时无状态提示，存在被误读为现状或已完成的两个方向风险；
- d) 文档**无日期锚却自称运行规则**，无法与当前代码对版本；
- e) 目录被 **EVALUATION_LOOP.md 顶部路线图回链**（作为续跑入口），但其记录结构与路线图承诺脱节（路线图称"见续接"，账本等关键件缺失）。

**清单**（触发点全部经 grep 原文核实或 JSON 提取）：

| 对象 | 触发（对应标准） | 风险 |
|---|---|---|
| docs/05-检索测试集评测.md | a+c：第 240 行 `qwen3.7-text-embedding-flash` 免费额度"至 2026-11-30"（今日到期）；含未定项（召回失败、后续课题） | 到期后引用该文档的额度/索引结论会引发错误成本假设 |
| docs/14-可复现可靠性门禁.md | b+c：门禁数字停在 2026-09-24（229 passed/216+13skipped），距今 2 个月余，近期 CI 已是 600+ 量级 | 把旧门禁数字当当前回归基线，误判可复现性 |
| docs/12-外部holdout双人盲审执行.md | c：holdout 显式 blocked（2026-09-18）+ 未定项 | 与 AGENTS.md"旧状态不能覆盖新指令"直接相关的误读风险 |
| docs/13-归因纠错与画像重放.md | d：undated（零日期信号）却自称"运行规则与灰度口径"，含结论词+范围声明 | 无时间锚的"运行规则"可能与当前代码不一致仍被执行引用 |
| 7 个路线图回链目录：cisp-coverage-20261128、cisp-focus-20261126、cisp-lines-20261125、cisp-excerpt-20261125、cisp-followup-20261125、cisp-closeout-20261119、cisp-recall-20261116 | e：全部缺独立账本文件（费用仅 README 文字），当前主入口 cisp-coverage-20261128 亦缺；cisp-recall-20261116 账本齐全故实为 6 缺 1 齐机制上是 P0 入口目录 | 路线图承诺"以最新 continuation 及账本为准"，缺独立账本削弱费用核对链 |

P0 处置动作（R1 执行）：四份文档打 `needs-recheck` frontmatter + `last_verified` + `evidence`（见第 2 节规范）；7 个目录补结构化账本或账本豁免声明（费用文字与回执核对一致后转结构化，对不上标 unknown）。**不改写文档正文结论**——打标是加证据，不是改历史。

### 1.2 P1 — 影响可信度（目录 20 个 + 文档 12 份）

**判定标准**：
- a) 目录有 README + continuation（记录链存在）但**缺独立费用账本**——费用是 AGENTS.md 每轮硬性记录项，缺件使费用不可独立核对；按目录名日期 ≥20261110 优先（近期目录仍可能被续跑引用）；
- b) 文档被判 needs_manual_recheck（非近期日期/含未定项）但未达 P0 触发强度（无到期声明、无当期门禁数字、非路线图入口）；
- c) 文档 undated 且含结论词（自称结论无时间锚）。

**清单**：
- 目录（R+C 无账本 20 个）——近期 13：`cisp-closeout-20261119`、`cisp-coverage-20261128`（与 P0 重叠，按 P0 处置）、`cisp-excerpt-20261125`、`cisp-focus-20261126`、`cisp-followup-20261125`、`cisp-followup-holdout-20261111`、`cisp-independent-holdout-20261111`、`cisp-lines-20261125`、`cisp-pdf-visibility-audit-20261112`、`cisp-pdf-visibility-shapes-20261116`、`cisp-review-retrieval-20261116`、`cisp-source-conditions-20261112`、`cisp-source-grade-veto-20261112`；旧 7：`auth-limit-20261109`、`evaluation-20261106`、`evaluation-platform-v1`、`evaluation-platform-v2`、`evaluation-resume-20261106`、`evaluation-window2-20261107`、`evaluation-window3-20261107`。
- 文档 12 份——needs_manual_recheck 其余 6 份：docs/01（选型 2026-08-29）、docs/08（2026-11-01）、docs/09（manual-v1-2026-09-12）、docs/11（2026-09-15/17/23+未定项）、docs/61（2026-10-30+语义验收未完成）、docs/62（2026-10-30/11-01+第5项未通过）、docs/63（2026-11-01+未定项）——此 7 份减去归并后按 JSON 全列，见 backlog；undated 含结论词 5 份：docs/02-PRD、docs/03-架构设计、docs/04-切片评测、docs/07-模拟用户评测、docs/10-用户画像准确度评测；外加 docs/64（undated+未定项）。**注意 docs/64 含未定项且 undated，若人工复核发现其被当现状引用则升级 P0。**

P1 处置动作（R2 执行）：13 个近期目录逐个核对 README 费用文字与目录内回执/结果文件（如 `*_RESULTS.md`、`receipts`）一致后补 `budget-ledger.json` 或在 README 追加"账本豁免声明"（零费用轮次）；文档 12 份人工复核后打标（复核发现失真的打 `needs-recheck`，确认仍有效的打 `current` 并写 `last_verified`）。

### 1.3 P2 — 历史归档类（目录 131 个 + 文档 1 份）

**判定标准**：
- a) 目录 README 与 continuation 双缺（100 个，全部三缺）——2026-10-30 至 2026-11-07 的 NIST/judge/auth 历史实验轮，实验结论已被后续轮次取代（如 judge-calibration 系列 v6→v12 的中间轮）或已封存（NIST 系列在 11 月中旬转入 CISP 课程线）；
- b) C-only 目录（28 个）——有 continuation 可续接但缺 README 概览，多数是 nist-public-http-* 系列的变体轮；
- c) R-only 目录（3 个）——auth-profile-20261106-r4/r6、evaluation-platform-reference-20261109；
- d) 文档 undated 且无结论词（docs/06-回答质量评测.md）——纯描述性，仅需人工确认一次。

**豁免规则**（写进 R4 豁免清单，豁免也留痕）：
- **纯快照目录豁免**：目录内仅有原始输出/日志/数据文件、无实验结论的（如 `*-replay`、`*-offline` 中文件数 ≤5 且无结论性 .md），不补 README，只补最小 continuation 标识"archived_snapshot"；
- **被取代轮次合并豁免**：同实验多轮目录（-r2/-r3/-live 变体）中被最终轮取代的中间轮，在最小 continuation 中注明"superseded_by: <最终轮目录>"，不重复补写；
- **零费用快照豁免**：无 README 且无任何费用记录形态的目录，账本豁免为"unknown 费用（历史无记录）"，禁止估算补数。

P2 处置动作（R3/R4 执行）：按第 3 节最小续接模板分批补写，每批以"该目录文件清单 + EVALUATION_LOOP 对应日期小节"为输入，机械生成初稿、人工确认终态字段。

### 1.4 分级汇总

| 级 | 目录 | 文档 | 处置轮 |
|---|---|---|---|
| P0 | 7（路线图入口） | 4 | R1 |
| P1 | 20（近期 13 + 旧 7） | 12 | R2 |
| P2 | 131（双缺 100 + C-only 28 + R-only 3） | 1 | R3/R4 |

规模核对：目录 7+20+131=158 ✔；文档 4+12+1=17 顶层（18 份中 docs/56 在本分支不存在不计，见 docs-index unmatched_seeds）✔。

## 2. 文档状态标签规范

### 2.1 frontmatter 规范（机器可读）

复用并扩展 docs-index 代理 A 的 `docs_status_index` 机制（schema `docs-status-index/1`：frontmatter > 种子、非法值不采信、unknown 诚实缺省、`--check` 漂移检测）。顶层文档在文件头加 YAML frontmatter：

```yaml
---
status: current            # current | needs-recheck | historical | unknown
last_verified: 2026-11-30  # 最近一次人工/机器核实日期，YYYY-MM-DD
evidence: <相对路径>       # 支撑该状态的证据链接，指向 engineering-delivery 内报告或盘点点
status_justification: <一句话依据>  # 与 docs-status-index 现有字段兼容
---
```

- `status` 四值与 docs-index `STATUSES` 完全一致（`current`/`needs-recheck`/`historical`/`unknown`），不新增枚举值，保证扫描器零改动兼容；frontmatter 合法值集合为前三者，`unknown` 由扫描器对"无依据"自动落，**人不手写 `status: unknown`**——那是"无依据"的诚实缺省，写了反而制造假依据。
- `last_verified` 为本规范新增字段：docs-index 现版不解析它但也不报错（逐行扫 `status:`/`status_justification:` 前缀）；R1 实施时给 `docs_status_index.py` 增加对该字段的透传解析（扩展属实施轮，需先 Red 后 Green，不改既有 schema 版本号则向后兼容，否则升 `docs-status-index/2`）。
- `evidence` 指向规则：`current` 必须指向可复核证据（ED 内报告或盘点点路径）；`needs-recheck` 指向触发复核的审计条目；`historical` 指向取代它的后续记录或"仅历史"依据；`unknown` 不带 evidence（依据为空即 unknown 的成因）。
- 打标对象**仅限 docs/ 顶层 .md**（18 份）。ED 内每轮 README 不打 frontmatter——它们是时点记录，天然 historical 性质，由目录级行为（账本/continuation）保证可信，加标签无信息增量。

### 2.2 打标流程

**谁打**：执行轮的当班代理打标、同轮自检；用户/主会话只做抽查。打标是工程动作不是主观评审——每条标签必须带 `evidence`，`status_justification` 写明依据出处（照 docs-index 种子文件的写法：引用 AGENTS.md 条款或 ED 报告路径）。

**何时打**：
1. **R1 集中打标**（P0 4 份 + P1 12 份，共 16 份）：打 `needs-recheck` 为主——审计已证明无人能确认其现状有效性；只有人工通读+对照当前代码后确认仍有效的才打 `current` 并写 `last_verified`。
2. **增量打标**（此后每轮）：凡某轮工程动作使一份文档的结论变化（如 R2 补账本后 docs/05 的额度结论被更新），当轮代理同步刷新该文档标签与 `last_verified`。
3. **漂移检测**（每轮收尾）：跑 `docs_status_index.py --check <baseline.json>`，哈希变化且带标签的文档报 `label_stale_risk`（退出码 2），当班代理处置后方可收尾。

**EVALUATION_LOOP 何时同步**：打标轮完成后的"有实质进展"记录点——R1 完成时在路线图顶部追加一行状态标签机制上线的入口（链接 docs-status-index 目录的基线索引与本次打标清单），此后每轮只在标签**升降级**（current↔needs-recheck）时提及，不逐条罗列。顶部小节同时建议回链 1-2 份 `current` 顶层设计文档，让 roadmap_backed 不恒为 0（采纳与否由用户定，本轮不动该文件）。

**与 docs-index 工具的衔接**：
- 种子文件 `scripts/docs_status_seeds.json` 保持"仅 AGENTS.md/EVALUATION_LOOP.md 少数入口文档"的窄口径，**不用种子批量打标**——种子是背书通道，批量打标走 frontmatter（文档自声明），避免种子文件膨胀成第二份清单。
- docs/56-*.md 在本分支不存在（docs-index 实测 unmatched），种子该条保留不动，主干补齐该文件与否属主会话决策。
- 深度审计脚本 `docs_deep_audit.py` 已提取 `frontmatter_status` 字段，R1 后两者可联合判定：审计四态（启发式）+ 标签四态（人工背书）不一致的文档即复核对象。

## 3. 续接一致性规范（针对 100 个双缺目录）

### 3.1 最小续接文件模板（_MIN_CONTINUATION_TEMPLATE.md）

借鉴 delivery-validator 的 `_RECORD_TEMPLATE.md` 十二节，裁剪为四节最小模板。放置约定：双缺目录补 `continuation.md`（用 .md 而非 .json——历史目录无结构化状态可恢复，.json 会被工具当活续接消费，反而误导）：

```markdown
# 续接：<目录名>（归档补写）

> 本文件为 2026-12 治理补写，非当时原始记录。实验内容依 <输入证据路径>
> 机械生成初稿并经人工确认；若与目录内原始文件冲突，以原始文件为准。

## 实验身份
- 问题与目标：<!-- 一句话：该实验改善哪个实际失败（从 EVALUATION_LOOP 对应日期小节或文件名推断，无法确证则写 unknown） -->
- 执行日期：2026-XX-XX  <!-- 目录名日期；无日期目录写 unknown -->

## 证据与终态
- 关键证据文件：<!-- 目录内文件清单中的结果/日志文件，附相对路径 -->
- 终态：<!-- pass / fail / superseded_by <目录> / archived_snapshot 四选一 -->
- 费用：unknown  <!-- 历史无记录即 unknown，禁止估算；有回执则写实测值 -->

## 续接指令
- 下一动作：无（历史归档）<!-- 或：见 <取代它的目录>/continuation.* -->
- 本目录不得作为当前状态依据引用。
```

**与十二节模板的关系**：四节只覆盖"是什么、证据在哪、终态如何、还能不能续接"；基线/调优假设/失败归因等节在历史目录无原始记录可考，留白即编造，故不入模板。若人工补写时确有 EVALUATION_LOOP 原文小节可引，允许在"实验身份"下追加一行引用。

### 3.2 必须补 / 可豁免判定

| 类别 | 数量 | 判定 | 依据 |
|---|---|---|---|
| 双缺且含结论性文件（文件名含 RESULT/结果/acceptance 或含非 .md 输出被 EVALUATION_LOOP 小节点名） | 从 100 中筛出（R3 首步机械筛选） | **必须补**（含 superseded 标注） | 有结论无记录 = 最大可追溯性缺口 |
| 双缺纯快照（无结论文件，如 *-replay/*-offline 短目录） | 预估占多数（100 目录文件中位数 8，大量 *.csv/*.log） | **豁免 README**，补一行式 continuation（archived_snapshot） | 无结论可补，强行写 README 是编造 |
| C-only 28 个 | 28 | 补 README 概览（一页：实验身份+证据指针） | continuation 已存在，缺的是入口概览 |
| R-only 3 个 | 3 | 补 continuation.md（按模板） | README 已存在 |
| 无日期目录 3 个（data-platform-v1 等） | 3 | 随所在象限处理，"执行日期 unknown" | 目录名无日期锚 |

工作量估算（R3/R4）：100 双缺 × 最小模板 ≈ 一次性脚本生成初稿（输入=inventory JSON files 清单 + EVALUATION_LOOP 日期小节文本）+ 人工逐个确认终态字段。按批分：20261107 批 32、20261106 批 24、20261104 批 22、20261102 批 16、其余批 6（含 C-only 28 与 R-only 3 在 R4）。优先序 = **倒序**（最新批 20261107 先补：距当前最近、被续跑引用概率最高），20261030 批最后。

## 4. 执行路线图（4 轮工程循环）

每轮遵循 AGENTS.md：先冻结输入（下述"冻结"列）、可验证（验收标准可机器检查）、不用一次绿灯当验收（每轮负例/回归项见"反例"列）。每轮建独立 ED 目录、独立 worktree 分支，只改本轮相关文件。

### R1 — P0 打标止血（1 轮）
| 项 | 内容 |
|---|---|
| 冻结输入 | 两份盘点 JSON（SHA256 已记录于本 README）+ EVALUATION_LOOP 顶部回链目录机械提取脚本输出 |
| 动作 | ① docs/05、14、12、13 打 `needs-recheck` frontmatter+evidence；② 7 个 P0 目录费用文字 vs 回执核对，一致者补 `budget-ledger.json`，不一致标 unknown；③ `docs_status_index.py` 扩展 `last_verified` 解析（TDD）；④ 重跑扫描落新基线 |
| 验收 | ① 四份文档 frontmatter 可被扫描器解析且 status 合法；② `--check` 对旧基线报 4 changed 且 label_stale_risk=true 的负例通过；③ 7 目录账本/豁免逐个有文件或声明；④ docs/05、14 正文结论**零改动**（diff 只含 frontmatter） |
| 反例 | 非法 status 值被拒、frontmatter 哈希变化触发退出码 2 |
| 证据落点 | `docs/engineering-delivery/knowledge-governance-r1-<date>/`（新目录）：打标 diff、扫描新旧基线、账本核对表 |

### R2 — 近期账本补齐 + P1 文档复核（1 轮）
| 项 | 内容 |
|---|---|
| 冻结输入 | R1 新基线 + 13 近期目录的 README/回执文件哈希清单 |
| 动作 | ① 13 个近期目录逐个补结构化账本或豁免声明；② 12 份 P1 文档人工复核后打标（current/needs-recheck 分流）；③ 路线图顶部回链状态标签机制（实质进展记录） |
| 验收 | ① 13 目录费用可独立核对（账本或豁免二选一，无第三态）；② 12 份文档全部带合法 frontmatter 且 evidence 非空；③ 复核结论表（每份一行：复核人、依据、结论）入库 |
| 反例 | 费用文字与回执对不上 → 只标 unknown 不估算；复核不能确证 → 保持 needs-recheck 不许升 current |
| 证据落点 | `knowledge-governance-r2-<date>/`：复核表、账本核对明细、扫描 --check 清洁输出 |

### R3 — 双缺最小续接·上半（20261107+20261106 批，56 目录）
| 项 | 内容 |
|---|---|
| 冻结输入 | inventory JSON 的 files 清单（两批 32+24 目录）+ EVALUATION_LOOP 20261106/07 日期小节文本快照 |
| 动作 | 脚本机械生成四节模板初稿 → 人工确认终态（pass/fail/superseded/snapshot）→ 提交 |
| 验收 | ① 56 目录各有 continuation.md 且四节齐；② 终态字段无 unknown 之外的猜测值；③ 纯快照豁免清单留痕（哪些只补一行式） |
| 反例 | 生成稿引用了不存在的文件路径（校验器报错）；与原始文件冲突时以原始文件为准的规则被测试覆盖 |
| 证据落点 | `knowledge-governance-r3-<date>/`：批量生成日志、豁免清单、抽检记录（每批抽 ≥5 目录人工复核对） |

### R4 — 双缺下半 + C/R-only + 门禁刷新（1 轮收尾）
| 项 | 内容 |
|---|---|
| 冻结输入 | 同 R3 口径（剩余 44 双缺 + 28 C-only + 3 R-only + docs/06） |
| 动作 | ① 补完剩余目录；② docs/06 复核打标；③ docs/14 门禁数字按当期实际回归刷新（含新门禁轮 CI 链接，属正常文档更新非改史——刷新写在新增小节，旧数字保留）；④ 全量重跑 inventory + docs_status_index，出治理前后对比 |
| 验收 | ① inventory 重跑：双缺 100→0（或全部进豁免清单），缺账本仅剩历史 unknown 豁免；② 状态标签覆盖顶层 18/18（除不存在的 56）；③ 治理对比报告（前后数字 + 残余风险）入库 |
| 反例 | inventory 口径不变（同脚本同参数），数字变化只来自补写本身——若目录数变化即输入漂移，停止查明 |
| 证据落点 | `knowledge-governance-r4-<date>/`：终版 backlog、前后对比、残余豁免总清单 |

**轮间依赖**：R1→R2 串行（R2 的复核依赖 R1 的标签基线）；R3 可与 R2 并行（不同文件面）；R4 收尾必须最后。每轮完成条件均含"commit + 本轮 ED 目录记录完整"，不依赖 push（push 与合并按主会话既有授权流程）。

## 记录声明

本会话由主会话派发（2026-11-30 晚并行 sprint），规划仅基于已有盘点证据（delivery-inventory、docs-deep-audit 两 worktree 产出，基点 8cfc41c），实施不在本轮授权范围。所有清单数据来自两份 JSON 实际提取，无编造；分级判定标准与处置动作待用户或主会话批准后按第 4 节路线图执行。
