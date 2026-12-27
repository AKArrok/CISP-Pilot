# CISP Pilot 工程手册

[返回中文首页](README.md) · [English](README.en.md) · [新版中文讲解](https://akarrok.github.io/CISP-Pilot/showcase/pilot.mp4) · [离线展示](https://akarrok.github.io/CISP-Pilot/)

本手册保留原首页的配置、命令和实验记录。只想体验项目时，请先使用[合成练习与诊断](docs/CISP-Pilot-工程导读.md#在干净检出上跑一遍)。下文的 3 分 10 秒短片是早期无声演示，真实资料处理可能需要外部服务与额外授权。

**按需查阅**　[功能](#功能) · [快速开始](#快速开始) · [测试与评测](#测试与评测) · [Docker 部署](#docker-部署) · [存储层切换](#存储层切换) · [结构](#结构) · [画像边界](#题目归因与长期画像边界)

基于 LangGraph 的课程学习系统。用户可以对照原文提问、通过诊断发现薄弱知识域，再用练习和间隔复习检查掌握情况。

[3 分 10 秒演示](docs/engineering-delivery/resume-baseline-20261213/CISP-Pilot.mp4) · [问答回放](https://akarrok.github.io/CISP-Pilot/engineering-delivery/qa-splits-20261219/walkthrough.html) · [交互诊断实验](https://akarrok.github.io/CISP-Pilot/engineering-delivery/diagnostic-coverage-20261220/diagnostic.html) · [架构与复现](docs/CISP-Pilot-工程导读.md) · [实验记录](EVALUATION_LOOP.md)

**先试 [哪个词改变了检索排名？](https://akarrok.github.io/CISP-Pilot/engineering-delivery/retrieval-lab-20261220/lab.html)** 下载 HTML 后离线打开，关闭「员工」观察来源变化，再重置并关闭「培训」。页面按实际倒排权重重算 32 道公开题。问答回放和诊断实验也能离线打开。

|工程问题|实测结果与代价|
|---|---|
|[固定抽查顺序会遗漏哪些弱项](docs/engineering-delivery/diagnostic-coverage-20261220/README.md)|稳定作答且自评两域全错的 4,000 名模拟学生中，会话换序让十域双题覆盖率极差从 66.50 缩小到 5.98 个百分点。整体弱域召回仍只有约 36%，功能默认关闭。|
|[索引加速能否传到接口](docs/engineering-delivery/selection-contract-20261220/README.md#http-实测)|180 题两路检索逐字段一致。1,152 次固定回执回放中，缓存未命中请求总耗时 P95 中位数从 113.08 降到 96.58 ms，缓存命中时从 84.50 升到 90.29 ms。|
|[回答能否追溯到原文](docs/CISP-Pilot-工程导读.md#引用为什么还要查到行)|100 道历史题中，95 题召回标注来源，88 题实际选中。23 题撤下可能越界的解释后，同模型严格评审通过数从 87 降到 84。实时页面原来漏链的 19 条响应已修复，93 条可渲染响应全部通过本机浏览器链接回放。|
|[用户自评错误时能否找回弱项](docs/engineering-delivery/resume-baseline-20261213/diagnosis-v7.json)|模拟学生自评两域全错、波动作答、每人最多 12 题时，弱域召回从 0 提高至 21.9%，平均多问 2.14 题。自评准确时召回下降 2.75 个百分点。真实学习效果待验证。|
|[缓存提速是否改变答案](docs/engineering-delivery/qa-splits-20261219/loopback.json)|用已保存的模型响应做本机 HTTP 冷热回放，576 次请求中 534 次完成，42 次按协议拦截。三轮热读的成功请求首字 P95 都低于冷读，不含在线模型延迟。|

在仓库根运行 `python -B -m scripts.qa_scorecard`，仅用 Python 标准库重算公开结果。安装项目依赖后，运行 `python -B -m tests.demo_course_guard` 可用合成案例复现引用编号正确但解释跨行的风险。两项均无需密钥或私有课件。

## Java 排程与 MySQL 到期复习

[双 JVM 连接分配实验](https://github.com/AKArrok/CISP-Pilot/blob/f812173fd491ed4deed4d9bdd8686d2c632fb699/docs/engineering-delivery/mysql-replicas-20261226/README.md)。一个实例保留全部空闲连接时，另一个实例即使没有竞争事务也会保存失败。按峰值实例数划分共享账号预算，并用跨实例重放验证版本和回执。

[连接池分档压力与 MySQL 进程恢复](docs/engineering-delivery/mysql-recovery-20261224/README.md)。两轮共 120 批本机合成负载，交错占用 0、1、2 条目标连接，逐批核对查询、回执及连接回收。另在提交前终止临时 MySQL，验证恢复后的版本、旧回执和原请求重放。

[慢写入隔离与故障恢复](docs/engineering-delivery/goal-resilience-20261224/README.md)。通过 MySQL 锁等待和 HikariCP 连接计数验证两条写连接满载。限制目标请求并为普通读取保留容量后，另一用户的趋势、复习计划与预估在两轮隔离实验中均可用。测试同时校验超时、强制断连与原提交重放。

[下载后离线体验三个实验](docs/engineering-delivery/goal-contention-20261223/demo.html) · [并发写入与重启记录](docs/engineering-delivery/goal-contention-20261223/README.md)。用两个新 JVM 重放旧回执，交叉验证同号幂等与异号冲突。通过 MySQL 行锁复现单用户占满两条连接，再用 `FOR SHARE NOWAIT` 让忙碌请求及时返回 503，另一用户在锁释放前保存成功。

[查看历史与恢复旧目标](docs/engineering-delivery/goal-history-20261223/history-390.png) · [游标翻页实验与失败分析](docs/engineering-delivery/goal-history-20261223/README.md)。恢复会追加一个版本。翻页中途有新提交时，按最后一个版本号继续读取，避免记录重复。2 万条合成记录的深页对照中，主键访问行数从 19,906 降至 6。

每日题量可以按线程保存。Spring JDBC 用独立连接池向 MySQL 追加版本，主键限制同一版本的写入，线程内唯一提交号支持丢失回执后的重试。双页面冲突时提示并重新加载。[手机端冲突提示](docs/engineering-delivery/review-goals-20261223/browser/390.png) · [并发及回滚记录](docs/engineering-delivery/review-goals-20261223/README.md)

[七天计划交互演示](docs/engineering-delivery/review-outlook-20261223/demo.html) · [手机预览](docs/engineering-delivery/review-outlook-20261223/390.png) · [MySQL 执行计划](docs/engineering-delivery/review-pending-20261223/README.md)

每天做多少题才能在一周内清空？MySQL 按北京时间统计到期卡，Java 对每个日期计算从当天起必须完成的题量，返回最低固定日容量与限制日期。用户可切换题量、查看每天结转。2,000 组合成输入与逐个试算一致。

**[离线演示，比较首批五题与 30 天等待](https://akarrok.github.io/CISP-Pilot/engineering-delivery/review-horizon-20261223/lab.html)** · [演示预览](docs/engineering-delivery/review-horizon-20261223/preview.png) · [刷题页截图](docs/engineering-delivery/review-plan-20261223/mobile.png) · [实验与复现](docs/engineering-delivery/review-horizon-20261223/README.md) · [服务配置](learning-analytics/README.md#到期复习独立开关)

在刷题页选择「到期复习」，可选最早到期、兼顾多域或按域轮换。MySQL 8 用窗口函数挑选候选，Java 21 + Spring Boot 负责编排，FastAPI 校验会话并沿用现有 FSRS 作答事务。复习模式默认关闭。

在 8 万张合成卡、160 个线程上用独立 Python 参考核对三种 Java 排序。80% 卡片集中于一个域时，三种策略的首批平均覆盖分别为 2.13、2.70、5.00 个域。另一组 30 天模拟中，每天新增和完成各 5 题，集中积压时三种策略的等待 P95 均值分别为 12、12.53、15.28 天。实验衡量排程取舍，未评估学习效果。

## Java 与 MySQL 学习趋势

[打开离线演示](https://akarrok.github.io/CISP-Pilot/engineering-delivery/java-mysql-20261222/demo.html) · [手机截图](docs/engineering-delivery/java-mysql-20261222/mobile.png) · [Spring Boot 服务和复现步骤](learning-analytics/README.md) · [SQL 原始计划与代价](docs/engineering-delivery/java-mysql-20261222/README.md)

刷题页可切换近 7 / 30 天，查看每天的答题分布和各知识域的错误次数。FastAPI 管理会话和写入，Java 21 + Spring JDBC 负责只读统计。MySQL 8 联合索引在 6 万条合成作答上将 7 天查询的实际访问行数从 56,470 降至 506，P95 从 47.28 降至 0.98 ms。批插 1,000 条的中位耗时由 15.12 增至 17.76 ms。数据来自本机 SQL 测试，功能默认关闭。

[并发重放和事务回滚](docs/engineering-delivery/mysql-mixed-20261222/README.md)覆盖作答回执、练习记录、知识点状态和 FSRS 复习卡。合成测试中，96 个提交键各并发提交 4 次，每键只计一次。模拟回执插入失败后四表均回滚，原请求可以安全重发。并发查询趋势增加了答题尾延迟，报告保留三轮数据。

![合成账号的七天练习趋势](docs/engineering-delivery/java-mysql-20261222/desktop.png)

## 功能

- **问答**：基于 10 大知识域课件/知识点总结的混合检索（DashScope flash 向量 + BM25 → RRF → 特征重排；外部 text-rerank 可选，当前默认关闭；embedding API 不可用时自动降级 BM25 兜底召回，远端向量与精排分数带磁盘缓存避免重复计费），流式回答并标注课件出处；支持多轮追问（指代消解）
- **刷题**：当前本地构建产物含 1360 道结构化真题（700题PDF + CISP216 + 51CTO六套），随机练习 / 薄弱强化两种模式；真题不足时 AI 参照课件生成补充题
- **入门诊断**：用户先选择自认为薄弱的知识域并填写少量目标/时间信息，系统用跨域校准题和可恢复的自适应诊断验证自评，再输出带证据来源的画像；可一键把结果带入 Tutor 对话做误区追问（`/diagnostic/*`）
- **画像**：按 `thread_id` 隔离答题、提问、知识点 Beta 状态与 FSRS 复习卡；分别输出知识域和知识点的掌握度、置信度与证据不足标记，反哺“薄弱强化”出题
- **账号与线程**：Web API 默认要求登录；服务端生成线程并检查所有权，Cookie 会话支持过期与注销，写操作检查同源 Origin 和会话绑定的 CSRF。旧线程不会自动认领。
- **记忆**：短期上下文保存在 LangGraph `MemorySaver` + Redis/内存缓存；长期记忆把每轮对话 embedding 后写入 `data/memory_vectors.npz`，并通过元数据支持 `GET /api/history?thread_id=` / `GET /api/threads`
- **可观测性**：请求级指标采集（路由/检索/首 token/总耗时 + Token 用量）落 SQL，`GET /api/metrics` 聚合分位数
- **数据一致性自检**：`data/manifest.json` 版本清单；迁移或资产未就绪时，readiness 与写接口返回 503，服务不自动修改 schema
- **存储层**：SQLAlchemy 2.0 单一建模 + Alembic 迁移，`DATABASE_URL` 驱动，支持 MySQL(utf8mb4) 和 SQLite；显式数据库连接失败时停止写入，不切换目标库。题库/知识块/答题记录/指标入库，用户长期记忆使用独立向量文件
- **Redis 缓存层**：公共检索结果缓存、线程画像统计缓存（答题即失效）及账号固定窗口限流。回答可能包含私人长期记忆，因此不共享答案缓存；Redis 不可达时仅提供单进程内存降级。

## 快速开始

原始资料目录默认是项目内的 `data/raw/courses` 与 `data/raw/exams`，导入配置不会创建它们。解析你已有且有权使用的资料前，显式设置 `CISP_COURSE_DIR`、`CISP_EXAM_DIR` 为对应目录；没有原始资料时使用 `scripts/prepare_demo.py` 的合成演示，勿直接执行下方真实资料解析命令。已准备的知识库及数据库路径不受这次默认目录调整影响。

```bash
pip install -r requirements.txt

# 1. 解析原始资料（课件 → 知识块；真题 → 题库）
python data_ingest/parse_courses.py
python data_ingest/parse_questions.py --llm-classify
python scripts/build_taxonomy.py --import-db  # 生成并导入可审校的知识点候选/题目多标签
# 若 dense 后端可用，可显式加入 --with-dense；不可用时会记录 dense_unavailable 而不是伪造三路一致

# 2. 构建向量索引
python data_ingest/build_index.py

# 3. 在 DATABASE_URL / CISP_DB_PATH 指定的演示数据库上显式完成迁移
alembic upgrade head

# 4. 启动 Web 面板
python server.py        # → http://127.0.0.1:9528
```

浏览器先注册或登录，再选择或新建本人线程。`CISP_PUBLIC_ORIGIN` 默认是 `http://127.0.0.1:9528`；浏览器地址必须与它一致，不能混用 localhost、其他端口或任意 Host。受控 HTTPS 演示需显式设置该变量为实际同源地址，Cookie 自动使用 Secure；非 loopback HTTP 配置会被拒绝。普通 API 客户端也需要登录 Cookie、写请求 Origin 和 `X-CSRF-Token`。人工运行的 `tests/e2e_smoke.py`、`func_suite.py`、`stress_test.py` 必须显式设置 `CISP_TEST_BASE_URL`，这些脚本会真实创建测试账号/线程并写入目标服务，不能指向默认业务库。

身份隔离的实现与验收范围见 [身份与会话隔离契约](docs/24-身份与会话隔离契约.md)。公开 health/readiness 只返回必要状态，登录后的 `/api/readiness` 提供迁移和资产详情。当前本地实现不等于已验证公网部署或多 worker 的共享限流。

## 测试与评测

`tests/fixtures/questions_sample.json` 与 `kb_chunks_sample.json` 现为原创合成的解析产物结构样本（24 条题目、20 条知识块）；它们检查字段、来源和格式边界，不证明真实文档提取或 CISP 答案质量。来源与数据许可提案见 `tests/fixtures/parser_samples.provenance.json`；许可仍待发布确认，其他检索/画像开发 fixture 和独立人工评审保持各自边界。

画像结构测试单独使用 `profile_schema_contract.synthetic.json` 的虚构、不可计分样本。真实画像评测 CLI 仍默认读取原校准数据；缺少默认案例时直接失败，不自动改用工程样本。真实校准 schema 与评分断言在有 taxonomy/tags 的集成测试中验证，公开无资产 CI 不代表它们已通过。

排序器的 split 算法测试使用独立的 `ranker_split_contract.synthetic.json`，检查分区互斥、完整覆盖和领域分布，以及重叠/缺失/未知 ID 拒绝。真实 gold/split 检查保留在依赖课件切片的集成测试中；训练和评测 CLI 默认输入没有改为合成数据。

RAG 的 `locked_test` 角色还要求四份已知历史题集可读且含可比较题目；缺少私人历史资料时拒绝隔离证明，不从工程样本补齐。Locked manifest 会复核同一数据集的人类声明、冻结标签及历史重叠，并绑定实际检查的字节摘要；这不能验证声明者的真实身份或语义近似泄漏。开发模式保留未知输入 `null`，不代表历史隔离已完成。详见 [RAG 评测契约](docs/22-RAG评测harness契约.md)。

```bash
pytest tests/test_parsers.py tests/test_grader.py tests/test_memory.py -q  # 快速单测；CI 执行完整离线套件
python tests/run_isolated_suite.py                   # 完整回归：临时 SQLite + 构建产物防污染
npm install && npx playwright install chromium     # 首次准备浏览器测试
npm run test:e2e                                   # 临时数据库上的浏览器诊断与归因纠错
python tests/eval_profile_accuracy.py              # 用户画像准确度基准与质量门槛
python tests/eval_retrieval.py                 # 旧检索 smoke：top5/top1 知识域命中率
python tests/eval_retrieval_gold.py --no-rerank # 知识点级 gold 检索评测（需 embedding API）
python tests/eval_retrieval_gold.py --gold tests/fixtures/retrieval_holdout.json --no-rerank # 独立 holdout 检索评测
python tests/eval_retrieval_gold.py --rerank    # 知识点级 gold 检索评测 + reranker
python tests/tune_retrieval_gold.py             # 基于 gold 集对 DENSE_K/SPARSE_K/RRF_K 做小网格调参
python tests/train_learning_ranker.py           # 固定 train/dev split 上训练并评估轻量学习排序
python tests/compare_chunking.py               # 三方案切片 A/B/C 对比（legacy/fixed/structured）
python tests/eval_intents.py                   # 意图路由/拒答行为回归（需 LLM API）
```

检索准确性看 `docs/05-检索测试集评测.md`；`tests/eval_retrieval.py` 只适合做回归烟测，不能证明知识点召回。
完整隔离回归、数据库目标与缓存原子写证据见 `docs/14-可复现可靠性门禁.md`；中文归因审阅与纠错口径见 `docs/13-归因纠错与画像重放.md`。

## Docker 部署

当前 Dockerfile 固定 Python 3.11.15 基础镜像摘要，安装带哈希的 Linux 云端依赖锁；构建上下文仅允许明确列出的代码文件。镜像不安装本地 embedding/reranker 模型依赖。实际镜像构建、启动和默认链路一致性仍待验证，不能把依赖解析成功当成容器验收。

```bash
docker build --platform linux/amd64 -t cisp-qa .
docker run -p 9528:9528 --env-file .env \
  -v /absolute/path/to/prepared-licensed-data:/app/data cisp-qa
# 仅挂载显式准备、已迁移的许可数据；不要直接用未升级的默认业务库。
# 默认 dense 使用 DashScope，需配置对应密钥与匹配的真实向量；精排默认关闭。
```

无私有资料的合成演示准备、Windows 命令与验收边界见 [容器与合成演示交付](docs/28-容器与合成演示交付.md)。合成向量只用于资产协议检查，普通演示须显式关闭 dense；接真实模型前重建索引。


## 存储层切换

`.env` 填 `MYSQL_PASSWORD`（或 `DATABASE_URL=mysql+pymysql://user:pwd@host/cisp_qa?charset=utf8mb4`）即用 MySQL；
两者留空时使用 `CISP_DB_PATH` 指定的 SQLite。显式连接配置错误会报错，不回退本地库；MySQL 数据库需事先创建并授权。正式服务启动只检查迁移与资产，未就绪时探针及所有写接口返回 503，不自动建表或补列。初始化和迁移应显式执行：

```bash
python scripts/import_to_db.py            # JSON 解析产物 → 数据库（幂等，按 id upsert）
python scripts/import_to_db.py --reset    # 清空 questions/kb_chunks 后重导
python scripts/import_to_db.py --legacy   # 迁移旧 SQLite 的历史答题/对话数据
alembic upgrade head                      # 服务启动前必须完成正式 schema 迁移
```

## 配置（.env）

| 变量 | 说明 |
|------|------|
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | DeepSeek 问答与路由 |
| `EMBEDDING_BACKEND` | `dashscope`（默认，qwen3.7-text-embedding-flash）/ `local`（Qwen3-Embedding-0.6B）/ `ark`（doubao-embedding-vision，需 Coding Plan 订阅有效） |
| `DASHSCOPE_API_KEY` / `DASHSCOPE_EMBEDDING_BASE_URL` / `DASHSCOPE_EMBEDDING_MODEL` | 百炼 embedding（OpenAI 兼容接口，默认模型 `qwen3.7-text-embedding-flash`，1024 维） |
| `ENABLE_DENSE_RETRIEVAL` / `DENSE_K` / `SPARSE_K` / `RRF_K` | dense 显式开关与候选池参数；关闭时直接走 BM25，不计为运行时降级 |
| `ENABLE_LEARNED_RANKING` / `LEARNED_RANKER_PATH` / `LEARNED_RANKER_QUERY_TYPES` | 轻量学习排序实验开关；默认关闭，当前模型全开会误伤 acronym/definition，门控默认 `process` |
| `ENABLE_RERANKING` / `RERANK_TOP_K` | 可选精排（后端由 `RERANK_BACKEND` 选择）；DashScope 精排额度不可用，按用户选择默认关闭；向量、BM25、RRF 与特征排序继续使用 |
| `CHUNK_STRATEGY` | `structured`（默认：语义 Child 检索、完整 Parent 回答）/ `fixed`（定长+字符重叠）/ `legacy`（旧按页切片，仅用于 A/B/C 对比） |
| `CISP_COURSE_DIR` / `CISP_EXAM_DIR` | 原始资料路径 |
| `DATABASE_URL` | 显式数据库目标；支持 `mysql+pymysql://...` 和 `sqlite:///...`，设置后优先于 `CISP_DB_PATH` |
| `CISP_DB_PATH` | 未设置 `DATABASE_URL` 时的 SQLite 文件路径，默认 `data/cisp_qa.db` |
| `SHORT_MEMORY_TTL` / `LONG_MEMORY_TOP_K` | 短期上下文缓存 TTL、长期向量记忆召回条数 |
| `ATTRIBUTION_*` | 题目归因三路阈值与 `ATTRIBUTION_CLASSIFIER_VERSION`；只能用开发集适配 |
| `ENABLE_CALIBRATION` / `CALIBRATION_MIN_ATTEMPT_GAP` / `CALIBRATION_MAX_INSERTIONS` | probable 弱点可靠题校准的开关、最小间隔和线程上限；题源或预算耗尽且仍不一致时记为 inconclusive，不进入画像 |
| `ENABLE_EVIDENCE_SUBAGENT` | 默认 false；复杂问答的有预算证据子代理实验。首轮合成样本未观察到覆盖增益，见 `docs/18-证据子代理实验.md` |

## 结构

```
data_ingest/   解析与建库        retrieval/  本地向量库 + BM25 + RRF
agents/        LangGraph 问答    quiz/       抽题/生成/判分/画像
server.py      FastAPI+SSE       static/     双页签面板
docs/          选型/PRD/架构/诊断流程     tests/      自检与评测
```

## 题目归因与长期画像边界

题目归因状态和用户掌握度是两个不同概念：`confirmed/probable/unverified` 表示“题目→知识点”的证据可信度；Beta 掌握度、Elo 和 FSRS 只表示用户在已确认知识点上的学习证据。三路归因结果（dense、字符 TF-IDF、题干/正确选项/解析精确证据）保存到 `question_attributions`，完整路由候选保存到审计事件；`GET /api/stats?thread_id=...` 和 `GET /api/attributions` 会返回状态、证据数、最近证据和原因。

`probable` 错题只创建线程隔离的 pending calibration 假设，不修改长期 Beta/Elo/FSRS。校准题必须是另一个已确认归因的 active 题；至少两道独立题的结果一致后，假设才解决并把暂存证据纳入画像。没有可靠题、证据矛盾且题源耗尽，或展示预算耗尽时记为 `inconclusive`，不进入画像。普通作答入口将原始 attempt、对应知识状态、校准证据及 FSRS 卡一起提交，任一步失败则整笔回滚。同题重新练习可以保留新的原始记录，但不能被当作另一道独立校准题。

`POST /quiz/answer` 必须携带本人 `thread_id` 和 `submission_id`（1–64 个 ASCII 字母、数字、下划线或连字符）。一次练习生成一个 ID，传输重试复用完整 payload；同 ID、同规范化选项返回持久化结果，同 ID 不同题目/选项返回 409，新一次练习生成新 ID。前端自动生成 UUID，失败后点击原选项重试；已提交结果的重放不依赖题库、缓存或检索。

`POST /diagnostic/start` 同样需要 `start_id`（1–64 位安全 ASCII ID），相同 ID 和规范化启动参数重放原会话，参数冲突返回 409。诊断作答以 `(session_id, question_id)` 绑定选择、信心和理由，重试复用完整 payload；修改参数返回 409。前端启动与作答失败后保留原请求，出题失败可在同一会话点击重试。新完成的诊断报告持久化冻结，旧报告不回填。本人诊断列表恢复、SQL 续聊与 MySQL 不同业务入口的统一锁仍待完善，验证范围见 `docs/25-状态恢复与故障边界契约.md`。

评测报告使用 `scripts/evaluate_attribution.py`。`rejection_rate`、`accepted_coverage` 的分母是全部待归因题；旧字段 `observed_misattribution_rate` 保持知识点优先口径以兼容历史报告。新报告同时给出 `observed_domain_misattribution_rate`、`candidate_domain_accuracy`、`joint_observed_misattribution_rate` 和 confirmed/probable 联合精度；空标签不计为已知金标，候选领域缺失按错处理。`calibration_resolution_rate` 是规定机会内解决假设的比例，不是答对率。以上都是可追溯开发/运行指标，不替代独立 holdout。外部 holdout 没有两名独立人工盲审者时保持 `blocked`，不参与普通 CI 或运行时功能。
