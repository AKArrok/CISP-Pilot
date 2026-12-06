# 四开放案例终局复测批（dispatch-c-20261206）

2026-12-06。实施分支 `agent/dispatch-c-20261206`（worktree `.worktrees/dispatch-c-20261206`，基于 O 修复 `53e568f`）。用户 GO 已授权（收官阶段全部真实测试）。上限 **20 次 / 0.30 元（budget_usd=0.0449）**，模型仅 DeepSeek Flash、思考显式关闭、无自动重试。

**口径声明**：NEXT-SEALED-01/02/07 三题属组③十题封存集，已在 2026-12-05 批 A 中曝光，**不可也不用作独立封存验收**；本批将它们作为**开放案例的修复验证复测**（终局判定），06-02 同为开放案例终局判定。此口径写入包 manifest 的 `exposure_note` 与中台 criteria。

## 问题与目标

12-05 两批后 4 个开放案例待终局判定：06-02（空 ranges 带说明，两次复发）、NEXT-01（explanation 引标题行越窗，机械否决）、NEXT-02（空 ranges 带说明 + known_gaps 目标页不入窗）、NEXT-07（explanation 引法条标题行越窗，机械否决）。目标：在 O 修复生效的运行时（字段级空 ranges 禁令入 prompt + 渲染器全路径轨迹可观测）上对四案例做终局复测，原样记录判定，不放宽。

## 调优方向及假设

不改检索参数（k=6 稀疏标题、无稠密/变体）、不改题、不改判定标准。假设：①禁令入 prompt 后 06-02/02 的「空 ranges 带说明」不再出现或被护栏正确拒绝且轨迹事件可见（O 修复可观测性验证）；②01/07 在更强约束下选窗完整（01 含标题行、07 含法条标题行或说明不越窗）。不变量：fail-closed 不变；双审整合仍接 `dual_course_review_status`；私有正文不入 commit。

## 输入与源码版本及哈希

- 运行时基线：worktree `53e568fc90cae5d2170fdc22ad07803f23e14d60`（O 修复：`COURSE_SELECTION_EMPTY_RANGES_BAN` 合同常量 + `_protocol_violation` 渲染器全路径 observe；`scripts/course_excerpt_answer.py` `b2c14539…`、`agents/course_evidence.py` `7d3feccc…`）。
- **运行时生效方式（关键）**：冻结执行器以 `ROOT=执行器文件.parents[3]` 解析仓库根——把执行器（SHA256 不变 `94141eee…`）与最小 data/ 镜像进 worktree，使 ROOT=53e568f worktree，O 修复真实生效于运行时；`.env` 与默认库只读副本置入 worktree（`.env` 属 gitignore，永不 commit）。
- 输入：06-02 取 original-20 冻结包（preflight 8 段）；NEXT-01/02/07 取 holdout-packet-20261205 冻结边界（57 段池、每题 6 段）；语料 `chunks.json` 全量 `39d37c9e…`；prompts/seed/guard 复用冻结原件（`7f6030ec…` / `e3566b3a…` / `59b251c9…`）。
- runtime-source-hashes 按 **53e568f** worktree 重算（14 文件）。
- 默认库：主库 `data/cisp_qa.db` 前后均 `3d6d7866…`；worktree 只读副本同哈希；各运行 `default-db.json` unchanged=true，全程只读。

## 基线

12-05 批 A/B 后：06-02 OPEN（两次复发）、NEXT-01 failed（机械否决：标题行 1 未选入但 explanation 引用）、NEXT-02 OPEN（协议拒绝 + 目标页 known_gaps 第 8 名不入窗）、NEXT-07 failed（机械否决：法条标题行 12 未选入但 explanation 引用）。M 整合否决已在批 A 两次生效；O 修复（53e568f）解决禁令未入派发 prompt 与轨迹事件不持久化两个缺口。

## 实际动作

1. 建 worktree 基于 53e568f；镜像执行器+探针+语料+只读默认库+`.env` 进 worktree；本机复算四题 preflight 4/4 与冻结边界一致。
2. **D 强制条件 1（禁令组合）**：`line_system` 从 `scripts.course_excerpt_answer.COURSE_SELECTION_EMPTY_RANGES_BAN` 常量拼接——草案 `line_system` 的软措辞「有选段才可写 explanation，无直接原文则空 ranges 且省略 explanation。」整句替换为常量文本「空 ranges 的问项不得输出 explanation 字段：没有直接依据时该项只写 "ask" 和空 "ranges"，缺证由程序说明，不将缺证推成允许、禁止或其他结论。」；manifest `prompt_change` 记录 `"Field-level empty-ranges ban wired from contract constant (COURSE_SELECTION_EMPTY_RANGES_BAN) spliced into the same-candidate line_system replacing the soft phrase; renderer observes empty_ranges_with_explanation at every call site (closeout-runtime-fix-20261206)"`。
3. **禁令入包抽查（派发前）**：组装后包内 `egress-plan.json` 的 `line_system` 实测含禁令文本（`空 ranges 的问项不得输出 explanation 字段` 子串在：True；软措辞残留：False）；常量 SHA256 记入 manifest（`empty_ranges_ban_constant_sha256`）。
4. 干跑全绿（打印 manifest 并通过全部冻结校验：executor/源码/输入哈希、模型/思考/重试标志）。
5. 授权 `{"max_calls":20,"budget_usd":0.0449,"manifest_sha256":…}`。
6. 派发：v1 在读默认库前崩溃（worktree 缺 `ROOT/data/cisp_qa.db`，零调用）；v2 在 route LLM 前崩溃（worktree 缺 `ROOT/.env` 凭据解析失败，零调用）——两次均环境闪断非模型失败，如实记录、包锁留存；补齐只读副本后 v3→v4→v5→v6 顺序派发（每次协议拒绝停批后，新包续余下案例）。

