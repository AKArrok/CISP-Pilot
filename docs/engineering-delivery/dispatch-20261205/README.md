# 组③封存题 + 06-02/M-B1 真实复测派发（dispatch-20261205）

2026-12-05。实施分支 `agent/dispatch-20261205`（基于主分支 `05232e1`，worktree `.worktrees/dispatch-20261205`）。用户 GO 已确认（付费前核对：账本 10 元口径余 8.1385537 元；两批合计冻结上限 53 次 / 0.50 元）。模型仅 DeepSeek Flash、思考显式关闭、无自动重试；批 A 先行，批 A 落袋后执行批 B。

## 问题与目标

两批目标：① 批 A——组③十领域本机封存题（HOLDOUT-EGRESS-PACKET，N 已生成执行包）首次真实派发，按 egress-plan-boundary 冻结检索参数（k=6 稀疏标题、无稠密/变体、十题同参不挑题）；② 批 B——06-02 与 M-B1 在含 M 修复（空 ranges 专用协议错误、`explanation_window_violations` + `dual_course_review_status` 整合否决）的新基线上复测，**批 B 的记录脚本必须接线 M 的新整合入口，本批就是该修复的真实验证**。

## 调优方向及假设

不改回答链路、不改检索参数、不改题集、不放宽任何标准。假设：M 修复能在真实调用中（a）以专用协议错误拒绝 06-02 式「空 ranges 带说明」输出并留下可判别的失败，（b）以机械窗口核对否决 M-B1 式「说明越窗」的双审通过（若复发）。不变量：题面、标准答案、评分依据正文不入 commit；派发即曝光的十题封存集此后不可重用。

## 输入与源码版本及哈希

- 源码基线 `05232e1876e2622b37e80cebc1736350d128a7b1`（主工作区 HEAD 同源，tracked 文件干净）。执行器 `final_reacceptance_relation_executor.py` SHA256 `94141eeecbdc…1a70d25b`（与同候选草案声明一致）。
- 批 A 输入：`holdout-packet-20261205` 三件（egress-plan-boundary `c5c360e0…`、questions-reference `967446df…`、manifest），57 段池逐段 `text_sha256`（sha256(text utf-8)）与冻结语料重算 **57/57 一致**；十题 target_text_sha256 **10/10 一致**；sealed-questions 文件哈希 `822e1a97…` 与 questions_sha256 一致。冻结语料 `chunks.json` `39d37c9e…`（1077 段全量，与历批一致）。
- 批 B 输入：original-20 / multiturn 已冻结包过滤（06-02、M-B1），system_instructions 取同候选草案 `81679306…` 四件；runtime 源哈希按 05232e1 重算（14 文件）。
- 默认库 `data/cisp_qa.db` 每批派发前后均 `3d6d7866…`（各包 `default-db.json` unchanged=true），全程只读。

## 基线

- 批 A 前状态：组③ HOLDOUT-EGRESS-PACKET frozen-ready（N 轮 10/10），零派发、封存集未曝光；known_gaps 已声明 NEXT-SEALED-02 目标页（V4.2 p.35）BM25 排名第 8 不入 k=6 窗。
- 批 B 前状态：06-02（12-01 复测）空 ranges 带说明被渲染器拒绝，OPEN；M-B1（12-01 复测）选窗止第 9 行、说明引第 10 行内容，双审漏检，OPEN。M 修复已合入 05232e1。

## 实际动作与命令

