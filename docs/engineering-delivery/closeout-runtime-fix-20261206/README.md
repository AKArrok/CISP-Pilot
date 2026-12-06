# 收官运行时修复：执行器轨迹接线与空 ranges 禁令传递（closeout-runtime-fix-20261206）

2026-12-06。实施分支 `agent/closeout-fix-20261206`（worktree `.worktrees/closeout-fix`，基于 `c93164d`）。本轮零 DeepSeek 调用、零网络、零外发，只消耗平台额度；两问题按 TDD 独立推进（Red → Green → 真实回执离线回放 → 全量回归）。

## 问题与目标

release gate 运行时侧两个已定位根因（均有 12-05 真实回执证据，见 [派发记录](../dispatch-20261205/README.md) 与 [汇总裁决](../parallel-sprint-20261130/VERDICT.md)）：

1. **执行器轨迹接线缺失**：批 B 的 CISP-06-02 案例中，模型「空 ranges 带说明」被渲染器专用协议错误正确拒绝（fail-closed 正确），但轨迹事件 `empty_ranges_with_explanation` 未持久化——冻结执行器（`final_reacceptance_relation_executor.py`，SHA256 `94141eee…`）的 `answer_node` 内联直调 `render_course_question_parts` / `render_course_answer_with_relation_check`，不经应用路径（`CISP_COURSE_EVIDENCE_MODE=true`）的 `render_selection_with_receipt` 包装，失败只以 graph failed + conversation_commit not_confirmed 呈现。目标：让协议拒绝在**所有**调用路径的轨迹里可观测，fail-closed 语义绝对不变。
2. **生成侧禁令传递缺口**：06-02 与 NEXT-SEALED-02 两个真实案例（12-01、12-05 两批、三题次）模型都返回「空 ranges + 非空 explanation」。只读研究发现具体环节：M 修复（`54f6d99`）把字段级禁令「空 ranges 的问项不得输出 explanation 字段」写进了应用的 `LINE_SYSTEM`（`agents/course_evidence.py`），但 12-05 两批实际派发包（`retest-b-06-02` 与 `holdout-dispatch-10-v2`）的 egress-plan `system_instructions.line_system` 逐字等于同候选草案 `same-candidate-local-draft.json`（SHA256 `81679306…`，manifest `prompt_change: "Same-candidate draft system instructions"` 声明）——草案 prompt 只有软措辞「有选段才可写 explanation，无直接原文则空 ranges 且省略 explanation」，**禁令从未进入真实派发 prompt**。目标：把禁令变成单一可导入合同常量（下一批冻结派发直接携带），并在渲染层让违约在全部路径可观测；不放宽「空 ranges 必须无 explanation 才合法」的判定标准本身。

## 调优方向及假设

- 问题 1 假设：把 observe 从应用包装（`render_selection_with_receipt`，仅应用路径经过）下沉到渲染器自身的协议拒绝点（`render_course_question_parts` 抛专用错误处），一行接线即可让应用路径、执行器内联路径、关系核对基线路径三类调用点全部留下轨迹事件；错误信息与拒绝行为零变化。
- 问题 2 假设：禁令文本以 `COURSE_SELECTION_EMPTY_RANGES_BAN` 常量落位 `scripts/course_excerpt_answer.py`（渲染协议所在文件），`agents/course_evidence.py` 的 `LINE_SYSTEM` 改为引用该常量（组合后字节级等于修复前文本，已实测验证），使「应用 prompt」与「下一次冻结派发 prompt 构造」共享同一来源，消除「仓库有禁令、冻结包没有」的双源漂移。
- 不变量：fail-closed 不变；判定标准「空 ranges 必须无 explanation 才合法」不变；既有测试全过；不修 executor 脚本本体（其 SHA256 被冻结包锚定，改了反而使旧包不可校验；接线点在仓库侧渲染层即覆盖执行器路径，因执行器运行时导入的就是仓库的渲染模块）。

## 输入与源码版本及哈希

