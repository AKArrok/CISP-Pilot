# 冻结准备：三组开放项同候选清单冻结包（freeze-prep-20261130）

2026-11-30。实施分支 `agent/freeze-prep-20261130`（基于 `8cfc41c`）。本轮零外发、零模型调用、零网络调用，只盘点现有冻结输入、核对哈希并产出三组候选清单的冻结包，供将来获用户批准的真实验证直接使用。

## 问题与目标

路线图最新记录明确：「B1及原20题3个开放项采用核对后的引用窗口回放，双中台已更新。三组同候选清单尚未冻结，外发0」。三组指：

1. **组①** 原20题三个开放案例：CISP-01-01、CISP-02-02、CISP-06-02；
2. **组②** 完整多轮开放项：M-B1（含 B 组参照输入 M-A1）；
3. **组③** 十领域本机新封存题候选（continuation.json `next_holdout_local_author`，状态 `local_sealed_pending_common_candidate`）。

目标：把「冻结准备」做完——不派发、不调用模型，产出三组的冻结清单（候选条目 + 输入文件路径与 SHA256 + 派发前检查单），并对「缺什么才能完全冻结」如实记录。

## 验收条件（本轮开工前写清）

- 三组清单 JSON 可被机器校验：manifest 可解析、每条目必需字段齐全、声明的文件存在且 SHA256 一致、blocked 条目必须带缺失原因；
- blocked 条目被放行但显式标记，绝不把「定位不到」美化成「已冻结」；
- 新增校验脚本 + 测试按先 Red 后 Green 完成，聚焦测试全绿，新文件通过 ruff；
- 对私有材料只记录路径、SHA256、页码/编号、字节级元数据，私有正文与标准答案一律不复制进任何将被 commit 的文件；
- 默认库 `data/cisp_qa.db` 只读，实验前后核对 SHA256；
- 本轮文件清单全部列出后才 commit，不 push、不合并。

## 基线（开工时现状）

- 主工作区 HEAD `8cfc41c`（分支 `codex/nist-evaluation-20261030`，含未提交改动：EVALUATION_LOOP.md 顶部最新记录、continuation.json 的 `final_open_local_replays` 等，属用户/其他并行轮已有改动，本轮不改不覆盖）。
- 三组同候选清单未冻结，外发 0；`release_gate` 仍为 `failed`。
- `same-candidate-local-draft.json` 状态 `local_draft_not_frozen`；封存回执 `local_seal_ready_not_dispatched`。

## 输入及哈希（实际计算与核对）

来源：主工作区 `docs/engineering-delivery/cisp-coverage-20261128/continuation.json`（最新版，含 `final_open_local_replays`）、`FINAL_OPEN_CASE_REPLAYS.md`、`COMMON_CANDIDATE_PREFLIGHT.md`、四份报告，及 `data/evaluation/cisp-coverage-20261128/` 下本机冻结材料。逐文件计算实际 SHA256 与记录核对：

| 项目 | 声明值来源 | 实际计算 | 结论 |
|---|---|---|---|
| 默认库 `data/cisp_qa.db` | continuation.json `default_db_sha256` | `3d6d7866…77669d5b62` | 一致（与 `ledger-reconciliation.json` 同） |
| 组① ORIGINAL_20_EGRESS.md | `review_sha256` | `49b80ec1…a3e53a2460f35` | 一致 |
| 组① original-20 manifest | `manifest_sha256` | `dc001f60…2674bad` | 一致 |
| 组② MULTITURN_EGRESS.md | `review_sha256` | `cc6665cc…0034ae5` | 一致 |
| 组② multiturn manifest | `manifest_sha256` | `488f3964…848fb9d081` | 一致 |
| 组③ sealed-questions.json | `questions_sha256` | `822e1a97…3fc09ee0b` | 一致 |
| 组③ private-rubric.json | 封存回执 `private_rubric_sha256` | `6e24f6dc…742baeb65` | 一致 |
| 组③ source-inventory.json | 封存回执 `source_inventory_sha256` | `da2d29f9…bdddde233f5` | 一致 |
| 同候选草案 runner | 草案 `runner_sha256` | `94141eee…1a70d25b`（= `final_reacceptance_relation_executor.py` 实际） | 一致 |
| candidate-lock.json（11-30）运行时 25 个源文件 | `runtime_source_hashes` | 25/25 与当前主工作区一致 | 一致 |

