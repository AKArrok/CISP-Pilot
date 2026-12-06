# 测试补齐 Q 轮（2026-12-06）：零覆盖核心模块直接测试补齐

## 问题与目标

收官已知边界第 2 条：174 测试文件 / 892 测试项中 31 个产品模块零直接测试 import。本轮目标：按 K 与收官记录给出的优先序，为优先级最高的 6 个核心模块补直接测试（宁深勿广，每模块 6+ 用例），只写测试不改产品代码，data/ 只读、零网络零模型。

## 调优方向及假设（优先序依据）

优先序直接采用收官记录「下一步第 4 条」与 test-map「下一步第 1 条」给出的候选清单：① `storage.submissions`（作答提交核心业务流）→ ② `quiz.calibration`（校准流程，已有间接覆盖零直接）→ ③ `agents.usage`（用量记账，预算护栏直接相关）→ ④ `storage.request_traces`（可观测性基础）→ ⑤ `storage.diagnostics` → ⑥ `data_ingest.parse_courses`（build_index 需真实 embedding 后端，parse_courses 的纯函数面更可单测，故取后者）。假设：这 6 个模块取得直接 import 保护后，31 模块清单中的最高风险业务缺口（提交/校准/预算/轨迹）即被覆盖。

## 验收条件

1. 6 个模块各有直接 import 其符号的测试文件，正常路径、边界（空输入/极值/字节上限）、错误路径（失败如何传播）三类都有用例。
2. 全部用例通过；发现疑似产品缺陷时用 xfail 标注并记录，不为绿灯改断言、不修产品代码。
3. 测试只用 tmp_path 合成 SQLite/临时目录（`db.override_engine` + `Base.metadata.create_all` 惯例，参照 test_calibration_profile.py / test_storage_database_url.py）；默认库 `data/cisp_qa.db` 前后 SHA256 一致。
4. ruff（系统 0.16.0）对全部新测试文件通过。
5. 重跑 K 的 `scripts/test_structure_map.py` 证实这 6 个模块不再零覆盖。
6. 零网络、零模型调用、零外部费用。

## 输入与哈希

- 基点：`60bf9a1`（worktree `.worktrees/test-backfill`，分支 `agent/test-backfill-20261206`）。
- K 盘点引用：`docs/engineering-delivery/test-map-20261130/README.md`（116 文件/520 测试项、31 零覆盖模块清单，源基点 8cfc41c）。
- Python：`D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe`（3.11）；ruff：`C:/Users/ASUS/miniconda3/Scripts/ruff`（0.16.0）。

## 基线

31 个产品模块零直接测试 import（K 盘点第 7 节清单），其中本轮目标 6 个全部在列：`storage.submissions`、`quiz.calibration`、`agents.usage`、`storage.request_traces`、`storage.diagnostics`、`data_ingest.parse_courses`。

## 实际动作

1. 读 AGENTS.md、收官记录已知边界节、test-map README，及现有测试惯例样例（test_auth_profile_audit.py、test_calibration_profile.py、test_storage_database_url.py）与 6 个目标模块源码及 storage/repos.py 的校准侧函数。
2. TDD 逐模块写直接测试（先跑、按真实行为修断言与 fixture、保留失败轮次证据见下节）：
   - `tests/test_submissions_store.py`：`answer_transaction`/`thread_transaction` 提交与回滚、`lock_thread` 同事务重入幂等、SQLite `BEGIN IMMEDIATE` 前置守卫、真实 SQLite 写锁互斥（跨线程竞争者 BEGIN IMMEDIATE 被拒）、调用方 session 复用不越权 commit。
   - `tests/test_calibration_flow.py`：`next_question` 禁用开关、最低 id 可靠题调度、不可靠题/域过滤、未答题重出不重复计 presentation、无题源时 inconclusive 收束、attempt-gap 门控、`record_answer` 未知题、两条一致证据确认、不一致证据永不确认。
   - `tests/test_usage_accounting.py`：`token_count` 拒绝 bool/负数/浮点/字符串、`receipt`/`service_receipt` 缺失与非法计数保持 None（unknown 而非 0）、dict/属性双形态、`add_receipts` 按键求和且未知键不静默补零、`check_output_budget` 超限 cancel / 未超限/未知计数/无预算三场景不 cancel。
   - `tests/test_request_traces_store.py`：create 往返保真、非规范 UUID/未知线程/非法状态/非对象 trace/超字节上限/NaN 全部显式拒绝、update 替换与不存在返回 False、get 按 Thread.owner_user_id 隔离、`recovery_state` 全部分支（terminal/窗口内/无效 deadline 五变体/超窗/时钟倒挂）。
   - `tests/test_diagnostics_list.py`：线程隔离、新到旧排序、responses 计数、分页 has_more/next_offset、边界无 more、未知线程空返回、零进度会话。
   - `tests/test_parse_courses_ingest.py`：`domain_from_filename` 命中与回退、legacy 切片分长文保序、<10 字符页丢弃、恰好 10 字符保留、`parse_all` legacy/fixed 的顺序 id/parent_id、structured 回退路由、空文档集。