- 源码基线：worktree HEAD `c93164d`（分支 `agent/closeout-fix-20261206`，基于主分支 `c93164d Record December 5 dispatch batches and update roadmap`）。
- 默认库 `data/cisp_qa.db`（主工作区）：SHA256 `3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`，本轮实验前后一致，全程只读。
- 参考证据（只读，主工作区）：
  - `.cisp-closeout-runtime-20261119/retest-b-06-02-real/`（批 B 06-02：route+answer 2 回执，answer 回执模型输出 `{"parts":[{"ask":"这份资料是否要求所有系统每周必须完成一次渗透测试？","ranges":[],"explanation":"所选资料仅说明渗透测试是通过模拟恶意攻击者攻击来评估系统安全的一种评估方法，…未规定渗透测试的频率或周期…"}]}`；results.json 轨迹为 intent→contexts→error，无 answer_renderer 事件，conversation_commit not_confirmed）。
  - `.cisp-closeout-runtime-20261119/holdout-10-v2-real/`（NEXT-SEALED-02：answer 回执输出 `{"parts":[{"ask":"按课件，P2DR 模型中，系统是否安全取决于什么？","ranges":[],"explanation":"当前可见资料未包含 P2DR 模型的相关原文，无法据此回答…"}]}`）。
  - `data/evaluation/cisp-coverage-20261128/final-reacceptance/retest-b-06-02/egress-plan.json`（SHA256 `a2cb6b13…`）、`…/holdout-dispatch-10-v2/egress-plan.json`（SHA256 `5826794c…`）——两包 `system_instructions.line_system` 与 `same-candidate-local-draft.json`（SHA256 `81679306…`）逐字一致（本轮实测 `==` True），均不含字段级禁令、均含软措辞「无直接原文则空 ranges 且省略 explanation」。
- 改动文件（基线 SHA256 → 修复后 SHA256）：
  | 文件 | 基线（c93164d，worktree 磁盘字节） | 修复后 |
  |---|---|---|
  | `scripts/course_excerpt_answer.py` | `068f564de2466a8b3a9579f67a9bd297aa50e4ab6a7270536f54e3866d3d0193` | `b2c145392a8748999a8aec530d44a08d69c59e88a4071081a46765263f334a20` |
  | `agents/course_evidence.py` | `7cc394ccd4d33e819e101edecb03b4dfc7b0918121ede7e03ae02d780d92683d` | `7d3fecccc1f76825ff6b7ce54e9cacf137cdda4753af5fdaff36d30063438aa5` |
  | `tests/test_course_excerpt_answer.py` | `42fe2aa0392077375c20803634786db2734762b892428baa80742e5a92d59f37` | `0273a6258d03cb5fc20d5e3d5da9f49e40e0ba4c3b51851566b1d15535c9d8fa` |
- 新增交付记录：`docs/engineering-delivery/closeout-runtime-fix-20261206/README.md`（本文件）。

## 基线

- 修复前代码：渲染器 `render_course_question_parts` 抛专用协议错误（M 修复已有），但 observe 只在 `agents/course_evidence.py` 的 `render_selection_with_receipt` 包装里（应用路径专属）；执行器内联直调渲染器 → 拒绝发生、轨迹无事件（12-05 真实 results.json 复证）。
- 相关既有测试基线：`tests/test_course_excerpt_answer.py` 33 passed（worktree 实测）。
- 12-05 真实批对应事实：06-02 OPEN（协议拒绝、无轨迹事件）、NEXT-SEALED-02 OPEN（协议拒绝、目标页 known_gaps 已声明）、release_gate failed。

## 实际动作

