# 组③ HOLDOUT-EGRESS-PACKET 执行包生成（holdout-packet-20261205）

2026-12-05。实施分支 `agent/holdout-packet-20261205`（基于 `65c71f2` 的独立 worktree）。本轮零 DeepSeek 调用、零派发、零网络调用，只生成组③十领域封存题的派发用执行包、扩展机器校验并记录。真实派发等待用户后续 go 与预算上限冻结，本轮不自行派发。

## 问题与目标

路线图与监督验收（parallel-sprint-20261130 VERDICT.md C 项）明确：组③十领域本机封存题为 3/4 frozen-ready + 1 blocked，blocked 原因是 **HOLDOUT-EGRESS-PACKET 未生成**——每题允许上下文、检索选项与外发逐字清单缺失，组③不得与组①②一起派发。用户已批准组③派发（授权已给），但按流程先要执行包 + 派发前检查。

目标：生成组③执行包 HOLDOUT-EGRESS-PACKET（十题条目 + egress-plan 外发边界声明 + manifest），私有正文与标准答案留在本机 data/，包内只有路径、SHA256、页码/chunk 标识与编号；用机器校验（TDD 扩展 `scripts/freeze_manifest_check.py`）证明包字段齐全、哈希一致、无私有正文。

## 调优方向及假设

不改回答链路、不改检索参数、不改题集。假设：派发阻塞仅在于「无冻结的每题上下文与外发清单」这一缺口；把既有 original-20 执行包协议（k=6 稀疏标题检索、无稠密/变体/向量、每题空会话、egress_guard 逐段哈希校验）逐字镜像到十题封存集，即可在不扩大外发面的前提下补齐执行包。不变量：题面、标准答案、评分依据正文不进任何将 commit 的文件；允许外发的每段课件以 text_sha256 锚定。

## 输入与源码版本及哈希

源码基线：worktree `agent/holdout-packet-20261205` @ `65c71f218a999fdd79c661ce60298e78b985c6ac`（主工作区同源 HEAD `c32c468` 仅多一个未跟踪探测脚本，不影响本轮）。逐文件实际计算 SHA256 并与声明核对：

| 输入 | 实际 SHA256（前 12 位） | 与声明一致性 |
|---|---|---|
| `data/evaluation/cisp-coverage-20261128/next-final-author-local/sealed/sealed-questions.json` | `822e1a977fb4…` | 与 group3 manifest `questions_sha256`、封存回执逐字一致 |
| `…/sealed/local-seal-receipt.json` | `6c6f2f36885e…` | 与 group3 manifest 一致；回执状态 `local_seal_ready_not_dispatched`、`production_egress=0` |
| `…/sealed/private-rubric.json`（私有，只读不复制） | `6e24f6dca16b…` | 与封存回执 `private_rubric_sha256` 一致 |
| `…/next-final-author-source-inventory.json` | `da2d29f91b01…` | 与封存回执 `source_inventory_sha256` 一致；30 候选页、20 排除包全在 |
| `…/final-reacceptance/original-20/chunks.json` | `39d37c9e6b05…` | 与已派发 original-20 packet `frozen_sha256` 一致 |
| `…/final-reacceptance/original-20/prompts.json` | `7f6030ec9e77…` | 同上（review_system 与组①②派发同版） |
| `…/final-reacceptance/original-20/seed-history.json` | `e3566b3a0643…` | 同上（空 seed，与空会话口径一致） |
| `…/final-reacceptance/original-20/egress_guard.py` | `59b251c97c04…` | 同上 |
| 默认库 `data/cisp_qa.db` | `3d6d78663b93…` | 本轮前后各核一次，一致，全程只读 |

30 候选页的 30/30 `text_sha256` 与冻结 chunks.json 逐段重算一致；十题目标证据页全部落在 30 候选页内（10/10），且目标 chunk 的 `source_sha256`（评分依据侧）与语料侧重算逐字一致，零漂移。

## 基线

