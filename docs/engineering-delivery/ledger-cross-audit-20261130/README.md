# 跨账本费用字段盘点审计（ledger-cross-audit-20261130）

2026-11-30，代理 H（第二波并行 sprint）。分支 `agent/ledger-cross-audit-20261130`，基线提交 `8cfc41c`（与第一波代理 E 并行、分工不同：E 核对路线图行级数字，本审计做跨账本全链路机器可读汇总）。

## 问题与目标

- **问题**：CISP 项目跨 `docs/engineering-delivery/**/budget-ledger.json` 的费用字段结构高度异构（同一语义有 `known_estimate_usd`/`known_cost_estimate_usd`/`initial_estimate_usd` 等多种写法；USD/CNY 两套口径并存于 continuation），历史上出现过未知费用预留口径漂移（如 `1.9783490 → 1.9783490/3美元` 的记法争议）。此前没有任何机器可读的跨账本字段全貌汇总。
- **目标**：新增只读盘点脚本，把所有 budget-ledger.json 的费用相关字段拉通清点：每个账本的路径、SHA256、可解析金额条数、字段一览；全仓去重字段清单；币种混记与「estimate/已知/预留」分类；无法识别的字段标 `unparsed_field` 而不是猜。产出真实运行结果供后续与路线图口径对照。

## 验收条件（冻结于运行前）

1. `scripts/budget_ledger_cross_audit.py` 递归扫描 `docs/engineering-delivery/**/budget-ledger.json`，支持 `--json`，退出码恒为 0（盘点脚本，不是门禁；不做行级裁决）。
2. `tests/test_budget_ledger_cross_audit.py` 先 Red（模块不存在收集失败）后 Green，fixture 覆盖：异构字段名、USD/CNY 混记、含旧未知预留账本、unparsed_field 标注、币种分类、损坏 JSON、非账本 JSON 忽略。
3. 对真实 `docs/engineering-delivery/` 运行一次，结果存入本目录 `cross_audit_result.json`。
4. ruff check 新文件通过（共享 venv 无 ruff，按协调者指示用系统 ruff）。
5. 零外部调用、零模型调用、`data/` 只读；不修改任何 ledger/continuation/报告/EVALUATION_LOOP.md。

## 输入及哈希

- 基线提交：`8cfc41c`（worktree 干净检出，无本地改动）。
- 审计对象：15 个已提交 `budget-ledger.json`。SHA256 清单（与本轮 `cross_audit_result.json` 内 `sha256_by_ledger` 一致）：

| 账本 | SHA256（前16位） |
|---|---|
| cisp-citation-identity-20261111 | `43b59b8184ba4457` |
| cisp-course-preparation-20261111 | `5d00bacf4fc56ce5` |
| cisp-course-real-20261111 | `3fe1f55d92fa6fd5` |
| cisp-recall-20261116 | `27be3ef06659ece0` |
| concise-regression-20261110 | `f2a6634cc3ef4757` |
| live-platform-four-20261110 | `9edf24e1c043d665` |
| nist-mixed-quality-20261104 | `b7792543e95989ae` |
| nist-public-http-insufficient-20261104-live | `1f00604d261ff638` |
| nist-public-http-interleaved-20261104-live | `ffd8625dc303f8f1` |
| nist-public-http-leading-20261104-r2-live | `a99bdbb8c98dc53d` |
| nist-public-http-natural-zh-20261104-live | `58f6c72c60f01bb2` |
| nist-public-http-natural-zh-20261104-r2-live | `425b12b845cd5ccb` |
| nist-public-http-natural-zh-20261104-repeat-live | `1f5f4d5c0c15f248` |
| nist-public-http-paramfix-regression-20261104-live | `b8dd76eb4e537adc` |
| nist-public-http-switch-20261104-live | `7021ba9f3d4297e0` |

## 基线（现状）

- 跨账本无机器可读汇总：没有脚本能把 15 个结构各异的账本拉通；字段语义只能人工逐个打开核对。
- 历史口径漂移（EVALUATION_LOOP.md 多处记录）：`累计含旧预留1.9783490/3美元` 等行曾把「美元累计」与「/3美元上限」混写；旧未知预留 0.0656585 USD 在多个账本中以三种不同字段名出现。

## 实际动作与命令

1. 先写测试（Red）：
   `"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/test_budget_ledger_cross_audit.py -x -q`
   → `ImportError while importing test module ... scripts/budget_ledger_cross_audit.py`（模块尚不存在），确认 Red。
