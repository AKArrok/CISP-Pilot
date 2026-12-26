# 2026-12-26 · 独立审阅加固、未跟踪测试纳管与交付刷新

## 问题与目标

对 12 月 13–24 日提交（至 `0303dde`）及整个仓库做独立审阅后，按顺序完成四项收口工作：

1. **P0 仓库收口与测试盘点**：核实 `0303dde` 远端 CI（run `51536834132`）已通过；盘点 `tests/` 下 47 个未跟踪本地测试文件，仅把零未跟踪依赖、无本机路径、无跳过、隔离可复现的 32 个测试文件纳入 Git；补全 `.gitignore`（追加 `.pytest-*/`、`.venv/`、`output/`）。
2. **P1 审阅代码 Bug 修复**：
   - `storage/trends_http.py`：区分上游 `400`/`404` 与 `3xx`/`5xx`/网络故障（避免配置错配或已删线程被吞成 `503`）；补齐所有功能未启用 `503` 分支的 `Cache-Control: no-store`；为每日目标容量增加 `MAX_GOAL_CAPACITY = 10_000` 上界；通过 `config.py` 暴露可配置的进程内槽位（`ANALYTICS_MAX_IN_FLIGHT`、`ANALYTICS_GOAL_MAX_IN_FLIGHT`）。
   - `learning-analytics/`：通过 `ANALYTICS_READ_POOL_SIZE`（默认 4）与 `ANALYTICS_GOAL_POOL_SIZE`（默认 2，范围 1–32）解除硬编码单进程假设；`ReviewGoals.Change` 同步限制 `MAX_CAPACITY = 10_000`；`persist()` 在 `lockOwner()` 验证归属后改为单表主键读取最新版本，消除事务内重复 JOIN `threads`。
   - `static/outlook.js`：修复空队列且已有历史目标时对 `limitingDay === null` 求 `Date.parse(null)` 产出 `NaN` 的脆弱边界。
   - `retrieval/bm25.py`：为 `_title_index` 懒加载增加双检锁，消除并发首次查询竞态。
   - `storage/cache.py`：为降级内存缓存 `_MemClient` 增加 `50_000` 条容量上限与 `dict` 插入序 LRU 淘汰，防止 Redis 故障期间 OOM。
3. **路线 A 交付与文档刷新**：更新 `docs/CISP-Pilot-工程导读.md` 补入 Java 21 / Spring Boot + MySQL 8 统计、排程与故障恢复主线，刷新本机 `output/interview-notes/`（简历提纲与 `claims.json`）和 `output/CISP-Pilot.zip` / `CISP-Pilot.pdf`（校验严格 1 页 A4、无外部请求、1300/390 视口零溢出）。
4. **路线 B 问答核心卡点离线修复与冻结准备**：定位 12 月 20 日编号选段协议 14/15 中第 35 题多余 `"2": null` 键的提示示例干扰；在不放宽 `bind()` 严格 fail-closed 契约的前提下移除固定两键示例并动态声明必需编号键，同时将 `COURSE_SELECTION_EMPTY_RANGES_BAN` 并入 `COURSE_COMPOSED_PARTS_SYSTEM`；对齐 `docker-compose.yml` 的双形态部署与 `analytics` profile；核查本机 96 题盲审队列完整性并起草零外发冻结验证计划。

## 基线与只读保护

- 起点提交：`0303ddef15fbb3444e448c5baa02e475f2afe7bb`（CI Run `51536834132`，已于 2026-12-26 核实 `completed / success`）。
- 默认库 `data/cisp_qa.db` 前后 SHA256：`3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`（全程只读，未修改）。
- 费用账本沿用 `selection-contract-20261220/audit-review.json`（46 批 / 1,001 笔，987 笔可核，14 笔历史批 C 缺件，新 ¥5 预算已用 299/300 次，余额约 ¥3.70）。本轮外部模型调用 **0**，费用 **¥0**。

## 实际动作与原始验证证据

### P0 · 未跟踪测试盘点与纳管

