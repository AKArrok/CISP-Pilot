# 开放案例修复：输出约束执行与说明-窗口一致性审阅（open-case-fix-20261205）

2026-12-05。实施分支 `agent/open-fix-20261205`（worktree `.worktrees/open-fix`，基于 `65c71f2`）。本轮零 DeepSeek 调用、零网络调用、零外发；修复与验证全部离线完成，只消耗平台额度。两个修复按 TDD 独立推进：先 Red（测试复现真实失败形态并失败）、后 Green（最小修复）、再回归。

## 1. 问题与目标

2026-12-01 付费复测批（commit 9420e27，见 [冻结与复测](../freeze-prep-20261130/README.md) 与 [续接](../cisp-coverage-20261128/continuation.json) `freeze_prep_retest` 节点）留下两个 OPEN 案例的精确失败证据：

1. **CISP-06-02（输出协议违约）**：模型返回空 `ranges` 却带非空 `explanation`（回执原文：`{"parts":[{"ask":"这份资料是否要求所有系统每周必须完成一次渗透测试？","ranges":[],"explanation":"所选资料仅说明渗透测试…覆盖率较低…缺证。"}]}`），违反冻结 line_system 的「无直接原文则空 ranges 且省略 explanation」约束；`render_course_question_parts` 护栏正确 fail-closed 拒绝（renderer_protocol_gate=error），HTTP 未完成，批在该案例停止，route+answer 2 次调用已耗、未进审阅。
2. **M-B1（审阅层盲区）**：模型选行 1-9 行（end=9），explanation 却声称「信息安全分析（安全要求、安全环境）」——该内容在第 10 行，窗口未选入（citation_window_completeness=failed）；**两份隔离上下文 AI 审阅均判 pass、未检出该缺口**（回执原文均为 `{"verdict":"pass","issues":[],...}`）。监督代理 VERDICT 已把此定性为「审阅层盲区」，并明确「review_system 需增加 explanation 逐句对照所选行窗口的机械核对，AI 审阅结论不能单独作为通过依据」。

目标：
- 06-02：在输出协议执行层让「空 ranges 必须无 explanation」约束更早、更明确地执行——渲染器对该矛盾形态给出指名协议违约的结构化错误，回答节点在轨迹中留下结构化回执（`answer_renderer`/`empty_ranges_with_explanation`），使复测能区分「模型输出违约」与「系统错误」；同时强化 LINE_SYSTEM 约束的显著位置。**护栏 fail-closed 语义不放宽：矛盾输出继续被拒绝，绝不静默放行。**
- M-B1：增加说明-窗口一致性的机械核对（程序级比对 explanation 引用内容与实际所选窗口边界），并在双 AI 审阅的整合逻辑中加入该程序级否决——即使两份 AI 审阅均判 pass，只要机械核对发现 explanation 引用窗口外行，案例必须判 failed。

## 2. 验收条件（开工前写清）

- 06-02：
  - Red 测试用真实失败形态（空 ranges + 非空 explanation）复现护栏拒绝，且断言专用协议错误信息；实施前失败（当前错误信息为通用 `A bounded explanation needs original evidence...`，无法区分）。
  - 修复后：矛盾输出仍被 ValueError 拒绝（fail-closed 不变）；错误信息指名 `Model output violated the frozen protocol: empty ranges must omit the explanation`；`answer_from_course_evidence` 在拒绝前记录 `("answer_renderer", "empty_ranges_with_explanation")` 轨迹观察；LINE_SYSTEM 中「空 ranges 的问项不得输出 explanation 字段」置于任何 explanation 规则之前。
  - 相关既有测试全过、ruff 过。
- M-B1：
  - Red 测试用 M-B1 真实失败形态构造固定 fixture（窗口止第 9 行、explanation 引第 10 行「信息安全分析：分析安全要求、分析安全环境」），机械核对必须标记第 10 行；实施前函数不存在（ImportError）。
  - 修复后：`explanation_window_violations` 对失败形态返回 `{"ask":…,"source":1,"line":10}`；对核对后的正确窗口（扩到第 10 行，即 11-29 回放口径）返回空；对无 explanation 的问项不误报。
  - 整合层 `dual_course_review_status`：双审均 pass + 存在窗口违规 → status=failed、inconsistent=True、reason=`explanation_asserts_unselected_lines`；无违规时保持双审原结论（双 pass→passed，一 uncertain→unknown，非双审→error）。
  - 用 2026-12-01 真实回执（retest-b1 的 reviews.jsonl 原文 + actual-contexts）离线验证：机械核对标记第 10 行，双审原文 pass 被整合否决为 failed。
  - 相关既有测试全过、ruff 过。

