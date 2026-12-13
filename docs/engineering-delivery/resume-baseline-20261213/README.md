# 第一阶段 · 公开版本可复现性

基线 1f4f4a7c9615c74d2ae3a935caac27f4ff94ecb4。假设本机未跟踪文件可能掩盖公开版本缺口。只以 Git 归档文件测试，按路线图第一阶段判定。默认库只核哈希。启动时无 Python 实验进程，五小时额度剩余 84%。新增外部模型调用 0。

首次尝试 git archive HEAD 后 Windows tar 中文路径失败，Python tarfile 全目录提取在 .github/workflows 权限失败。另建空目录仅提取全部普通文件，Python 3.11.15 复用本机 .venv-win，禁用 dotenv，数据库指向临时路径，清空 DATABASE_URL 与 MYSQL_PASSWORD，启动 python -B tests/run_ci_suite.py。锁定安装另验。

## 基线复查

- 归档 SHA256 46d0ad1624045b16ab4abb27a8da9ddf6453901809a6c6f352ab9a58597dff17。默认库前后 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。git ls-files --others --exclude-standard 排除本轮后共 3626 路径，其中 docs 下 2137，tests、scripts、eval_tests 下 Python 文件分别 47、13、1，未并入成果。
- [基线 CI 134](https://github.com/AKArrok/CISP-Pilot/actions/runs/47634797732) push success。Windows 沙箱首次 544 过、6 败、396 错、19 跳，pytest 临时目录拒绝访问；第二次 546 过、4 败、396 错、19 跳，PYTEST_ADDOPTS 中反斜杠被吃掉。第三次使用正斜杠和新临时目录。原始日志本机 %TEMP%/cisp-1213-1f4f4a7/{suite,second,third}.log。
- python scripts/eval_answer_workflow.py --mode offline --output-dir ../offline 返回 16 项结构检查，未测语义。python scripts/prepare_demo.py --output-dir ../demo 成功。Linux 专用运行脚本在 Windows 按预期拒绝，使用其 copy_application 和合成 data，FastAPI TestClient 生命周期内 /、/api/health、/api/ready 均 200，Redis 离线降级。无本机 Docker 验收。
- dispatch-c-20261206 所指 final-closeout-20261130/ledger-reconciliation.json 缺失，历史汇总 2.0252652 元不能代替明细复核。06-02、NEXT-02 待原输入及授权，release gate 仍失败。

## 第二阶段独立子项 · 检索回放

固定现有 gold 80 和历史 holdout 100，不作为新盲测。OPENBLAS_NUM_THREADS=1，禁用 dotenv，python -B -m tests.eval_cached_retrieval。只读既有向量，缓存缺失时各组共同排除，gold 76/80、holdout 100/100，精确问题去重。BM25 20、向量 10、RRF k=20，父文档去重。P95 仅本机索引查询至排序，不含向量生成、网络或回答。

[首轮](replay-v1.json) 发现 hit5 不变但 recall5 下降。[拆分复测](replay-v2.json) 保留全部输入哈希与各组结果，新增纯重排及所有标注证据均匹配比例。hit5 为任一命中，recall5 为每题前五命中的不同相关父文档占全部相关父文档比例再宏平均。历史 100 题 RRF → 重排 → 折叠的 MRR@10 为 .89767 → .94444 → .94810，recall5 为 .975 → .975 → .870，全部标注覆盖 97 → 97 → 76 题。版本折叠可能合并等价页，不能将严格来源损失直接解释为事实错误。下一步核对被合并证据，保持原门限。pytest tests/test_cached_retrieval.py 两项通过，ruff check 两文件通过。

## 基线结果及诊断对照预注册

第三轮 249.82 秒，944 通过、21 项本机资产跳过、1 条警告，跳过审计通过。此为 1f4f4a7 归档，与最新提交的 CI 分开报告。

阶段三可离线子项。冻结种子 0–199，十域中两弱，分别模拟自评全对或全错，稳定作答与含猜测、失误的难度波动。每人每域按作答序号共享潜在结果，各策略最多 12 题，同用现有停止规则、掌握度与弱点判定。与随机、累计错误优先、最低正确率、Beta 均值最低、后验方差最高对比，额外检验控制域答错后复核一次的候选。主要看弱域召回和误报，同时报告独立下一题 Brier、十箱 ECE、平均题数。只评估诊断，不推断学习增益。候选不直接上线。

## 诊断首轮与二轮冻结

[首轮](diagnosis-v1.json) 自评全错时 current 两组召回为 0；recheck 分别 11.5%、12.25%，但提高误报。每五题才有一个控制题，判弱至少两题，当前停止规则使未选域很难复测。追加实验独立种子 200–1199，另测自评对一半。候选在两焦点域首四题至少三答对时转向未测域，遇错复测，两题一对一错则第三题裁决；沿用原始判弱与停止。预先约定相较 current 自评全错召回增益至少 20 个百分点，任一场景误报增加不超过 5 个百分点、召回下降不超过 3 个百分点。未满足时保留实验、不换生产策略。

[二轮](diagnosis-v2.json) expand 在波动且两域选错场景召回 +26.15pp，但误报 +5.9125pp，超出 5pp 约束。候选不合格。下一轮只限制扩大探索的时长，累计 6 道控制题后不再开启新域，已答错的域仍按原规则复核，其余题回到焦点域。原因是逐域试探增加误报机会。保留原指标及阈值，同输入复测及新种子 1200–2199 复核。

[三轮](diagnosis-v3.json) bounded 在波动、自评全对下两组召回分别下降 4.9、4.25pp，未达标。两焦点各补一道时，初始一对一错者补对即变成 2/3，平滑掌握度恰为 0.6，可能仅凭一题改变判定。四轮只改控制题达到 6 后的分配，优先在同一个表现较弱的焦点域连续复核两道，保留判弱和停止条件。同输入与新种子 2200–3199，门限不变。

[四轮](diagnosis-v4.json) 波动且自评全对召回仍下降 3.2、3.15、3.5pp。尾段只剩一题时连续复核无法完成。五轮把需要的复核提前，在首四题三对时先对一对一错的焦点域补足两题，随后再做控制域探索，四对直接探索。冻结 seed 200–4199，包含新种子 3200–4199。门限不变，报告额外题量。

[五轮](diagnosis-v5.json) 波动、自评全对时召回下降 3.35–3.65pp。首四题一对一错的域已符合判弱条件，反复复核它无法发现两题全对的潜在弱域。六轮检验另一假设，沿用三轮探索上限，剩余题优先验证尚未确认薄弱且首两题全对的焦点域，复核最多两次。保留全部种子，新增 4200–5199，原门限不变。

[六轮](diagnosis-v6.json) verify 对最新波动自评全错组召回增加 22.55pp，但误报增加 5.3875pp。两题一对一错的焦点域一直未获复核，保留了大量初筛误报。七轮按剩余预算决策，能完成一对复核时用 paired；如果只剩一题，改用 verify 核验全对域。固定原种子和 5200–6199，原门限不变。

## 局部接入及负例

[七轮](diagnosis-v7.json) 36 组（同一组种子配对，不能当作 36 份独立验证）最差召回变化 −3pp、最大误报增幅 3.2pp、全错组最小召回增益 20.05pp。新种子 5200–6199 波动且选错两域时召回 0→21.9%，误报 4.4375%→6.8375%，题数 9.469→11.611；自评准确时召回 75.8%→73.05%。只在默认 12 题、两焦点各测两题且首四题至少三对时触发。缺题回退，未更改停止及判弱。未部署。合成题库每域供题充足，未模拟真实知识迁移，门限仅用于开发筛选。python -m tests.eval_diagnostic_policy --version 7，接入前后输出 SHA256 均为 09723ad38f3f1d6598dd385f621aa2b515197bcc8c2ad85aeb47c7459ce3e09f，版本 1–6 可同样复跑。测试用例含题量边界及控制题耗尽。

[折叠核查](replay-v3.json) gold 18 条丢失来源中 16 条仍有单页匹配全部词、2 条没有；历史 holdout 对应 20 和 1。两组均无规范化原文相同的替代页，词匹配不能说明结论等价。未修改历史标签及线上折叠。ruff 初查 B905 已补 strict=True。27 项聚焦测试通过。[79dbf87 CI](https://github.com/AKArrok/CISP-Pilot/actions/runs/49095850295) 成功。

## 阶段四 · 本机回执并发与重启

8f0be5e，限定单进程 Uvicorn、合成 SQLite、无 Redis、无模型。预设两个进程周期（初启、重启），每轮同一账号、同一请求 ID，首组 4 并发，随后 4 并发共 40 次重放；成功须所有回执一致、跨账号访问 404、库中只有一次作答。首组与后续分报 P50/P95 和吞吐，不把回执耗时当作模型 TTFT。

[运行结果](receipt-benchmark.json) 通过。python -B -m tests.demo_replay <全新临时目录>，初启、重启预热后各 40 次 P95 为 30.29、36.975 ms，88 次回执相同，数据库一次作答，跨账号两次 404。默认库复核哈希未变。此测试没有流式生成，尚缺 SSE 断连、超时、缓存及模型质量费用联测。

## 账本路径更正及旧包复查

前文查找位置不完整。主账本实际位于 data/evaluation/cisp-coverage-20261128/final-closeout-20261130，续接项在 docs/engineering-delivery/cisp-coverage-20261128/continuation.json。python -B scripts/audit_receipt_sources.py 逐项核对唯一响应 ID、输入输出 token 和估算费用。[脱敏结果](ledger-audit.json) 含 22 批原文件哈希、7 批按历史脚本 JSON 键排序及 LF 规范化后匹配，532 个唯一 ID 合计 0.2912400 USD。其余 14 条对应批 C v3–v6 共 0.0052920 USD，仅有汇总。旧清理记录包含移除临时工作树命令，现未发现原文件。历史未知请求另有 0.0483840 元预留，既有汇率尾差不回写。不从汇总补造逐笔记录。

12 月 5 日 final-reacceptance 下 retest-b-06-02 和 holdout-dispatch-10-v2 各自 manifest 中 7 项文件 SHA256 全部匹配；两个目标问题和对应历史 results 一致，各 6 段捕获。清单 SHA256 依次为 fbaac9dc6b94d077b47b4406c86f81fd9ee7aff13821df6ca455544fc645adf6、11ee017f458f62751361cafc582ca6a40b293e4cce5f6092f312acba70e6bdd8。pytest tests/test_course_excerpt_answer.py -k "empty_ranges or field_level or empty_range" 3 过、33 未选。新真实复测未执行，门禁维持失败，费用新增 0。

## 阶段五 · 演示

[8f0be5e CI](https://github.com/AKArrok/CISP-Pilot/actions/runs/49096673516) 通过。Windows 首次 Chrome 启动受沙箱限制，获准后使用临时浏览器与合成库跑通 12 题和随机练习。合成每域仅两题，会触发题量不足回退。[190 秒无声演示](CISP-Pilot.mp4) 使用真实页面截图和实验汇总，已检查 19 个画面及容器时长。[导读与复现](../../CISP-Pilot-工程导读.md)。尚无真实用户、个人贡献或生产容量证明。
