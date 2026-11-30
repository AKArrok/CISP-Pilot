# 8cfc41c 全量离线回归基线（本机 Windows）

日期：2026-11-30。代理：并行 sprint 第二波基线代理 G。本轮只建立基线，不修改任何产品代码、测试代码或配置文件。

## 问题与目标

并行 sprint 各实施代理只跑聚焦测试，仓库缺少「当前 HEAD 8cfc41c 在本机 Windows 的全量离线回归真实状态」。本基线在无本地资产的 git worktree 中复现 CI 形态的离线回归，如实记录每一条失败/跳过，作为 sprint 各项工作的回归对照起点。

验收条件：如实记录全量结果（不为绿而绿），逐条列失败与跳过及原因，给出本机 vs CI 形态对照，不修改任何代码。

## 输入及哈希

- 源码：HEAD `8cfc41c843a8d45cbbb44b97f311eca877236271`（"Run course evidence selection through the chat application"），worktree `D:/Users/ASUS/Desktop/学习资料/代码/CISP/.worktrees/regression-baseline`，分支 `agent/regression-baseline-20261130`，运行前工作区干净。
- Python：`D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe`，Python 3.11.15，Windows-10-10.0.26300-SP0（win32 x64），sqlite 3.53.1。
- worktree 不含 `data/`（.gitignore 忽略本地资产），即 CI 形态的「无本地资产」checkout；也不含主仓库 `.env`（该文件同样被忽略）。
- 主仓库默认库只读核对（本轮未执行任何写库脚本）：`data/cisp_qa.db` SHA256 `3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`。
- 零网络、零模型调用、外部费用 0。

## 基线（现状）

此前无 8cfc41c 在本机的全量离线回归记录。EVALUATION_LOOP.md 引用的最近完整 CI 是 46052236566，其基线为 `acfa9072fe09a979b01a056018dea7fc5f3b82ee`（见 docs/engineering-delivery/cisp-coverage-20261128/README.md 与 continuation.json），早于当前 HEAD，不能当作当前版本绿灯。

## 实际动作与命令

1. 全量离线 pytest（本基线主命令，加 `-p no:cacheprovider` 避免缓存写入，`PYTHONUTF8=1 PYTHONIOENCODING=utf-8` 避免子进程解码坑，见 docs/15）：

   ```
   PYTHONUTF8=1 PYTHONIOENCODING=utf-8 "D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" \
     -m pytest tests/ -q --basetemp "D:/Users/ASUS/Desktop/学习资料/代码/CISP/.worktrees/regression-baseline/.pytest-regression-baseline-20261130/" \
     -p no:cacheprovider
   ```

   退出码 0。结果 `717 passed, 12 skipped, 1 warning in 389.89s`。原始输出：`raw_pytest_output.txt`。

2. 同命令加 `-rs` 复跑一次以记录每条跳过原因（basetemp 用独立子目录 `.pytest-regression-baseline-20261130-skipcheck/`，跑完已删）：`717 passed, 12 skipped, 1 warning in 376.18s`，退出码 0。原始输出：`raw_pytest_skip_reasons.txt`。两次运行计数一致。

3. 按仓库实际 CI 入口 `tests/run_ci_suite.py`（CI 工作流 .github/workflows/ci.yml 的 "Offline regression" 步骤）复现两种形态：
   - 裸环境（未设 `PYTHON_DOTENV_DISABLED`）：`717 passed, 12 skipped`，但跳过审计失败，退出码 1，报 `Expected asset skips not observed: tests/test_table_chunking.py::TestRealPdfExtraction::test_known_table_page_extracts_with_caption`。原始输出：`raw_ci_suite_output.txt`。
   - CI 形态（`PYTHON_DOTENV_DISABLED=1`，同 CI 的 env）：`716 passed, 13 skipped, 1 warning in 286.31s`，退出码 0，`CI skip audit passed: 13 expected asset-only skips`。原始输出：`raw_ci_suite_ci_env_output.txt`。
   - 注意：run_ci_suite.py 内部调用 `pytest.main(["-q"])`，不经过 `--basetemp`；其临时文件走 pytest 默认临时目录。本机该默认目录本轮未报权限错误（docs/15 的 2026-09-29 坑未复现）。

