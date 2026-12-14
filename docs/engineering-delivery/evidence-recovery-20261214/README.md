# 跨版本页面折叠与证据保留

2026-12-14 从 efb15adb36da39d01d76c2b2b0af355520973a91 恢复。五小时剩余 71%，沿用用户 30% 暂停线。无运行中 Python 实验。保留 AGENTS.md 及前次本地检查点改动。默认库只读，初始 SHA256 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。账本复核 532/546，四批原回执暂缺，既有未知费用一项。本轮零外部模型调用。

固定[上一轮输入哈希及配置](../resume-baseline-20261213/replay-v3.json)，gold 76/80、历史 holdout 100/100，不调整标签。复现折叠前五条内 2+1 项缺词，检验同标题页能否保留新增查询信息。合格条件为两组缺词归零，Hit@5、严格父文档 Recall@5、全标签覆盖均不退化，报告 MRR、nDCG 和耗时变化。保留旧测试，检查确实重复和残页反例。未达到条件的候选不接入。

## 复现和候选

三项缺词中保留页与丢失页长度分别为 132→138、80→157、159→191。后者新增分词 6、24、8，但新增查询词均为零。[离线试验](longer.json) 在老折叠结果后按原排名恢复比保留页长的页面，缺词归零，gold 召回 92.105%、历史留出 90.5%。该原型后处理耗时不能当作应用延迟。进一步排除纯排版、重复词填充和残页，保留有新增词的较长完整版本，维持单页折叠函数原默认契约。固定阈值不动。

## 同输入复测

新增重复与扩展负例首先因缺少参数失败。新策略要求首个版本达到已有完整页长度界线、后续版本规范化更长且有新词。接入 HybridRetriever，缓存版本从 v2 递增 v3，避免命中旧排序。[候选](expanded.json) 与[最终配对](paired.json) 质量一致。运行 OPENBLAS_NUM_THREADS=1、PYTHON_DOTENV_DISABLED=1、python -B -m tests.eval_cached_retrieval。核对七个 SHA256 均同前，legacy_fold 除时间外全部复现。最终计时移出标注诊断，仅在 paired 内比较。

|样本|前五召回|全标注覆盖|MRR@10|nDCG@10|P95 毫秒|
|---|---|---|---|---|---|
|gold 76|.88377 → .93421|57 → 65|.93794 → .93575|.86140 → .90246|4.114 → 6.113|
|历史留出 100|.87 → .90|76 → 82|.94810 → .94958|.87453 → .89451|3.743 → 5.763|

两组 Hit@5 保持 100% 和 98%。逐题无新增召回下降，分别 8、6 题改善；各有一题首相关位置后移。三项缺词归零，仍有 8、15 条指定来源被折叠，术语匹配不证明答案正确。更长和新词是启发式，不能保证所有差异都保留；未经独立人工验收。pytest -p no:cacheprovider -q tests/test_retrieval_corpus_cache.py tests/test_cached_retrieval.py tests/test_rank_features.py tests/test_retrieval_gold.py 共 28 过，Ruff 通过。默认库哈希不变。

## 真实 HTTP 断流验证计划

基线 7ab1b7d。此前仅验证迭代器关闭。冻结场景为本机临时 Uvicorn 端口、httpx HTTP/1.1、隔离 SQLite、真实 LangGraph、模拟路由与挂起的回答节点。收到 intent 后由客户端关闭流，要求 5 秒内挂起节点清理、请求记录 cancelled 且未声称 SQL 已提交、历史为空，随后同线程可完成新请求。对照超时路径，禁止网络模型。

首次和诊断重跑均在测试客户端 cookie 容器不兼容处失败，转成字典后通过。增加服务端 2 秒超时用例，同本机 TCP 中断、SQL 恢复共 7 过、1 条 Starlette 弃用警告。命令 pytest tests/test_sse_disconnect.py tests/test_chat_sql_recovery.py，未测真实供应商连接或多实例。

## 诊断后新题验证

现有报告能发起对话，无法直接用未答题复核。目标是选择有证据的知识域，先高信心错题，再薄弱，再低信心答对，再样本不足，域内按固定顺序挑本会话未答且不在本次诊断的可用题。无模型调用，不从其他用户获取记录。要求校验诊断归属、未完成拒绝、空池提示、答案不提前暴露、普通提交后不再重复、报告不被改写，并验证浏览器操作。

[检索提交 7ab1b7d](https://github.com/AKArrok/CISP-Pilot/actions/runs/49275033539) 已核对远端 SHA 和 CI 成功。新题功能首次测试因缺少 followup 失败。补齐服务端、页面按钮及普通答题衔接。pytest tests/test_diagnosis.py tests/test_diagnostic_policy.py 共 14 过；test_http_identity.py 的 cross_account、missing_session 各 1 过，分别覆盖 404、401。Ruff 及 node --check 通过。保留原诊断报告结构，仅按报告已有的 domains 选择，未对历史库迁移。

两次无头 Chrome 实测均输出 PASS diagnostic to fresh practice 12。第二次追加 Cache-Control no-store、无提前返回答案与解析、成功提交后重新请求不再返回同一题。合成库由 scripts/prepare_demo.py 创建，tests/browser_followup_e2e.cjs 接入 tests/linux_browser_smoke.py。缺题、未完成、跨域回退和报告快照通过本机测试。复核题属于普通练习，最多证明本线程未作答，不能断言同一知识点迁移或学会。默认库复核 SHA256 未变。下一步为模拟保持率与新批次冻结。

## 到期卡与普通练习的冲突

基线 a626559。_pick_due_card 调用 available，在同域仍有新题时会排除任何曾经答对的到期题。先构造到期卡与未答题并存的用例，要求 weak 选择到期卡、普通练习继续排除已答对题，坏题和重复题不可复习。只改到期卡过滤。随后在共同曝光记录上对比命中率，不宣称真实学习收益。

新增用例首次返回 None，确认到期卡被普通练习过滤。首次修复新增 bank.eligible 方法，旧校准题库接口不支持，31 过 1 败。改为对原有 all(domain) 使用共享有效性过滤；普通练习保留答对去重。pytest tests/test_review.py tests/test_calibration_profile.py tests/test_attribution_correction.py 原输入重跑 32 过、1 警告，Ruff 通过。默认库哈希未变。

[候选资格对照](due-coverage.json) 只比较过滤层，构造 100 道同域有效合成题均假定到期，mock attempted_ids 返回前 n 题，n 取 0、25、50、75、99、100。比较 QuestionBank.available 与 _eligible(bank.all(domain)) 的数量。旧逻辑在 99 道答对时仅剩 1 道候选，100 道答对时又回退到 100 道。新过滤均保留全部有效题。实际先取最早到期 20 卡的限制不变，这不是复习正确率或记忆保持率。
