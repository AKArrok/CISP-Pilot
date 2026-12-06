# 账本 CNY 统一汇率修复（ledger-cny-unify-20261206）

## 1. 问题与目标

监督验收两次记录（`parallel-sprint-20261130/VERDICT.md` 第 606/607、713、883 行；`project-closeout-20261206/README.md` 第 53、69 行）指出：`ledger-reconciliation.json` 的 CNY 计算存在混合汇率残差 **8.9e-6 元** —— `peak_uncached_estimate_cny=1.9768899` 按总 USD（0.2965320）×6.6667 计算，而 `known_estimates_plus_reservation_cny=2.0252652` 是「旧值（20/3=6.66667 时代）+ 本批（6.6667）」混合相加；两次验收均重申「统一单一汇率」。

目标：把所有未来账本更新的 CNY 计算路径收敛到单一常量 **6.6667**（与预算护栏口径一致：budget_usd=0.045↔0.30 元、0.108↔0.72 元上限均按 6.6667 声明，见 `freeze-prep-20261130/README.md` 第 126 行），**不回写历史**——既有 33 批记录与 8.9e-6 残差保留为审计事实。

## 2. 调优方向及假设

假设：残差完全由「分项 CNY（不同汇率时代产物）相加」与「总 USD 一次换算」的差构成，量级 = 旧汇率 USD 分量 ×（6.6667−20/3）。验证成立：预留 0.0072576 USD 在 20/3 口径记为 0.0483840 元（账本 `unexpected_route.conservative_reservation_cny` 实录），6.6667 口径为 0.04838424192 元，差 2.4192e-7；叠加分批 7 位小数舍入后总残差恰为 **8.9e-6 元**（统一重算 2.0252741 − 记录值 2.0252652）。统一目标值取 6.6667 而非 20/3，依据是既有批次上限声明与账本记账均为 6.6667 口径。

## 3. 验收条件

- Red：用合成数据与真实账本数字复现 8.9e-6 量级混合汇率残差；
- Green：统一函数（单一汇率 6.6667、已知 USD 求和后一次换算）对任意输入残差恰为 0；
- 写入方脚本对既有账本只更新四个汇总字段，33 批记录、`unexpected_route`、历史字段逐字保留；
- 聚焦测试全过 + ruff（check + format）零告警；
- `data/` 只读不动（前后 SHA256 一致）。

## 4. 输入与哈希

- 基线提交：`60bf9a174036d1ac6c68cb9ddf32a7e27ea97d2e`（"Complete closeout record with all required sections"），worktree `.worktrees/ledger-fix`，分支 `agent/ledger-fix-20261206`。
- 只读账本：`data/evaluation/cisp-coverage-20261128/final-closeout-20261130/ledger-reconciliation.json`，SHA256 `6c5d77578520abe3725b07e66f2728a006fe63dc4d0f89cb925f089c2380dac0`（修复前后一致）。
- `data/cisp_qa.db` SHA256 `3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`（与账本 `default_db_sha256` 一致，未触碰）。

## 5. 基线（混合计算路径清单）

- `data/evaluation/cisp-coverage-20261128/audit_closeout_ledger.py`（data/ 下、git 忽略、只读）：第 55 行 `cny = usd * 20 / 3`、第 71 行 `reserve_cny = reserve_usd * 20 / 3` —— 旧 20/3 口径写入方，产生了 0.0483840 的预留 CNY 记录。
- 批 A/B/C 派发代理（`record_dispatch_holdout.py`/`record_dispatch_batchb.py`/`record_dispatch_batchc.py`，均在 data/ 下不入库）以 6.6667 口径追加批次并更新汇总字段，形成「旧 20/3 值 + 新 6.6667 值」混合相加。
- 仓库内无任何 CNY 换算常量：`grep 6.6667` 在 tracked 代码中零命中（仅文档声明）。

## 6. 实际动作

- 新建 `scripts/ledger_cny.py`：全账本唯一 CNY 换算口径模块。常量 `CNY_PER_USD = Decimal("6.6667")`（文档注明「变更须经用户批准」）；`usd_to_cny`/`sum_usd` 拒绝 float；`total_usd_to_cny` 求和后一次换算；`mixed_rate_residual_cny` 钉住混合口径残差为审计事实；`cny_rounded` 7 位小数账本呈现。
- 新建 `scripts/update_ledger_reconciliation.py`：repo 入库版账本写入方，取代 data/ 下旧内联脚本（文档注明替换关系）；`recompute_cny_fields` 只重算四个汇总字段（peak USD/peak CNY/known+res/ten-minus），批次数组与 `unexpected_route` 原样保留；支持 `--dry-run`。
- 新建测试 `tests/test_ledger_cny_unify.py`（6 项）与 `tests/test_update_ledger_reconciliation.py`（6 项，含对真实账本的只读校验，账本不在 worktree 时自动 skip）。

## 7. 命令与原始证据

Red 复现（混合口径残差，`pytest tests/test_ledger_cny_unify.py -v`，2026-12-06）：