4. ruff。共享 venv 内无 ruff 模块（`python -m ruff` 报 `No module named ruff`），按协调方指示改用系统 ruff `C:/Users/ASUS/miniconda3/Scripts/ruff`（v0.16.0），未安装任何依赖、未改 venv。CI 同形命令（`ruff check .`，见 ci.yml Lint 步骤）：
   - 裸跑 `ruff check .`：退出码 1，`Found 60 errors`（30 个 invalid-syntax + 30 个 W292），全部 60 条位于本轮 `--basetemp` 产生的临时目录 `.pytest-regression-baseline-20261130/`（测试自身写入的合成 `executor.py` 等夹具文件，内容为 `synthetic executor` 等非 Python 文本），仓库源码 0 条。原始输出：`raw_ruff_bare_output.txt`。
   - 排除临时目录后 `ruff check . --exclude ".pytest-regression-baseline-20261130,.pytest-regression-baseline-20261130-skipcheck"`：退出码 0，`All checks passed!`。原始输出：`raw_ruff_output.txt`。
   - CI 中 `ruff check .` 能通过，是因为 CI 的 pytest 临时目录在 `${{ runner.temp }}`（runner 工作区之外），ruff 扫不到；本机把 basetemp 放在 worktree 内才暴露这 60 条。这是本基线运行方式与 CI 的环境差异，不是产品代码 lint 回归。

## 结果

### 总计数（三种形态对照）

| 运行形态 | 命令要点 | passed | failed | skipped | 耗时 | 退出码 |
| --- | --- | --- | --- | --- | --- | --- |
| 全量 pytest（basetemp 隔离） | `pytest tests/ -q --basetemp .../` | 717 | 0 | 12 | 389.89s / 376.18s（两次） | 0 |
| run_ci_suite.py 裸环境 | 未禁 dotenv | 717 | 0 | 12 | 380.26s | 1（跳过审计） |
| run_ci_suite.py CI 形态 | `PYTHON_DOTENV_DISABLED=1` | 716 | 0 | 13 | 286.31s | 0（审计通过） |
| ruff 裸跑（含 basetemp 临时文件） | `ruff check .` | — | 60 errors | — | — | 1 |
| ruff 排除临时目录 | `ruff check . --exclude ...` | — | 0 | — | — | 0 |

CI 形态（`PYTHON_DOTENV_DISABLED=1`）的 13 跳过恰好等于 `tests/run_ci_suite.py` 的 `EXPECTED_ASSET_SKIPS` 集合（13 条），逐条核对一致，审计输出 `CI skip audit passed: 13 expected asset-only skips`。

### 失败清单

无。三种 pytest 形态均 0 failed。

### 跳过清单（12 条裸环境 + 1 条差异，逐条）

裸环境 12 条（与 `-rs` 输出一致）：

| # | 测试 | 跳过原因（输出原文） | 在 EXPECTED_ASSET_SKIPS 中 |
| --- | --- | --- | --- |
| 1 | tests/test_dense_taxonomy.py::test_development_set_is_reproducible_and_disjoint（:117） | 当前 checkout 不含真实题库资产 | 是 |
| 2 | tests/test_dense_taxonomy.py::test_external_holdout_rejects_renamed_current_question（:151） | 当前 checkout 不含真实题库资产 | 是 |
| 3 | tests/test_parsers.py::TestLocalData::test_kb_chunks_valid_and_cover_all_domains（:141） | 本地 data/ 不存在（CI 环境） | 是 |
| 4 | tests/test_parsers.py::TestLocalData::test_question_bank_nonempty（:144） | 本地 data/ 不存在（CI 环境） | 是 |
| 5 | tests/test_parsers.py::TestLocalData::test_questions_valid（:147） | 本地 data/ 不存在（CI 环境） | 是 |
| 6 | tests/test_profile_accuracy_eval.py::test_current_primary_tags_are_present_in_benchmark（:71） | 当前 checkout 不含真实知识点与题目标签资产 | 是 |
| 7 | tests/test_profile_holdout_eval.py::test_holdout_is_stratified_clean_and_disjoint（:16） | 当前 checkout 不含真实题库资产 | 是 |
| 8 | tests/test_profile_holdout_eval.py::test_holdout_scores_current_artifacts_without_fixture_predictions（:35） | 当前 checkout 不含真实知识点与题目标签资产 | 是 |
| 9 | tests/test_reranker_backend.py::test_dense_can_be_intentionally_disabled_without_error（:79） | 当前 checkout 不含真实课件切片资产 | 是 |
| 10 | tests/test_reranker_backend.py::test_dense_degradation_falls_back_to_bm25（:119） | 当前 checkout 不含真实课件切片资产 | 是 |
| 11 | tests/test_retrieval_gold.py::test_gold_has_balanced_domain_coverage_and_resolvable_evidence（:20） | 当前 checkout 不含真实课件切片资产 | 是 |
| 12 | tests/test_retrieval_gold.py::test_holdout_has_no_question_overlap_and_resolvable_evidence（:57） | 当前 checkout 不含真实课件切片资产 | 是 |