## 3. 输入与源码版本及哈希

- 基线：worktree HEAD `65c71f2`（分支 `agent/open-fix-20261205`）。
- 默认库 `data/cisp_qa.db`（主仓库）：SHA256 `3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`，实验前后一致（`data/` 全程只读，未写任何 data 文件）。
- 参考证据（只读）：`.cisp-closeout-runtime-20261119/retest-open-3-real/`（06-02 回执：route 1 + answer 1，`failure.json` error_type=RuntimeError；模型原始输出见 receipts.jsonl）与 `.cisp-closeout-runtime-20261119/retest-b1-real/`（M-B1 回执：answer 原文 `{"parts":[{"ask":"风险管理的背景建立阶段要做哪些准备和分析？","ranges":[{"source":1,"start":1,"end":9}],"explanation":"…信息安全分析（安全要求、安全环境）。"}]}`；review_1/review_2 均 verdict=pass）。两目录在主仓库本机，未进入本 worktree 提交。
- 改动文件（基线 SHA256 → 修复后 SHA256）：
  | 文件 | 基线（65c71f2） | 修复后 |
  |---|---|---|
  | `scripts/course_excerpt_answer.py` | `6a62d447…5a232d` | `068f564d…d0193` |
  | `scripts/audit_ai_review.py` | `f0a69e90…96aca` | `1629accb…a8a0beb` |
  | `agents/course_evidence.py` | `762eaba0…1ecccf` | `7cc394cc…d92683d` |
  | `tests/test_course_excerpt_answer.py` | `c8859101…e3cd6497` | `42fe2aa0…92d59f37` |
  | `tests/test_ai_review_audit.py` | `803f5302…ab319844` | `137cb094…17a91be9` |
- 新增交付记录：`docs/engineering-delivery/open-case-fix-20261205/README.md`（本文件）。

## 4. 基线（开工时现状）

- 相关既有测试（`tests/test_course_excerpt_answer.py` + `tests/test_course_relation_check.py` + `tests/test_ai_review_audit.py`）：55 passed。
- 全量本机回归（共享 venv，排除 `tests/test_complex_rag_probe.py`——该文件在基线 `65c71f2` 即因缺少 `scripts/probe_complex_rag.py` 收集失败，与本轮无关，详见第 9 节）：**816 passed / 12 skipped**。
- 两个 OPEN 案例维持 open；`release_gate` 仍为 `failed`。

## 5. 实际动作与命令

按「复现 → 定位 → 最小修复 → 同输入复测 → 负例与回归」推进，两问题独立：

1. 只读定位：`render_course_question_parts`（`scripts/course_excerpt_answer.py`）、课程问答输出协议 `LINE_SYSTEM`（`agents/course_evidence.py`）、审阅整合 `course_question_review_outcome`（`scripts/audit_ai_review.py`）；读取 retest-open-3/retest-b1 回执原文与 freeze-prep README 失败描述。
2. 06-02 Red：在 `tests/test_course_excerpt_answer.py` 追加 3 个测试（专用协议错误信息、回答节点 fail-closed 且留轨迹观察、LINE_SYSTEM 约束位置），运行确认 3 failed。
3. 06-02 最小修复：渲染器把「空 ranges 带非空 explanation」从通用 bounded-explanation 错误中拆出为专用协议错误；`agents/course_evidence.py` 新增 `render_selection_with_receipt` 包装两个渲染调用（拒绝前 `observe("answer_renderer", "empty_ranges_with_explanation")` 后原样重抛）；`LINE_SYSTEM` 重排：新增「空 ranges 的问项不得输出 explanation 字段」置于「有证据才写 explanation」之前。
4. M-B1 Red：在 `tests/test_course_excerpt_answer.py` 追加 3 个测试（M-B1 fixture 检出第 10 行、正确窗口不误报、无 explanation 不误报，首两个先于函数存在，ImportError），在 `tests/test_ai_review_audit.py` 追加 2 个整合否决测试（ImportError），运行确认失败。
5. M-B1 最小修复：`scripts/course_excerpt_answer.py` 新增 `explanation_window_violations(raw, contexts)`——对每个带 explanation 的问项，把 explanation 与全部资料行做去空白比对，任一 ≥6 字符片段同时出现在某未选行且未出现在所选窗口内即标记该行（`WINDOW_OVERLAP_CHARS=6`）；`scripts/audit_ai_review.py` 新增 `dual_course_review_status(reviews, window_violations)`——双审整合时窗口违规直接 failed/inconsistent=True，无违规时保持双审结论。
6. 同输入复测与负例：用 2026-12-01 真实回执数据（retest-b1 的 actual-contexts、reviews.jsonl 原文；retest-open-3 的 01-01/02-02 answer 回执）离线复验：M-B1 失败形态检出第 10 行、双审 pass 被否决；正确窗口（end=10）零违规；02-02 通过形态零违规；06-02 矛盾形态被渲染器以专用错误拒绝且真实 `RequestTrace` 快照含 `answer_renderer` 事件。
7. 回归与 ruff：命令（共享 venv）：
   - `"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/ -q -p no:cacheprovider --ignore=tests/test_complex_rag_probe.py`
   - `"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/course_excerpt_answer.py scripts/audit_ai_review.py agents/course_evidence.py tests/test_course_excerpt_answer.py tests/test_ai_review_audit.py`

