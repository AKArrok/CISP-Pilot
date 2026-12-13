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