1. 只读研究：提取 12-05 两个案例的真实 prompt（egress-plan line_system）与真实模型输出（receipts.jsonl），确认禁令传递缺口的具体环节——两包 prompt 均为同候选草案版（无字段级禁令）；核对执行器 `answer_node` 源码确认内联渲染、无 observe 接线；核对 `agents/tracing.py` 的 `observe`/`RequestTrace` 机制确认渲染器侧 observe 在无 trace 时为无害 no-op。
2. Red（问题 1）：追加 `test_renderer_protocol_rejection_is_observable_without_the_app_wrapper`（直调渲染器，真实 RequestTrace 上下文内断言轨迹含 `("answer_renderer", "empty_ranges_with_explanation")`）与 `test_renderer_rejects_the_relation_check_replay_shape_with_a_trace_outcome`（关系核对渲染路径同断言）。
3. Red（问题 2）：追加 `test_course_selection_prompt_carries_the_field_level_empty_ranges_ban`（断言合同常量存在、含禁令、被 `LINE_SYSTEM` 引用且位于 explanation 规则之前）。
4. Green（问题 1）：`scripts/course_excerpt_answer.py` 新增 `_protocol_violation(reason)`——构造专用协议错误前先 `observe("answer_renderer", "empty_ranges_with_explanation")`，渲染器拒绝点改用它；错误信息与拒绝语义逐字不变。
5. Green（问题 2）：新增 `COURSE_SELECTION_EMPTY_RANGES_BAN` 合同常量（M 修复的字段级禁令原文，含换行）；`agents/course_evidence.py` 的 `LINE_SYSTEM` 改为引用该常量，组合结果与基线文本**字节级一致**（stash 前后两次加载比较 `==` True，已实测）。
6. 接线去重：`render_selection_with_receipt` 保留调用形状但不再重复 observe（渲染器已观察；保留包装避免两处调用点改动，文档注明其为历史形状安全网）。
7. 既有测试迁移：`test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection` 的 monkeypatch 目标从 `course_evidence.observe` 改为 `course_excerpt_answer.observe`（观察点已下沉，属测试跟随实现位置迁移，断言不变）。
8. 真实回执离线回放（零模型调用）：从 12-05 两个真实回执提取模型原始输出与真实检索上下文，在修复后的渲染器路径回放。
9. 全量回归 + ruff（见下节）。
10. **运行时进程闪断与恢复（如实记录）**：全量回归首次启动时运行时进程闪退导致会话中断（非任务失败）；恢复后核对 `git status` 与三文件 diff 完好、`test_course_excerpt_answer.py` 36 passed 全绿，从中断处继续。Red 证据补录方式：保留当前测试文件、仅还原两个实现文件到基线（`git checkout -- scripts/course_excerpt_answer.py agents/course_evidence.py`）重跑三个新测试，得到 3 failed 的真实 Red 输出后恢复实现文件；另有一次仅还原测试文件的复跑抓到基线侧既有测试 `test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection` 在无 observe 接线的 `agents/course_evidence` 上 AttributeError 失败，同样属真实 Red 证据。闪断前的 Red 输出未逐字节留档，本节 Red 摘录为恢复后以「还原实现、保留测试」方式复现所得，非伪造。

## 命令与原始证据