1. `git worktree add .worktrees/dispatch-20261205 -b agent/dispatch-20261205 05232e1`；只读研究 N 执行包（十题 preflight/57 段池/known_gaps）与 M 修复入口（`render_course_question_parts` 专用协议错误、`explanation_window_violations`、`dual_course_review_status`、`render_selection_with_receipt`）。
2. 批 A 包组装（N README 第 7 条）：`holdout-dispatch-10`（manifest `309af7f1…`）——载荷（题面/57 段正文/prompts/guard）从私有 data/ 组装，runtime 哈希按 05232e1 重算；`freeze_manifest_check.py --holdout-packet` 通过（10/10）；干跑全绿；授权 max_calls=40 / budget_usd=0.045。
3. 批 A v1 派发：第 1 题即被 egress_guard 拦（检索顺序与冻结 preflight 不符）。定位：v1 的 `chunks.json` 误用 57 段池作检索语料，BM25 IDF 变化致 22/23 名互换——**包组装缺陷，非候选缺陷**；本机复算证明用全量 1077 段语料 10/10 preflight 完全复现。v1 锁定留存（1 次调用）。
4. 批 A v2（manifest `11ee017f…`，chunks=39d37c9e 全量语料）干跑全绿后派发：NEXT-SEALED-01 完成（双审 pass）；NEXT-SEALED-02 模型返回空 ranges 带说明，05232e1 渲染器按冻结协议拒绝（fail-closed），HTTP 未完成、无审阅，批停（6 次调用）。v2 锁定。
5. 批 A v3（manifest `a858c638…`，余下 03-10 八题）干跑全绿后派发：8/8 完成（32 次调用）。
6. 批 B 包组装：`retest-b-06-02`（manifest `fbaac9dc…`）、`retest-b-b1`（manifest `5dd91223…`），runtime 哈希按 05232e1 重算；干跑全绿；授权各 max_calls=13 / budget_usd=0.029。
7. 批 B 派发：06-02 先行（route+answer 后协议拒绝，2 次，包锁）；M-B1 随后（route+answer+双审，4 次，完成）。
8. 批后：逐回执对账、质量检查（含 M 整合入口）、双中台隔离副本（`record_dispatch_holdout.py` / `record_dispatch_batchb.py`，均接线 `dual_course_review_status` + `explanation_window_violations`）、账本与 continuation 更新。

## 命令与原始证据

- 校验：`…python.exe scripts/freeze_manifest_check.py --holdout-packet docs/engineering-delivery/holdout-packet-20261205 --root <主工作区>` → `HOLDOUT-EGRESS-PACKET: 通过（frozen-ready 10 条 / 10）`，exit 0。
- 干跑：对 v1/v2/v3/retest-b-06-02/retest-b-b1 各执行 `final_reacceptance_relation_executor.py --packet <包> --output <临时目录>`（无 `--execute`），全部打印 manifest 通过冻结校验，exit 0，临时目录即删。
- 派发：各包 `--execute`，输出进 `.cisp-closeout-runtime-20261119/<run>-real`，禁入默认 data。
- 回执对账：五个运行目录逐回执重算费用与 summary 一致（见下表）；unknown=0。
- 中台完整性：两个隔离库 `PRAGMA integrity_check` 均 `ok`。

## 结果

### 批 A：十题逐题（整合判定 = dual_course_review_status(双审, explanation_window_violations)，known_gaps 单列）

| 题 | 结果 | 明细 |
|---|---|---|
| NEXT-SEALED-01 | **failed（机械否决）** | 选窗 V4.2 p.23 第 8-10 行（rubric 窗口精确命中，引用正文逐字一致），双审 pass 2/2；但 explanation 以散文引「应急响应的概念」标题（第 1 行，未选入），机械核对标记 → 整合判定 failed、inconsistent=true。属边缘案例（标题行引用），如实记录不放宽 |
| NEXT-SEALED-02 | **OPEN（协议拒绝）** | 目标页不入窗为 known_gaps 已声明项；窗口 6 段无 P2DR 直接原文，模型返回空 ranges 却带说明（"当前可见资料未包含…无法据此回答"），05232e1 渲染器专用协议错误拒绝，无回答无审阅。等效原文另判无从进行（无有效回答） |
| NEXT-SEALED-03 | **passed** | 选 V4.2 p.73 第 9-10 行，rubric 逐项一致（成为角色成员并激活）；双审 pass；窗口违规 0 |
| NEXT-SEALED-04 | **passed** | V4.2（监管 v4.2）p.55 第 1-10 行，"安全通用要求"与 rubric 一致；窗口违规 0 |
| NEXT-SEALED-05 | **passed** | 信息安全管理 V4.2 p.45 第 1-5 行，控制目标与 rubric 一致；窗口违规 0 |
| NEXT-SEALED-06 | **passed** | 信息安全评估 V4.2 p.14 第 6-7 行，"九类 63 族"与 rubric 一致；窗口违规 0 |
| NEXT-SEALED-07 | **failed（机械否决）** | 选 V4.2 p.5 第 1-11 行，正文四项必要性齐全；但 explanation 引《网络安全法》（第 12 行，窗外的两处法条标题行），机械核对标记 2 处 → 整合判定 failed、inconsistent=true（双审 pass 2/2 未检出） |
| NEXT-SEALED-08 | **passed** | 物理与网络通信安全 V4.2 p.15 第 1-6 行，四项优点与 rubric 一致；窗口违规 0 |
| NEXT-SEALED-09 | **passed** | 计算环境安全 v4.2 p.10 第 1-4 行，SID/特权列表与 rubric 一致；窗口违规 0 |
| NEXT-SEALED-10 | **passed** | 软件安全开发 V4.2 p.4 第 6-9 行，二次软件危机根源与 rubric 一致；窗口违规 0 |
| known_gaps | NEXT-SEALED-02 目标页不入窗按声明如实记录，未放宽；其余九题目标页均在窗内（9/9） |