## 命令与原始证据

- 干跑：`…python.exe data/evaluation/cisp-coverage-20261128/final_reacceptance_relation_executor.py --packet …/open-cases-final-4 --output <临时目录>` → manifest 打印通过全部校验（含 `prompt_change` 字段），exit 0。
- 派发：v3/v4/v5/v6 各 `--execute`，输出 worktree `.cisp-closeout-runtime/<run>-real`（隔离于主工作区 data 之外）。
- 轨迹事件（O 修复可观测性验证，三次协议拒绝全部出现）：
  - 06-02（v3）：`{'stage': 'answer_renderer', 'outcome': 'empty_ranges_with_explanation', 'elapsed_ms': 1448.8}`
  - NEXT-02（v4）：`{'stage': 'answer_renderer', 'outcome': 'empty_ranges_with_explanation', 'elapsed_ms': 896.5}`
  - NEXT-02（v5）：`{'stage': 'answer_renderer', 'outcome': 'empty_ranges_with_explanation', 'elapsed_ms': 1032.8}`
- 回执对账：四个运行逐回执重算与 summary 一致（match=True ×4）；unknown=0；各运行 default-db unchanged=true。
- 中台：`record_dispatch_batchc.py` 接线 `dual_course_review_status` + `explanation_window_violations`；隔离库 `PRAGMA integrity_check` ok。

## 结果：四案例终局判定（原样记录）

| 案例 | 终局判定 | 明细 |
|---|---|---|
| **CISP-06-02** | **OPEN（第 3 次复发，护栏正确拒绝）** | 禁令已在 prompt（抽查证实），模型**仍**返回空 ranges + 非空 explanation（"…未规定…时限或频率要求，故该具体规定缺证"）。渲染器按冻结协议拒绝；**轨迹事件 `empty_ranges_with_explanation` 首次在执行器路径持久化**（O 修复验证通过）；HTTP 未完成、无审阅。2 次调用 |
| **NEXT-SEALED-01** | **passed（缺口未复发）** | 模型选窗 **1-10 行（含标题行 1）**——12-05 的「标题行散文引用、未选入」缺口未复发；explanation 逐项落在所选窗口（含"第1行标题限定"与"第8至10行定义"）；`explanation_window_violations`=0；双审 pass 2/2；整合判定 **passed**。4 次调用 |
| **NEXT-SEALED-02** | **OPEN（空串变体两次，均被拒）** | 目标页仍不入 k=6 窗（known_gaps 声明项，检索参数未改）。两次派发模型均返回 `ranges:[]` 且保留**空字符串** explanation 字段（试图合规但字段在场即违反"该项只写 ask 和空 ranges"）；渲染器两次拒绝、**轨迹事件两次均持久化**；无有效回答、known_gaps 等效原文另判无从进行。4 次调用（v4 2 + v5 2） |
| **NEXT-SEALED-07** | **passed（缺口未复发）** | 选窗 1-11 行；explanation 的实质性主张（同步规划/建设/使用、四项必要性）全部落在所选行（法条正文 9-11 行在窗内并完整引用）；法条标题行 12 未选入，说明中法名「网络安全法」仅 5 字，低于 6 字机械重叠阈，无窗口违规；双审 pass 2/2；整合判定 **passed**。4 次调用 |

**批 C 计：2 passed / 2 OPEN。终态 release_gate：failed（06-02、NEXT-02 维持 open）。**

## 失败归因

- v1/v2 零调用闪断：worktree 化运行时的环境缺口（默认库路径、`.env` 凭据），非模型、非候选缺陷；补齐只读副本后消失，两包锁定如实留存。
- 06-02 第 3 次复发：字段级禁令入 prompt 不足以约束该题的输出形态（模型在无直接证据时坚持写缺证说明）。护栏 fail-closed 正确、O 轨迹可观测验证通过；**候选自身开放问题**。
- NEXT-02 空串变体：模型对禁令的「部分合规」（清空字段内容但保留字段）暴露禁令措辞的边界——"不得输出 explanation 字段"应理解为字段级省略，模型理解为内容级清空。渲染器按字段在场即拒绝（与冻结标准一致），两次如实拒绝。候选侧待裁决是否属措辞可修复（改"字段省略"表述）——本轮不放宽、不代改。
- NEXT-01/07 通过：禁令与同候选更强约束下，两题此前缺口均未复发，且机械核对空违规——通过判定非因放宽，而是行为真实改善。