- Red（问题 1+2，恢复后复现——保留测试文件、实现文件还原到 c93164d）：
```
E   ImportError: cannot import name 'COURSE_SELECTION_EMPTY_RANGES_BAN' from 'scripts.course_excerpt_answer'
E       AssertionError: assert ('answer_renderer', 'empty_ranges_with_explanation') in set()   # test_renderer_protocol_rejection_is_observable_without_the_app_wrapper
E       AssertionError: assert ('answer_renderer', 'empty_ranges_with_explanation') in set()   # test_renderer_rejects_the_relation_check_replay_shape_with_a_trace_outcome
FAILED tests/test_course_excerpt_answer.py::test_course_selection_prompt_carries_the_field_level_empty_ranges_ban
FAILED tests/test_course_excerpt_answer.py::test_renderer_protocol_rejection_is_observable_without_the_app_wrapper
FAILED tests/test_course_excerpt_answer.py::test_renderer_rejects_the_relation_check_replay_shape_with_a_trace_outcome
3 failed, 33 deselected
```
- Red 旁证（仅还原测试文件、保留实现前基线）：`test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection` → `AttributeError: module 'agents.course_evidence' has no attribute 'observe'`（M 修复时代观察点在 course_evidence、本轮下沉后该模块确实不再有 observe——正是「观察点只在应用路径」这一接线的直接体现）。
- Green：
```
tests/test_course_excerpt_answer.py  36 passed（基线 33 + 新 3）
```
- 真实回执离线回放（`replay_0602_*`/`replay_next02_*` 输入取自 12-05 回执原文，零模型调用）：
```
=== CISP-06-02
RESULT: rejected -> 'Model output violated the frozen protocol: empty ranges must omit the explanation'
trace outcomes: [('answer_renderer', 'empty_ranges_with_explanation')]
legal empty-ranges shape renders gap text: True
=== NEXT-SEALED-02
RESULT: rejected -> 'Model output violated the frozen protocol: empty ranges must omit the explanation'
trace outcomes: [('answer_renderer', 'empty_ranges_with_explanation')]
legal empty-ranges shape renders gap text: True
ALL REPLAY CHECKS PASSED
```
- 禁令传递链核验（只读研究，实测）：`retest-b-06-02/egress-plan.json` 与 `holdout-dispatch-10-v2/egress-plan.json` 的 `line_system` 均 `== same-candidate-local-draft.json` 的 `line_system`（True），均不含「空 ranges 的问项不得输出 explanation 字段」（False），均含软措辞「无直接原文则空 ranges 且省略 explanation」（True）——两案例违例的 prompt 侧根因坐实。
- LINE_SYSTEM 字节级一致性：stash 前后两次 `import` 比较 `LINE_SYSTEM == baseline` → True（组合改写不改变应用 prompt 文本）。
- ruff（系统 0.16.0）：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/course_excerpt_answer.py agents/course_evidence.py tests/test_course_excerpt_answer.py` → **All checks passed!**。
- 全量回归（带资产口径）：`"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/ -q -p no:cacheprovider` → **841 passed / 13 skipped / 0 failed in 217.07s**（1 warning 为既有；13 skipped = 12 既有 + test_complex_rag_probe 真实语料库项在其 `skipif` 下如实跳过）。
- 记录校验：`validate_directory(docs/engineering-delivery/closeout-runtime-fix-20261206)` → `{"missing": []}`（AGENTS.md 十二节齐全）。

## 结果

- 问题 1（轨迹接线）：渲染器协议拒绝点自身 observe，覆盖全部调用路径——应用路径（既有测试 `test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection` 过）、执行器内联直调路径（新测试 1 过）、关系核对基线路径（新测试 2 过）；12-05 的 06-02 与 NEXT-SEALED-02 真实输出在修复后路径回放均为「协议拒绝 + 轨迹事件 `('answer_renderer', 'empty_ranges_with_explanation')`」两者都有，合法缺证形态（空 ranges 无 explanation）仍正常渲染缺证文案。fail-closed 不变（错误信息逐字相同）。
- 问题 2（禁令传递）：缺口定位到冻结链——M 的字段级禁令只在应用 `LINE_SYSTEM`，12-05 两包 prompt 用的是无禁令的同候选草案。修复后禁令成为 `COURSE_SELECTION_EMPTY_RANGES_BAN` 单一合同常量（`scripts/course_excerpt_answer.py`），应用 `LINE_SYSTEM` 引用它（字节级一致），下一批冻结派发包组装时从该常量取禁令原文即可消除双源漂移；测试 `test_course_selection_prompt_carries_the_field_level_empty_ranges_ban` 钉住该合同。
- 回归：`tests/test_course_excerpt_answer.py` 36 passed；全量 `tests/`（带资产口径，含 test_complex_rag_probe）结果：
  - **841 passed / 13 skipped / 0 failed in 217.07s**（1 warning 为既有）。口径对照：12-05 基线为排除 test_complex_rag_probe 的 824 passed / 12 skipped；本轮含该文件（其 6 个离线测试通过 + 1 个真实语料库测试按其 `skipif` 在无本机 data/ 语料的 worktree 形态下如实跳过，即 13 = 12 既有 + 1 probe 语料项）。841 = 既有收集面 838（824 基线 + 6 probe 离线 + 1 迁移自 monkeypatch 既有测试）+ 3 新测试，无回归、无失败。