- 盘点全部 47 个未跟踪 `tests/*.py`：
  - 8 个依赖未跟踪 `scripts/*.py`（不纳管）；
  - 3 个使用过期 `SimpleNamespace` mock 在当前代码失败（`test_usage_receipts.py`、`test_chat_service_restart.py`、`test_trace_process_recovery.py`，不纳管）；
  - 2 个在 Windows 下因符号链接权限触发 3 个 skip（`test_linux_browser_smoke.py`、`test_prepare_demo.py`，避免污染 `run_ci_suite.py` 跳过审计，不纳管）；
  - 其余 **32 个文件**（`tests/local_demo_provider.py` + 31 个核心测试模块，含 `test_write_readiness_gate.py`、`test_auth_service.py`、`test_answer_transaction.py`、`test_diagnostic_transaction.py`、`test_db_readiness_audit.py`、`test_docker_runtime_smoke.py`、`test_request_budget.py`、`test_llm_nonretryable.py`、`test_thread_transaction_locking.py`、`test_identity_storage.py`、`test_rag_harness_history.py` 等）在无 `data/` 资产的隔离目录运行 `ruff check` 全过、pytest 全部通过且 0 跳过，纳入 Git 跟踪。

### P1 · 代码修复与复测

- 修复前复现：`storage/trends_http.py` 对上游 `404`/`400` 均返回 `503`；`_MemClient` 无容量上限；`BM25Index._title_index` 懒加载无锁；`ReviewGoals` 池大小硬编码且无容量上限；`static/outlook.js` 空队列+历史目标时 `Date.parse(null)` 产出 `NaN`。
- 修复后验证：
  - `.venv-win/Scripts/python.exe -B -m pytest -q tests/test_trends_http.py tests/test_memory_rate_limit_expiry.py tests/test_bm25_postings.py tests/test_retrieval_corpus_cache.py tests/test_roadmap_consistency_audit.py` → **36 passed**（含新增 404/400/no-store/capacity 上界、并发 `_title_index` 单次构建、`_MemClient` LRU 淘汰负例）。
  - `ruff check` 覆盖全部修改与新增 Python 文件 → **All checks passed**。
  - `node --check static/outlook.js` → 语法通过。
  - 说明：本机未安装独立 `mvn` 命令（仅 JDK 21 `D:/jdk21`），Java 侧编译与 JUnit 验证（含 `ReviewGoalsTest` 新增池大小与 `MAX_CAPACITY` 用例）由远端 GitHub Actions CI 的 `mvn -B -ntp -f learning-analytics/pom.xml verify` 实测核验。

### 路线 A · 交付材料刷新（本机 `output/`，不入公开仓库）

- 刷新 `output/CISP-Pilot/index.html`（新增第 05 节 Java/MySQL 趋势、慢写隔离与崩溃恢复，并引入 `goals.html`），经无头 Chromium 打印为 `output/CISP-Pilot/CISP-Pilot.pdf` 与 `output/pdf/CISP-Pilot.pdf`。
- Poppler `pdfinfo` 核实：`Pages: 1`，`595.92 x 842.88 pts (A4)`，SHA256 `29bfdc68189a12502e3ceb9b0a33464a79efe582bf8787efa48471d7e5ed817a`（首次新增第 05 节曾溢出为 2 页，调整 `@media print` 间距后压回 1 页 A4）。
- 刷新 `output/CISP-Pilot.zip`：2,227,684 字节，SHA256 `5e86dcbaa88c802fd1bfdb135a028a166179133cb3d356a16354ffdfede7b8f5`；Chromium 1300px 与 390px 校验 `index.html` 与 `goals.html` 均零横向溢出、零外部网络请求。
- 更新 `output/interview-notes/简历与面试提纲.md` 与 `claims.json`（补充 `cisp-20261224-java-mysql`，保留个人职责待本人确认）。

### 路线 B · 协议离线加固、盲审核查与冻结计划

