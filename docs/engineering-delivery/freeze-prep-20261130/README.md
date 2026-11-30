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

## 停止原因

本轮目标（零外发的冻结准备）已达成：三组清单产出并通过机器校验，哈希核对与不一致项如实记录，测试与 ruff 通过。后续动作（清单正式冻结、派发、真实验证）均需用户授权，按边界不在本轮执行。

## 本轮文件清单

- `docs/engineering-delivery/freeze-prep-20261130/README.md`（本文件）
- `docs/engineering-delivery/freeze-prep-20261130/manifests/group1-original-open.json`
- `docs/engineering-delivery/freeze-prep-20261130/manifests/group2-multiturn-b1.json`
- `docs/engineering-delivery/freeze-prep-20261130/manifests/group3-holdout-candidates.json`
- `scripts/freeze_manifest_check.py`
- `tests/test_freeze_manifest_check.py`