- 组③此前状态：`HOLDOUT-EGRESS-PACKET` = **blocked-missing**（freeze-prep-20261130 manifest 如实记录「每题允许上下文与外发逐字清单（执行包）未生成」），组③无执行包、零派发、封存集未曝光。
- 已派发参照：组①+组② 15 次/0.0618 元（24 次/0.72 元上限）；旧 fresh-holdout-10（11-28 批）已曝光、不可复用为新封存验证。
- 本机预检事实（本轮只读复算）：十题在冻结 k=6 稀疏检索下 9/10 目标证据页入窗；NEXT-SEALED-02 目标页《信息安全保障_V4.2》第 35 页 BM25 排名第 8（不入前 6）。原20题 packet 的 20 个 preflight 用同一检索口径复算 0 漂移（协议可复现性旁证）。

## 实际动作

1. 只读研究：核对 group3 manifest 三个 frozen-ready 条目、既有执行包五件形态（final-reacceptance/original-20 与 multiturn 的 cases/egress-plan/prompts/seed-history/chunks）、retest 子集包 manifest 形态、`scripts/freeze_manifest_check.py` 校验协议、封存题集与 30 候选页私有文件的键结构。
2. 只读复算：用与 original-20 完全相同的本机稀疏检索口径（k=6、标题检索、无稠密/变体/向量；`retrieval_pilot_probe.retrieve` 同实现）对十题冻结每题允许上下文（57 个唯一课件段），逐段计算 `text_sha256`；确认 `alternative()` 辅助检索模式对十题均不触发（十题均不改变检索参数）。
3. 生成执行包三件（`docs/engineering-delivery/holdout-packet-20261205/`）：
   - `egress-plan-boundary.json`：检索协议声明 + 57 段允许外发池（每段 source/page/domain/text_sha256/line_count，无正文）+ 十题 preflight（每题 6 个 context_ids）+ known_gaps（NEXT-SEALED-02 目标页不在窗内，如实声明）；
   - `questions-reference.json`：十题引用与哈希（id/domain/目标证据页标识/target_text_sha256/行窗口元数据），题面正文只以 `questions_sha256` 锚定；
   - `manifest.json`：freeze-prep manifest 形态，题数 10、每题条目带 frozen-ready 状态、evidence_ref（引用窗口/证据页标识）、inputs（包内两件 + 私有 data/ 侧八件，全部带 SHA256）、retrieval_options（k=6、dense/query_variants/vector_memory 全 false）。
4. TDD 扩展校验器：先写 `tests/test_holdout_packet_check.py`（8 项：真实包字段/哈希/池锚/缺口协议 + 7 组合成负例），运行确认 Red（`ImportError: cannot import name 'check_holdout_packet'`）；再在 `scripts/freeze_manifest_check.py` 实现 `check_holdout_packet` / `check_holdout_packet_dir`（题数 10、id 逐字 NEXT-SEALED-01..10、retrieval_options 冻结、包内两件哈希一致、池逐段 text_sha256 锚、preflight 不越池、目标页不在窗内必须显式 known_gaps、docs/data 双根路径解析）与 CLI `--holdout-packet`，测试转 Green。
5. 机器校验与隐私检查：CLI 全绿；grep 式检查确认十题题面、评分依据 expected/source_excerpt、57 段课件正文、30 候选页正文在包文件中零出现；57 段锚哈希逐段与语料重算一致。

## 命令与原始证据

- Red（实施前）：`…python.exe -m pytest tests/test_holdout_packet_check.py -q -p no:cacheprovider` → `ImportError: cannot import name 'check_holdout_packet'`（1 error）。
- Green（实施后）：同命令 → **8 passed**；连同既有 `tests/test_freeze_manifest_check.py` → **22 passed**。
- 扩展回归面：`…python.exe -m pytest tests/test_freeze_manifest_check.py tests/test_holdout_packet_check.py tests/test_course_excerpt_answer.py tests/test_course_relation_check.py tests/test_ai_review_audit.py tests/test_citation_layout.py -q -p no:cacheprovider` → **92 passed**（1 warning 为既有）。
- 执行包校验（CLI 新形态）：
  `…python.exe scripts/freeze_manifest_check.py --holdout-packet docs/engineering-delivery/holdout-packet-20261205 --root "D:/Users/ASUS/Desktop/学习资料/代码/CISP"` → `HOLDOUT-EGRESS-PACKET: 通过（frozen-ready 10 条 / 10）`，exit 0。
