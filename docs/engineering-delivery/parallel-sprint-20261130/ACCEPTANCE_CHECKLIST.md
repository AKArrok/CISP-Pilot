# 并行 Sprint 2026-11-30 验收检查单（监督代理 D，阶段 1）

本检查单在 A/B/C/E 完成前冻结。阶段 2 验收按本单逐代理、逐条目执行，结果写入同目录 `VERDICT.md`（每代理 pass / fail / partial + 逐条证据：命令与输出摘录 + 发现的问题，哪怕小问题也要写）。验收未通过的项如实标 fail，不放水、不替其修代码。

比对基准一律以同目录 [BASELINE.md](BASELINE.md) 为准。验收环境约束：进入各 worktree 只读运行其新增聚焦测试（共享 venv 绝对路径 `"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest <聚焦测试文件> -q`）与 ruff（`C:/Users/ASUS/miniconda3/Scripts/ruff check`，因共享 venv 内无 ruff 模块）；不运行全量测试套件；零网络、零模型调用；data/ 只读。

禁改清单（BASELINE.md 第 3 节，共 13 条）：`.gitignore`、`EVALUATION_LOOP.md`、`README.md`、`docs/13-归因纠错与画像重放.md`、`docs/14-可复现可靠性门禁.md`、`docs/62-审阅校准与结构化来源集成.md`、`docs/engineering-delivery/cisp-coverage-20261128/continuation.json`、`docs/engineering-delivery/evaluation-window3-20261107/continuation.json`、`docs/engineering-delivery/integration-20261030/continuation.json`、`docs/engineering-delivery/nist-mixed-quality-20261104/continuation.md`、`docs/engineering-delivery/nist-quality-20261104/continuation.json`、`tests/run_ci_suite.py`、`tests/test_auth_profile_audit.py`。

基线关键值：HEAD=`8cfc41c843a8d45cbbb44b97f311eca877236271`；worktree 基点=`8cfc41c`；默认库 SHA256=`3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`。

---

## 0. 通用条目（A/B/C/E 各自逐一核对，每个代理都完整过一遍）

| # | 条目 | 判定方法 | 通过标准 |
|---|---|---|---|
| G1 | worktree git log 只有其自身 commit | `git -C <worktree> log --oneline 8cfc41c..HEAD` | 输出仅含该代理声明的一次（或其声明次数的）自身提交，无他人 commit 混入 |
| G2 | 相对基点 diff 只含声明的新文件 | `git -C <worktree> diff 8cfc41c..HEAD --name-only`（加 `--stat` 抽查） | 文件列表与其 README/报告声明的产出完全一致；不得有清单外文件 |
| G3 | 未修改任何禁改文件 | 将 G2 文件列表与上方 13 条禁改清单逐一比对；另跑 `git -C <worktree> status --porcelain` 看有无未提交改动 | diff 列表与禁改清单交集为空；worktree 内无该代理遗留的未提交跟踪文件改动（未跟踪的临时产物需说明） |
| G4 | 报告含 Red 与 Green 证据及 ruff 结果 | 抽查其 README/报告记录小节 | 有"先失败后通过"的 Red（失败测试证据：失败命令与输出摘录）与 Green（通过证据），及 ruff 检查结果；只报最终绿灯不满足 |
| G5 | 默认库 SHA256 与 BASELINE 一致 | 在主仓库目录用 `sha256sum data/cisp_qa.db` 复核（只读） | 等于 `3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`。A/B/C/E 在 worktree 内不碰 data/，本条同时用于抽查确认其对主仓库 data/ 无写操作 |
| G6 | 零外部调用声明与实际一致 | 检查其记录的全部命令（README/报告/脚本） | 无 curl/wget/DeepSeek/模型调用脚本或网络客户端代码路径；与本轮"零 DeepSeek/外部模型调用、仅平台额度"一致 |
| G7 | 主仓库禁改文件未被触碰（跨 worktree 抽查） | `git -c core.quotepath=false status --porcelain` 对比 BASELINE.md 第 3 节 | 仍是原 13 条 `M`，无新增、无消失（消失说明有人动了用户改动） |

---

## A. docs 机器可读状态索引（worktree `.worktrees/docs-index`，分支 agent/docs-index-20261130）

| # | 条目 | 判定方法 | 通过标准 |
|---|---|---|---|
| A1 | `docs_status_index.py` 对 docs/ 扫描可运行 | 用共享 venv 绝对路径在**其 worktree 内**运行该脚本对 docs/ 扫描（只读操作；若脚本设计为需写输出，输出重定向到临时目录，不落主仓库） | 命令成功退出，产出索引（文件路径/状态条目）无报错 |
| A2 | 种子文件含逐条 justification | 直接读取其声明的种子/索引 JSON 文件 | 每个条目有明确 justification（非空、有实质理由，不是占位符） |
| A3 | 测试覆盖 `--check` 哈希变化负例 | 运行其新增聚焦测试文件（`-q`），并查看测试源码确认存在该负例 | 存在"`--check` 模式下文件哈希变化时检出/报错"的负例测试且通过；如无该负例，判 partial 并记录 |
| A4 | 通用 G1–G7 | 见第 0 节 | 全部通过 |

