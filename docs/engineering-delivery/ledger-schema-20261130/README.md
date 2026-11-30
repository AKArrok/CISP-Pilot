# 账本 Schema 规范化：9 语义角色与 47 字段映射（ledger-schema-20261130）

本目录交付 budget-ledger.json 的规范化 Schema：9 个语义角色的定义与标准字段名建议、47 个现有金额字段名到标准名的映射表，以及只读校验脚本与 15 账本真实运行结果。本会话由主会话派发，与主会话内并行子代理分工：H 代理做跨账本盘点（已提交 0a802d2，`ledger-cross-audit-20261130/`），本会话做 Schema 规范化；角色分类沿用其盘点结论，不重复盘点工作。

- Schema 文档（本文）：`docs/engineering-delivery/ledger-schema-20261130/README.md`
- 只读校验脚本：`scripts/ledger_schema_check.py`
- 聚焦测试：`tests/test_ledger_schema_check.py`
- 15 账本运行结果：`schema_check_result.json`

## 一、9 个语义角色：定义、标准字段名、币种与单位

全部金额均为 USD 单币种（15 账本经盘点确认 `usd_only`）。机器可读定义见 `scripts/ledger_schema_check.py` 的 `ROLE_DEFINITIONS`。

| # | 角色 | 定义 | 标准字段名建议 | 币种 | 单位 |
|---|------|------|----------------|------|------|
| 1 | `budget_cap` | 用户批准的总额度上限，全部账本均为 3 USD | `budget_cap_usd` | USD | 美元总额度 |
| 2 | `known_estimate` | 按已知调用量与保守单价估算的已知费用，非账单 | `known_estimate_usd`（批内可加 `/calls` 修饰） | USD | 美元估算值 |
| 3 | `estimate` | 未经调用数细分核实的费用估算（按调用汇总的合计估算） | `estimate_usd` | USD | 美元估算值 |
| 4 | `reservation` | 未知费用的保守预留，占用总额度；旧预留 0.0656585 USD 未释放 | `unknown_reservation_usd` | USD | 美元预留值 |
| 5 | `accounted_with_reservations` | 含未知预留的累计占用 = 已知累计 + 全部预留 | `accounted_with_reservations_usd` | USD | 美元累计占用 |
| 6 | `allocation` | 批内分配额度或预留总额，计划性分配而非实际花费 | `allocation_usd`（合计用 `total_reserved_usd`） | USD | 美元分配额 |
| 7 | `batch_ceiling` | 单批冻结上限，或含新预留的最大累计占用上限 | `batch_ceiling_usd`（最大占用用 `max_accounted_ceiling_usd`） | USD | 美元上限 |
| 8 | `remaining` | 从总额度扣除累计占用后的剩余可用额度 | `remaining_usd` | USD | 美元余额 |
| 9 | `unit_price` | 保守估算单价（每百万 token 输入/输出），非实际花费 | `unit_price_usd_per_1m_input` / `unit_price_usd_per_1m_output` | USD | 美元/百万 token |

角色区分依据（与 H 代理盘点一致）：
- `known_estimate` 与 `estimate` 的界线：known 系列有逐批调用数与单价支撑（如 `prior_known_estimate_usd`、`batches/*/known_estimate_usd`）；`estimate` 系列（`new_cost_estimate_usd`、`initial_estimate_usd` 等）只给合计估算值。跨账本求和时两类都计入已知费用，但不应混名。
- `accounted_with_reservations` 是唯一「含旧预留」的累计口径（路线图「累计含旧预留」行同源）；`max_accounted_usd`、`max_accounted_with_new_reservation_usd` 归入 `batch_ceiling` 而非本角色，因为它们是「占用上限」不是「已占用」。
- `allocation` 与 `batch_ceiling` 的界线：allocation 是批内计划分配（`planned_allocations/*/allocation_usd`、`candidate_pending_allocation_usd`）；batch_ceiling 是冻结上限或含预留的最大占用（`approved_batch_cap_usd`、`batch_ceiling_usd`）。`total_reserved_usd` 是预留合计，保持 allocation。

## 二、47 个现有字段名 → 标准名映射表

映射冻结自 15 账本全量盘点（0a802d2 的 `cross_audit_result.json`），机器可读版见脚本 `FIELD_ROLE_MAP`。「写法数」指该角色下现有不同字段名的个数。

### budget_cap（预算上限，5 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `approved_total_usd` | `budget_cap_usd` |
| 2 | `budget_total_usd` | `budget_cap_usd` |
| 3 | `total_budget_usd` | `budget_cap_usd` |
| 4 | `standing_authorization_usd` | `budget_cap_usd` |
| 5 | `standing_total_usd` | `budget_cap_usd` |