## 6. 原始证据（Red/Green 摘录）

06-02（Red，实施前）：
```
FAILED tests/test_course_excerpt_answer.py::test_empty_ranges_with_explanation_names_the_output_protocol_violation
E   AssertionError: Regex pattern did not match.
E     Expected regex: 'empty ranges must omit the explanation'
E     Actual message: 'A bounded explanation needs original evidence and no citation markup'
FAILED tests/test_course_excerpt_answer.py::test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection
FAILED tests/test_course_excerpt_answer.py::test_line_system_prompt_states_the_empty_ranges_contract_up_front
3 failed, 27 passed
```

06-02（Green，实施后）：
```
tests/test_course_excerpt_answer.py::test_empty_ranges_with_explanation_names_the_output_protocol_violation PASSED
tests/test_course_excerpt_answer.py::test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection PASSED
tests/test_course_excerpt_answer.py::test_line_system_prompt_states_the_empty_ranges_contract_up_front PASSED
真实 RequestTrace 快照复验（专用脚本）：
renderer rejected: Model output violated the frozen protocol: empty ranges must omit the explanation
trace events: [{'stage': 'answer_renderer', 'outcome': 'empty_ranges_with_explanation', 'elapsed_ms': 1.3}]
```

M-B1（Red，实施前）：
```
E   ImportError: cannot import name 'explanation_window_violations' from 'scripts.course_excerpt_answer'
E   ImportError: cannot import name 'dual_course_review_status' from 'scripts.audit_ai_review'
FAILED tests/test_ai_review_audit.py::test_dual_pass_reviews_cannot_survive_the_window_consistency_violation
FAILED tests/test_ai_review_audit.py::test_dual_review_status_without_violations_keeps_the_reviewed_outcome
2 failed, 18 passed
```

M-B1（Green，实施后）：
```
tests/test_course_excerpt_answer.py::test_window_check_flags_the_mb1_explanation_quoting_an_unselected_line PASSED
tests/test_course_excerpt_answer.py::test_window_check_passes_when_the_explanation_stays_inside_the_selected_lines PASSED
tests/test_course_excerpt_answer.py::test_window_check_ignores_parts_without_an_explanation PASSED
tests/test_ai_review_audit.py::test_dual_pass_reviews_cannot_survive_the_window_consistency_violation PASSED
tests/test_ai_review_audit.py::test_dual_review_status_without_violations_keeps_the_reviewed_outcome PASSED
```

真实回执离线复验（同输入复测与负例，专用脚本、零模型调用）：
```
# retest-b1 真实上下文 + 真实 M-B1 失败形态（end=9）：
FAILED-shape violations: [{'ask': '风险管理的背景建立阶段要做哪些准备和分析？', 'source': 1, 'line': 10}]
# 正确窗口（end=10，11-29 回放口径）：
PASSED-shape violations: []
# retest-b1 真实双审原文（均 verdict=pass）+ 窗口违规整合：
per-review audits: ['passed', 'passed']
integrated status: {'status': 'failed', 'inconsistent': True,
  'reason': 'explanation_asserts_unselected_lines',
  'window_violations': [{... 'source': 1, 'line': 10}]}
# retest-open-3 02-02 通过形态（V4.2 第5页 8-10 行）：
violations 02-02: []
```

