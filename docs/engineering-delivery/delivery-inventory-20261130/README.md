# delivery 目录全量结构盘点（2026-11-30）

## 问题与目标

`docs/engineering-delivery/` 下有约 160 个逐轮实验目录，是项目知识库的核心资产，但从未做过全量结构盘点：哪些目录缺 continuation、哪些缺费用账本、哪些只有 README、文件数量分布如何，一直没有机器可读的答案。本轮新增只读盘点脚本，产出目录级清单与缺口报告；与同日代理 B 的「单目录记录小节完整性校验器」互补：B 查单目录小节齐不齐，本轮查全仓结构缺口。

分工边界：本轮不读取文件内容、不判断记录质量，只盘目录结构。

## 验收条件

1. `scripts/delivery_inventory.py` 对 `docs/engineering-delivery/` 每个一级子目录输出：目录名、文件数、README 是否存在、continuation（.json/.md）是否存在、费用账本是否存在、结果/证据文件清单（非 .md/.json 附件附 SHA256）、git 跟踪状态（`git ls-files` 对比，未跟踪只标注不判罪）。
2. 先写 `tests/test_delivery_inventory.py` 跑出 Red，再实现脚本转 Green；测试用 tmp_path fixture 覆盖完整目录、缺 continuation、缺账本、含 untracked 文件四种形态。
3. 对真实目录运行一次，结果存入本目录 `inventory_result.json`（全量 JSON）与 `inventory_result.md`（汇总表）。
4. ruff 检查新文件通过。
5. 全程只读：不修改 `docs/engineering-delivery/` 下任何现有文件，不写库，零网络、零模型调用。

## 输入及哈希

- 仓库基线提交：`8cfc41c843a8d45cbbb44b97f311eca877236271`（worktree `.worktrees/delivery-inventory`，分支 `agent/delivery-inventory-20261130`）。
- 盘点根：worktree 内 `docs/engineering-delivery/`，一级子目录 158 个；顶层另有 2 个散置 json 文件（`flash-answer-rubric-v1.json`、`nist-new-controls-20261104-negative.json`），盘点半径只到一级子目录，散置文件不计入。
- `data/cisp_qa.db` 本轮未读取、未改动。
- 产出文件 `inventory_result.json` SHA256：`7325fbe694720a85da05b5b2fdd031b0fae10b0dfe60ef5dc1d0f5c0348f6008`（写出后计算）。

## 基线

现状：无全仓结构盘点。此前只能逐目录 `ls` 人工核对三件套是否齐全；对「缺 continuation 的目录有多少、缺账本的目录有多少」没有机器可读答案。本轮开始前 `scripts/delivery_inventory.py` 与对应测试均不存在。

## 实际动作与命令

1. 通读 `AGENTS.md`、`EVALUATION_LOOP.md` 顶部路线图，确认交付记录规范。
2. 抽查两个典型目录结构：`cisp-coverage-20261128`（近期完整目录：README + continuation.json + 多份 `*_RESULTS.md`）、`evaluation-platform-v1`（早期目录：README + continuation.json + IMPLEMENTATION/VALIDATION + 日志）。
3. TDD Red：先写 `tests/test_delivery_inventory.py`（7 个测试，tmp_path 内临时 git 仓库 fixture，覆盖完整目录、缺 continuation、缺 ledger、untracked 标注、顶层散置文件忽略、Markdown 汇总表、CLI 输出）。
4. Red 证据（命令 `python -m pytest tests/test_delivery_inventory.py -x -q`，Python 为 `.venv-win/Scripts/python.exe`，3.11.15）：

```
tests\test_delivery_inventory.py:12: in <module>
    from scripts.delivery_inventory import build_markdown_summary, scan_delivery_root
E   ModuleNotFoundError: No module named 'scripts.delivery_inventory'
!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!
```

5. 实现 `scripts/delivery_inventory.py`：`scan_delivery_root()` 扫一级子目录；`scan_directory()` 盘点单目录（README/continuation/ledger 判定、结果文件识别、非 .md/.json 附件 SHA256、untracked 对比）；`build_markdown_summary()` 渲染汇总表；CLI `--root`/`--out` 写 JSON+MD。判定口径：continuation 匹配 `continuation.json`/`continuation.md`；账本按文件名含 `ledger`/`budget`/`费用`/`账本`；结果文件按文件名含 `RESULT(S)`/`结果`。
6. 首轮 Green 前失败一次：测试期望完整目录文件数为 3，但 fixture 还写了 `RESULT.md`，实际 4。归因为测试期望值笔误，修正测试期望为 4（脚本无改动）。
7. Green（命令同上）：`7 passed in 2.49s`；收尾复跑 `7 passed in 2.45s`。
8. 真实运行（在本 worktree 内）：

```
python scripts/delivery_inventory.py --out docs/engineering-delivery/delivery-inventory-20261130/
```