- `.venv-win/Scripts/python.exe -B -m pytest -q tests/test_numbered_selection.py tests/test_numbered_report.py tests/test_course_window_guard.py tests/test_course_excerpt_answer.py` → **56 passed**，`ruff check` 全过。
- 核查本机 `data/evaluation/qa-splits-20261219-v2/`：`blind.json` 共 96 题，字段严格限定为 `['id', 'options', 'question']`，无答案键、标签或评审结论泄漏；`review.html`、`open-review.txt`、`inventory.json` 完整可读。
- 新冻结小额真实验证批草案见 [FROZEN_VALIDATION_PLAN.md](FROZEN_VALIDATION_PLAN.md)（当前 0 次调用，等待单独批准）。

## 失败归因与局限

- 本机 Windows 环境缺少 `mvn` 命令，Java 单测通过推送后的远端 Linux CI（Temurin JDK 21 + Maven）实测验证；不把未执行的本地编译当作已通过。
- 47 个历史未跟踪测试中仍有 15 个未纳管（8 个依赖未跟踪 `scripts/`、3 个 mock 过时、2 个含 Windows symlink skip、2 个配套本地崩溃 server），留作后续清理项，不强行修改旧测试换绿灯。
- 编号选段协议（Q35）与 `06-02`/`NEXT-02` 候选侧修复目前仅完成离线协议与单测验证，**release gate 仍维持未通过**，需新冻结批授权后由真实模型复测裁决。
- 独立人工盲审完成数仍为 **0**（AI 不冒充人工盲审者）；`codex/nist-evaluation-20261030` 尚未合并至 `main`，留待用户决定整合方式。

## 费用与停止原因

- 离线代码修复与交付刷新阶段（提交 `db3b01b`）：0 次调用 / ¥0，远端 CI Run `51923505364` 全部 26 步通过。
- 经用户明确批准执行的冻结验证批（`qa-numbered-20261226` + `qa-numbered-review-20261226`，脱敏汇总见 [live-validation-20261226.json](live-validation-20261226.json)）：
  - 实际调用 **33 / 40 次**（17 选段 + 16 审阅），33 笔唯一回执 ID，0 思考 token，0 自动重试，DeepSeek Flash；
  - 逐笔原始回执重算：45,206 输入 + 2,070 输出 = `$0.0160458` = **¥0.10697253**（按汇率 6.6667，低于 ¥0.50 批上限；新 ¥5 预算余额 `¥3.69759949 → ¥3.59062696`）；
  - **配对 15 题结果**：8/8 对照严格通过（零退化）；7 个原失败中 3 个恢复严格通过（49、55、60），3 个诚实缺证（25、28、37），**第 35 题仍因输出多余 `"2":null` 被严格协议拒绝（14/15 可渲染，未达 15/15 接入门槛）**——真实实验证伪了“仅靠修改提示词即可根治单子句多余键”的假设，后续需改用 API 级严格 `json_schema`（`additionalProperties: false`）或结构化解码约束；
  - **开放案例 `CISP-06-02` / `NEXT-SEALED-02`**：在编号选段协议下 **2/2 协议合规**（分别输出 `{"1":null}` 与 `{"1":null,"2":null,"3":null}`），此前三次复发的空 `ranges` 带非空/空串 `explanation` 违约未复发；因冻结 6 段窗口本身无直接依据，审阅均给出 `support/complete/citation/gap = True`（诚实缺证）。历史曝光题复测不改写原 `release_gate = failed`。