两个 packet 内部 `frozen_sha256`（egress-plan、cases、prompts、seed-history、runtime-source-hashes、chunks、egress_guard 七件）与文件实际哈希全部一致；执行器声明（组① `ab3f72b8…`、组② `94141eee…`）与实际文件一致。`same-candidate-local-draft.json`（`81679306…`）无历史声明值可对，本轮首次记录实际值。

### 哈希核对不一致项（如实记录，不掩盖）

- 两个 packet 的 `runtime-source-hashes.json` 是按**冻结时（11-29，基线 `8f001f8`）的工作区字节**记录的；与**当前**工作区逐文件比对，`agents/graph.py`、`server.py`、`retrieval/hybrid.py`、`config.py`（组②另加 `scripts/course_relation_check.py`）共 5 个文件不一致。逐一核实：这 5 个文件正是 `8cfc41c`（11-30 "Run course evidence selection through the chat application"）改动的文件；对 `8f001f8` 提交内容重新计算则 5/5 一致（其中 `server.py` 的声明值 `ecb5513e…` 源自 11-11 未提交工作区状态，任何提交都没有承载它，属历史沿袭记录而非本轮漂移）。**结论：非篡改，是候选演进的正常版本差；真实派发前必须按同一候选版本重核。**
- `final-acceptance/multiturn/egress-plan.json`（旧批）= `5bd87f10…`，与 `final-reacceptance/draft-multiturn/local-only-manifest.json` 声明的 `scope_sha256` 一致；而 `draft-multiturn/egress-plan.json` 实际为 `33ea8ecc…`（草案包内清单字段沿用旧值）。草案包未冻结、不派发，仅记录该差异。

## 实际动作与命令

1. 盘点（只读）：读取路线图、continuation.json、四份报告与 FINAL_OPEN_CASE_REPLAYS.md / COMMON_CANDIDATE_PREFLIGHT.md；对每组定位题目清单、引用窗口/证据页、prompt 模板、审阅标准与已有 packet SHA256，逐文件计算实际 SHA256。
2. 先写测试 `tests/test_freeze_manifest_check.py`（14 项，含字段齐全、文件存在、SHA256 一致、blocked 必须带原因、blocked 不得算 frozen、id 唯一等），运行确认 Red：`ModuleNotFoundError: No module named 'scripts.freeze_manifest_check'`。
3. 实现 `scripts/freeze_manifest_check.py`（数据类结果、逐条目校验、blocked 放行但标记、CLI 可对交付目录全量校验），测试转 Green。
4. 产出三份清单（`manifests/` 下）并接好仓库根解析（`.worktrees/*` 检出内运行时相对路径指向主工作区 data/，`data/` 属未跟踪本机证据）。
5. 校验命令（共享 venv）：
   - `"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" scripts/freeze_manifest_check.py`
   - 输出：`group1-original-open.json: 通过（frozen-ready 3 条）`、`group2-multiturn-b1.json: 通过（frozen-ready 2 条）`、`group3-holdout-candidates.json: 通过（frozen-ready 3 条，blocked-missing 1 条（如实用缺失原因放行：HOLDOUT-EGRESS-PACKET））`，exit 0。