### known_estimate（已知费用估算，10 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `prior_known_estimate_usd` | `known_estimate_usd`（前缀 `prior_` 保留为批次修饰） |
| 2 | `anchor_known_estimate_usd` | `known_estimate_usd`（`anchor_` 修饰） |
| 3 | `batch_known_estimate_usd` | `known_estimate_usd`（`batch_` 修饰） |
| 4 | `current_known_estimate_usd` | `known_estimate_usd`（`current_` 修饰） |
| 5 | `initial_batch_known_cost_usd` | `known_estimate_usd`（`initial_batch_` 修饰） |
| 6 | `new_known_estimate_usd` | `known_estimate_usd`（`new_` 修饰） |
| 7 | `known_cost_estimate_usd` | `known_estimate_usd` |
| 8 | `known_estimate_usd` | `known_estimate_usd`（已是标准名） |
| 9 | `known_total_estimate_usd` | `known_estimate_usd`（`total_` 修饰） |
| 10 | `cumulative_known_estimate_usd` | `known_estimate_usd`（`cumulative_` 修饰） |

### estimate（合计费用估算，4 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `initial_estimate_usd` | `estimate_usd`（`initial_` 修饰） |
| 2 | `resume_estimate_usd` | `estimate_usd`（`resume_` 修饰） |
| 3 | `new_peak_estimate_usd` | `estimate_usd`（`new_peak_` 修饰） |
| 4 | `new_cost_estimate_usd` | `estimate_usd`（`new_` 修饰） |

### reservation（未知费用预留，4 种拼写）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `old_unknown_reserved_usd` | `unknown_reservation_usd`（`old_` 修饰） |
| 2 | `old_unknown_reservation_usd` | `unknown_reservation_usd`（`old_` 修饰） |
| 3 | `prior_unknown_reserved_usd` | `unknown_reservation_usd`（`prior_` 修饰） |
| 4 | `rewrite_retest_unknown_reserve_usd` | `unknown_reservation_usd`（`rewrite_retest_` 修饰） |

### accounted_with_reservations（含旧预留累计，6 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `prior_accounted_usd` | `accounted_with_reservations_usd`（`prior_` 修饰） |
| 2 | `accounted_total_usd` | `accounted_with_reservations_usd` |
| 3 | `accounted_with_reservations_usd` | `accounted_with_reservations_usd`（已是标准名） |
| 4 | `accounted_with_old_unknown_usd` | `accounted_with_reservations_usd` |
| 5 | `previous_accounted_usd_including_old_unknown_reserve` | `accounted_with_reservations_usd`（`previous_` 修饰） |
| 6 | `previous_accounted_including_unknown_reservations_usd` | `accounted_with_reservations_usd`（`previous_` 修饰） |

### allocation（批内分配，9 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `allocation_usd` | `allocation_usd`（已是标准名，嵌套于 `planned_allocations/*`） |
| 2 | `total_reserved_usd` | `total_reserved_usd`（已是标准名，预留合计） |
| 3 | `new_total_reserved_usd` | `total_reserved_usd`（`new_` 修饰） |
| 4 | `baseline_allocation_usd` | `allocation_usd`（`baseline_` 修饰） |
| 5 | `candidate_allocation_reserved_usd` | `allocation_usd`（`candidate_` 修饰） |
| 6 | `candidate_pending_allocation_usd` | `allocation_usd`（`candidate_pending_` 修饰） |
| 7 | `conditional_retrieval_allocation_usd` | `allocation_usd`（`conditional_retrieval_` 修饰） |
| 8 | `pending_allocations_usd` | `allocation_usd`（`pending_` 修饰） |
| 9 | `next_batch_allocated_usd` | `allocation_usd`（`next_batch_` 修饰） |

### batch_ceiling（批上限，4 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `batch_ceiling_usd` | `batch_ceiling_usd`（已是标准名） |
| 2 | `approved_batch_cap_usd` | `batch_ceiling_usd`（`approved_` 修饰） |
| 3 | `max_accounted_usd` | `max_accounted_ceiling_usd` |
| 4 | `max_accounted_with_new_reservation_usd` | `max_accounted_ceiling_usd` |

### remaining（余额，3 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `remaining_usd` | `remaining_usd`（已是标准名） |
| 2 | `remaining_authorization_usd` | `remaining_usd` |
| 3 | `remaining_from_3_usd` | `remaining_usd` |

