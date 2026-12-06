# 候选侧生成修复：空 ranges 问项带 explanation（gen-fix-20261206）

2026-12-06。实施 worktree `.worktrees/gen-fix`，分支 `agent/gen-fix-20261206`，基于 `60bf9a1`（收官头）。本轮**零 DeepSeek 调用、零网络、data/ 只读**；修复效果留主会话统一小验证批。

## 问题与目标

release gate 两个 open 案例根因已收窄到候选生成侧：CISP-06-02（12-01、12-05、12-06 三次真实复测均为「空 ranges + 非空 explanation」）与 NEXT-SEALED-02（12-06 批 C 两次均为「空 ranges + 保留空串 explanation 字段」）。目标：在渲染前的候选输出处理层做最小修复，使模型不再产出该形态，**冻结判定标准本身（空 ranges 必须无 explanation 才合法）不放宽**。

## 调优方向及假设（两个方向及证据取舍）

- **方向1a 程序归一放行**：检测到违例形态时程序剥离 explanation 后按合法缺证形态渲染并记录 `violation_normalized`。**证据取舍后放弃**：dispatch-c 三次违例中渲染器按冻结协议 fail-closed 拒绝是 release gate 判定的输入——若程序在渲染前剥离字段放行，gate 将不再度量模型合规性，等于把「模型须输出合法形态」标准改成「程序替模型合法化」。判断这构成标准放宽，故不做（如实交监督验收裁决）。
- **方向1b 更早拒绝+更精确错误**：**已存在且经生产验证**（O 修复 `53e568f`：`_protocol_violation` 专用错误 + `empty_ranges_with_explanation` 轨迹事件，批 C 三次拒绝轨迹全部持久化），无需重复建设；它不消除违例只加速失败，收窄靠方向2。
- **方向2 禁令字段级形态示例（采纳）**：NEXT-02 v4/v5 回执证明模型对禁令做「内容级清空」理解（`"explanation": ""` 字段在场）——理解了「省略内容」没理解「省略字段」；06-02 v3 证明禁令在场（包 manifest `empty_ranges_ban_constant_sha256` 与常量实测一致）仍压不住复杂问项。假设：把禁令措辞改为显式字段级 JSON 形态示例后，两种理解歧义收敛为唯一读法（丢弃键）。这是措辞精确化而非历史标准放宽；效果待小验证批实证。

## 验收条件

1. Red 测试先行：禁令常量缺少形态示例时测试必须失败。
2. 三次真实违例形态（v3 非空说明、v4/v5 空串字段）以结构等价合成 fixture 复现，修复前后都必须**继续被渲染器以专用协议错误拒绝**（防放宽回归）。
3. 应用 `LINE_SYSTEM` 仍拼接禁令且位于 explanation 规则之前（保持批 C 接线形态）。
4. ruff 通过；全量回归计数如实记录。
5. fixture 不含私有正文（合成等价形态）。

## 输入与源码版本及哈希

- 基线：`60bf9a174036d1ac6c68cb9ddf32a7e27ea97d2e`（干净工作区）。
- 真实回执（只读参考，不入 commit）：`.worktrees/dispatch-c-20261206/.cisp-closeout-runtime/open-cases-final-4-v{3,4,5}-real/receipts.jsonl`（answer 阶段原始模型输出）与 `data/evaluation/cisp-coverage-20261128/final-reacceptance/open-cases-final-4-v{3,4,5}/egress-plan.json`（派发 prompt）。
- 三次违例原始形态（answer 阶段回执，结构摘录）：
  - v3（06-02）：`{"parts":[{"ask":"…","ranges":[],"explanation":"所选资料仅说明渗透测试的定义…未规定…时限或频率要求，故该具体规定缺证。"}]}`
  - v4（NEXT-02）：`{"parts":[{"ask":"…","ranges":[],"explanation":""}]}`
  - v5（NEXT-02）：同 v4。
  - 三包 `line_system` 同一（sha256 前16 `22d9e4a82139d9ea`），内含禁令全文；禁令常量 sha256 `493991eb69ca1439…d6507a4` 与三包 manifest 记录一致——**禁令在场仍违例**坐实措辞理解歧义假设。
- data/ 只读，本轮零库操作。

## 基线

- 修复前目标测试（`tests/test_empty_ranges_generation_fix.py`）：`test_ban_constant_names_the_exact_field_level_json_shape` 失败（Red），其余 9 项过（含三次违例形态继续拒绝的防放宽断言）。
- 全量 CI 套件（`tests/run_ci_suite.py`，本机运行）：修复前两次运行分别为 865 passed/1 failed（`test_calibration_profile.py::test_review_card_failure_rolls_back_entire_confirmation`）与 866 passed/13 skipped——该失败为**间歇性**（第二次复跑通过），与本次改动无关（改动文件不在其依赖面）。合并前基线以单次全量验证为准；本轮收到额度收紧指令后未再跑全量（见停止原因）。

## 实际动作