6. 测试命令：`…python.exe -m pytest tests/test_freeze_manifest_check.py tests/test_course_excerpt_answer.py tests/test_course_relation_check.py tests/test_ai_review_audit.py tests/test_citation_layout.py -q -p no:cacheprovider` → **84 passed**（新 14 + 相关既有 70）。
7. Ruff：共享 venv 无 ruff 模块（`No module named ruff`，Python 3.11.15），按监督代理指示改用系统 `C:/Users/ASUS/miniconda3/Scripts/ruff`（v0.16.0）：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/freeze_manifest_check.py tests/test_freeze_manifest_check.py` → **All checks passed!**。未为此安装任何依赖、未改 venv。

## 原始证据（摘录）

- Red（实施前）：`ERROR tests/test_freeze_manifest_check.py`…`ModuleNotFoundError: No module named 'scripts.freeze_manifest_check'`（1 error）。
- Green（实施后）：`..............  [100%]  14 passed in 0.13s`；扩展相关面：`84 passed, 1 warning in 51.19s`。
- 清单校验：三份全部 `通过`，组③ blocked 条目按缺失原因放行并显式列出。
- 默认库 SHA256 校验前后一致，`data/` 全程只读，未写库、未建索引。

## 结果：三组状态

| 组 | frozen-ready | blocked | 说明 |
|---|---|---|---|
| ① 原20题三开放案例 | 3/3（CISP-01-01、CISP-02-02、CISP-06-02） | 0 | 输入五件套（cases/egress-plan/prompts/seed-history/chunks）哈希与 packet `frozen_sha256` 全一致；证据页标识已写入清单；同候选外发清单与预算未冻结、授权待批 |
| ② M-B1（+参照 M-A1） | 2/2 | 0 | 同上六件输入（另含同候选草案与 relation 执行器）哈希一致；M-B1 引用窗口按核对后扩到第10行的口径已记录 |
| ③ 十领域封存题 | 3/4（题集、私有评分依据、30候选页） | 1（HOLDOUT-EGRESS-PACKET） | 题集/评分依据/来源清单三项哈希与封存回执全部一致；**缺执行包**（每题允许上下文、检索选项与外发逐字清单未生成）；旧 fresh-holdout-10 已曝光不可复用，如实标 blocked |

## 失败归因

- 本轮无实验失败。过程中的测试失败均按 TDD 预期发生：1 次模块未实现的 Red、1 次清单未生成的 Red、2 次对根解析函数的断言口径修正（`resolve_default_root` 对非 worktree 检出应原样返回，首版断言写错，属测试自身口径错误，非实现缺陷）。

## 局限

- **本包不等于真实验证通过**：所有 frozen-ready 只表示「输入材料齐备且哈希核对一致」，模型自主选段、引用窗口完整性与回答质量仍须真实调用检验；本机回放与模拟只证明运行链。
- **清单冻结仍需用户确认**：三组的同候选精确外发清单与预算尚未冻结（草案状态 `local_draft_not_frozen`），派发需单独授权；本轮零外发。
- 两个 packet 的 runtime 源哈希反映 `8f001f8` 时刻的字节，与当前 `8cfc41c` 有 5 个文件版本差（见上）；派发前须按最终同一候选版本重核并重算清单。
- `server.py` 声明哈希 `ecb5513e…` 溯源到 11-11 未提交工作区状态，任何提交都不承载它；本轮不修改历史 packet，只在 README 与清单中如实记录。
- 组③ 30 候选页的逐页正文与题面不复制进清单（清单只含 chunk 标识、页码与文件哈希），完整内容以本机 source-inventory 为准。
- 校验器的哈希比对依赖本机 data/ 路径存在；在干净检出上运行会报「输入文件不存在」而非跳过——这是有意的防美化行为，运行时应在主工作区或显式 `--root` 指向含 data/ 的根。

## 费用

- 外部模型调用 0、网络调用 0、外发 0。本轮只消耗平台额度（无 API 费用）。

## 下一步（待用户批准后的派发流程，本轮不自行派发）

派发前逐项检查单（按组执行，全部满足才可派发）：

1. **输入哈希核对**：对本清单每个 frozen-ready 条目的输入文件重算 SHA256，与清单值一致；执行器、prompt、egress_guard 与 packet `frozen_sha256` 复核；默认库 SHA256 与 `3d6d7866…` 一致。
2. **候选版本统一**：确认最终候选版本（candidate-lock 或更新版）；如候选较 `8cfc41c` 有演进，重算 runtime 源哈希并把版本差如实写入新清单，禁止用旧哈希掩盖漂移。
3. **上下文冻结**：每题允许的有序上下文、同组历史数、检索选项（k=6、稀疏标题检索、无稠密/变体）与 packet 一致；审阅上下文只带必要同组上一轮。
4. **审阅标准版本**：review_system 哈希（当前 `7f6030ec…`）与派发包一致；acceptance 口径保持 "not human gold"，AI 评测不得称独立人工测试。
5. **回执记账**：批前冻结调用数与硬上限（人民币账本按 2026-11-30 核对为 10 元口径余 8.2003200 元，含一次意外外发预留 0.048384 元）；批后逐回执对账，0 未对账、0 未知费用方可关账。
6. **费用上限待批**：每批单独报批冻结上限；旧单轮额度不可自动复用；五小时额度剩 10% 保存现场并暂停。
7. 组③先补 HOLDOUT-EGRESS-PACKET（每题上下文与外发清单），再回到第 1 步。

## 冻结批次声明（组①+组② 真实复测，2026-12-01 准备，零派发）

用户已授权 DeepSeek 预算用于真实测试，并冻结本批上限：**最多 24 次调用 / 0.72 元**。付费前核对已由主会话完成：总授权 3.00 USD、已入账（含旧未知预留）2.2572 USD、剩余约 0.74 USD ≈ 4.9 元。本批按下列声明准备，**派发等待两个前置都满足：① 监督代理 D 对冻结清单的验收通过；② 用户明确发令。在此之前零派发。**

### 批次参数（冻结值）

| 项 | 冻结值 |
|---|---|
| source_commit | `8cfc41c843a8d45cbbb44b97f311eca877236271`（本 sprint 各 worktree 同源，互不影响；主工作区该提交对应产品代码文件与提交内容一致，仅两个未跟踪测试辅助脚本不属于产品代码） |
| 本地 CI 证据 | G 代理在本机 CI 形态全量回归 **716 passed / 13 skipped / 0 failed**（本地证据；远端 CI 待推送后核实，此前不得引用任何远端绿灯） |
| 输入哈希 | 引用 `manifests/group1-original-open.json`、`manifests/group2-multiturn-b1.json` 的 frozen-ready 条目（组①五件套 + 组②六件，含同候选草案 `81679306…` 与 relation 执行器 `94141eeecbdc…`）；执行前重算并与清单一致 |
| 执行器 | `data/evaluation/cisp-coverage-20261128/final_reacceptance_relation_executor.py`（SHA256 `94141eeecbdcf9ad…51341a70d25b`，与同候选草案声明一致，已实测核对；派发时校验器再验 `executor_sha256`） |
| 模型 | 仅官方 DeepSeek Flash（`https://api.deepseek.com/v1`，执行器硬校验主机与凭据） |
| 思考 | 显式关闭（`extra_body={"thinking":{"type":"disabled"}}`，与历史批次同） |
| 自动重试 | 无：批内 `max_attempts_per_call=1`（执行器设 `CHAT_MAX_ATTEMPTS_PER_CALL=1`，审阅器 `max_retries=0`，budget 机制二次封顶） |
| max_calls | **24**（批级硬上限，回执计数器超限即 `Batch dispatch stopped`） |
| budget_usd | **0.108**（=0.72 元，项目口径 1 USD = 6.6667 元；批级硬上限，`cost + 0.0072576 > budget` 即停） |
| 单次输入字节界 | 16000 字节（执行器预检） |
| 上下文/检索 | k=6 稀疏标题检索、无稠密、无变体、无向量记忆；02-02 保留 pattern 触发的辅助检索（实测匹配该问项） |
| 派发节奏 | 案例间 ≥3.1 秒（低于应用 20 新线程/分钟限） |
| 默认库 | 派发前后 SHA256 均须等于 `3d6d7866…`（执行器自动记录 `default-db.json`） |
| 组③ | **本轮不派发**：HOLDOUT-EGRESS-PACKET 未生成，且派发会曝光新封存集；维持 blocked |