2. 实现 `scripts/budget_ledger_cross_audit.py`（`audit_ledger` 单账本解析 + `cross_audit` 全仓汇总 + `main` CLI）。
3. 迭代修正测试对 fixture 真实解析行为的期望（call 计数字段按设计落入 unparsed_field，不猜语义），最终 8 项通过（Green）。
4. 真实运行：
   `"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" scripts/budget_ledger_cross_audit.py --json > docs/engineering-delivery/ledger-cross-audit-20261130/cross_audit_result.json`（退出码 0）。
5. Lint：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/budget_ledger_cross_audit.py tests/test_budget_ledger_cross_audit.py`（ruff 0.16.0；共享 venv 内无 ruff 模块，`python -m ruff` 报 No module named ruff，按协调者指示改用系统 ruff，如实记录，未安装任何依赖、未改 venv）。

## 原始证据

- Red 摘录（首轮）：
  `ERROR tests/test_budget_ledger_cross_audit.py ... ImportError while importing test module ... Hint: make sure your test modules/packages have valid Python names`（脚本尚不存在，收集失败，即 Red）。
- Green 摘录（最终）：
  `........ [100%]  8 passed in 0.14s`（pytest，Python 3.11.15，共享 venv）。
- ruff 摘录：首跑报 2 项（未用 `re` 导入 F401、`CEILING_FIELDS` 集合重复项 B033），修复后 `All checks passed!`（ruff 0.16.0）。
- 真实汇总统计（`cross_audit_result.json`）：
  - 账本总数：15（`ledger_count: 15`），全部解析成功，0 个 `parse_error`。
  - 去重金额字段名：47 个；role 分类 9 类：`accounted_with_reservations / allocation / batch_ceiling / budget_cap / estimate / known_estimate / remaining / reservation / unit_price`。
  - 币种：15 个账本全部 `usd_only`；`currency_mix_counts: {"usd_only": 15, "cny_only": 0, "mixed_usd_cny": 0}`。
  - unparsed 数值字段共 104 个，全部为调用/回执计数类（`calls` 34、`prior_calls` 8、`cumulative_calls` 8、`batch_calls` 7、`dispatch_attempts` 6 等）与传输参数（`client_min_interval_seconds` 6），按设计标 `unknown_field` 不猜语义。
  - 旧未知预留发现 5 处（字段名三种写法）：
    - `cisp-citation-identity-20261111`：`old_unknown_reserved_usd = 0.0656585`
    - `cisp-course-preparation-20261111`：`old_unknown_reserved_usd = 0.0656585`
    - `concise-regression-20261110`：`old_unknown_reservation_usd = 0.0656585`
    - `live-platform-four-20261110`：`prior_unknown_reserved_usd = 0.0656585`
    - `cisp-course-real-20261111`：`rewrite_retest_unknown_reserve_usd = 0.0048288`（重测单独预留）
    - 无任何账本标记 `old_unknown_reservations_released = true`，即旧预留从未释放。

## 结果

1. **账本总数**：15 个已提交 budget-ledger.json，全仓费用字段首次有机器可读全貌（见 `cross_audit_result.json`，含逐账本 SHA256）。
2. **字段异构度**：47 个去重金额字段名对应 9 个语义角色。同一语义多种写法的实例：
   - 预算上限：`total_budget_usd` / `approved_total_usd` / `budget_total_usd` / `standing_authorization_usd` / `standing_total_usd`（5 种）；
   - 已知估算：`known_estimate_usd` / `known_cost_estimate_usd` / `anchor_known_estimate_usd` / `batch_known_estimate_usd` / `initial_estimate_usd` / `resume_estimate_usd` / `new_peak_estimate_usd` 等；
   - 含预留占用：`accounted_with_reservations_usd` / `accounted_with_old_unknown_usd` / `accounted_total_usd` / `prior_accounted_usd` / `previous_accounted_usd_including_old_unknown_reserve` / `previous_accounted_including_unknown_reservations_usd`（6 种，语义同为「含旧未知预留的累计占用」）；
   - 旧未知预留：`old_unknown_reservation_usd` / `old_unknown_reserved_usd` / `prior_unknown_reserved_usd`（3 种拼写）。
3. **币种混记**：15 个 budget-ledger.json 全部为 USD 单币种，无 USD/CNY 混记账本；CNY 字段（`new_peak_uncached_estimate_cny`、`estimate_cny`、`max_cny`、`cumulative_max_cny`、`remaining_cny` 等）只出现在 `docs/engineering-delivery/cisp-coverage-20261128/continuation.json`（30 个 continuation.json 中唯一含 CNY 字段的文件）。即：**账本层 USD、续接层 CNY，同一项目两套币种口径并存于不同文件类型**，任何全链路汇总必须先按文件类型分币种再换算（当前记录未见任何账本内声明汇率）。
4. **与路线图预留口径对照结论**：
   - EVALUATION_LOOP.md 的累计行（如 11月26日「累计含旧预留 1.9783490/3美元」、11月16日「累计含旧未知预留 1.8578513/3 美元」）与账本层 `accounted_with_reservations_usd`/`accounted_with_old_unknown_usd` 系列同源：本轮盘点证实「含旧未知预留」口径在 5 个账本中金额一致（0.0656585 USD 预留，其中 cisp-course-real 另有 0.0048288 单独预留），且无账本声明预留已释放（`released` 全部为 None/False）。
   - 历史漂移 `1.9783490 → 1.9783490/3美元` 的机器可读结论：路线图行把「累计含预留金额」记为「金额/总授权」形式，账本层无 `/3` 后缀的独立字段；`remaining_from_3_usd`（cisp-course-real）是唯一显式带「3」的余额字段。脚本不裁决路线图行（E 的分工），只确认账本层旧预留口径自 20261110 起数值稳定（0.0656585 未变、未释放）。
   - 最新账本外证据（cisp-coverage-20261128/continuation.json，20261129）：`accounted_with_reservations_usd = 2.2571897`（含预留，USD）与 `new_peak_uncached_estimate_cny = 1.751296`（CNY）并存，USD 数字无法与 CNY 数字直接相加——再次确认两套口径必须分开报告。
5. 交付物：脚本 `scripts/budget_ledger_cross_audit.py`、测试 `tests/test_budget_ledger_cross_audit.py`（8 项通过）、真实结果 `cross_audit_result.json`。

## 失败归因

- 中途 3 个测试断言失败（`parsed_amount_count`、`unparsed_fields` 列表、`reservation` role）：原因是测试初版期望与 fixture 实际字段集不符（fixture recall 账本未含 `approved_batch_cap_usd`；`calls` 计数字段按脚本设计落入 unparsed）。属测试期望错误而非脚本行为变化，逐项修正期望后通过，脚本分类逻辑未改动以迎合测试。
- ruff 2 项（F401 未用导入、B033 集合重复项）：脚本初版笔误，直接修复。
- 平台连接中断一次（unexpected EOF，非任务失败），恢复后核对 worktree `git status` 干净、无已创建文件，从中断处（调研完成、未写文件）继续，无重复劳动、无覆盖他人改动。

## 局限

- 只能盘点已提交字段的**结构**，不能证明金额真实（所有账本自述为保守峰值估算而非账单，`cost_basis`/`method` 字段均如此声明）。
- 审计以 HEAD（`8cfc41c`）为准；主工作区存在未提交改动（EVALUATION_LOOP.md、多个 continuation.json 等），但经核对**无 budget-ledger.json 的未提交改动**，15 个账本哈希与 HEAD 一致，故本轮结论不受主工作区未提交内容影响；主工作区 continuation 改动属 E 的行级核对范围。
- `unparsed_field` 是设计行为：调用/回执计数（104 处）与传输参数有明确语义但非金额字段，脚本选择不猜；后续如需可将它们升级为 `call_count` 角色。
- continuation.json 的 CNY 字段由脚本设计覆盖（`_currency_of` 识别 `*_cny`），但本轮真实运行仅扫 budget-ledger.json（与任务规格一致）；continuation 费用字段盘点作为下一步。
- 单机单次运行，无第二实现交叉验证金额加总（盘点脚本不做加总裁决）。

## 费用

- 外部模型调用 0；网络 0；平台额度消耗仅本轮 sandbox 命令（属第二波已授权平台额度）。无新预算请求。

## 下一步

1. 将 continuation.json 纳入同一盘点（`--pattern` 参数化），输出全链路 USD/CNY 两口径分列汇总，与 EVALUATION_LOOP.md 最新累计行做机器对照（与 E 的行级审计结果汇合）。
2. 为「旧未知预留」补一个显式释放/未释放状态表（当前 `released` 依赖 `old_unknown_reservations_released` 字段，15 个账本中仅 cisp-recall-20261116 显式为 false，其余为 None）。
3. 若后续任何账本新增字段，脚本以 `unparsed_field` 暴露而非静默丢失，可作 CI 盘点基线。

## 停止原因

任务范围内四项交付（脚本、Red→Green 测试、真实运行+结果存档、记录）全部完成，ruff 通过，已 commit；continuation 全链路扩展超出本轮规格，按防漂移规则列为下一步而不在本轮顺带扩做。