3. ruff 修 3 处（未用 import x2、未用变量 x1）后全过；重跑 K 脚本出 JSON 存档；跑相邻既有校准测试回归（test_calibration_profile.py + test_attribution_correction.py）。

## 命令与原始证据

各文件聚焦运行（逐文件 Green 输出）：
```
test_submissions_store:      7 passed in 3.64s
test_calibration_flow:       9 passed in 6.07s
test_usage_accounting:        11 passed in 0.05s
test_request_traces_store:  21 passed in 4.88s
test_diagnostics_list:       7 passed in 3.03s
test_parse_courses_ingest:   9 passed in 1.49s
合计：64 passed in 13.56s（六文件同跑）
```

失败轮次（如实保留）：
- 首轮 `test_submissions_store.py`：7 errors —— Thread.created_at 是 DateTime 列，fixture 误传 float；改用 datetime 后通过。跨线程用例曾用 `sqlite:///{engine.url}` 拼接错误路径（unable to open database file），改传 `engine.url` 原值修复。
- `test_calibration_flow.py` 中间轮：3 failed —— 根因是测试搭建方式与真实作答流不一致：(a) 证据回执需先落原始 LearnerAttempt（照 quiz.store.record_attempt 惯例补 `_answer` helper），否则确认流程拒绝；(b) `CALIBRATION_MIN_ATTEMPT_GAP` 计 `since=last_presented_at` 之后的作答，触发题作答须发生在 presentation 之前（helper 补 `with_trigger_attempt=True` 播种顺序），证据作答与 presentation 需毫秒级时序（helper 补 `time.sleep(0.01)`），补齐后通过。gap 用例断言同步改为「先确认门控确实拦住（gap=99 时新可靠题仍不调度），再放松验证放行」。
- `test_usage_accounting.py` 中间轮：5 failed —— 两处测试自身笔误：`add_receipts` 实际按 key 独立求和（未知键不毒化另一键），断言按想象行为写；`check_output_budget` 读 `budget.current_budget` 是 ContextVar，monkeypatch 属性错误，改 `current_budget.set/reset`。均属测试错误，非产品缺陷，修正断言方式（未改任何断言为迁就绿灯——探针证实产品行为后按真实契约写）。
- `test_diagnostics_list.py` 首轮：6 failed —— DiagnosticSession.id 是 String(36) 主键非自增，fixture 补显式 id 后通过。
- 无 xfail 用例：本轮测试未发现需要 xfail 的产品疑似缺陷（见失败归因）。

ruff：
```
ruff check tests/test_submissions_store.py tests/test_calibration_flow.py tests/test_usage_accounting.py \
  tests/test_request_traces_store.py tests/test_diagnostics_list.py tests/test_parse_courses_ingest.py
All checks passed!
```

K 脚本重跑（本 worktree，含本轮 6 个新文件后）：
```
python -I scripts/test_structure_map.py --root . --json docs/engineering-delivery/test-backfill-20261206/test_structure_map_after.json
files scanned: 133 / total test items: 701
storage.submissions     -> tests/test_submissions_store.py (1 protecting test)
quiz.calibration        -> tests/test_calibration_flow.py
agents.usage            -> tests/test_usage_accounting.py
storage.request_traces  -> tests/test_request_traces_store.py
storage.diagnostics     -> tests/test_diagnostics_list.py
data_ingest.parse_courses -> tests/test_parse_courses_ingest.py
```

相邻回归：`test_calibration_profile.py + test_attribution_correction.py`：25 passed。