## 7. 结果

- 06-02：矛盾输出（空 ranges + 非空 explanation）仍被 fail-closed 拒绝（不放宽）；错误信息与轨迹回执现在可区分「模型输出违约」与「系统错误」；LINE_SYSTEM 把该约束前移并改写为字段级禁令（「空 ranges 的问项不得输出 explanation 字段」），降低模型产出矛盾输出的概率。
- M-B1：新增说明-窗口一致性机械核对并接入双审整合否决。M-B1 真实失败形态被机械检出（第 10 行越窗），两份 AI 审阅均 pass 的情况下整合结论判 failed——审阅层盲区获得程序级兜底。
- 本轮新增 8 个测试；相关既有测试与全量回归全过：`tests/` 全量 **824 passed / 12 skipped / 0 failed**（基线 816 passed / 12 skipped，净增 8，无回归）；ruff 对 5 个改动文件 **All checks passed!**。
- 默认库 SHA256 前后一致（`3d6d7866…`）；`data/` 全程只读。
- 两案例仍为 OPEN：本轮为修复与离线验证，非真实复测通过；`release_gate` 不变。

## 8. 失败归因

- 过程中的测试失败均按 TDD 预期发生：06-02 Red 3 failed（错误信息不匹配/观察缺失/prompt 约束缺失）、M-B1 Red 2 failed + 1 collection error（函数未实现）。实施中 1 次测试自身口径修正：`test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection` 首版用 `object()` 充当 LLM 触发 `AttributeError: 'object' object has no attribute 'with_config'`，属测试夹具错误（`answer_from_course_evidence` 需要 `llm.with_config`），改为 `MagicMock` 后通过，非实现缺陷。
- 复核发现基线既有事实（非本轮缺陷、未修改）：`tests/test_complex_rag_probe.py` 在基线 `65c71f2` 即因 `scripts/probe_complex_rag.py` 不存在而收集失败（stash 复现确认），本轮如实记录并从全量命令排除，不顺手修复（与两个目标无关）。

## 9. 局限

- **离线验证非真实复测**：所有 Green 证据来自固定 fixture 与 2026-12-01 已保存回执的离线回放；修复效果（模型端是否更少产出矛盾输出、真实批是否能通过）须重新冻结派发后由真实批验证。
- `explanation_window_violations` 是字符级机械比对（≥6 字符去空白片段），只能证明「explanation 引用了窗口外原文行」，不证明语义正确、不覆盖改写/概括后不含原文片段的越窗断言；阈值 6 为本轮口径，未做大规模误报统计（仅对 01-01、02-02、M-B1 三题真实上下文复验）。
- `dual_course_review_status` 是新的整合入口；既有 `record_*` 中台脚本（`data/evaluation/`，只读）仍用旧口径，下一批记录脚本须切换到新整合函数才能生效。
- 双审整合否决目前为库函数级实现；下一个冻结包的执行器/记录器须显式调用（须按 freeze-prep 7 步检查单重新冻结、重算 runtime 源哈希），本轮未生成任何新 packet。
- 06-02 修复不改变「模型可能仍产出矛盾输出」的事实，只是让违约可分类、约束更难触发；真实批中该形态再现时仍是拒绝（消耗调用），这是有意保持的 fail-closed 语义。

## 10. 费用

- 外部模型调用 0（零 DeepSeek）、网络调用 0、外发 0。本轮只消耗平台额度（无 API 费用）。

## 11. 下一步（待批准，本轮不自行派发）

1. 按 freeze-prep-20261130 README 的 7 步检查单重新冻结派发：同候选草案 + 本轮修复后的源码（重算 runtime-source-hashes.json 与执行器哈希），06-02 与 M-B1 按同样口径真实复测，验证修复效果（待用户授权，新批新包新授权）。
2. 下一批的中台记录脚本须采用 `dual_course_review_status(reviews, explanation_window_violations(selection, contexts))` 整合口径，使程序级窗口否决进入正式验收链。
3. 基线遗留 `tests/test_complex_rag_probe.py` 缺 `scripts/probe_complex_rag.py` 的问题移交独立工作项处理（非本轮范围）。

## 12. 停止原因

任务范围内的两个修复已完成 TDD 闭环（Red→Green→回归→ruff）、离线复验与记录，commit 后即停止；真实复测派发须单独授权，本轮不自行派发。