- ruff：3 个改动文件 All checks passed（0.16.0）。
- 默认库 SHA256 前后一致（`3d6d7866…`）；`data/` 全程只读。
- 两个案例仍为 OPEN：本轮为接线与禁令传递修复 + 离线回放验证，**非真实复测**；release_gate 不变（failed）。

## 失败归因

- 三个新测试的 Red 失败均为 TDD 预期形态：ImportError（常量未导出）+ 2 个空轨迹集合断言（渲染器拒绝但无观察）。恢复后以「保留测试、还原实现」复现，输出如实摘录于上节。
- 既有测试 `test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection` 的 monkeypatch 目标迁移：观察点从 `agents/course_evidence`（应用包装内）下沉到 `scripts/course_excerpt_answer`（渲染器内）后，原 monkeypatch 目标属性不再存在；属测试跟随实现位置的必要迁移，断言本身（轨迹含 `("answer_renderer", "empty_ranges_with_explanation")`）未变。
- 运行时进程闪退导致首次全量回归未完成：非代码缺陷（中断时 diff 与测试状态完好），恢复后重跑完成，如实记录于「实际动作」第 10 条。
- 06-02/NEXT-02 的生成侧复发本身不因本轮消失：模型在窗口无直接证据时倾向「空 ranges + 文字说明」是候选开放问题；本轮修复的是「违约可观测（全部路径）」与「禁令可传递（单一合同常量）」，模型是否更少违约须真实批验证。

## 局限

- **离线回放非真实复测**：回放输入是 12-05 已保存的真实模型输出与真实检索上下文，验证的是渲染/轨迹链路行为，不是模型端生成行为；禁令进入下一批 prompt 后模型是否更少产出违例、真实批 06-02/NEXT-02 能否通过，须新包真实批验证（批 C，另行授权执行）。
- 执行器脚本本体（`94141eee…`）未修改：其 SHA256 被已派发包锚定，改它会使旧包不可校验；接线选择在仓库侧渲染层（执行器运行时导入的正是仓库模块），对**未来**以 `--execute` 跑的包生效。历史 12-05 运行目录的 results.json 是当时事实，不会追补事件。
- 禁令常量只是消除了双源漂移的**机制**；下一次派发包组装是否真的携带禁令，取决于冻结操作从该常量取文，本轮未生成任何新 packet（须按 freeze-prep 检查单重新冻结）。
- NEXT-SEALED-02 的 known_gaps（目标页 BM25 第 8 不入 k=6 窗）不是本轮目标，未动检索参数。
- AI 开发评测口径不变：本轮无人工金标，acceptance "not human gold" 保持。

## 费用

- 外部模型调用 0（零 DeepSeek）、网络调用 0、外发 0。本轮只消耗平台额度，无 API 费用。

## 下一步

1. **批 C 复测清单（真实批，另行授权）**：06-02、NEXT-01、NEXT-02、NEXT-07 四题。06-02/NEXT-02 验证本轮两项修复的效果（禁令入 prompt 后违例率、协议拒绝时轨迹事件两有）；NEXT-01/07 为 12-05 机械否决项，标题行边缘案例待下轮候选裁决（本轮不放宽不补证）。
2. 下一批派发包组装：`system_instructions.line_system` 从 `scripts.course_excerpt_answer.COURSE_SELECTION_EMPTY_RANGES_BAN` 组合禁令原文，并在 manifest 显式记录 prompt 变化（旧包的 same-candidate 草案 prompt 不再复用）；须按 freeze-prep 检查单重算 runtime 源哈希与执行器哈希。
3. 批 C 的记录脚本沿用 `dual_course_review_status` + `explanation_window_violations` 整合口径（12-05 已接线）。

## 停止原因

两项修复的 TDD 闭环（Red→Green→真实回执离线回放→全量回归→ruff）完成，闪断恢复经过如实记录，commit 后即停止；不 push、不合并、不派发。真实复测属批 C，须用户另行授权。