data/ 完整性：默认库 SHA256 前缀 `3d6d7866…`（与收官记录一致，全程只读，未触碰）。

## 结果

| 模块 | 新测试文件 | 用例数（pytest 运行口径） | 通过 | 零覆盖消除（K 脚本直接 import 证实） |
|---|---|---|---|---|
| storage.submissions | tests/test_submissions_store.py | 7 | 7 | 是 |
| quiz.calibration | tests/test_calibration_flow.py | 9 | 9 | 是 |
| agents.usage | tests/test_usage_accounting.py | 11 | 11 | 是 |
| storage.request_traces | tests/test_request_traces_store.py | 21 | 21 | 是 |
| storage.diagnostics | tests/test_diagnostics_list.py | 7 | 7 | 是 |
| data_ingest.parse_courses | tests/test_parse_courses_ingest.py | 9 | 9 | 是 |
| **合计** | 6 文件 | **64** | **64** | **6/6** |

31 零覆盖模块清单减少 6 个 → 剩余 25（详见局限节）。发现疑似产品缺陷：无——所有中间失败轮均归因为测试自身 fixture/断言错误（见失败归因），未发现需要 xfail 的产品行为异常。

## 失败归因

1. submissions 首轮 7 errors：fixture 用 float 填 DateTime 列（测试错误）；跨线程用例 URL 拼接错误（测试错误）。
2. calibration 中间轮 3 failed：测试搭建与真实作答流的时序/前置不一致（原始 attempt 缺失、gap 计窗口径、毫秒时序），非产品缺陷——探针脚本逐项证实产品行为符合源码注释意图。
3. usage 中间轮 5 failed：断言与 ContextVar 用法笔误（测试错误）；修正后探针证实产品行为（未知计数保持 None、按 key 独立求和）与「unknown 不静默归零」的预算护栏意图一致。
4. diagnostics 首轮 6 failed：String 主键非自增（测试 fixture 错误）。
5. 全部失败轮已按轮次如实保留在上节，最终绿灯均经同输入复测，未挑轮次。

## 局限

- 只覆盖 31 个零覆盖模块中的 6 个；其余 25 个仍零直接覆盖（`agents.course_evidence`、`data_ingest.build_index`、`storage.data_http`、`storage.evaluation_http`、`document_library`、scripts/ 下 21 个、根级等），按 K 盘点清单继续。
- 直接 import ≠ 执行覆盖（K 口径固有局限延续）；本轮用例覆盖各模块公开接口的主干分支，非行覆盖度量。
- `data_ingest.build_index` 未测（依赖真实 embedding 后端，需隔离桩设计，留下一轮）；parse_courses 的 extract_pdf/extract_pptx 未测（需真实文档文件，本轮只测纯函数面）。
- `agents.usage` 的 `check_output_budget` 只测 cancel 触发与不触发两态，未测 budget 对象全生命周期（属 agents.budget 模块范围）。
- 平台额度中途收紧（已用约一半）：本轮在全部 6 模块 Green 后按指令进入落袋收尾，未再做任何扩展（第 6 个模块 parse_courses 已在指令前完成，无第 7 个模块）。

## 费用

- 外部模型调用 0 次、网络请求 0 次、外部费用 0 元。仅消耗平台额度（源码阅读 + 聚焦测试运行 + K 脚本重跑）。
- data/ 只读，默认库 SHA256 前后一致（`3d6d7866…`）。

## 下一步

1. 剩余 25 个零覆盖模块按序继续：`agents.course_evidence`、`data_ingest.build_index`（先设计 embedding 桩）、`storage.data_http`/`evaluation_http`、`document_library`，scripts/ 21 个按 K 建议的使用频率分级（regression_battery、verify_data_catalog 优先，一次性迁移脚本可不补）。
2. 主会话合并本分支后重跑 `scripts/test_structure_map.py --json` 刷新正式基线（本 worktree 扫描数 133/701 仅为分支口径）。
3. 考虑把本轮 `_answer`/`_evidence_answer` 式「真实作答流 seeding」helper 提炼为 tests/ 共享 fixture（避免下一轮重复实现）。

## 停止原因

平台额度收紧（Mistral 平台额度已用约一半，协调方下达收窄指令）：6 个目标模块已全部 Green、ruff 通过、K 脚本零覆盖消除证实、记录与产物已 commit 后停止；未开发任何目标清单之外的新模块测试。