第 13 条差异：`tests/test_table_chunking.py::TestRealPdfExtraction::test_known_table_page_extracts_with_caption`（EXPECTED_ASSET_SKIPS 最后一条）。裸环境它**未跳过而是 passed**（717 与 716 的差值即此），原因是 `config.py` 的 `load_dotenv(override=False)` 从主仓库共享的 `.env` 读到 `CISP_COURSE_DIR=D:/Users/ASUS/Desktop/学习资料/实习/...`（该目录真实存在），`@unittest.skipUnless(os.path.isdir(config.COURSE_DIR), ...)` 不成立，进入真实 PDF 提取断言并通过。设 `PYTHON_DOTENV_DISABLED=1`（同 CI）后 `.env` 不加载，该测试按预期跳过，跳过数回到 13，审计通过。

### 本机基线 vs CI 形态对照表

| 项 | CI（46052236566 形态，Linux 容器） | 本机基线（Windows worktree） | 差异归因 |
| --- | --- | --- | --- |
| 离线回归 | run_ci_suite.py 通过（无本地资产 + PYTHON_DOTENV_DISABLED=1） | 同形态复现：716 passed / 13 skipped，审计通过，退出码 0 | 一致；无本机专属失败 |
| 跳过集合 | EXPECTED_ASSET_SKIPS 13 条 | CI 形态 13 条逐条一致 | 一致 |
| run_ci_suite.py 裸环境 | CI 不出现（CI 显式设 PYTHON_DOTENV_DISABLED=1） | 本机报审计失败（12/13），第 13 条被 .env 泄漏的 CISP_COURSE_DIR 短路成 passed | 本机环境坑：python-dotenv 沿父目录向上搜索找到主仓库 .env；CI 容器无该文件。属环境差异，不是产品回归 |
| ruff | `ruff check .` 通过 | 裸跑 60 errors，全部来自 basetemp 临时目录内测试合成文件；排除后 All checks passed | 本机环境坑：basetemp 在 worktree 内而 CI 在 runner.temp；源码 0 违规，与 CI 一致 |
| 版本 | Python 3.11.15（setup-python 固定） | Python 3.11.15（.venv-win） | 一致 |
| 警告 | （CI 日志未逐条对比） | 1 条：starlette testclient 的 anyio.abc.BlockingPortal DeprecationWarning | 依赖层弃用警告，非失败；docs/15 已知 |
| 耗时 | CI 全流程 timeout 15 分钟（含 Docker/浏览器步骤） | 纯离线 pytest 约 4:46–6:30 | 本机含盘符中文路径 I/O；仅参考 |

## 失败归因（逐条）

1. `run_ci_suite.py` 裸环境退出码 1：不是测试失败，是跳过审计把「本应跳过却 passed」的第 13 条判为 `Expected asset skips not observed`。根因是 python-dotenv 的 `find_dotenv` 向上遍历父目录，从主仓库 `.env` 读到 `CISP_COURSE_DIR`，使 `skipUnless` 条件失效。CI 形态（`PYTHON_DOTENV_DISABLED=1`）不触发。本机 Windows 的正确入口是带 `PYTHON_DOTENV_DISABLED=1` 运行 run_ci_suite.py。
2. `ruff check .` 裸跑 60 errors：全部 60 条位于 `.pytest-regression-baseline-20261130/`（pytest basetemp），文件是测试运行时写入的合成产物（`synthetic executor` 等占位文本，非合法 Python）。仓库受版本控制源码 0 违规。归因于本基线把 basetemp 放进 worktree（任务要求的隔离方式），CI 中该目录在工作区之外故 CI 绿。
3. 无任何测试断言失败，无产品级回归发现。