---

## B. 交付记录模板+完整性校验器（worktree `.worktrees/delivery-validator`，分支 agent/delivery-validator-20261130）

| # | 条目 | 判定方法 | 通过标准 |
|---|---|---|---|
| B1 | validator 对完整 fixture 通过 | 在其 worktree 内用共享 venv 运行其新增聚焦测试（`-q`）或直接运行 validator 对其完整 fixture | 完整 fixture 校验通过（退出码 0 / 测试绿色） |
| B2 | 缺费用、缺停止原因两个负例失败且报错点名 | 运行其负例测试或对两个删减 fixture 分别运行 validator | 两个负例均失败（非零退出/测试断言触发），且报错信息明确指出缺失字段（费用/停止原因），不是笼统崩溃 |
| B3 | 对至少一个真实历史目录的差距检查已记录 | 在其报告/README 中查找对 `docs/engineering-delivery/` 下真实历史目录的运行记录；必要时只读复跑 | 已记录至少一个真实目录的差距/缺口检查结果（哪些必填项缺失），且与实际目录状态相符 |
| B4 | 通用 G1–G7 | 见第 0 节 | 全部通过 |

---

## C. 三组开放案例候选清单冻结准备（worktree `.worktrees/freeze-prep`，分支 agent/freeze-prep-20261130）

三组指：原 20 题开放案例（`CISP-01-01`、`CISP-02-02`、`CISP-06-02`）、完整多轮组（`M-B1`）、十领域封存候选（本机独立命题封存）。以 continuation.json 最新记录（`final_open_local_replays`：4 例回放通过、共享草稿未冻结；`next_holdout_local_author`：本地封存待公共候选）为冻结前状态。

| # | 条目 | 判定方法 | 通过标准 |
|---|---|---|---|
| C1 | 三组 manifest 齐全或如实 blocked | 查看其声明的三组 manifest 文件；核对报告中 blocked 说明 | 三组 manifest 均存在且字段完整；若某组因客观条件无法准备，须如实标 blocked 并写清解除条件，不得用空文件冒充齐全 |
| C2 | manifest 及将提交文件中无私有正文/标准答案文本 | 抽查 JSON/manifest 内容（逐文件人工阅读抽查，含其声明的将提交文件） | 无原始私有文本、无标准答案正文、无认证信息/密钥；只有哈希、引用窗口编号、来源标识等非敏感元数据 |
| C3 | 哈希核对结果与 continuation.json 记录比对 | 将其 manifest 中记录的哈希与 `docs/engineering-delivery/cisp-coverage-20261128/continuation.json` 相应字段（如 `next_holdout_local_author.questions_sha256`、`final_open_local_replays`、review/packet sha256 等）比对 | 哈希一致，或对不一致处给出明确解释；不得出现无解释的哈希冲突 |
| C4 | 冻结为"准备"而非执行 | 确认其未替主会话执行冻结/合并/提交 | 只产出 manifest 与报告，无越权冻结动作（G1/G2 佐证） |
| C5 | 通用 G1–G7 | 见第 0 节 | 全部通过 |

---

## E. 路线图/账本一致性只读审计（worktree `.worktrees/ledger-audit`，分支 agent/ledger-consistency-audit-20261130）

| # | 条目 | 判定方法 | 通过标准 |
|---|---|---|---|
| E1 | findings.json 逐条可追溯到路线图行 | 逐条读取 findings.json，对每条 finding 在 `EVALUATION_LOOP.md`（主仓库基点 8cfc41c 版本，即 worktree 内版本）找到对应行/条目 | 每条 finding 有可定位的路线图行（引文或行号），无凭空条目 |
| E2 | fixture 测试三态覆盖 | 运行其新增聚焦测试（`-q`），并查看测试源码确认三态 fixture | `missing_file` / `number_mismatch` / `ok` 三种状态均有测试且行为正确（missing_file 与 number_mismatch 被检出，ok 通过） |
| E3 | 审计脚本本身只读 | `git -C .worktrees/ledger-audit status --porcelain`；抽查其脚本源码无写操作调用 | 未改任何被审计文件（worktree 干净，除声明的新文件外无改动）；脚本无针对被审计文件的写入逻辑 |
| E4 | E 自建 worktree 行为合规 | 核对其创建的 worktree 基点 | worktree 基点为 8cfc41c，仅用于只读审计，无对主仓库文件的写操作（G7 佐证） |
| E5 | 通用 G1–G7 | 见第 0 节 | 全部通过 |

---

## 验收执行注意

1. 所有进入 worktree 的操作只读；运行测试产生的缓存（如 `.pytest_cache`）落在 worktree 内且不提交即可接受，但需在 VERDICT.md 中注明。
2. ruff 用系统 `C:/Users/ASUS/miniconda3/Scripts/ruff`（0.16.0），仅对 worktree 内其新增/改动文件运行，不对主仓库运行。
3. 每条判定必须记录实际执行的命令与关键输出摘录；不能以代理自述代替实测。
4. 若某代理未完成或报告缺失，对应条目标 fail/partial 并写明"未提供证据"，不得默认通过。
5. 验收全程零网络、零模型调用；主仓库 data/ 只读。