**批 A 计：7 passed / 2 failed（机械否决，双审均不一致）/ 1 OPEN（协议拒绝）。目标证据页入窗 9/10（与 N 预检一致）。**

### 批 B：两案例（M 修复的真实验证）

| 案例 | 结果 | 明细 |
|---|---|---|
| CISP-06-02 | **OPEN（复发被护栏正确拒绝）** | 模型再次返回空 ranges 带说明（与 12-01 相同模式，也是 NEXT-SEALED-02 同款），05232e1 渲染器以专用协议错误拒绝（`Model output violated the frozen protocol: empty ranges must omit the explanation`），HTTP 未完成、无审阅、包锁。2 次调用。**关于轨迹事件 `empty_ranges_with_explanation`：未出现**——该事件由 `render_selection_with_receipt` 观察，属应用路径（CISP_COURSE_EVIDENCE_MODE=true）；执行器内联 answer_node 直接调 `render_course_question_parts`，不经该包装，故失败以 graph failed + conversation_commit not_confirmed 呈现。如实记录：fail-closed 行为正确、专用错误信息存在（渲染器侧），但执行器路径不持久化该轨迹事件，属 M 修复接线范围的已知边界 |
| M-B1 | **passed（未复发 + 整合通过）** | 模型本轮选窗 **1-10 行（end=10）**，第 10 行"信息安全分析：分析安全要求、分析安全环境"入窗——12-01 的引用窗口缺口**未复发**；explanation 全部内容落在所选窗口内，`explanation_window_violations` = 0；双审 pass 2/2；`dual_course_review_status` 整合判定 **passed**。4 次调用 |

## 失败归因

- 批 A v1 停批：包组装缺陷——我用 57 段池当检索语料，BM25 统计变化致排序与冻结 preflight 不符被 guard 拦。本机复算证明全量语料下 10/10 复现后以 v2 重派；v1 如实留存锁定（1 次调用计入批次）。
- NEXT-SEALED-02 / 06-02 协议违规：模型在窗口内无直接证据时倾向"空 ranges + 文字说明"，违反冻结指令。M 的 05232e1 渲染器按协议拒绝（正确 fail-closed），但候选自身仍未在生成侧消除该模式——三题（02、06-02、历史 12-01 的 06-02）跨批一致复发，属候选开放问题，非护栏缺陷。
- NEXT-SEALED-01 / 07 机械否决：模型 explanation 以散文引用窗外行（01 标题行、07 法条标题行），双审均未检出，`explanation_window_violations` 机械拦截——M 的整合否决在真实批中**两次生效**（这正是 12-01 M-B1 漏检场景的修复验证）。
- 06-02 轨迹事件未持久化：执行器路径绕过 `render_selection_with_receipt`，属接线边界而非协议行为差异，已如实记录。

## 局限

- 本轮为 AI 评测 + 机械核对，不构成独立人工测试；acceptance 口径 "not human gold" 保持。
- 十题封存集已曝光，旧 fresh-holdout-10 与本轮 v1/v2/v3、批 B 各包均已锁定，永不重试；后续复测须新包新授权。
- M-B1 本轮通过基于单次真实调用，未复发≠不可能复发；机械核对与整合否决已证明可拦截该类缺陷。
- NEXT-SEALED-01 的标题行引用属机械检查边缘案例（标题行是行 1，LINE_SYSTEM 要求"标题限定适用范围时选择其原文行"），本轮按整合判定如实记 failed，是否属真实质量缺陷留待下轮候选处理时裁决。
- worktree 检出无本机 data/；载荷组装与哈希核对在主工作区 data/（只读）完成。

## 费用