### 调用数逐项列出（计划 17 次，≤24 上限，余量 7）

| 条目 | route | answer | 关系复核 | review×2 | 小计 | 依据 |
|---|---|---|---|---|---|---|
| CISP-01-01 | 1 | 1 | 1（关系问项触发二次核对） | 2 | 5 | 原批实测每案例 route+answer+2审；01-01 为关系问项（`course_relation_questions` 实测 True），按 multiturn 实测 answer 阶段对关系问项加 1 次二次核对 |
| CISP-02-02 | 1 | 1 | 0 | 2 | 4 | 非关系问项（实测 False） |
| CISP-06-02 | 1 | 1 | 0 | 2 | 4 | 非关系问项（实测 False）；原批已完成 route+answer+2审，检索上下文存在 |
| M-B1 | 1 | 1 | 0 | 2 | 4 | B 组第一轮，空会话起步，无 rewrite（首轮不改写）；非关系问项（实测 False） |
| **合计** | 4 | 4 | 1 | 8 | **17** | 计划值；执行器硬停在 24 |

重试说明：无自动重试；若某案例检索空（`no_retrieval_context`）则该案例只计 route+answer、省 2 次审阅，实际调用只减不增；上限 24 覆盖一切意外路径（批内每请求另有 `CHAT_MAX_CALLS=6` 单请求封顶）。