- 既有清单回归（不回归破坏）：显式传三份 freeze-prep manifest 全部 `通过`（组③仍如实标 blocked 1 条——该 blocked 条目属 freeze-prep 既有 manifest，本轮不修改它；执行包作为新增文件补齐其缺口），exit 0。
- Ruff：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/freeze_manifest_check.py tests/test_holdout_packet_check.py tests/test_freeze_manifest_check.py` → **All checks passed!**
- 隐私 grep：十题题面 / rubric `expected`+`source_excerpt`+`original_author_question` / 57 段允许外发课件正文 / 30 候选页正文在包内三件文件中 **0 命中**；57 段 text_sha256 锚逐段与语料重算一致（bad anchors 0）；十题 target_text_sha256 与评分依据侧 source_sha256 一致（bad target hashes 0）。
- 默认库 SHA256 前后均 `3d6d7866…`，`data/` 全程只读，未写库、未建索引、未运行任何模型。

## 结果

| 项 | 结果 |
|---|---|
| 执行包就绪状态 | **10/10 frozen-ready**：十题条目字段齐全、检索选项冻结、每题 6 段允许上下文 + 57 段池逐段哈希锚定、包内与私有输入哈希全部一致 |
| 输入哈希一致性 | questions/rubric/inventory/receipt 与 group3 冻结清单及封存回执逐字一致；chunks/prompts/seed-history/egress_guard 与已派发 original-20 packet `frozen_sha256` 一致，**无差异需说明** |
| 目标证据页入窗 | 9/10 在冻结 k=6 窗内；NEXT-SEALED-02 目标页 BM25 排名第 8 不入窗，已在 known_gaps + manifest 显式声明，不美化 |
| 检索协议 | 与 original-20 逐字同参（k=6、稀疏标题检索、无稠密/变体/向量、辅助模式对十题均不触发）；每题空会话；单次输入字节预算实测最大 7802 ≤ 16000 |
| 机器校验 | CLI `通过（frozen-ready 10 条 / 10）`；新 8 项 + 既有 14 项 + 相关回归共 92 passed；Ruff 全过 |
| 私有正文外泄 | 0（题面、标准答案、评分依据、课件正文均不入包） |
| 派发 | **0 次调用 / 0 元**：本轮只生成执行包，真实派发未发生 |

## 失败归因

- 本轮无实验失败。过程中的测试失败均按 TDD 预期发生：1 次模块未实现的 Red；2 次测试口径修正——首版把 docs/ 与 data/ 两种相对路径按单一根解析（worktree 检出内 docs 文件、主工作区内 data 文件分属两个根），属测试自身解析口径错误，非包数据缺陷；修正为 docs/ 侧改绝对路径、data/ 侧相对主工作区解析后转 Green。
- NEXT-SEALED-02 目标页不入 k=6 窗是**既有检索现状的如实暴露**，非本轮缺陷：十题由本机 Llama 3 命题时目标页取自 30 候选页，命题未做检索可达性筛选。处置：不改检索参数、不挑题，known_gaps 显式记录，实际验收按「是否存在支持同一结论的等效原文」另判（与旧封存批 8/10 口径一致）。

## 局限

- **执行包就绪 ≠ 已派发**：本轮零 DeepSeek 调用、零派发；真实派发等待用户明确 go 与批预算上限冻结。执行包为派发提供冻结边界，不证明回答质量。
- **docs 侧包不含载荷正文**：包内只有引用与哈希；派发时需按本 README 下一步的命令序列在私有 data/ 下组装完整载荷包（题面 + 57 段课件正文 + prompts/guard，从冻结原件过滤，哈希锚定不变），该组装步骤属派发流程、未在本轮执行。
- **派发即曝光**：十题封存集一旦派发即失去「未曝光」属性；旧 fresh-holdout-10（11-28 批）已曝光不可复用，本包是唯一新封存执行包，派发后不得重用。
- 目标页入窗 9/10 为本机预检口径；真实调用中模型自主选段与引用窗口完整性仍待真实检验，AI 双审不构成独立人工测试。
- 包内行窗口（target_line_range）源自私有评分依据的行号元数据，仅作验收核对参照；最终引用是否落在窗口内由派发后审阅与程序护栏判定。
- worktree 检出内无本机 data/；校验与哈希核对均在主工作区 data/（只读）上完成，与 freeze-prep 轮同一防美化口径。

## 费用

- 外部模型调用 **0**、网络调用 **0**、外发 **0**、API 费用 **0 元**。本轮只消耗平台额度。
- 派发批预算建议（待批，见下一步）：40 次 / **0.30 元**。

## 下一步（真实派发流程，本轮不自行派发）

**预算上限建议（待用户批准）**：按历史每题 4 次调用口径（route 1 + answer 1 + review×2，参照组①②已派发批），十题计划 **40 次调用**；逐调用 token 均值取自历史真实回执（route 309/15、answer 1360/121、review 1591/127，DeepSeek Flash 0.30/1.20 USD 每百万 token），计划估算 **0.019233 USD ≈ 0.1282 元**；即便 40 次全按历史最大单调用（2,345 入/680 出）也只 0.06078 USD ≈ 0.4052 元。**建议冻结上限：40 次调用 / 0.30 元**（约为计划估算的 2.3 倍、最坏情形的 0.74 倍封顶；执行器按调用数 + 预算双重硬停，任何路径不可能超过 0.30 元）。若 NEXT-SEALED-02 触发关系问项二次核对或多轮追问，超出 40 次须另行报批，不在本上限内自动扩容。

派发前检查单（按 freeze-prep README 七步，组③已就绪项标注）：

1. 输入哈希核对：**本轮已核**（执行包 10 条全绿）；派发时执行器再验 packet 内哈希。
2. 候选版本统一：派发时按最终候选版本重算 runtime-source-hashes（参照 retest 子集包口径，14 文件）。
3. 上下文冻结：**本轮已核**（57 段池 + 十题 k=6 preflight 哈希锚定）。
4. 审阅标准版本：review_system 取 `7f6030ec…`（与组①②同版），acceptance 口径 "not human gold" 保持。
5. 回执记账：批后逐回执对账，0 未对账、0 未知费用方可关账，写入两个中台。
6. 费用上限：上述 40 次/0.30 元建议值待用户批准；旧单轮额度不复用；五小时额度剩 10% 保存现场暂停。
7. 载荷组装（派发时执行，产物放私有 data/evaluation，不 commit 正文）：从冻结原件过滤十题生成子集包（cases/egress-plan/chunks/prompts/seed-history/egress_guard 七件 + 重写 manifest：max_calls=40、budget_usd=0.045（=0.30 元）、executor_sha256 按派发时执行器），授权文件 manifest_sha256 取子集包实际哈希。

## 本轮文件清单

- `docs/engineering-delivery/holdout-packet-20261205/manifest.json`（新增）
- `docs/engineering-delivery/holdout-packet-20261205/egress-plan-boundary.json`（新增）
- `docs/engineering-delivery/holdout-packet-20261205/questions-reference.json`（新增）
- `docs/engineering-delivery/holdout-packet-20261205/README.md`（本文件）
- `scripts/freeze_manifest_check.py`（扩展：check_holdout_packet / check_holdout_packet_dir / CLI --holdout-packet，既有行为不变）
- `tests/test_holdout_packet_check.py`（新增）

不修改：EVALUATION_LOOP.md、AGENTS.md、历史交付记录、continuation.json、freeze-prep 既有 manifest（组③ blocked 条目留在原 manifest 中如实记录；本执行包作为新增文件补齐其缺口，合并后由账本/路线图轮次统一对齐）。

## 停止原因

执行包生成、校验与记录已完成（10/10 frozen-ready、CLI 全绿、92 项回归通过、零外泄）；真实派发需用户明确 go 与批预算上限冻结（建议 40 次/0.30 元），属单独授权事项，本轮到待批边界即停。平台额度未触及 10% 阈值，无重置券使用。