- 本机 19 题定向争议队列 AI 盲审预核对（`data/evaluation/qa-splits-20261226-ai-preaudit/`）：19 题中 11 题材料足够、5 题部分足够/待复核、3 题真缺证；12 条已展示回答中 8 条完整有据、4 条检出缺陷（`#02` 漏拒绝服务、`#06` 双栏倒序致 PA07 重复归类及解释错乱、`#09` 仅列标题与条号、`#12` 漏工具审核误报漏报）。
- **全量三层替代盲审（`surrogate_blind_audit`，¥0 成本）**：针对单人开发者无法提供两名独立人工评审者的现实约束，设计并实现了可复现的三层替代盲审脚本 [scripts/surrogate_blind_audit.py](../../../scripts/surrogate_blind_audit.py) 与单测 [tests/test_surrogate_blind_audit.py](../../../tests/test_surrogate_blind_audit.py)（脱敏汇总见 [surrogate-blind-audit-20261226.json](surrogate-blind-audit-20261226.json)，所有原始私有明细仅存本机 `data/evaluation/qa-splits-20261226-ai-preaudit/`）：
  - **第一层（确定性机械核验）**：`audit_blind_mcq` 扫描题干/选项完整性与缺图/乱码；`audit_rendered_answer` 复用 `agents.sources.citation_is_verifiable`（支持嵌套 `《...》` 书名）、逐行原文接地率与非原文乱码解释检测。
  - **第二层（零答案泄漏独立盲答与质量评审）**：在**不接触任何答案键或历史裁判结论**的前提下，逐题独立作答全部 96 道选择题并逐行核查全部 100 个历史问答窗口（93 渲染 + 7 拒答），随后以 `seal_blind_decisions()` 计算 SHA256 锁定封条（96 选择题封条 `3993738c0ba350b2…`；100 问答题封条 `ea26c0d0952a8aac…`）。
  - **第三层（事后分歧校准）**：解锁后对照原题库答案键与 12 月 19 日 `verdicts.json`：
    1. **96 道盲审选择题**：2 组重复/近重复题（`Q23 == Q73`、`Q79 ≈ Q85`）、1 道缺图无法作答（`Q28`）、多题 OCR 错字或题干截断；95 道可作答题上独立盲答与原题库标准答案一致率 **85/95（89.47%）**，10 道分歧中直接定位出 **4 处真实题库错标/矛盾标准答案**（`Q23`/`Q73` 同题标键矛盾、`Q85` 将 GB/T 20988 的 7 要素 6 级标反、`Q57` 将源代码审核定义错标为模糊测试、`Q67` 将 SDL 特点错标且含 OCR 乱码）。
    2. **100 题历史问答窗口**：93 条已渲染回答 **93/93 通过出处可核验检查**，第一层机械核验精准检出 1 条乱码解释（`#53`），第二层盲审共检出 **4/4 条已知已渲染缺陷**（`#27` 漏拒绝服务、`#40` 漏工具误报漏报、`#53` 双栏倒序与乱码解释、`#58` 仅列标题条号），与 12 月 19 日裁判全量一致率 **95/100（95.00%）**（已渲染一致率 **88/93 = 94.62%**，拒答一致率 **7/7 = 100%**）；5 条“原裁判不通过 / 替代盲审通过”分歧中，3 条（`#31/#32/#72`）为原裁判 `gap=true` 机械罚分，1 条（`#79`）为完整性边界分歧，1 条（`#97`）为 12 月 19 日 `guarded` 快照差异（原 `original.strict=true`）；7 条拒答窗口被进一步归因为 **5 条检索上下文充分却被协议误拒**（`#25/#35/#49/#55/#60`）与 **2 条真实缺证拒答**（`#28/#37`）。
  - **诚实边界声明**：本替代盲审严格标注 `evaluation_tier="surrogate_blind_audit"`、`independent_human_verified=0`，用于替代单人场景下的工程级全量质检与裁判校准，**绝不冒充独立双人人工金标**。
- **`main` 分支收口与停止原因**：`codex/nist-evaluation-20261030` 已快进合入 `main` 并核实 `main` CI 全绿；默认库 `data/cisp_qa.db` SHA256 全程不变；`release_gate` 仍维持 `false`。双人独立人工盲审标记为**外部条件阻塞（个人开发者无第二审核人）**，后续技术推进聚焦：① API 级严格 `json_schema`（`additionalProperties: false`）解决 Q35 键集漂移以达成 15/15；② 课件 PDF 双栏阅读顺序抽取修复（根除 `#53` 类错乱）；③ 题库去重与错标准确性清洗（依据本轮 96 题盲审定位的 4 处错标与 2 组重复题）。