### 逐调用费用估算（历史账本口径：DeepSeek Flash 输入 0.30 USD/百万、输出 1.20 USD/百万，由两个真实批次账单反解并复核）

依据：原20题批 97,003 输入/7,792 输出 token = 0.0384513 USD；多轮批 38,629/2,441 = 0.0145179 USD（两组账单精确反解得 0.30/1.20）。各阶段每调用 token 均值取自对应真实回执（route 309/15、answer 1360/121、review 1591/127、关系复核 ~1875/90）。

| 条目 | 估算输入 tok | 估算输出 tok | 估算 USD | 估算元 |
|---|---|---|---|---|
| CISP-01-01（含关系复核） | 6,726 | 480 | 0.002594 | 0.0173 |
| CISP-02-02（上下文 8 段） | 4,851 | 390 | 0.001923 | 0.0128 |
| CISP-06-02 | 4,851 | 390 | 0.001923 | 0.0128 |
| M-B1 | 5,366 | 359 | 0.002041 | 0.0136 |
| **计划合计（17 次）** | 21,794 | 1,619 | **0.008481** | **0.0565** |
| 最坏情形：17 次全按历史最大单调用（2,345 入/680 出） | — | — | 0.025801 | 0.1722 |
| 上限情形：24 次全按历史最大单调用 | — | — | 0.036468 | **0.2431** |

结论：计划估算 **0.0565 元**，远低于历史同类批次量级（用户预计 0.1–0.2 元口径成立）；即便 24 次全部按历史最大单调用计也只 0.2431 元，双硬上限（24 次 + 0.108 USD）由执行器强制执行，**不可能超过 0.72 元**。0.108 USD 预算内含执行器 0.0072576 USD 单调用预留余量。

### 派发前 7 步检查单逐项落实情况

1. **输入哈希核对**：manifest 已载（commit `ea9fe76`），派发时执行器自动校验 packet 内 `frozen_sha256` 与 `executor_sha256`；派发代理须先跑 `scripts/freeze_manifest_check.py` 全绿。
2. **候选版本统一**：派发包的 `runtime-source-hashes.json` 必须按**当前**工作区字节重算（旧包内 11-29 哈希与 `8cfc41c` 有 5 个文件版本差，沿用会直接触发 `Frozen application source changed`）；重算口径与 `final-closeout-20261130/candidate-lock.json` 的 25 文件一致（已实测 25/25 匹配当前工作区）。
3. **上下文冻结**：子集包 cases/egress-plan 从已冻结原包过滤生成，不改动问题、上下文序与 guard 选择集；`egress_guard.py` 不变（哈希 `59b251c9…`）；每案例空会话。
4. **审阅标准版本**：review_system 取自原包 prompts（`7f6030ec…`），acceptance 口径 "not human gold" 保持，AI 评测不称独立人工测试。
5. **回执记账**：批后从 `receipts.jsonl` 逐条对账（回执含原始 LangChain LLMResult、非 HTTP 体），0 未对账、0 未知费用方可关账；写入两个中台。
6. **费用上限**：本批冻结 24 次/0.72 元（用户 2026-12-01 授权）；旧单轮额度不复用；五小时额度剩 10% 保存现场暂停。
7. **组③**：不派发、不准备派发（blocked 维持）。