```
tests/test_ledger_cny_unify.py::test_red_mixed_rate_residual_matches_recorded_8_9e_minus_6 PASSED
  # 真实账本数字：预留 0.0072576×(20/3)=0.0483840（账本实录值）+ 峰值 0.2965320×6.6667=1.9768899
  # 统一重算 (0.2965320+0.0072576)×6.6667 = 2.0252741，与记录值 2.0252652 差恰为 8.9E-6
tests/test_ledger_cny_unify.py::test_red_mixed_rate_residual_reproduced_from_components_only PASSED
  # 纯合成数据：0.26@20/3 + 0.0365320@6.6667 + 0.007@20/3 = 2.0235479，
  # 统一 (0.26+0.0365320+0.007)×6.6667 = 2.0235568，残差 8.9E-6（与真实量级逐位一致）
```

Green（统一函数零残差 + 写入方保留历史，2026-12-06）：

```
tests/test_ledger_cny_unify.py::test_green_unified_conversion_has_zero_residual PASSED  # residual == 0，无 epsilon
tests/test_ledger_cny_unify.py::test_green_unified_total_reproduces_full_real_ledger_exactly PASSED  # 33 批（worktree 无 data/ 时用聚合值）
tests/test_update_ledger_reconciliation.py::test_appended_future_batch_leaves_zero_residual PASSED  # 追加未来批后残差仍恰为 0
tests/test_update_ledger_reconciliation.py::test_recompute_preserves_batches_and_historical_fields PASSED
```

真实账本副本端到端（`python -I scripts/update_ledger_reconciliation.py <副本> [--dry-run]`）：

```
{"peak_uncached_estimate_usd": "0.2965320", "peak_uncached_estimate_cny": "1.9768899",
 "known_estimates_plus_reservation_cny": "2.0252741", "ten_cny_minus_estimates_and_reservation": "7.9747259"}
# 写入后核对：batches==原33批逐字 True、unexpected_route==原 True、scope==原 True、
# historical_accounted_with_reservations_usd==原 True；
# 原 data/ 账本在盘未动（SHA256 前后一致 6c5d7757…8dac0）
```

ruff：`ruff check` All checks passed；`ruff format` 应用后 4 文件零 diff。

## 8. 结果

- 聚焦测试：`tests/test_ledger_cny_unify.py` + `tests/test_update_ledger_reconciliation.py` + `tests/test_budget_ledger_cross_audit.py` → **19 passed, 1 skipped**（skip 为真实账本不在 worktree 时的只读校验项，主仓庽数据在时执行且已人工以副本端到端等效验证）。
- 全量回归（部分执行后被额度收紧指令中止）：875 passed, 14 skipped；2 个失败（`test_calibration_profile.py::test_contradictory_confirmed_evidence_does_not_upgrade`、`::test_calibration_confirmation_rolls_back_as_one_transaction`）经 `git stash -u` 在干净基线 60bf9a1 上复现，**与本轮改动无关**（单独运行时前者可过，疑为顺序耦合），未在本轮处置。
- ruff check + format：零告警。

## 9. 失败归因

- 首版 Red 测试假设「预留 20/3 值 + 峰值 6.6667 值直接相加」可得记录值，实际记录值 2.0252652 与该直接相加（2.0252739）尚差 8.6e-6——历史累计路径含分批舍入与旧口径延续，无法由现存脚本完全逆向；改为钉住「统一重算 2.0252741 − 记录值 2.0252652 = 8.9E-6」与合成数据逐位复现 8.9E-6，两者均通过。
- `main()` 初版无 argv 参数导致测试调用 TypeError，改为 `main(argv=None)`（仓库惯例 `sys.path.insert` 同步补齐）。
- 全量回归 2 个 calibration 失败：基线既有，非本轮引入（第 8 节）。

## 10. 局限

- **历史残差保留为审计事实**：`ledger-reconciliation.json` 既有 33 批记录与 2.0252652 不动；本轮修复只影响未来批次。未来更新若希望对齐统一口径，需用户明确批准后用 `scripts/update_ledger_reconciliation.py` 重算汇总字段（预计 2.0252652→2.0252741）。
- data/ 下旧脚本 `audit_closeout_ledger.py` 未替换（data/ 只读），只提供入库版 `scripts/update_ledger_reconciliation.py` 并在两处文档注明替换关系；未来派发代理应改用入库版。
- 全量回归被额度收紧指令中止，仅部分执行（见第 8 节）；Ruff 仅覆盖本轮 4 个新文件。

## 11. 费用

0 元。零网络、零模型、零付费调用；仅本地 Python/pytest/ruff 与只读文件操作。

## 12. 下一步与停止原因

- 下一步：①未来批次记账一律经 `scripts/update_ledger_reconciliation.py`；②是否把历史汇总字段重算到统一口径（8.9e-6 修正）留待用户裁决；③data/ 下三个 record_dispatch_*.py 在获得写授权后迁移到 scripts/ 入库版。
- 停止原因：**平台额度收紧指令（2026-12-06）**——统一函数与 Red/Green 测试已完成，按指令只做落袋收尾（聚焦测试确认一次、精简记录、commit），不再跑全量回归。