9. ruff：`.venv-win` 内无 ruff 模块（`python -m ruff check` 报 `No module named ruff`，退出码 1），按协调者提示改用系统 ruff：

```
"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/delivery_inventory.py tests/test_delivery_inventory.py
All checks passed!   # ruff 0.16.0
```

## 原始证据（真实盘点统计）

- 目录总数：**158**（一级子目录；顶层 2 个散置 json 不计入）。
- 三件套（README/continuation/ledger）齐全：**7** 个——`cisp-citation-identity-20261111`、`cisp-course-preparation-20261111`、`cisp-course-real-20261111`、`cisp-recall-20261116`、`concise-regression-20261110`、`data-platform-v1`、`live-platform-four-20261110`。
- 缺口分布：缺 README **128**、缺 continuation **103**、缺费用账本 **142**；README 与 continuation 双缺 100 个；只有 README 三缺二 3 个；未见结果/证据文件（文件名无 RESULT(S)/结果）**48** 个。
- continuation 形态：`continuation.json` 30 个目录，`continuation.md` 25 个目录（其余 103 个目录两者皆无）。
- 账本形态：命中账本的 16 个目录中，`budget-ledger.json` 15 个，另有 `budget-baseline-comparison.json`、`budget-baseline.log`、`budget-repro.log` 各 1（含 `nist-mixed-quality-20261104` 等 9 个「有账本但三件套仍不全」的目录）。
- 文件数分布：1 个文件 4 目录、2–5 个 45、6–10 个 79、11–20 个 11、21–30 个 13、>30 个 6；最小 1、中位 8、最大 110（`evaluation-platform-v2`）。
- git 跟踪状态：本 worktree 基于 `8cfc41c`，delivery 下 1714 个文件全部已跟踪，含 untracked 文件的目录数为 **0**（该检测在 fixture 中用临时 git 仓验证，真实仓为 0 属预期）。
- 完整 JSON/MD 表见同目录 `inventory_result.json`、`inventory_result.md`。

## 结果

- 脚本、测试、真实运行产出、ruff 检查全部通过验收条件 1–5。
- 最大缺口是**费用账本**（142/158 缺），其次是 continuation（103/158 缺）与 README（128/158 缺）。早期目录（如 `auth-profile-20261106` 系列、`judge-calibration-20261030` 系列）普遍无 README/continuation/账本；近期 CISP 目录普遍有 README+continuation，但大多无账本文件。
- 盘点口径说明：缺三件套≠记录不合格——早期目录把记录写在 `IMPLEMENTATION.md`/`VALIDATION.md`/日志里（如 `evaluation-platform-v1`），费用可能记在统一账本而非目录内。本盘点只回答「结构上有没有」，不回答「内容好不好」。

## 失败归因

- 测试首轮 1 failed（file_count 3≠4）：fixture 另写 `RESULT.md` 造成，测试期望笔误，与脚本逻辑无关；修正后 7 passed。
- ruff 首选命令失败（venv 无 ruff）：共享 venv 未装 ruff，按协调者指示改用系统 ruff 0.16.0，不为此改 venv；实际命令已如实记录在上文。
- 两次失败均不涉及盘点逻辑或真实数据。

## 局限

1. 结构盘点不查内容质量：README 是否含必备小节、continuation 是否可解析、账本数字是否正确，均不在本轮范围（代理 B 的校验器覆盖单目录小节完整性，两者互补）。
2. 账本判定按文件名关键词，可能漏掉命名为 `cost.md` 之类不含关键词的账本文件；实际目录中 `budget-ledger.json` 是主流形态，误报风险低但非零。
3. 盘点半径只到一级子目录，不递归子目录，也不读文件内容（SHA256 仅对非 .md/.json 附件）。
4. 结果文件按文件名 `RESULT(S)/结果` 识别，`LOCAL_CLOSEOUT.md`、`FINAL_ACCEPTANCE_PREPARATION.md` 这类证据文件不计入 `result_files`（仍在 `files` 全量清单里）。
5. untracked 判定基于 worktree（干净检出 `8cfc41c`），主工作区可能有本地未跟踪文件，本盘点不代表主工作区状态。

## 费用

- 外部调用 0：零网络、零模型调用、零数据库写入。仅本机 Python/ruff/git 运行。

## 下一步

1. 与代理 B 的单目录校验器互补使用：本轮结构清单负责「哪些目录值得深入复查」（先看 7 个齐全目录与 100 个双缺目录），B 的校验器负责对选中目录查 README 小节完整性。
2. 对 103 个缺 continuation 的目录，可按时间线分批补写（优先近期仍活跃的目录；早期目录是否回补由用户决定）。
3. `inventory_result.json` 为机器可读全量清单，后续中台/脚本可直接消费；重跑命令见上文第 8 步。

## 停止原因

任务清单全部完成（脚本、测试 Red→Green、真实运行、ruff、记录、commit），本轮只花平台额度、零外部费用，无待批准的后续实验；盘点为只读操作，无需要恢复的运行现场。