### 派发命令序列（准备件；仅在前置①②都满足后执行）

**第 0 步（包准备，主工作区 `D:/Users/ASUS/Desktop/学习资料/代码/CISP` 下执行；产物放本机 data/evaluation，不 commit 私有正文）**

包准备要点：从 `final-reacceptance/original-20/` 过滤出 3 个开放案例生成 `retest-open-3/` 子集包；从 `final-reacceptance/multiturn/` 过滤出 M-B1 生成 `retest-b1/` 子集包；两包均复用原包 chunks/prompts/seed-history/egress_guard（哈希不变），重写 manifest（max_calls=24、budget_usd=0.108、executor_sha256=`94141eee…`）并按当前工作区重算 `runtime-source-hashes.json`；`egress-plan.json` 只保留对应案例（`course_context_pool` 保留原集，guard 按题匹配不受影响）。子集包内不含私有正文新增外发（与原包同一范围）。

**第 1 步（静态校验，不派发）**

```bash
# 1a. 清单校验（冻结清单全绿）
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" scripts/freeze_manifest_check.py --root "D:/Users/ASUS/Desktop/学习资料/代码/CISP"

# 1b. 执行器干跑（不 --execute，打印 manifest 并完成全部冻结校验：executor/源码/输入哈希、授权文件匹配）
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" data/evaluation/cisp-coverage-20261128/final_reacceptance_relation_executor.py --packet data/evaluation/cisp-coverage-20261128/final-reacceptance/retest-open-3 --output <工作区独立临时目录>
# 对 retest-b1 同样干跑一次
```

**第 2 步（写授权文件；格式与原包一致，manifest_sha256 为对应子集包 manifest 实际哈希）**

```json
{"max_calls": 24, "budget_usd": 0.108, "manifest_sha256": "<子集包 manifest.json 实际 SHA256>"}
```

**第 3 步（真实派发；go 信号后执行，隔离运行目录放工作区 `.cisp-closeout-runtime-20261119/` 下，禁入默认 data 目录）**

```bash
# 3a. 组①：3 案例真实复测（预期 13 次调用）
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" data/evaluation/cisp-coverage-20261128/final_reacceptance_relation_executor.py --packet data/evaluation/cisp-coverage-20261128/final-reacceptance/retest-open-3 --output ".cisp-closeout-runtime-20261119/retest-open-3-real" --execute

# 3b. 组②：M-B1 真实复测（预期 4 次调用）
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" data/evaluation/cisp-coverage-20261128/final_reacceptance_relation_executor.py --packet data/evaluation/cisp-coverage-20261128/final-reacceptance/retest-b1 --output ".cisp-closeout-runtime-20261119/retest-b1-real" --execute
```

执行器自动产出并须逐项复核：`summary.json`（dispatch_attempts=17、cost、stopped=false、completed_http_requests=4）、`receipts.jsonl`（逐条 token 回执）、`reviews.jsonl`（8 份审阅）、`relation-checks.jsonl`（01-01 的 1 条二次核对）、`actual-contexts.jsonl`、`default-db.json`（before==after）、`dispatch.lock`（一次性，永不删除重试）。

**第 4 步（批后）**：从回执复算费用（对照上表口径）、对账 0 未知、检查 01-01 是否覆盖第3页联合条件与关系二次核对、02-02 是否只引 V4.2 第5页范围标题与直接正文且无邻近多选、06-02 是否点明频次缺证且无附带流程、M-B1 引用窗口是否完整覆盖第9-10行（信息安全分析入窗）；用 `record_*` 脚本写入两个中台并保留全部失败轮次。

### 本批次声明小结

- 计划 17 次调用、估算 0.0565 元；硬上限 24 次/0.72 元由执行器双重强制（调用数 + 预算），任何路径都不可能超上限。
- DeepSeek Flash、思考关闭、无自动重试、仅官方端点。
- 输入哈希以 `ea9fe76` 的 manifests 为准；运行时源哈希按当前工作区重算并如实记录版本差（相对 11-29 包的 5 文件演进属 `8cfc41c` 候选改动，已在上一轮 README 归因）。
- 本地 CI 证据 716 passed/13 skipped/0 failed（G 代理本机全量回归）；远端 CI 待推送后核实。
- **派发前置：① 监督代理 D 验收通过本冻结清单；② 用户明确 go。两个前置缺一不可；当前状态：零派发，等待中。**