## 局限

- worktree 无本地资产（无 data/、无 .env），这是 CI 形态基线；主工作区带真实资产的形态（历史记录约 730+ 项全通过）不在本基线覆盖内，两者不可互相替代。
- run_ci_suite.py 内部 `pytest.main(["-q"])` 无法传 `--basetemp`，其临时文件走系统默认目录；本轮未复现 docs/15 记录的默认临时目录权限坑，但该坑 historically 依赖沙箱状态，本结果不能证明其已消失。
- ruff 版本差异：CI 用 requirements-build.lock.txt 锁定版本（未在本机核对具体号），本机用 miniconda 系统 ruff 0.16.0；规则集由仓库 pyproject.toml 固定（E/W/F/B 等，line-length 100，target py311），版本差异可能造成边缘规则结果差异，本轮未发现实质差异。
- pytest 默认收集顺序/并行性与 CI 相同（串行 -q），但 Windows 与 Linux 的文件系统行为（编码、路径分隔符）可能造成个别用例路径字符串断言的环境敏感性，本轮 0 failed 未暴露此类问题。
- 耗时数据为单机单次，仅供量级参考。

## 费用

外部调用 0 元。全部离线（无网络、无模型调用、无数据库写入；主仓库 data/cisp_qa.db 只核对哈希未触碰）。

## 下一步（本轮不修）

1. 后续在本机跑 run_ci_suite.py 时统一带 `PYTHON_DOTENV_DISABLED=1`（或考虑让 run_ci_suite.py 自身显式屏蔽 .env 加载，属产品代码改动，需另行授权与本轮无关）。
2. 建议将 `--basetemp`/`-p no:cacheprovider` 与 `.pytest*` 临时目录排除写入本机运行惯例（或把 basetemp 放 worktree 外），避免 ruff 裸跑误报；本轮不改 .gitignore/.ruff 配置。
3. sprint 各实施代理合并前，可按本基线命令复跑全量，对照 717/12（裸）或 716/13（CI 形态）+ ruff 源码 0 违规作为回归门槛。
4. docs/15 的默认临时目录权限坑未复现，保留观察，不据此关闭。

## 停止原因

基线目标已达成：全量离线回归在 8cfc41c 本机 Windows 上完成三轮运行（两种 pytest 形态 + CI 入口两环境），0 失败，跳过集合与 EXPECTED_ASSET_SKIPS 完全对齐，ruff 源码 0 违规，全部原始输出已存档并提交。任务边界明确禁止修改产品代码，故对发现的两个环境差异（.env 泄漏、basetemp lint 误报）只记录不修复。

## 原始证据索引

- `raw_pytest_output.txt` — 全量 pytest 主运行（-q，basetemp 隔离）：`717 passed, 12 skipped, 1 warning in 389.89s`，退出码 0。
- `raw_pytest_skip_reasons.txt` — 同命令 `-rs` 复跑：12 条 SKIPPED 原因逐条 + `717 passed, 12 skipped, 1 warning in 376.18s`。
- `raw_ci_suite_output.txt` — run_ci_suite.py 裸环境：审计失败，`Expected asset skips not observed: tests/test_table_chunking.py::TestRealPdfExtraction::test_known_table_page_extracts_with_caption`，退出码 1。
- `raw_ci_suite_ci_env_output.txt` — run_ci_suite.py CI 形态（PYTHON_DOTENV_DISABLED=1）：`716 passed, 13 skipped, 1 warning in 286.31s` + `CI skip audit passed: 13 expected asset-only skips`，退出码 0。
- `raw_ruff_bare_output.txt` — 系统级 `ruff check .`（v0.16.0）裸跑：`Found 60 errors`，全部位于 basetemp 临时目录。
- `raw_ruff_output.txt` — 排除 basetemp 后：`All checks passed!`，退出码 0。
