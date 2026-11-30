# 并行 Sprint 2026-11-30 基线快照（监督代理 D，阶段 1）

本文件由监督代理 D 于阶段 1（验收开始前）写入，作为 A/B/C/E 四个并行子代理完成后的独立验收比对基线。阶段 2 验收时以本文件数值为唯一比对基准；若实际状态与本文件冲突，以本文件为准判定是否发生越界改动。

## 1. 快照时间与角色

- 快照时间：2026-11-30 22:54:21 至 22:56:36（Asia/Shanghai，+0800）
- 采集环境：Windows 10（win32 10.0.26300 x64），Git Bash
- 采集者：监督代理 D（独立验收层，不写业务代码；本轮仅花平台额度，零 DeepSeek/外部模型调用）
- 主会话并行派出：A（docs 机器可读状态索引）、B（交付记录模板+完整性校验器）、C（三组开放案例候选清单冻结准备）、E（路线图/账本一致性只读审计）；主会话负责最后合并与 EVALUATION_LOOP.md 更新。

## 2. 主仓库版本状态

- 主仓库目录：`D:/Users/ASUS/Desktop/学习资料/代码/CISP`
- 当前分支：`codex/nist-evaluation-20261030`
- HEAD commit：`8cfc41c`（完整哈希 `8cfc41c843a8d45cbbb44b97f311eca877236271`，提交信息 "Run course evidence selection through the chat application"，作者 AKArrok，2026-11-30 20:38:11 +0800）
- 该 commit 同时是本轮四个并行 worktree 的统一基点（见第 5 节）。

## 3. 用户未提交改动（禁改清单）

`git status --porcelain` 中已跟踪修改（`M` 开头）共 **13** 个文件，全部为用户已有未提交改动，对 A/B/C/E 及监督代理 D 均为禁改。逐条列出（`core.quotepath=false` 可读名）：

1. `.gitignore`
2. `EVALUATION_LOOP.md`
3. `README.md`
4. `docs/13-归因纠错与画像重放.md`
5. `docs/14-可复现可靠性门禁.md`
6. `docs/62-审阅校准与结构化来源集成.md`
7. `docs/engineering-delivery/cisp-coverage-20261128/continuation.json`
8. `docs/engineering-delivery/evaluation-window3-20261107/continuation.json`
9. `docs/engineering-delivery/integration-20261030/continuation.json`
10. `docs/engineering-delivery/nist-mixed-quality-20261104/continuation.md`
11. `docs/engineering-delivery/nist-quality-20261104/continuation.json`
12. `tests/run_ci_suite.py`
13. `tests/test_auth_profile_audit.py`

说明：`docs/engineering-delivery/*/continuation.*` 形式的路径即上述第 7–11 条；阶段 2 验收时按本清单逐一核对。

未跟踪（`??`）条目共约 **803** 个，为历史实验产物与用户文件，不计入禁改清单，包括：

- `.pytest-*` 临时目录约 34 个（pytest 缓存/临时输出，不列明细）
- 根目录散落历史/用户文件约 18 个（如 `PROJECT_STATE.md`、`HANDOFF-20261020.md`、`uv.lock`、`career-claim-ledger.json`、`面经-CISP-QA.md`、`简历提升-CISP-QA.md`、`导学-CISP-QA.md`、`前置知识八股-CISP-QA.md`、`tutorial.md`、若干八股/面经笔记与导出脚本等）
- 其余为 `docs/`（约 480）、`evaluation/`（约 206）、`tests/`（约 49）、`scripts/`（约 16）下的未跟踪历史文件

另：`git status` 扫描时对 `.complex-probe-test-tmp/`（Permission denied）与 `.venv/lib64/`（Function not implemented）两条目录产生只读警告，属环境既有现象，非本轮改动。

## 4. 默认库与运行环境

- 默认库：`data/cisp_qa.db`
- **基线 SHA256：`3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`**
- 文件大小 3,256,320 字节，修改时间 2026-09-15 19:36（采集时 `ls -la` 所示）。
- 该哈希与最新账本 `docs/engineering-delivery/cisp-coverage-20261128/continuation.json` 的 `default_db_sha256` 字段一致，说明自 11-29 轮以来默认库未被改动。本轮全程只读，A/B/C/E 声称不碰 `data/`；阶段 2 验收时用本哈希复核，任何不一致即判 fail。
- 共享 venv：`D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe`，**Python 3.11.15**（pytest 9.1.1 可用；该 venv 内无 ruff 模块，ruff 使用系统 PATH 中的 `C:/Users/ASUS/miniconda3/Scripts/ruff`，版本 0.16.0）。

## 5. Worktree 分支与基点

`git worktree list` 输出（2026-11-30 22:56:36，5 条记录）：

| 路径 | HEAD | 分支 | 基点核对 |
|---|---|---|---|
| 主仓库 `D:/Users/ASUS/Desktop/学习资料/代码/CISP` | 8cfc41c | codex/nist-evaluation-20261030 | — |
| `.worktrees/docs-index` | 8cfc41c | agent/docs-index-20261130 | 与基点 8cfc41c 一致，暂无自身提交 |
| `.worktrees/delivery-validator` | 8cfc41c | agent/delivery-validator-20261130 | 与基点 8cfc41c 一致，暂无自身提交 |
| `.worktrees/freeze-prep` | 8cfc41c | agent/freeze-prep-20261130 | 与基点 8cfc41c 一致，暂无自身提交 |
| `.worktrees/ledger-audit` | 8cfc41c | agent/ledger-consistency-audit-20261130 | 与基点 8cfc41c 一致，暂无自身提交 |

补充说明：

- 基点要求为 `8cfc41c`，四个 worktree 全部检出该 commit，符合要求。
- `.worktrees/ledger-audit` 由 E 在快照采集期间（约 22:54）自行创建完成并注册到 git worktree list，分支 `agent/ledger-consistency-audit-20261130` 已存在；创建行为与其任务书一致（"若不存在，E 会自行创建"）。
- 采集时四个 worktree 分支均无自身提交（`git diff 8cfc41c..<branch> --name-only` 为空），A/B/C/E 工作尚在进行中；阶段 2 验收时要求各分支出现且仅出现其自身提交。
- 主仓库 `agent/*` 分支共 4 条，与上表一一对应，无多余 agent 分支。

## 6. 阶段 1 声明

- 本文件及同目录 `ACCEPTANCE_CHECKLIST.md`、后续 `VERDICT.md` 是监督代理 D 在主仓库唯一允许新建/写入的内容。
- 除上述目录外，本代理不修改任何文件，不 commit、不 push、不创建分支、不动任何 worktree 的内容（对 A/B/C/E 的 worktree 只读）。
- 本轮零网络、零模型调用、零 DeepSeek 费用；仅平台额度消耗。
- 快照命令均为只读（`git rev-parse` / `git branch` / `git worktree list` / `git status --porcelain` / `git log` / `git diff <base>..<branch> --name-only` / `sha256sum` / `python --version` / `ls`），未写库、未建索引、未运行测试。