## 本轮文件清单（含 2026-12-01 批次声明轮）

- `docs/engineering-delivery/freeze-prep-20261130/README.md`（本文件，含冻结批次声明）
- `docs/engineering-delivery/freeze-prep-20261130/manifests/group1-original-open.json`
- `docs/engineering-delivery/freeze-prep-20261130/manifests/group2-multiturn-b1.json`
- `docs/engineering-delivery/freeze-prep-20261130/manifests/group3-holdout-candidates.json`
- `scripts/freeze_manifest_check.py`
- `tests/test_freeze_manifest_check.py`

批次声明轮（2026-12-01）只修改本 README（追加冻结批次声明、派发命令序列与逐调用估算），不改代码与清单文件；零派发、零外部调用、零费用。

## 实测记录：组①+组②真实复测（2026-12-01 执行，GO 信号后）

前置满足情况：监督代理 D 对冻结清单验收 PASS；用户明确授权动用 DeepSeek 预算并确认上限 24 次/0.72 元。按本 README 命令序列执行，全程 DeepSeek Flash、思考关闭、无自动重试、仅官方端点。

### 实际动作与命令

- 步骤 0：构建 `retest-open-3`（manifest SHA256 `5e890d6d…afad1e5`）与 `retest-b1`（`4c6ad3bb…e57a54`）子集包：cases/egress-plan 从已冻结原包过滤，chunks/prompts/seed/guard 复用（哈希不变），system_instructions 采用同候选草案（`81679306…`）四件；`runtime-source-hashes.json` 按当前工作区重算（14 文件）；manifest max_calls=24、budget_usd=0.108、executor=`94141eee…`。
- 步骤 1：`scripts/freeze_manifest_check.py` 三份清单全绿；两包执行器干跑（不 `--execute`）通过全部冻结校验（执行器/源码/输入哈希、模型/思考/重试标志）。干跑输出临时目录已删除。
- 步骤 2：两包写入 authorization.json（max_calls=24、budget_usd=0.108、各自 manifest_sha256）。派发前默认库 SHA256 `3d6d7866…` 一致。
- 步骤 3a：派发 retest-open-3（`--execute`，输出 `.cisp-closeout-runtime-20261119/retest-open-3-real`）。
- 步骤 3b：派发 retest-b1（输出 `.cisp-closeout-runtime-20261119/retest-b1-real`）。
- 步骤 4：逐回执对账、四题逐项质量检查、双中台隔离副本记录（`record_freeze_prep_retest.py`，隔离库 `platform-freeze-prep-retest-20261201.sqlite3`，完整性通过）、账本与 continuation 更新。

### 结果：逐案例（原样记录，未放宽任何标准）

| 案例 | 结果 | 具体差异 |
|---|---|---|
| CISP-01-01 | **对上**（双审 pass 2/2） | 首轮定义选 V4.2 第4页 2-11 行；关系问项空 ranges 缺证后，独立关系二次核对自选第3页 6-8 行（灾难情境、DRP、BCM 与 DRP 共同作用）+ 第4页 7-11 行；解释保留前提与共同作用、无单方保证提升；窗口内容一致性检查通过 |
| CISP-02-02 | **对上**（双审 pass 2/2） | 唯一来源 资料8=《信息安全保障_V4.2》第5页（8-10 行），保留广义信息安全范围标题与直接正文，无邻近条目、无 V4.1 重复摘引 |
| CISP-06-02 | **未对上（OPEN）** | 模型返回空 ranges 却带非空 explanation（"仅说明渗透测试…覆盖率较低…缺证"），违反冻结指令"无直接原文则空 ranges 且省略 explanation"；`render_course_question_parts` 护栏按协议拒绝（A bounded explanation needs original evidence），HTTP 未完成，批在该案例停止；route+answer 2 次调用已消耗、未进审阅。无自动重试，原样记录 |
| M-B1 | **未对上（OPEN）** | 选行 1-9 行（end=9），explanation 却声称"信息安全分析（安全要求、安全环境）"——该内容在第 10 行，窗口未选入：FINAL_OPEN_CASE_REPLAYS 记录的引用范围缺口在本轮真实复测中**重现**。两份 AI 审阅均判 pass、未检出该缺口；本批程序级窗口一致性检查判 failed。双审漏检如实记录 |