### unit_price（保守单价，2 种写法）

| # | 现有字段名 | 标准名 |
|---|-----------|--------|
| 1 | `conservative_usd_per_1m_input` | `unit_price_usd_per_1m_input` |
| 2 | `conservative_usd_per_1m_output` | `unit_price_usd_per_1m_output` |

合计 5+10+4+4+6+9+4+3+2 = **47 行**。标准化原则：标准名 = 角色标准字段名 + 保留批次/阶段前缀修饰（`prior_`、`new_`、`cumulative_` 等）；前缀表达时间与批次语义，不表达角色。唯一例外的 `total_reserved_usd`（预留合计）与 `max_accounted_ceiling_usd`（占用上限）作为同角色第二标准名保留，避免把合计压扁成单值。

## 三、只读校验脚本用法

```bash
# 单文件或目录（默认 docs/engineering-delivery）
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" scripts/ledger_schema_check.py [path] [--output RESULT.json]
```

脚本对键名含 `usd` 的字段（含嵌套 `batches/*`、`planned_allocations/*`）判定角色；Schema 外字段（含 `usd` 但不在 47 名单内）列入 `out_of_schema_fields` 不猜语义；非金额标量列入 `non_amount_fields`；记录每账本 SHA256；任何情况下不写账本文件。退出码：有 Schema 外字段或解析错误时 1，否则 0。

## 四、15 账本运行结果

见 `schema_check_result.json`。汇总：15/15 解析成功、金额字段实例共 135 个、Schema 外字段 0 个、每账本 SHA256 与 H 代理盘点（0a802d2）逐一核对一致（证明本轮零账本修改）。

| 账本 | budget_cap | known_estimate | estimate | reservation | accounted | allocation | ceiling | remaining | unit_price | 合计 | Schema 外 |
|------|-----------|----------------|----------|-------------|-----------|------------|---------|-----------|------------|------|-----------|
| cisp-citation-identity-20261111 | 1 | 1 | 0 | 1 | 2 | 0 | 1 | 1 | 0 | 7 | 0 |
| cisp-course-preparation-20261111 | 1 | 1 | 0 | 1 | 2 | 0 | 1 | 1 | 0 | 7 | 0 |
| cisp-course-real-20261111 | 1 | 1 | 0 | 1 | 2 | 0 | 0 | 1 | 0 | 6 | 0 |
| cisp-recall-20261116 | 1 | 0 | 3 | 0 | 2 | 1 | 1 | 1 | 0 | 9 | 0 |
| concise-regression-20261110 | 1 | 6 | 1 | 1 | 2 | 7 | 1 | 1 | 0 | 20 | 0 |
| live-platform-four-20261110 | 1 | 4 | 1 | 1 | 2 | 4 | 1 | 1 | 2 | 17 | 0 |
| nist-mixed-quality-20261104 | 1 | 36 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 37 | 0 |
| nist-public-http-insufficient-…-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-interleaved-…-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-leading-…-r2-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-natural-zh-…-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-natural-zh-…-r2-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-natural-zh-…-repeat-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-paramfix-…-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| nist-public-http-switch-…-live | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| **合计** | **15** | **73** | **5** | **5** | **12** | **12** | **5** | **6** | **2** | **135** | **0** |

（表中列名缩写：accounted = accounted_with_reservations，ceiling = batch_ceiling。）

## 五、会话分工与边界

- 本会话（L2 Schema 规范化）由主会话派发，在 worktree `.worktrees/ledger-schema`（分支 `agent/ledger-schema-20261130`，基点 8cfc41c）独立工作；不 push、不合并、不动主工作区。
- 主会话的 H 代理已提交跨账本盘点（0a802d2，worktree `.worktrees/ledger-cross-audit`）；本轮只读参考其 `cross_audit_result.json` 与 README，角色分类与其 9 类完全一致，未重复盘点。
- 本轮零网络调用、零外部模型调用、`data/` 未触碰、15 个账本与 continuation.json/EVALUATION_LOOP.md/AGENTS.md/README.md/历史交付记录零修改（SHA256 逐一核对）。

## 六、下一步

1. 主会话（或 E 代理）以本 Schema 为口径，裁决路线图「累计含旧预留」行与账本层的一致性。
2. 后续新账本写作采用标准字段名；校验脚本可在交付前跑一遍，Schema 外字段非零即拦截。
3. continuation.json 的 CNY 口径（cisp-coverage-20261128 等）不在本轮 47 字段范围，若需统一须另行授权与盘点。