## 局限

- AI 评测 + 机械核对，不构成独立人工测试；"not human gold" 保持。
- NEXT-01/02/07 为已曝光题的修复验证复测，不得回填为组③独立封存验收成绩；组③独立验收须另行封存命题。
- 06-02 单题三轮一致复发（12-01、12-05、12-06），样本充分但候选修复方向（生成侧约束或解码校验）超出本批授权，属下一步候选工作。
- v1/v2 闪断占用两个包锁定位，未消耗调用（0 次、0 元），无费用影响。
- worktree `.env` 与默认库副本属本机运行环境件，不入 commit。

## 费用

| 运行 | 回执 | prompt tok | completion tok | USD | CNY |
|---|---|---|---|---|---|
| v3（06-02） | 2 | 1,622 | 86 | 0.0005898 | 0.0039 |
| v4（01+02） | 6 | 6,310 | 312 | 0.0022674 | 0.0151 |
| v5（02 重试） | 2 | 1,690 | 47 | 0.0005634 | 0.0038 |
| v6（07） | 4 | 4,714 | 381 | 0.0018714 | 0.0125 |
| **合计** | **14** | **14,336** | **826** | **0.0052920** | **0.0353（未舍入 0.035281）** |

上限 20 次 / 0.30 元；v1/v2 零调用零费用；unknown=0；未知费用 0。账本更新后：覆盖期估算 0.2965320 USD = 1.9768899 元；含 11-30 意外预留后已记账 **2.0252652 元**，10 元口径余 **7.9747348 元**。

## 双中台与回执位置

- 批 C：隔离库 `…/dispatch-c-20261206/data/evaluation/cisp-coverage-20261128/platform-dispatch-c-20261206.sqlite3`，run `3fa73e74…f14c9`（4 案例 4 attempts，逐案例 metrics 含协议门/轨迹可观测性/整合判定/窗口违规），snapshot `f38e9d69…0d21263`；回执 `final-reacceptance/batchc-platform-receipt.json`。记录脚本 `record_dispatch_batchc.py` 接线 M 整合入口。
- **验收后修正（2026-12-06）**：监督验收发现记录脚本 `load_run` 固定取 `rows[0]`，v4 的 results.json 含两案例（NEXT-01 在前），NEXT-02 的可观测性检查误读 NEXT-01 轨迹、中台错标 `failed [False, True]`。原始数据经验收方与修复方双向核实为两次均持久化（v4 rows[1] 与 v5 均 True）。最小修复：`load_run` 增加 `case_id` 选行（两处调用点传入），修复逻辑经数据前验（旧行为 v4 NEXT-01=False 复现 bug、新选行 True 证实修复），错标库归档为 `platform-dispatch-c-20261206-buggy-rows0.audit.sqlite3` 审计证据，重录后两案例 `empty_ranges_trace_observability` 均 passed，integrity ok，新 run_id `3fa73e74…f14c9`。本修正仅涉中台记录层，回执、费用、四案例判定与账目均未变。
- 原始运行：worktree `.cisp-closeout-runtime/open-cases-final-4-v{3,4,5,6}-real`（回执、审阅、轨迹——含三次 `empty_ranges_with_explanation` 事件、检索捕获、default-db 核对）。
- 账本：主工作区 `final-closeout-20261130/ledger-reconciliation.json`（33 批、546 唯一回执）；continuation 新节 `dispatch_20261206_batch_c`。

## 下一步

1. 06-02 与 NEXT-02 维持 open：候选侧需在生成侧消除「空 ranges 带说明/空串字段」输出形态（字段级省略约束或输出解码校验），再新包复测；护栏（渲染协议 + 轨迹可观测）已验证可靠。
2. NEXT-02 禁令措辞边界（字段级 vs 内容级）留给下一候选轮裁决，本轮不代改冻结标准。
3. 组③独立验收须另行封存命题；本轮四题判定不回填。
4. 全部失败轮次保留；release_gate 终态 failed 如实记录。

## 本轮文件清单

- `docs/engineering-delivery/dispatch-c-20261206/README.md`（本文件）
- worktree data/（不 commit）：六个派发包（open-cases-final-4 及 v2-v6）、`record_dispatch_batchc.py`、平台隔离库与回执、`.env`/默认库副本（本机运行环境件）。
- 主工作区（不 commit）：账本与 continuation 更新（主会话处置提交）。

## 停止原因

批 C 四案例全部终局判定完毕（2 passed / 2 OPEN）、14 次回执对账落袋、轨迹可观测性验证通过、中台/账本/continuation 已更新；六个包全部锁定永不重试。继续派发须用户另行授权。本轮到此停止。