### 回执与费用对账

- retest-open-3：11 次回执（route 3、answer 4、review_1 2、review_2 2），重算 0.0076113 USD 与 summary 一致；status=stopped（06-02 渲染拒绝后停止，非护栏预算停止）；cost_unknown=false。
- retest-b1：4 次回执（route 1、answer 1、review_1 1、review_2 1），重算 0.0016536 USD 与 summary 一致；status=completed；cost_unknown=false。
- 合计 **15 次回执 / 24 上限**，**0.0092649 USD = 0.0618 元 / 0.72 元上限**，未知回执 0。计划 17 次中 06-02 少 2 次审阅（护栏在渲染时拦截），总调用只减不增。
- 默认库 SHA256 派发前后均 `3d6d7866…`（两包 `default-db.json` unchanged=true）。

### 护栏触发情况

- `dispatch.lock`：两包均已锁（一次性批，永不删除重试）。
- 预算护栏：未触发（15/24、0.0093/0.108 USD）。
- 结构护栏：触发 1 次——06-02 的渲染器协议检查拒绝空 ranges 带说明的模型输出（fail-closed，按冻结协议正确行为）。
- 检索范围护栏（egress_guard）：未触发（检索命中均在冻结选择集内，`scope-violation-local.jsonl` 未生成）。

### 双中台记录

- 测评中台：隔离副本 `data/evaluation/cisp-coverage-20261128/platform-freeze-prep-retest-20261201.sqlite3`，run `a3c89c06…a6588cb`，4 案例 4 attempts；每案例带 metrics（01-01 关系二次核对 passed、02-02 单源 passed、06-02 渲染协议 error、M-B1 引用窗口 failed + 双审记录）；SQLite 完整性检查 ok。
- 数据中台：snapshot `cce4bd58…e48e64d`（retest 检索证据，namespace cisp-freeze-prep-retest）；回执 `final-reacceptance/retest-platform-receipt.json`。
- 账本：`ledger-reconciliation.json` 追加两批（合计 24 批、487 唯一回执）；覆盖期估算 0.2719593 USD=1.8130711 元；含 11-30 意外外发预留后已记账 1.8614463 元，10 元口径余 **8.1385537 元**。
- continuation：`docs/engineering-delivery/cisp-coverage-20261128/continuation.json` 追加 `freeze_prep_retest`（status=live_completed_two_open，release_gate 仍 failed）。

### 失败归因

- 06-02：模型未遵守冻结 line_system 的"空 ranges 省略 explanation"约束；渲染器按协议拒绝是正确拦截。该题缺证口径（不补充流程、点明频次缺证）在历史回放中已通过，本轮真实调用未复现，属开放。
- M-B1：模型选行止于第9行、说明越窗引用第10行内容（并列子项逐项引用约束未满足）；两份 AI 审阅均未按冻结 review_system 的"只根据实际引用的行核对解释"要求发现该缺口，审阅层漏检一并如实记录。

### 下一步（待批准，本轮不自行派发）

1. 06-02 与 M-B1 维持 open；下一候选须修复"空 ranges 带说明"的输出约束执行与"说明-窗口一致性"的审阅检查，再按同样 7 步检查单重新冻结派发。
2. 组③ HOLDOUT-EGRESS-PACKET 仍未生成，维持 blocked；其派发会曝光新封存集，须单独授权。
3. 两个已锁包永不重试；新批须新包新授权。

### 停止原因

GO 授权的批次（组①+组②、24 次/0.72 元上限）已全部派发并对账完毕；两个开放项结果如实记录为未达标。继续任何新派发需新的用户授权。本轮到此停止。