1. 提取三次真实违例输出与派发 prompt（receipts/egress-plan），核对禁令在场性（manifest sha 对照）。
2. 建结构等价合成 fixture `tests/fixtures/empty_ranges_violation_shapes.synthetic.json`（保留键序 `ask/ranges/explanation`、空 ranges、各回执 explanation 空实性；正文全部合成）。
3. 写 Red 测试 `tests/test_empty_ranges_generation_fix.py`（10 项：fixture 结构复现、禁令形态示例、示例不含合规 explanation 键、LINE_SYSTEM 接线、三种形态渲染器拒绝×3、端到端轨迹事件×3）。
4. 确认 Red 后做唯一代码改动：`scripts/course_excerpt_answer.py` 的 `COURSE_SELECTION_EMPTY_RANGES_BAN` 追加字段级形态示例（见下），其余语义、renderer 判定逻辑零改动。

### 禁令文本 diff（组合进 LINE_SYSTEM 后即生效文本）

```diff
 空 ranges 的问项不得输出 explanation 字段：没有直接依据时该项只写 "ask" 和空 "ranges"，
-缺证由程序说明，不将缺证推成允许、禁止或其他结论。
+缺证由程序说明，不将缺证推成允许、禁止或其他结论。该项输出必须形如 {"ask": "…", "ranges": []}
+——不得包含 explanation 键，也不得保留取值为空串的 explanation 键。
```

新常量 sha256：`243f851394e7a290e9b15a77480f5e40138c1bacbbf3c63237053ba11ff6cf9c`（旧 `493991eb…`，供下一批 manifest 对照）。**这不是历史标准放宽而是措辞精确化**：判定规则（渲染器 fail-closed 拒绝两种形态）在修复前后逐字不变，且有防放宽回归测试钉住；下一批组装须记录 `prompt_change` 并携带新常量 sha，由监督验收裁决。

## 命令与原始证据

- 全量基线（修复前）：`…python.exe tests/run_ci_suite.py` → 865 passed/1 failed（间歇）→ 复跑 866 passed/13 skipped。
- Red：`…python.exe -m pytest tests/test_empty_ranges_generation_fix.py -v` →
  `FAILED test_ban_constant_names_the_exact_field_level_json_shape ... assert '"ranges": []}' in '空 ranges 的问项不得输出 explanation 字段：…'`；其余 9 项 PASSED（含三形态拒绝）。
- Green：同命令修复后 → `10 passed`；连同相邻套件 `tests/test_empty_ranges_generation_fix.py tests/test_course_excerpt_answer.py tests/test_course_relation_check.py` → `56 passed in 2.17s`（旧禁令测试 `test_course_selection_prompt_carries_the_field_level_empty_ranges_ban` 等全部保持通过，无历史断言被改）。
- 收集计数：`pytest tests/ --collect-only` → 879 tests collected（改动前）。
- ruff：`ruff check scripts/course_excerpt_answer.py tests/test_empty_ranges_generation_fix.py` → `All checks passed!`

## 结果

- 采纳方向2（禁令措辞精确化为字段级 JSON 形态示例）；方向1a 明确放弃（构成标准放宽），方向1b 已存在无需建设。
- 三次真实违例形态在合成 fixture 中复现，修复前后均被渲染器以 `empty ranges must omit the explanation` 专用协议错误拒绝并留 `empty_ranges_with_explanation` 轨迹事件——冻结标准未被触碰。
- Red→Green 完成；相邻课程套件全绿；ruff 过。全量回归因额度收紧指令未在修复后复跑（见停止原因与局限）。

## 失败归因

- 基线全量中 `test_calibration_profile` 一次失败为间歇性（复跑即过），与本次改动无关，如实保留记录。
- 06-02 三次复发说明 prompt 级禁令对该复杂问项的约束力有限——本轮措辞精确化针对 NEXT-02 的字段级歧义有直接回执证据，对 06-02 属「最强措辞下的复测机会」，效果未知待验证批；不宣称已修复。

## 局限

- 离线修复，效果未经验证批实证：06-02 与 NEXT-02 是否消解违例须由主会话统一小验证批（真实 DeepSeek 调用）判定，本记录不预支结论。
- 收到平台额度收紧指令后未在修复后复跑全量回归，合并前须做单次全量验证；已知基线 866 passed/13 skipped（含 K 合并后 174 文件口径）。
- fixture 为结构等价合成形态，非私有正文回放；三次回执原文保留在 dispatch-c worktree data/（只读参考）。

## 费用

- 外部模型调用 0 次、0 元；网络 0；data/ 只读零变更。仅消耗平台额度（研究回执、写测试与记录）。

## 下一步（小验证批清单，主会话统一派发）

1. 仅两个案例：CISP-06-02 与 NEXT-SEALED-02，新包冻结，`line_system` 携带新禁令（sha `243f8513…`），manifest `prompt_change` 记录「字段级形态示例措辞精确化（gen-fix-20261206），判定标准未变」。
2. 判定不放宽：模型仍输出任一违例形态即维持 open（渲染器拒绝+轨迹事件应再现）；合法缺证形态（无 explanation 键）则按正常流程进双审与 known_gaps 口径（NEXT-02 目标页不入窗为已声明 known_gaps，不因本修复改动）。
3. 合并前单次全量回归验证。

## 停止原因

平台额度收紧指令：修复与 Green 已完成，完成最小记录与 commit 后停止；全量回归留给合并前单次验证。小验证批不在本代理授权范围。