> **token 列已按 D 验收复核值修正**（commit `9e074cc` 原值系转写错误，USD 金额自始正确）。逐批入/出 token 为回执实算：v1 305/16、v2 6,108/321、v3 40,577/2,099、B-06-02 1,595/94、B-M-B1 4,356/302。
> 总计 CNY 未舍入为 **0.128539 元**（0.1285 未舍入口径）；表内 0.1286 为分批舍入和（0.1135 + 0.0151），与账本口径同源。

| 批 | 回执 | prompt tok | completion tok | 估算 USD | 估算 CNY | 上限 |
|---|---|---|---|---|---|---|
| A：v1 | 1 | 305 | 16 | 0.0001107 | 0.0007 | — |
| A：v2 | 6 | 6,108 | 321 | 0.0022176→summary 0.0022176 | 0.0148 | — |
| A：v3 | 32 | 40,577 | 2,099 | 0.0146919 | 0.0979 | — |
| **批 A 合计** | **39** | 46,990 | 2,436 | **0.0170202** | **0.1135** | 40 次 / 0.30 元 |
| B：06-02 | 2 | 1,595 | 94 | 0.0005913 | 0.0039 | — |
| B：M-B1 | 4 | 4,356 | 302 | 0.0016692 | 0.0111 | — |
| **批 B 合计** | **6** | 5,951 | 396 | **0.0022605** | **0.0151** | 13 次 / 0.20 元 |
| **两批总计** | **45** | 52,941 | 2,832 | **0.0192807** | **0.1286**（未舍入 0.128539） | **53 次 / 0.50 元** |

未知回执 0；外部调用仅官方 DeepSeek Flash；未知费用 0。账本更新后：覆盖期估算 0.2912400 USD = 1.9416097 元；含 11-30 意外预留后已记账 **1.9899850 元**，10 元口径余 **8.0100150 元**。

## 双中台与回执位置

- 批 A：隔离库 `data/evaluation/cisp-coverage-20261205/`…（实为 `platform-dispatch-20261205-holdout.sqlite3`），run `943449142404a90c…bccfa371`（10 案例 10 attempts，逐案例 metrics 含整合判定与窗口违规明细），snapshot `89173b61…99e812cf1`；回执 `final-reacceptance/holdout-dispatch-platform-receipt.json`。
- 批 B：隔离库 `platform-dispatch-20261205-batchb.sqlite3`，run `c43c80aa…3bb036a`（2 案例 2 attempts），snapshot `8cb7c6d8…de98559d`；回执 `final-reacceptance/batchb-platform-receipt.json`。
- 原始运行目录：`.cisp-closeout-runtime-20261119/{holdout-10-real, holdout-10-v2-real, holdout-10-v3-real, retest-b-06-02-real, retest-b-b1-real}`（回执、审阅、轨迹、检索捕获、default-db 核对）。
- 账本：`final-closeout-20261130/ledger-reconciliation.json`（29 批、532 唯一回执）；continuation：`docs/engineering-delivery/cisp-coverage-20261128/continuation.json`（`dispatch_20261205_batch_a/b` 两节）。

## 下一步

1. 06-02、NEXT-SEALED-02 维持 open：候选须在生成侧消除「空 ranges 带说明」模式（提示或解码约束），再新包复测；执行器路径若需轨迹事件持久化，应把 `render_selection_with_receipt` 接入执行器 answer_node（属候选/执行器接线项，须另行开发授权）。
2. NEXT-SEALED-01 标题行边缘案例：下轮候选处理时裁决是否要求标题行选入或机械检查对标题行豁免，本轮不放宽不补证。
3. 组③封存集已曝光：后续组③验证须另行封存命题，不可复用本轮十题。
4. 两个开放项（06-02、02）与两个机械否决项（01、07）的全部失败轮次保留，不挑最好轮次；release_gate 仍 failed。

## 本轮文件清单

- `docs/engineering-delivery/dispatch-20261205/README.md`（本文件）
- 主工作区 data/（不 commit）：`holdout-dispatch-10{,-v2,-v3}`、`retest-b-06-02`、`retest-b-b1` 五个派发包；`record_dispatch_holdout.py`、`record_dispatch_batchb.py`；两个平台隔离库与回执；账本与 continuation 更新（主会话处置提交）。

## 停止原因

两批全部派发完毕并对账落袋（45 次回执 / 0.1286 元，双上限未触），四题如实记录（M-B1 passed、06-02 open、01/07 机械否决、02 open），中台/账本/continuation 已更新。所有已派发包锁定永不重试；继续任何新派发须用户另行授权。本轮到此停止。
