# 当前目标与续跑路线图

## 2026-12-27 · 目标故障时保留趋势读取与合并 JVM 就绪检查

- [报告](docs/engineering-delivery/mysql-trend-fallback-20261227/README.md) · [续接](docs/engineering-delivery/mysql-trend-fallback-20261227/continuation.json)。已复核 bf6a328 的 CI。显式开启只读降级后，本机双端写失权下三次趋势均从 503 恢复为 200，目标写入仍阻断。三个路由进程同时恢复时趋势 SELECT 从 4 次降至 1 次，严格模式回归通过。下一步可查临时 MySQL 重新授权后列权限仍被拒绝的原因。无部署或模型调用，发布门槛仍未通过。

## 2026-12-27 · 接流后的单节点与共享 MySQL 故障

- [报告](docs/engineering-delivery/mysql-runtime-20261227/README.md) · [续接](docs/engineering-delivery/mysql-runtime-20261227/continuation.json)。已核实 84ff0b9 的 CI。本机两 JVM 隔离复验通过。单端失权时第三次显式保存由 503 恢复为 200，两端同时失权时 8 次请求仅转发 2 次业务保存。普通池忙不切换。停库恢复后验证双端就绪、原回执及版本唯一，保留首次备用未就绪的失败。下一项可验证写权限同时丢失时趋势只读服务及多 worker 探测预算。默认关闭备用，未部署，发布门槛仍未通过。

## 2026-12-27 · Java 接流权限与代理故障切换

- [报告](docs/engineering-delivery/mysql-proxy-20261227/README.md) · [续接](docs/engineering-delivery/mysql-proxy-20261227/continuation.json)。已复核 aaafa35 的 CI。主代理停机时趋势由 503 恢复至 200。撤销目标表单列 INSERT 权限复现就绪误报，Java 复用写入 SQL 做 EXPLAIN 后拒绝接流。已提交但回执丢失的保存不自动补写，原号重放取得同一版本。三实例混合构建回归通过。仅隔离环境，默认不开启备用入口。下一步可验证接流之后发生权限变化时如何区分单节点故障与共享库故障，避免全体切换加重过载。

## 2026-12-26 · Java 滚动升级和接流检查

- **第三实例加入和旧实例排空**。[报告](docs/engineering-delivery/mysql-rollout-20261226/README.md) · [续接](docs/engineering-delivery/mysql-rollout-20261226/continuation.json)。已核对上次 CI。两个账号各限 3 条，连接从各 2 条升至 3 条并恢复。新实例目标池不可用时拒绝接流，原事务排空后退出，在同一登录会话验证切换。下一项可评估代理自身中断时的回退。

## 2026-12-26 · 多 JVM 共享 MySQL 连接限额

- **连接分配与交替施压**。[报告](docs/engineering-delivery/mysql-replicas-20261226/README.md) · [续接](docs/engineering-delivery/mysql-replicas-20261226/continuation.json)。在临时账号上限 2 的条件下复现空闲连接占满配额，按峰值实例数静态分配后，另一 JVM 保存从 503 恢复为 200。下一步可验证滚动升级期间的第三副本和读账号饱和。独立的离线课件重建和待批准的模型实验仍按原记录跟进。

## 2026-12-26 · 离线三项核心加固（Responses `json_schema` / PDF 阅读顺序 / 题库清洗）

- **零费用离线工程加固**。[报告](docs/engineering-delivery/offline-hardening-20261226/README.md) · [题库脱敏汇总](docs/engineering-delivery/offline-hardening-20261226/bank-cleanse-summary-20261226.json) · [续接](docs/engineering-delivery/offline-hardening-20261226/continuation.json)。在 0 次付费外调与默认库只读前提下完成三项推进：① 核实 DeepSeek `POST /responses` 支持 `text.format=json_schema`，在 `agents/numbered_selection.py` 与 `llms.py` 实现动态严格 Schema（`additionalProperties: false`）与 `invoke_responses_structured`（27 passed，待批 3 次 ≤¥0.05 冻结实测）；② 修复 `data_ingest/tables.py` 与 `parse_courses.py` 的 PDF 页眉/页脚/双栏留白槽阅读顺序，全库 658 页零丢字、倒序页 **40 → 0**、`安全工程与运营_V4.2` p23 `PA01@L12 < PA11@L32`（16 passed）；③ 新增 `scripts/audit_question_bank_quality.py` 摸底 1,360 题全库（182 组/254 题完全重复、44 组同题答案矛盾、164 对近重复、1 缺图、27 结构缺陷），在隔离副本应用 4 处已证实勘误后净缩至 1,105 题且完全重复清零（3 passed）。`release_gate` 仍维持 `false`。

## 2026-12-26 · 独立审阅加固、测试纳管与交付刷新

- **审阅修复、32 项未跟踪测试纳管、实测复验、分支收口与全量三层替代盲审**。[报告](docs/engineering-delivery/review-hardening-20261226/README.md) · [实测汇总](docs/engineering-delivery/review-hardening-20261226/live-validation-20261226.json) · [替代盲审汇总](docs/engineering-delivery/review-hardening-20261226/surrogate-blind-audit-20261226.json) · [续接](docs/engineering-delivery/review-hardening-20261226/continuation.json)。`db3b01b`（CI [51923505364](https://github.com/AKArrok/CISP-Pilot/actions/runs/51923505364)）完成审阅代码 Bug 修复、32 项未跟踪测试纳管与离线交付刷新；`d6aca11` 合入 `main`（CI [51925911296](https://github.com/AKArrok/CISP-Pilot/actions/runs/51925911296)）记录冻结验证批结果：DeepSeek Flash 33/40 次（33 笔唯一回执、0 思考、0 重试，估算 ¥0.10697253，新 ¥5 预算余约 ¥3.59），15 题配对 14/15（第 35 题仍因多余 `"2":null` 被拒，证伪纯提示词假设，后续须走 API 级严格 `json_schema`），`CISP-06-02` 与 `NEXT-SEALED-02` 2/2 协议合规。针对单人开发者无法开展双人人工盲审，新增零费用三层替代盲审（[脚本](scripts/surrogate_blind_audit.py)，`evaluation_tier="surrogate_blind_audit"`、`independent_human_verified` 如实保持 0，不冒充人工金标）：96 道盲审选择题（先 SHA256 锁定再校准）一致率 **85/95（89.47%）**，定位出 2 组重复题、1 道缺图无法作答与 **4 处真实题库错标/矛盾标准答案**；100 题历史问答窗口校准一致率 **95/100（95.00%，已渲染 88/93 = 94.62%、拒答 7/7 = 100%）**，93/93 出处可核验、4/4 已知已渲染缺陷全检出，并将 7 条拒答拆解为 5 条协议误拒 + 2 条真缺证。默认库 SHA256 不变，`release_gate` 维持失败。

## 2026-12-24 · 慢写入隔离与恢复

- **连接池压力和数据库进程恢复**。[报告](docs/engineering-delivery/mysql-recovery-20261224/README.md) · [续接](docs/engineering-delivery/mysql-recovery-20261224/continuation.json)。120 批合成负载中，360 次读取与 120 次写入均返回预期结果。满载时 40 次预估省略已保存目标。临时 MySQL 在提交前退出的两次复测均保留已提交版本、回滚未提交版本，原应用无需重启。主应用就绪可能早于 Java 实际可读。下一项可单独验证多进程共用数据库时的总连接限额和长时间负载下的公平性。

- **目标池饱和**。[报告](docs/engineering-delivery/goal-resilience-20261224/README.md) · [续接](docs/engineering-delivery/goal-resilience-20261224/continuation.json)。公开入口保留读取名额，Java 对目标事务限流，MySQL 目标连接限制锁等待。两轮测试中趋势、计划、预估从三个 503 恢复为三个 200。超时和强制断连后没有残留版本，原提交可安全重放。下一步在独立临时库模拟进程崩溃，核对已提交与未提交数据、不可用响应、连接重建及应用无需重启。

## 2026-12-23 · Java 与 MySQL

- **目标保存的行锁隔离**。[报告](docs/engineering-delivery/goal-contention-20261223/README.md) · [续接](docs/engineering-delivery/goal-contention-20261223/continuation.json)。独占单个线程时，另一个用户保存从 503 变为 200。12 路并发与逐个回放只提交预期的八个版本。两个新 JVM 在重启后重放一致。[交互演示](docs/engineering-delivery/goal-contention-20261223/demo.html)。下一步验证目标插入变慢时趋势读取是否可用，核对回执、超时、降级和恢复。

- **目标历史与恢复**。[报告](docs/engineering-delivery/goal-history-20261223/README.md) · [续接](docs/engineering-delivery/goal-history-20261223/continuation.json)。Java 通过复合主键按版本翻页，旧容量恢复为新版本。两万条合成历史最深页读取 19,906 → 6 行，保留初版首页变慢的执行计划。下一步验证多客户端竞争和连接池繁忙时的行为，要求同号重放一致、异号同版单一赢家、故障恢复无额外版本。

- **Java 每日目标保存与冲突恢复**。[报告](docs/engineering-delivery/review-goals-20261223/README.md) · [续接](docs/engineering-delivery/review-goals-20261223/continuation.json)。每日容量单独开关，Spring 独立连接池只向 MySQL 新表追加版本。12 组同号重放，12 组版本竞争，模拟插入失败、目标表不可用及浏览器丢回执均通过。下一步做历史版本查询与恢复，检查游标翻页稳定性、跨线程隔离和执行计划。

- **七天复习量预估**。[报告](docs/engineering-delivery/review-outlook-20261223/README.md) · [续接](docs/engineering-delivery/review-outlook-20261223/continuation.json)。[演示](docs/engineering-delivery/review-outlook-20261223/demo.html)。Java 模拟结余并求可清空的最小日容量，2,000 组试算一致。下一步给每日题量增加可选持久化，验收含并发版本冲突、重试、越权、写入权限隔离与中断恢复，默认不开启。

- **按线程展开待校准题号**。[报告](docs/engineering-delivery/review-pending-20261223/README.md) · [续接](docs/engineering-delivery/review-pending-20261223/continuation.json)。JSON_TABLE 去重后排除校准题。两轮 160 对本地 MySQL 直查中 159 对更快，100 条有效待办的第二轮 P50 从 111.93 ms 降至 3.05 ms。下一步做七天复习量预估，验收覆盖时间边界、空队列、归属隔离、每日结余守恒、手机交互和异常恢复。

- **排程和作答共享归因条件**。[报告](docs/engineering-delivery/review-eligibility-20261223/README.md) · [续接](docs/engineering-delivery/review-eligibility-20261223/continuation.json)。提前排除未确认与待校准题，线程写锁下复查，旧页面四次提交均返回 409，不再产生额外回执。第 101 个校准任务已覆盖。下一步测量待校准证据量上升时查询开销，保留三种策略和旧标签回归。

- **复习快照并发提交**。[失败与复测](docs/engineering-delivery/review-stale-20261223/README.md) · [续接](docs/engineering-delivery/review-stale-20261223/continuation.json)。同一张到期卡、两个不同提交号，原版写入两次。加入线程锁内快照检查后，一次成功、一次 409，同号重试仍可返回回执。普通练习保持原语义。下一步核实归因变化使 FSRS 未推进时的处理。

- **每天五题的 30 天排程**。[三策略交互演示](docs/engineering-delivery/review-horizon-20261223/lab.html) · [报告和复现](docs/engineering-delivery/review-horizon-20261223/README.md) · [续接](docs/engineering-delivery/review-horizon-20261223/continuation.json)。上一版 [cc2805c 验证通过](https://github.com/AKArrok/CISP-Pilot/actions/runs/51261966733)。新增「兼顾多域」，保留最早四题，第五题可在 24 小时时间差内补域。三策略 480 次 MySQL 请求与独立参考相符，960 条固定输入轨迹复现。80% 集中且每天新增 5 题时，轮换平均每天只比最早到期多覆盖 0.383 个域，等待 P95 均值多 3.275 天。兼顾多域的等待 P95 均值多 0.525 天。默认策略未变。下一步验证多设备同时拿到同批题时的重复作答边界，不能把本次单队列模拟当作学习效果。

- **Java 到期复习与首批五题对照**。[交互演示](docs/engineering-delivery/review-plan-20261223/lab.html) · [报告](docs/engineering-delivery/review-plan-20261223/README.md) · [续接](docs/engineering-delivery/review-plan-20261223/continuation.json)。按域轮换、最早到期均可在刷题页选择，默认关闭。MySQL 窗口查询和 Java 排序已在 160 个合成线程上与独立参考逐题对照。集中积压时首批平均覆盖 2.125 → 5 域，同时平均逾期时长差 23.685 小时。稀疏场景覆盖索引扫描 25 行，半数到期时优化器选主键。下一步可在固定每日题量下测多轮积压和域覆盖，不能将首批覆盖直接当成学习效果。

- **拆分行锁和工作线程等待**。[四轮测量](docs/engineering-delivery/mysql-waits-20261223/README.md) · [续接](docs/engineering-delivery/mysql-waits-20261223/continuation.json)。跨四账号的混合读写没有观察到行锁等待，同键重放则存在等待。MySQL 写入就绪检查使用单连接查询指定版本表，不再枚举整库。40 对的作答 P95 从 56.51 降至 51.47 ms，重采样区间包含零，保留不确定性。迁移版本缺失与过期均阻止写入。

## 2026-12-22 · Java 趋势接口连接复用

[四轮实验与限制](docs/engineering-delivery/trend-transport-20261222/README.md) · [续接](docs/engineering-delivery/trend-transport-20261222/continuation.json)。同进程 48 对合成并发批次，查询 P95 102.77 → 58.27 ms，答题 P95 84.57 → 81.40 ms，但答题 P50 59.83 → 64.62 ms。跨进程首轮未观察到改善。已验证连接生命周期与 Cookie 隔离，下一步再区分锁等待与线程池排队。

## 2026-12-22 · Java 数据库就绪检查

[复测与失败记录](docs/engineering-delivery/mysql-mixed-20261222/README.md#跨平台复测失败与修订) · [续接](docs/engineering-delivery/mysql-mixed-20261222/continuation.json)。Linux 首次鉴权后查询出现 500，原始异常类型未知。现启动时检查时间列和只读查询，保留一个空闲连接。旧 FLOAT 拒绝启动、正确结构及跨账号 404 在隔离 MySQL 8.0.44 通过。

## 2026-12-22 · MySQL 四表回滚与 Java 并发读取

[报告与三轮记录](docs/engineering-delivery/mysql-mixed-20261222/README.md) · [续接](docs/engineering-delivery/mysql-mixed-20261222/continuation.json) · [前端离线演示](docs/engineering-delivery/java-mysql-20261222/demo.html)。第三轮 96 个提交键各并发 4 次，无重复落账。模拟回执写入异常，四张表一起回滚，同键重发后只计一次。故障检查第二轮误期望 500，按原中间件 503 约定更正并验证了 MySQL 错误计数。正常并发读取时答题 P95 三轮均上升，下一步定位额外等待时间。

## 2026-12-22 · Java / MySQL 学习趋势

[离线演示](docs/engineering-delivery/java-mysql-20261222/demo.html) · [执行与验收](docs/engineering-delivery/java-mysql-20261222/README.md) · [续接](docs/engineering-delivery/java-mysql-20261222/continuation.json) · [模块说明](learning-analytics/README.md)。Java 21 统计、MySQL 8 覆盖索引、刷题页 7 / 30 天趋势已完成本机合成测试。逐日与域汇总一致，验证回执重放、越权、空线程、服务故障及手机端。6 万行基准的 7 天 SQL P95 为 47.28 → 0.98 ms，批插耗时上升。默认关闭，未迁移业务库。下一项为验证高并发读写下的答题尾延迟和故障隔离，不能从单连接 SQL 推断。

## 2026-12-20 · 公开检索解释实验

[单文件演示](docs/engineering-delivery/retrieval-lab-20261220/lab.html) · [验收与复算](docs/engineering-delivery/retrieval-lab-20261220/README.md) · [续接](docs/engineering-delivery/retrieval-lab-20261220/continuation.json)。冻结 NIST 32 道开发题，双语检索 31 题首位、32 题前二命中目标来源。205 次逐词屏蔽中有 7 次目标跌出前二，涉及 5 题。只解释来源排名，未做答案验收。

## 2026-12-20 · 诊断覆盖与等精度题量

[交互演示](docs/engineering-delivery/diagnostic-coverage-20261220/diagnostic.html) · [实验记录](docs/engineering-delivery/diagnostic-coverage-20261220/README.md) · [续接](docs/engineering-delivery/diagnostic-coverage-20261220/continuation.json)。首轮 8 个策略比较未通过换序门槛。另取 4,000 名模拟学生做配对复核，稳定作答、自评全错时，十域双题覆盖率极差 66.50→5.98 个百分点，平均题量不变。总召回仍不足 36%。仅可选开启。实际用户效果、人工金标及历史缺失回执仍未解决。

## 2026-12-20 · 选段协议配对复测

[倒排索引与 HTTP 配对](docs/engineering-delivery/selection-contract-20261220/README.md#http-实测) · 180 问逐字段一致。紧凑索引分配从 5.26 到 3.50 MB，构建增加约 107 ms。1152 次本机固定回执回放，缓存未命中总 P95 中位下降 14.6%，命中上升 6.9%。[匿名计时重算](scripts/postings_scorecard.py)。

[同窗检索对照](docs/engineering-delivery/selection-contract-20261220/ranking.json) · 稀疏课程应用路径，首轮提前重排丢 2 题，未采用。改为窗口内前移后，80、100、10 题组前六来源全部保留，前两组 MRR@10 分别从 0.7932 到 0.8595、0.7919 到 0.8254。仅可选开启，未测生成质量。

[记录](docs/engineering-delivery/selection-contract-20261220/README.md) · [续接](docs/engineering-delivery/selection-contract-20261220/continuation.json) · [逐题结果](docs/engineering-delivery/selection-contract-20261220/paired.json)。7 道原失败中 3 道恢复严格通过，3 道缺证，1 道仍拒绝。8 道对照均保持严格通过。未达到 15/15 可展示，未接入。原 100 题成绩不改。100 题授权已用 299/300 次，¥5 预算余约 ¥3.70，后续离线。

## 2026-12-19 · 历史题隔离与证据盲审

**展示** · [单文件交互回放](docs/engineering-delivery/qa-splits-20261219/walkthrough.html) · [面试演示顺序](docs/CISP-Pilot-工程导读.md#两分钟演示顺序) · [当前记录](docs/engineering-delivery/qa-splits-20261219/README.md) · [续接](docs/engineering-delivery/qa-splits-20261219/continuation.json)。100 题历史回放、合成校准和 96 道待审选择题分开报告。发布门禁仍未通过。

**缓存与接口** · 3 万背景键下内存缓存热读 P95 中位数 1.103→0.0738 ms，结果指纹相同。固定回执的本机 HTTP 三轮 576 次，534 次完成、42 次协议拒绝。[实测表](docs/engineering-delivery/qa-splits-20261219/README.md) · [公开重算](scripts/qa_scorecard.py)。未测试在线模型首字与跨机吞吐。

**页面引用** · 旧页面展示前四个检索来源，93 条响应中 19 条漏链。实时页面按出处编号和位置核对后，本机 Chrome 模拟接口回放 93/93 链接匹配。协议拒绝和解释撤下均有单独提示。[复测详情](docs/engineering-delivery/qa-splits-20261219/README.md)。

[100 题选段](docs/engineering-delivery/qa-splits-20261219/windows.json) · [配对评审](docs/engineering-delivery/qa-splits-20261219/verdicts.json) · [稳定性](docs/engineering-delivery/qa-splits-20261219/stability.json)。历史题选段 93/100 可渲染，88/100 实际选中标注来源。撤下 23 个越界风险解释后严格 AI 通过数 87→84，未证明质量提升。补行候选引入无关主体，未接入应用。270 次费用估算 ¥0.93886，授权余约 ¥3.79。下接引用展示一致性。

[记录](docs/engineering-delivery/qa-splits-20261219/README.md) · [续接](docs/engineering-delivery/qa-splits-20261219/continuation.json) · [分组](docs/engineering-delivery/qa-splits-20261219/inventory.json)。用户已解除平台 30% 暂停线，付费预算继续按 ¥5 总额核算。518 条历史记录归一后有 244 个问法；20 组跨训练和已曝光实验，隔离处理。新建 96 道选择题的本机双人审核队列，独立人工验收仍为 0。分母按题型分开，下一步验证历史题回答质量。

## 2026-12-15 · 引用完整性和复习对照

**第五阶段** · [工程导读](docs/CISP-Pilot-工程导读.md#引用为什么还要查到行) 新增引用核对案例。运行 `python -B -m tests.demo_course_guard` 复现越界说明和保留原文的处理过程，无需模型。个人贡献与独立人工评测待确认。

**后续** · [应用回放](docs/engineering-delivery/flash-retention-20261215/guard.json) 保留 7 个原答案，3 个撤下越界说明，保留带出处的原文。10 个最终答案均通过同模型双审。原始 7/10 不变。[评审校准](docs/engineering-delivery/flash-retention-20261215/judge.json) 基线 23/24，候选完成 23 项，余 1 项 HTTP 522 未重试，未达验收。[账本](docs/engineering-delivery/flash-retention-20261215/audit-tail.json) 688/702 逐笔可核，新增预算估算及预留 ¥0.26789。未通过独立验收。

[本轮记录](docs/engineering-delivery/flash-retention-20261215/README.md) · [续接](docs/engineering-delivery/flash-retention-20261215/continuation.json) · [逐批审计](docs/engineering-delivery/flash-retention-20261215/audit-remaining.json)。保留 30% 暂停线。第一阶段两道旧题协议重放通过，账本仍缺历史 14 条原件。第二阶段修复标题排序挤掉精确术语，曝光包目标命中 9→10/10，真实选段引用目标 10/10，解释窗口合规 7/10，尚未通过。第三阶段完成四组等题量保持率模拟，FSRS 修复未证实一致收益。下接逐项解释约束。

## 2026-12-14 · 跨版本页面证据保留

**复习修复** · FSRS 到期卡不再被普通练习的答对过滤排除。[候选资格对照](docs/engineering-delivery/evidence-recovery-20261214/due-coverage.json)及 32 项相关回归通过。尚需等题量的遗忘模型对照及真实用户验证。未经新批次批准不外发。

**跟进** · [7ab1b7d CI](https://github.com/AKArrok/CISP-Pilot/actions/runs/49275033539) 通过。诊断报告已增加同域未答新题复核，真实本机 HTTP 验证断流与超时后可重新提问，[验证记录](docs/engineering-delivery/evidence-recovery-20261214/README.md)。复核题不更新原诊断快照，尚未验证学习保持率。

[当前记录](docs/engineering-delivery/evidence-recovery-20261214/README.md) · [续接](docs/engineering-delivery/evidence-recovery-20261214/continuation.json) · [逐题对照汇总](docs/engineering-delivery/evidence-recovery-20261214/paired.json)。同输入复测 176 题，三处术语缺失消除，历史 100 题全标注覆盖 76→82，严格召回 87%→90%，P95 增加约 2 ms。保留两例首相关后移。仅离线检索验证，真实门禁仍失败。下接教学决策和 SSE 断流验证。沿用 30% 暂停线。

## 2026-12-13 起 · 可信问答与自适应学习

当前执行第一阶段。[工作记录与证据](docs/engineering-delivery/resume-baseline-20261213/README.md) · [续接状态](docs/engineering-delivery/resume-baseline-20261213/continuation.json)。下方旧状态仅供追溯。本轮用户指定五小时额度剩余 **30%** 时保存并暂停，优先于 AGENTS.md 的旧阈值。阶段边界与付费前核查，重置后不自动恢复。阻塞项单列，继续独立任务。未批准的私有外发与新付费批次不执行。

|阶段|目标|验收标准（须链接版本、命令、输入与结果）|
|---|---|---|
|1 进行中|建立可复现基线|清点未跟踪源码及资产；干净检出按锁安装、离线回归、公开演示启动、明确跳过及间歇失败；核实提交对应 CI、费用明细及默认库前后哈希；06-02/NEXT-02 原输入同门限复测通过方可关闭。|
|2 部分完成|证明检索与回答策略的收益|盘点去重后冻结开发、回归、独立测试与人工审核分组，目标约 300 题，缺口明列。相同输入比较 BM25、向量、融合、重排、改写，报告 Recall@5、MRR@10、nDCG@10、P95；逐项比较证据约束、补检、结论验证，报告正确性、引用支持、误拒答、风险与覆盖率、费用，保留退化与分母。|
|3 部分完成|验证学习状态驱动的教学决策|可回放诊断、讲解、练习、复习、验证和推进的依据与停止条件。固定种子、题量和独立模拟学生机制，对比随机、错题、最低正确率、Beta、不确定性和完整策略，报告弱点识别、等精度题数、Brier、校准、保持率与分层差异。真实用户结果单列。|
|4 部分完成|验证性能、成本与可靠性|隔离库同负载对比冷暖缓存，给出 TTFT、P50/P95、吞吐、成功率、每有效回答费用和同期质量；验证超时降级、SSE 断开、重复并发提交、重启恢复及隔离，差异有归因。|
|5 部分完成|交付可展示项目|从干净检出复跑公开演示；README、架构与状态图、学习更新图、实验报告、3–5 分钟演示视频、源码导读与面试材料齐全；简历每个数字可追到版本、数据和对照，个人贡献待本人确认。|

### 12 月 13 日进展

1f4f4a7 归档回归 944 过、21 项预期跳过；[79dbf87 CI](https://github.com/AKArrok/CISP-Pilot/actions/runs/49095850295) 成功。第一阶段仍缺逐笔账本和两个开放案例。独立推进了[来源损失分解](docs/engineering-delivery/resume-baseline-20261213/replay-v3.json)及[七轮模拟诊断](docs/engineering-delivery/resume-baseline-20261213/README.md)。12 题双焦点候选仅达模拟开发标准，需关注自评准确时的退化和额外题量。下一项为隔离运行与公开演示。

**后续核实** · 已找到主账本，原件核对 29/33 批、532/546 份，缺批 C 四批。已找到 12 月 5 日两题原包，未复用旧授权。[8f0be5e CI](https://github.com/AKArrok/CISP-Pilot/actions/runs/49096673516) 通过。第三至五阶段均有部分成果，见[工程导读](docs/CISP-Pilot-工程导读.md)。下一步核对剩余回执是否有备份，按原题新建冻结包；并推进证据缺失三例的事实裁决、诊断后教学与保持率对照、SSE 故障及质量成本联测。

### 历史路线图

## 总目标与本轮入口

- **12月6日优化轮完成（额度收紧下离线落地）**。四路离线：P 候选侧禁令措辞字段级 JSON 形态精确化（含三次真实违例的合成 fixture，冻结标准未放宽，待小验证批）；Q 六核心模块直接测试补齐（submissions/calibration/usage/traces/diagnostics/parse_courses，58 个新测试项，全量 892→950，已知间歇性 flaky 一个：test_next_question_respects_attempt_gap_after_presentation 本机 8 轮 1 败、CI 形态未复现，留观察）；R 账本 CNY 单一常量统一（scripts/ledger_cny.py，历史 33 批不回写）；S P0 记录补齐（4 目录，validator 全过，S 经 D 验收 PASS）。DeepSeek 外部调用 0，验证批待用户确认。见[生成修复](docs/engineering-delivery/gen-fix-20261206/README.md)、[补测](docs/engineering-delivery/test-backfill-20261206/README.md)、[汇率统一](docs/engineering-delivery/ledger-cny-unify-20261206/README.md)、[治理台账](docs/engineering-delivery/doc-governance-r1-20261206/README.md)。

- **12月6日项目收官完成**。批C终局复测：NEXT-01/07缺口未复发passed；06-02第3次复发但轨迹事件首次持久化（O修复生产验证）；NEXT-02空串变体两次正确拒绝。14次/0.0353元（上限20/0.30），账本33批546回执、已记账2.0252652元、余7.97元。O运行时修复（轨迹接线+禁令双源消除，根因=M禁令从未进真实prompt，五个12-05包全量验证坐实）与K测试结构盘点（合并后刷新174文件/892测试项、31零覆盖模块）均验收PASS（VERDICT共19项全PASS）；批C记录脚本rows0取行bug由D发现、双向核实后修复，错标库归档审计。release_gate终态failed如实：06-02/NEXT-02维持open（候选侧生成级约束留下一循环），完整已知边界清单与总账见[项目收官记录](docs/engineering-delivery/project-closeout-20261206/README.md)。

- **12月5日两批真实派发完成，账本已记账，验收全过**。批A组③十题：7题通过、NEXT-01/07 双审全pass却被新机械核对否决（12-01审阅盲区修复的生产级验证）、NEXT-02按known_gaps如实OPEN；批B M-B1缺口未复发（选窗1-10完整）判定passed，06-02空ranges复发被专用协议错误正确拒绝（执行器不持久化轨迹事件属已知接线边界）。45次/0.0192807美元=0.1286元（上限53次/0.50元，unknown_calls=0），已记账1.9899850元，10元口径余8.0100150元；监督代理逐条重算回执费用并亲跑机械否决复现，五项补录全过。release_gate仍failed：06-02/NEXT-02开放（候选侧仍产空ranges带说明）、01边缘待裁决、执行器轨迹接线待另行授权；组③封存集已曝光不可重用。见[派发记录](docs/engineering-delivery/dispatch-20261205/README.md)与[汇总裁决](docs/engineering-delivery/parallel-sprint-20261130/VERDICT.md)。

- **12月5日两项收尾交付完成：组③执行包就绪与开放案例修复落地**。十领域封存题 HOLDOUT-EGRESS-PACKET 生成（10/10 frozen-ready，57段允许外发池仅锚哈希、隐私扫描零命中；NEXT-SEALED-02 目标页 BM25 第8不入 k=6 冻结窗，按不挑题不改参数显式声明 known_gaps）；06-02 输出协议修复（空 ranges+explanation 拆专用协议错误+轨迹事件，fail-closed 不变）与 M-B1 窗口一致性机械核对（越窗检出+双审整合否决，12-01 真实回执离线复验通过）均经监督代理独立复现。组③派发批上限建议 40 次/0.30 元待批；修复效果待重新冻结派发由真实批验证。47 份历史 docs/15-60 与 rag-probe 依赖链已入库，CI 绿。见[执行包](docs/engineering-delivery/holdout-packet-20261205/README.md)、[修复记录](docs/engineering-delivery/open-case-fix-20261205/README.md)及[汇总裁决](docs/engineering-delivery/parallel-sprint-20261130/VERDICT.md)。

- **12月1日并行sprint完成：11分支验收合并，付费复测01-01与02-02首次真实通过**。docs状态索引（含修复）、65份逐份复核、深度审计、治理规划、记录校验器（含修复）、三组冻结清单、路线图行级审计、跨账本审计、账本Schema、本机CI形态回归基线（716通过/0失败）、交付目录盘点共11个分支经监督代理逐路独立验收PASS后合并；监督层另实测抓出两处实施测试盲区缺陷并闭环。付费复测批15次/0.0618元（硬顶24次/0.72元，unknown_calls=0）：CISP-01-01关系与02-02范围双审2/2通过；06-02输出协议违约被结构护栏fail-closed拦截，M-B1引用窗口缺口重现且两份AI审阅均漏检（审阅层盲区留证），两例维持OPEN待下一候选。组③封存题未派发。见[汇总裁决](docs/engineering-delivery/parallel-sprint-20261130/VERDICT.md)、[冻结与复测](docs/engineering-delivery/freeze-prep-20261130/README.md)及[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日四个遗留项本机回放完成**。B1及原20题3个开放项采用核对后的引用窗口回放，双中台已更新。三组同候选清单尚未冻结，外发0；周额度余1%。见[回放报告](docs/engineering-delivery/cisp-coverage-20261128/FINAL_OPEN_CASE_REPLAYS.md)。

- **11月29日完整A/B两组三轮实测完成**。29次/29回执，估算0.096786元。A1自主选中第3页，B2范围准确，12/12双审通过。B1说明仍有未落在引用窗口的内容，整体门槛未过。两个中台已更新，十领域10题已在本机独立命题并封存。见[实测与封存准备](docs/engineering-delivery/cisp-coverage-20261128/FINAL_REACCEPTANCE_MULTITURN_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日最终原20题实测完成，门槛未通过**。80次/80回执，估算0.256342元，模型双审19/20。01-01召回但漏选第3页，02-02找回并引用第5页、范围仍漏。两个中台已更新。完整A/B关系复核候选断网通过，最多29次、0.500000元，待批。见[实测与多轮准备](docs/engineering-delivery/cisp-coverage-20261128/FINAL_REACCEPTANCE_ORIGINAL20_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日02-02编号及范围实测通过，原20题最终首批已冻结**。3次/3回执，估算0.006362元，双审2/2。两个中台已更新。原20题20次隔离断网问答、40份模拟审阅通过；正式最多80次、0.900000元，待批。完整多轮和新封存仍待。见[单题实测和最终准备](docs/engineering-delivery/cisp-coverage-20261128/PROJECTION_OPEN_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日检索衔接实测完成，02-02仅编号仍待真实复测**。8次/8回执，估算0.036108元。合成题和01-01双审通过；02-02实际找回第5页，单来源编号错配拦截。两个中台已更新，真实返回本机重放通过，下一批最多3次、0.145152元，待批。见[实测及最终准备](docs/engineering-delivery/cisp-coverage-20261128/RETRIEVAL_PILOT_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日等价分段实测完成，隔离检索预检已完成**。10次/10回执，估算0.038126元。01-01、02-02双审通过，01-01复述仍改变原文语气，合成题仍有跨阶段推断。两个中台已更新，45种冻结检索原前6保持，02-02辅助命中第2。下一批最多10次、0.483840元，待批。见[实测与衔接预检](docs/engineering-delivery/cisp-coverage-20261128/COVERAGE_BOUND_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日分项锚点实测完成，01-01与02-02仍开放**。8次/8回执，估算0.013846元。01-01分项正确，等价分段误拦截；02-02漏范围标题；03-02说明只据AES原文并双审通过。双中台已更新。逐行等价和范围标题已在本机验证，新批最多10次、0.483840元，待批。见[实测](docs/engineering-delivery/cisp-coverage-20261128/ANCHOR_OPEN_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日最小原文窗口实测完成，3道仍有结构或来源问题**。17次/17回执，估算0.061140元。01-01二次选对两页却因首轮合并问项拦截，02-02已直接作答，03-02解释引用未选依据，05-02、06-01双审通过。两个中台已更新。下一批最多13次、0.628992元，待批准。见[本轮实测](docs/engineering-delivery/cisp-coverage-20261128/SCOPE_OPEN_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日明确判断实测完成，仍有5个本机来源与范围问题**。30次/30回执，估算0.103832元。原题5/7双审通过。01-01保留联合条件但双审分歧，02-02明确作答仍多选，06-01输出拦截。合成正反审阅符合预期。本机两中台已更新，下一批最多19次、0.919296元，待批。见[实测报告](docs/engineering-delivery/cisp-coverage-20261128/JUDGMENT_OPEN_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日原20题11道未达标题实测完成，剩7道待修**。30次/30回执，估算0.166652元。01-01保留第3页条件并说明缺证，双审一过一败；02-02选中直接原文仍漏判断。4道原答重审通过，其他题仍有5份审阅错认题设。两个中台已更新。新批已冻结，最多32次、1.548288元，待批准。见[实测报告](docs/engineering-delivery/cisp-coverage-20261128/ORIGINAL_OPEN_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日关系绑定实测，A1选段通过、完整回答仍未通过**。23次/23回执，估算0.092380元。A1留住第3页 BCM 与 DRP 联合条件，双审仍判更一般关系及缺证界限说明不足。3道合成题、07-01和B2通过。两中台已更新。原20题的11道未达标题已冻结，最多30次、1.451520元，待批准。见[实测与外发清单说明](docs/engineering-delivery/cisp-coverage-20261128/RELATION_BOUND_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日本机收尾核对完成，真实门禁未通过**。从原始日志复算148次回执；原20题11个未达标案例逐题定位，发现7份审阅把题设当成回答断言，6道固定证据回放通过，02-02找到直接原文。双中台已更新，55项测试及23个断网模拟步骤通过，外发0。定向批仍待批准，后续真实验收依赖该批结果。见[本机收尾报告](docs/engineering-delivery/cisp-coverage-20261128/LOCAL_CLOSEOUT.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日关系说明原文绑定离线通过**。3道新开发题和A1、07-01、B2回放均完成。A1只选定义时阻止泛化，缺证先呈现已知事实，55项测试及23个断网模拟步骤通过。双中台已更新，外部调用0。真实清单已冻结，最多23次、1.112832元，等待确认。见[原文绑定](docs/engineering-delivery/cisp-coverage-20261128/RELATION_BOUND.md)及[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日关系证据二次核对实测完成，A1仍未达标**。23次/23回执，估算0.089060元。原07-01和B2双审通过。A1的核对只选第4页，漏选第3页联合条件；合成缺证负例仍有覆盖争议。两个中台已更新，当前不能收尾。见[真实复测和剩余条件](docs/engineering-delivery/cisp-coverage-20261128/RELATION_RECHECK_RESULTS.md)与[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月29日关系证据二次核对离线通过**。恢复后复核上一提交CI成功，53项针对性测试、6题隔离回放和23个模拟步骤通过。A1两个入口的共同条件重新核对，B2防退步。两个中台已更新，外部调用0。定向真实清单已冻结，最多23次、1.112832元，待授权。见[二次核对](docs/engineering-delivery/cisp-coverage-20261128/RELATION_RECHECK.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日三批CISP最终验收已完成，上线门槛未过**。36题次、148次/148回执，估算0.517352元，无新增未知费用。A1两条入口均取到第3页却漏选联合条件。封存指定块8/10，另两题均有等效原文并双审通过。两中台已更新。五小时额度剩9%，保存交付后暂停新实验。见[真实验收](docs/engineering-delivery/cisp-coverage-20261128/FINAL_ACCEPTANCE_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日三批CISP最终验收已冻结并通过本机预检**。原20题、A/B完整三轮、十领域新独立封存题均已备齐。候选源码CI成功，两个中台记录36条预检和166段资料快照，新封存前6指定页8/10，保留两条漏检。最终批零派发，最多148次、2.72元。见[最终验收准备](docs/engineering-delivery/cisp-coverage-20261128/FINAL_ACCEPTANCE_PREPARATION.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日A1同证据编排的固定答复双审通过，推进最终验收准备**。2次/2回执，估算0.017964元。两审确认关系与联合条件；两个中台已更新。两组无网演练6轮完成，新封存题在本机独立命题。见[结果和准备](docs/engineering-delivery/cisp-coverage-20261128/COMPOSITION_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日A1选中第3页联合条件，整题关系表述仍待验收**。3次/3回执，估算0.022556元。第3页原文及BCM与DRP条件均保留，关系问项重复定义且没有讲清联系，两审均判覆盖失败。两中台已更新。本机准备去重后的答案双审及最终输入盘点（26个原问、十领域30页），均未外发。见[本轮报告](docs/engineering-delivery/cisp-coverage-20261128/QUALIFIED_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日A1找回关系页后实测仍未达标**。3次/3回执，估算0.012878元。模型选对第4页两定义，未选已送达的第3页联合条款，双审一过一败。限定关系的隔离渲染补齐，44项离线测试和3条固定回放通过，本机模型对照超时或内存不足。两个中台已更新，最终验收门槛仍开放。见[完整题复测](docs/engineering-delivery/cisp-coverage-20261128/RECOVERED_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日B2范围正反对照通过，A1找回原PDF关系证据**。7次/7回执，保守估算0.0035217美元。原B2双审判范围失败，新B2双审通过；A1关系单项仍为空。原V4.2课件第3页确有关系依据，本机真实稀疏路径排行第6，旧前5漏页。双中台已更新。完整A1同题复测逐字清单已冻结，最多3次、0.145152元，等待批准。见[对照及原件检查](docs/engineering-delivery/cisp-coverage-20261128/GATE_PROBE_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日关系证据与追问范围受控复测完成，定向门槛仍开放**。14次/14回执，保守估算0.0088272美元。02-02、A2、新B2均双审通过；A1所选原文未回答关系，原B2的两次范围审阅均漏报。两个中台已更新。A1关系单项与B2正反范围对照已在本机验证切分，冻结最多7次、0.338688元，等待授权。见[真实定向复测](docs/engineering-delivery/cisp-coverage-20261128/FOLLOWUP_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日逐问项真实复测完成，收尾定向门槛未过**。34次/34回执，保守估算新增0.0206379美元，本轮无新增未知费用。开发及负例均符合预期，02-02、新B2通过。A1漏关系依据、A2审阅分歧、原B2仅1/2正确判多选。两个中台已更新。已核对原20题和两组多轮的输入，旧封存题已曝光，最终需新封存。对照复测范围已缩小，最多14次、0.1016064美元，待授权。见[真实结果](docs/engineering-delivery/cisp-coverage-20261128/REAL_RESULTS.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日逐问项作答及覆盖审阅候选离线通过，等待真实复测授权**。新开发4题，历史候选4题，漏答或多选负例5份。43项针对性测试通过，两个中台已更新。本机外部调用0。两批合计最多34次、0.2467584美元。收尾须在该候选通过定向复测后，再验证原20题、完整多轮及独立封存题。见[本轮与收尾门槛](docs/engineering-delivery/cisp-coverage-20261128/README.md)和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。

- **11月28日部分作答、原B2双审与完整多轮真实复测完成，质量门槛未过**。42次/42回执，估算新增0.0161463美元，无新增未知费用。开发3题符合预期，02-02选择了原文但范围错配，原B2仅1/2审阅检出多选。A、B共6/6轮完成并命中原证据，新B2正确缩到四项准备工作；A1漏答关系，A2部分作答范围不明。两中台已更新。见[真实结果](docs/engineering-delivery/cisp-focus-20261126/REAL_RESULTS.md)和[续接](docs/engineering-delivery/cisp-focus-20261126/continuation.json)。

- **11月28日两组多轮本机演练完成**。使用冻结执行器和本地课程检索跑通6轮及12次模拟审阅。双审收到同组必要上文，注入的B2范围失败均正确落库。两中台隔离副本已更新，外部调用与费用皆为0。真实复测仍按原两批清单等待批准。见[演练记录](docs/engineering-delivery/cisp-focus-20261126/README.md#11月28日冻结多轮本机演练)和[续接](docs/engineering-delivery/cisp-focus-20261126/continuation.json)。

- **11月26日部分作答与选段范围回放**。开发3题、历史2题，本机确认范围失败可阻止顶层审阅通过。02-02部分作答与B2最小选段已回放，模型自主选择及双审识别多选仍待验证。两中台已更新，外部调用0。两批最多42次、0.3048192美元，待批准。见[本机记录](docs/engineering-delivery/cisp-focus-20261126/README.md)与[续接](docs/engineering-delivery/cisp-focus-20261126/continuation.json)。

- **11月26日行号真实验收**。A、B完整三轮均完成，6/6命中原目标且原文、SSE和落库一致。B2审阅使用上文并核对了四项准备工作，但未指出多选邻近事项。02-02仍为空选段。31次/31回执，新增估算0.0104415美元，累计含旧预留1.9783490/3美元。两中台已更新。见[真实验收](docs/engineering-delivery/cisp-lines-20261125/REAL_RESULTS.md)和[续接](docs/engineering-delivery/cisp-lines-20261125/continuation.json)。

- **行号候选与多轮审阅本机回放完成**。6道开发题和4道历史题验证原文取回，三次原格式拦截保留并成功回放，02-02本机验证部分作答，B2审阅增加同组上一轮。24项针对性测试通过。两中台已更新，外部调用0。02-02与两组完整三轮清单待批准，合计最多31次、0.2249856美元。见[本机记录](docs/engineering-delivery/cisp-lines-20261125/README.md)和[续接](docs/engineering-delivery/cisp-lines-20261125/continuation.json)。

- **摘录候选真实复测完成，完整多轮未过**。06-01和监管题自行选全原文并双审通过，02-02空摘录，固定B2和多轮A1、B3因项目符号或换行不匹配被拦截。两组完成2/6轮，实际召回回合均命中且无外发越界。两中台更新。24次/24回执，保守费用0.0099579美元，累计含旧预留1.9679075/3美元。见[真实结果](docs/engineering-delivery/cisp-excerpt-20261125/REAL_RESULTS.md)和[续接](docs/engineering-delivery/cisp-excerpt-20261125/continuation.json)。

- **摘录候选本机回放完成**。6道开发题的错误选择均拦截，4道历史题保留原失败并完成程序渲染回放。14项针对性检查及Ruff通过。两中台已更新，外部调用0。四题固定证据和两组完整三轮已冻结，最多40次、0.290304美元，待外发批准。见[本机记录](docs/engineering-delivery/cisp-excerpt-20261125/README.md)和[续接](docs/engineering-delivery/cisp-excerpt-20261125/continuation.json)。

- **五题定向真实复测完成，质量门槛未过**。两组改写均命中目标页，B组保留具体阶段。02-02原错误措辞未重现，但仍有无依据归纳。06-01五项齐全却称六项，监管题核心内容齐全但附带主体分类无原文支持。两中台已更新。17次/17回执，0.0194529美元，累计含旧预留1.9579496/3美元。见[真实结果](docs/engineering-delivery/cisp-followup-20261125/TARGETED_RESULTS.md)和[续接](docs/engineering-delivery/cisp-followup-20261125/continuation.json)。

- **11月25日本机开发与历史回放**。新开发8题简化前后均7/8。A组保留真实改写，B组补回具体阶段后目标命中。06-01、封存监管题候选查询找回直接证据，02-02目标仍漏。两中台已更新，新增外部调用0。五题定向复测清单待批准，最多17次、0.1233792美元。见[本机记录](docs/engineering-delivery/cisp-followup-20261125/README.md)和[续接](docs/engineering-delivery/cisp-followup-20261125/continuation.json)。

- **11月21日真实验收已记录，质量门槛未过**。原20题完成20，多轮完成2/6，两个第2轮越界拦截，封存10题完成10且原证据页命中9。02-02仍有无依据分类，06-01及封存监管题缺直接证据，06-02原错误未重现。132份回执对账，新增保守费用0.0806454美元，累计含旧预留1.9384967/3美元。两中台已更新。见[真实验收](docs/engineering-delivery/cisp-closeout-20261119/REAL_ACCEPTANCE.md)和[续接](docs/engineering-delivery/cisp-closeout-20261119/continuation.json)。

- **11月19日收尾验收准备**：历史五题影响已逐题复核并录入双中台。02-02与06-02已补候选回答依据规则，真实复测待授权。06-01缺失直接证据，仍阻塞收尾。55项离线回归通过。原20题和6轮追问的冻结外发范围含96段、最多108次、0.7838208美元，新封存10题覆盖10领域，来源页召回9/10，真实问答和双审阅待批准。两批合计最多148次、1.0741248美元。见[进度](docs/engineering-delivery/cisp-closeout-20261119/README.md)和[续接](docs/engineering-delivery/cisp-closeout-20261119/continuation.json)。

- **11月16日原20题真实召回问答（完成，质量门槛未过）**：新开发实际召回12→17/20、原题13→15/20；用户明确批准20题/81段后，真实Flash问答完成20题、80次/80回执。出处身份20/20，双AI分项38通过/2不确定，另有当前AI复查发现06-02覆盖率与适用范围混淆；不晋级默认。首批池60配置遗漏触发范围拦截，恢复固定30，保留失败及第三题路由回执复用；实际20题上下文与冻结相同。两中台留存及6个open问题完成，默认库哈希不变。新增保守费用0.0377805美元，累计含旧未知预留1.8578513/3美元。见[真实报告](docs/engineering-delivery/cisp-recall-20261116/REAL_RESULTS.md)、[账本](docs/engineering-delivery/cisp-recall-20261116/budget-ledger.json)与[续接](docs/engineering-delivery/cisp-recall-20261116/continuation.json)。

- **11月16日审阅一致性与真实本地检索诊断**：上一提交CI43743990437成功；原课程20题真实稀疏路径有/无特征均13/20目标命中，漏检目标BM25排248，未宣称修复。新增只读AI审阅一致性审计，26份历史审阅检出4份矛盾并保留unknown；32项测试与Ruff通过，零新模型调用。见[记录](docs/engineering-delivery/cisp-review-retrieval-20261116/README.md)和[续接](docs/engineering-delivery/cisp-review-retrieval-20261116/continuation.json)。

- **11月16日PDF形状误报修复**：圆形包围盒误报合成红灯已复现，检测收紧至单个不透明矩形；19项回归及Ruff通过，真实已知遮挡2/2仍检出，零新模型调用。见[记录](docs/engineering-delivery/cisp-pdf-visibility-shapes-20261116/README.md)和[续接](docs/engineering-delivery/cisp-pdf-visibility-shapes-20261116/continuation.json)。

- **11月12日PDF遮挡文本只读审计（候选检测完成，待本提交CI）**：新增只读矢量遮挡启发式，不删除文字、不重建索引；真实已知遮挡2个span均提示，该页共23个候选，其余未人工确认；17个相关页未报警不等于干净。合成正反例及表格回归18通过、Ruff通过，零新增模型调用。详见[记录](docs/engineering-delivery/cisp-pdf-visibility-audit-20261112/README.md)及[续接](docs/engineering-delivery/cisp-pdf-visibility-audit-20261112/continuation.json)。

- **11月12日来源评分冲突门禁（实现，待本提交CI）**：合成红灯重现来源维度 `unsupported` 仍获来源满分；最小修复后24项来源审阅/校准测试通过、Ruff通过，零新模型调用。只约束显式来源维度结构化风险，不能替代自由格式AI审阅核验；详见[记录](docs/engineering-delivery/cisp-source-grade-veto-20261112/README.md)与[续接](docs/engineering-delivery/cisp-source-grade-veto-20261112/continuation.json)。用户最新要求持续至额度用完，覆盖旧10%暂停阈值，不使用重置券。

- **11月12日课程来源与条件忠实预检（质量未通过，不晋级）**：核对原10题7个同版原PDF页，3个V4.1原件缺失但V4.2另页可核；发现物理页/印刷页差异、图箭头丢失和PDF隐藏文本与可见页不一致。修订默认回答规则后，历史三题固定资料两轮仍有条件/图示问题和AI审阅矛盾；独立本地Qwen/Llama命题10题固定资料预检，出处身份10/10、AI顶层20次pass，但当前AI逐项核查5初步支持/3失败/2不确定，不是人工金标、真实检索或上线验收。用户授权本轮48次，均有回执，新费用保守估算0.0447747美元，含旧未知预留累计1.8200708/3美元。已测试题不再是未暴露封存集，详见[本轮记录](docs/engineering-delivery/cisp-source-conditions-20261112/README.md)与[续接](docs/engineering-delivery/cisp-source-conditions-20261112/continuation.json)。

- **11月12日历史审阅补完与命题候选（未完成独立封存）**：用户批准的历史补审8次和课程命题10次已执行，18次都有回执，新增峰值保守估算0.0147429美元；含旧未知预留累计1.7752961/3美元。8份审阅顶层均通过，但5份有不支持或不确定的分项，按严格资料忠实门槛保留疑点及历史分歧。10题同DeepSeek上下文隔离命题候选中4条摘录非逐字连续匹配，且命题与被测模型相同，不构成独立模型命题或已封存验收。两中台私有副本已追加记录；后续新题答案及检索外发须另行确认。详见[本轮记录](docs/engineering-delivery/cisp-independent-holdout-20261111/README.md)与[续接](docs/engineering-delivery/cisp-independent-holdout-20261111/continuation.json)。

- **11月11日追问复测与封存候选**：M-B2 在恢复 TLS 后重新执行，目标课程片段排名第 1，出处身份检查与两次 AI 审阅通过，5 次调用均有回执；这是单题对照，原批次失败保留。10 题本机候选共享已用语料且非独立命题，也尚未获新问题外发授权，不计作独立验收。上次未知费用无法从余额反推，继续预留；累计含预留 1.7605532/3 美元。详见[本轮记录](docs/engineering-delivery/cisp-followup-holdout-20261111/README.md)及[续接](docs/engineering-delivery/cisp-followup-holdout-20261111/continuation.json)。

- **11月11日 CISP 默认回答与真实课程检索（36题已尝试，有未完成项）**：默认提示改为课程依据与充分解释；真实稀疏检索和模型中35题有回答，1题因清单外片段在回答前拦截；两次AI审阅29题均通过、2题分歧、4题审阅截断。实际输出的11条出处误报已定位嵌套书名号，离线修复回放35/35身份通过，非修复后真实重跑。用户要求的独立封存验收仍未完成：10题候选同工作流生成、共享语料且已作离线观察，无独立人工金标。改写单题对照遭连接错误并触发来源边界，1次费用未知按0.0048288美元预留，暂停付费调用，不自动重试；总保守占用1.7585072/3美元。两中台记录、问题及限制见[本轮记录](docs/engineering-delivery/cisp-course-real-20261111/README.md)与[续接](docs/engineering-delivery/cisp-course-real-20261111/continuation.json)。

- **11月11日 CISP 出处身份修复（固定片段同题复测完成，实际检索验收未完成）**：模型明确选择有效资料编号时由程序生成来源与页码；缺失、伪造或不匹配时保留回答并提示未核实。流式输出与SQL一致；77项相关测试通过、Ruff通过，零新增模型调用，同20题固定片段真实复测60次调用，程序出处身份20/20，上轮缺名称3/3本次写全；双AI审阅均通过，但整体评测中台仍20题证据不足，数据中台复测不标fixed。真实检索、多轮和封存验收未执行。身份校验不证明语义支持。见[本轮记录](docs/engineering-delivery/cisp-citation-identity-20261111/README.md)。

- **11月11日 CISP 课程问答（20题固定证据预检完成，存在出处缺失）**：用户已明确以课程为依据、回答充分、来源可核验、缺口不编造，外部资料和历史回答不可自动成为知识证据；最终验收须CISP各领域、回归/封存隔离及两次AI审阅。已在本机准备10领域20题、10个对应片段和完整请求预览，固定证据单轮预检，准备期间零模型调用，未修改业务库；课程原文、版本权威性尚待核实。用户仅授权清单中的20题和10个固定课程片段发往DeepSeek，已完成60次调用，双AI审阅20/20均通过，但3题未写资料名称、审阅均漏检；保守估算0.0182409美元。私人材料仅保存在忽略的data目录，不推送。见[准备记录](docs/engineering-delivery/cisp-course-preparation-20261111/README.md)和[续接状态](docs/engineering-delivery/cisp-course-preparation-20261111/continuation.json)。真实检索、多轮及独立封存验收尚未准备，勿称已通过。

- **11月10日精简回答扩大回归（实验及双中台记录完成，代码精确CI通过）**：出处标题确定性换行，SSE/SQL一致92/92；原40题两臂综合38/40→38/40（1修复/1退化/38未变），多轮两会话各3轮两臂均6/6。精简字符中位数474→189.5，但仍有虚构定位、句中出处和口头形式扩展，不晋级默认。实际Top2无重复40/40，取消已有父段折叠的诊断38/40出现重复，不新增检索去重或盲删块。4个真实批次192次Flash调用/0.0976107USD保守估算，105项相关回归通过；代码1926321已推送，[CI42849919473](https://github.com/AKArrok/CISP-Pilot/actions/runs/42849919473)637通过/13预期跳过，镜像/容器/6组Linux浏览器检查通过。源文复核为AI开发判读，非独立人工验收。见[本轮报告](docs/engineering-delivery/concise-regression-20261110/README.md)、[逐题原回答](docs/engineering-delivery/concise-regression-20261110/QA_COMPARISON.md)、[双中台记录](docs/engineering-delivery/concise-regression-20261110/platform-records.json)及[最新费用账本](docs/engineering-delivery/concise-regression-20261110/budget-ledger.json)。用户不因平台额度停止的新指令优先于下面历史暂停；默认库及索引只读，不部署。

- **11月10日真实问答与优化（两批真实执行完成）**：当前默认应用链路4题与同输入精简候选4题完成，共16次Flash调用/保守估算0.0096162USD，无思考/无自动重试。两批核心源文代理复核4/4、机械审计通过；字符中位数547→149.5，本轮延迟中位数5.148→2.922秒，样本小不作SLA或泛化。候选仍有题外二次通知句、1处出处未换行，不替换默认提示。实际两批/知识快照/改进复测已落入隔离中台，核心原判4项unchanged不冒称修复。真实使用发现schema2缺提示覆盖指纹，反例复现后最小补齐，49项回归通过，代码0e7d2b2的CI42783800319已success（625通过/13预期跳过）。最新额度97%已用，按剩余10%规则保存暂停，不再实验/推送；最终CI及暂停记录暂存本机。见[本轮记录](docs/engineering-delivery/live-platform-four-20261110/README.md)和[逐题原回答](docs/engineering-delivery/live-platform-four-20261110/QA_COMPARISON.md)。默认业务库哈希不变，未改默认索引或原失败。

- **11月10日数据中台第一版（功能及限定工程验收完成）**：参考固定版本DataHub/OpenLineage/DVC，完成不可变知识快照、资产质量检查、失败分项/来源分析、候选切片血缘和追加改进/复测账本，见[实施记录](docs/engineering-delivery/data-platform-v1/README.md)、[使用说明](docs/engineering-delivery/data-platform-v1/USER_GUIDE.md)、[验证报告](docs/engineering-delivery/data-platform-v1/VALIDATION.md)。后端49通过，浏览器24项+重启通过；代码759a388的[CI42777739163](https://github.com/AKArrok/CISP-Pilot/actions/runs/42777739163)625通过/13预期跳过，镜像/容器/Linux浏览器通过。**本机完整回归1085通过/2失败/4跳过，非全绿**：既有50ms预算测试和恢复测试注册5秒超时，均在上一提交以相同用例复现，保留日志和缺口，未改策略或用例换绿灯。公开101块有71个重复正文、历史预览多候选；本机1077块/30来源索引对齐通过，原文指纹与历史执行未知。默认库及索引只读、零模型调用，不宣称回答质量改善、独立人工验收或部署。可读账本及收尾证据提交CI另核。

- **11月9日测评中台四项升级（代码与工程验收完成）**：逐次/分项数据模型、并排比较与trace、实际离线审计任务取消恢复、审阅认领与分歧裁决均已实现，见 [实施记录](docs/engineering-delivery/evaluation-platform-v2/README.md)、[验证报告](docs/engineering-delivery/evaluation-platform-v2/VALIDATION.md)和[使用说明](docs/engineering-delivery/evaluation-platform-v2/USER_GUIDE.md)。本机1069通过/4跳过，定向31通过，浏览器19项+重启通过；800项任务保存5项后取消、恢复到800且前5项不重跑。代码d518730的[CI42644809334](https://github.com/AKArrok/CISP-Pilot/actions/runs/42644809334)成功，包含离线回归、镜像、容器及Linux浏览器门禁。两批历史原判39/40与37/40、1修复/3退化/36未变；新离线审计80项有1项引用检查失败，独立保留。默认业务库哈希不变、零新模型调用，无部署、无独立人工金标、不晋级默认回答。文档收尾提交CI另核。

- **11月9日测评中台GitHub对照（调研完成，改进未实施）**：核读promptfoo、Langfuse、Phoenix、Ragas的相关执行器、数据模型、比较界面及审阅代码，固定提交/文件证据见 [调研记录](docs/engineering-delivery/evaluation-platform-reference-20261109/README.md)。下一轮优先补逐题逐次结果和分项评分、并排比较/trace、离线执行闭环、审阅队列；当前V1仍是历史证据审阅台，不以此前工程测试通过代替完整平台能力。

- **11月9日测评中台交付（独立工作项）**：用户授权先完成测评中台第一版，入口见 [目标与实施计划](docs/engineering-delivery/evaluation-platform-v1/README.md)。新增隔离评测库、历史导入、逐题证据、版本比较、追加复核、脱敏导出及零模型离线完整性检查；第一版代码验收完成：本机1056通过/3跳过，新中台浏览器15项+重启通过；f73b7ce的CI42577191076成功（591通过/13预期跳过、容器与Linux浏览器门禁通过）。历史同40题比较修复1/退化3/未变36，零新模型调用、默认库SHA不变；首次CI失败及夹具修正均保留。后续交付文档提交另核CI。此项不改写原历史语义结果，不代表默认回答晋级，也不替代下述认证/质量实验接续。

持续改善 CISP 的检索覆盖、回答正确性、来源及引用支持、合理拒答、评测可信度、认证与服务性能、可靠性和可审计交付。借鉴 OpenJudge 的审阅/校准和 claw-eval 的冻结任务、执行轨迹、失败保留方式；采用这些流程不等于已经完整接入其所有功能。企业级交付需要可复现、可追踪、权限隔离、费用控制和真实质量证据，不能仅靠包装文档或压力测试完成。

- **当前执行状态**：用户11月9日明确恢复，实际额度允许（五小时9%/周2%已用）。认证隔离Locust 1/4/8用户回归通过；新增31次IP限流边界，429在3.72ms返回且无密码计算，生产密码参数/并发/门限未改。回答质量仍未通过、不晋级。
- **最新质量与费用续跑记录**：[live-platform-four-20261110/continuation.json](docs/engineering-delivery/live-platform-four-20261110/continuation.json)、[账本](docs/engineering-delivery/live-platform-four-20261110/budget-ledger.json)。累计2029次调用、已知保守估算1.4449224USD＋旧未知预留0.0656585USD，合计占用1.5105809/3USD，剩余1.4894191USD，无待执行分配；不是账单。此前认证记录保留于[auth-limit-20261109](docs/engineering-delivery/auth-limit-20261109/continuation.json)。原40题质量与校准3/8未被本轮4题覆盖，不重复启动旧实验。
- **11月7日新增证据**：原生参数所属动作候选首轮8/8、同输入重复7/8，AC8风险前提错误重现，稳定性未过、不晋级；两轮32次计入原3美元。完整业务TCP223请求零失败后，刷题阶段定位首次检索加载453ms；就绪启动预加载本地索引4行修复，复测232请求零失败、检索最大0.645ms，冷成本398ms转移到启动，默认库哈希不变。详见最新记录操作11—12，不宣称生产SLA或语义闭环。公开交付1abcf69对应CI42274328854已success，后续启动4行变更另需新提交CI。
- **继续验证**：启动修复06eb7bf对应CI42275376749已success；180秒隔离负载714请求零失败、RSS中位增长1.457MiB，零模型调用。无辅助消融候选首轮8/8、重复6/8（AT2译词/CP9范围），默认不晋级；4个原生参数批64调用/0.088632美元、32份重复候选AI支持29份/逐字来源32份，这不是32道独立测试。最新累计1457次、已知保守估算1.0888029美元，另未知预留0.0656585，含预留1.1544614/3美元；详细实时账本以continuation为准。
- **上轮详细证据**：[nist-mixed-quality-20261104/continuation.md](docs/engineering-delivery/nist-mixed-quality-20261104/continuation.md)；[账本](docs/engineering-delivery/nist-mixed-quality-20261104/budget-ledger.json)。
- **已验证交付**：35d2b47 已推，Actions 41859222126 completed/success。默认应用回答/来源代码保持该基线；后续评测工具已有变更，文档及用户既有改动须以实际 Git 状态核对。
- **资源**：同一3美元总授权；当前累计2013次、已知保守估算1.4353062美元＋旧未知预留0.0656585，合计占用1.5009647/3美元；非账单，以最新continuation.budget及冻结funding-preflight为准。本窗口最终五小时66%已用、周额度100%已用，已保存暂停，不用重置券、不跨窗口自行恢复。默认数据库只读且前后SHA核实。

## 已做什么，以及证据能证明到哪里

| 工作 | 当前结果与证据 | 尚不能据此宣称 |
|---|---|---|
| 一手补充资料及中文检索 | 隔离 NIST 来源翻译/分段及 BM25 逻辑词修复；自然 4 题排名 1、旧 44 题保留 42 个前五命中、8 条无关负例无 NIST 前五；180 条旧课件 174/180 保持。见上轮报告及 bm25-function-words-20261104 | 默认索引已更新；剩下 2 个指代失败已修好 |
| 完整应用回答 | 上轮候选与本轮当前默认均目标前二32/32、AI复查31/32，但失败不同：本轮AC8多语言借用了二次告知风险条件，默认同输入重复2/3；上轮默认混合4/4 | 当前默认32题语义全部通过；独立人工金标或泛化 |
| 审阅与证据契约 | 原答案哈希绑定、空/重复/未知 ID 拒绝、原始回执工具参数保留；旧争议 12 题仍 10/12 | CI/结构检查通过即语义正确；所有审阅分歧已闭环 |
| 性能及可靠性 | 隔离 Locust 固定长度替身 8 用户/60 秒 238 请求零失败；修复内存限流 TTL 丢失并验证到期恢复；GitHub 离线/容器/浏览器 CI 成功 | 真实模型并发性能、云端 SLA、Redis 多进程或真实业务库上线 |
| 版本验证 | 上轮最终 94 定向及 Ruff 通过，35d2b47 CI 成功；更早完整本机快照 830 通过 4 跳过 | 后续任何改动都自动继承旧全量成绩 |

## 接下来按这个顺序推进

| 优先级 | 方向与具体动作 | 验收与后续决定 |
|---|---|---|
| P0 已执行 | AGENTS入口、路线图已推并CI成功；原32题当前默认基线已完成，AI31/32且原失败保留 | 文档链接可用；原始回执/用量/追踪与哈希保存；逐题区分检索、引用、语义和执行失败，不能拿旧候选 31/32 代替 |
| P1 当前，未闭环 | 对实际失败拆分主张，逐项绑定参数、对象、动作、时间和来源；当前处理批准形式未知的作用域/泛否定导语歧义，保留已修复范围及全部失败 | 原失败同输入复测、相邻负例和原 32 题完整回归；旧 4 份获准混合片段验证无退化。全部预先冻结的标准未满足就不晋级候选 |
| P2 诊断未通过，暂不启用自动审阅 | 审阅校准：分析旧 12 题剩余分歧，检查逐主张审阅能否识别语义错误，保留原分与裁决 | 明确支持/不支持的证据及分歧；开发校准通过只作为开发证据，独立真人金标仍需外部人员 |
| P3 | 质量稳定后扩展未见预验与检索组合比较，测正常问答、缺证据、错误前提、主题切换、指代隔离 | 新题排除历史题、先冻结；比较正确性/引用/拒答/失败/延迟/费用；公开题和 AI 标签不包装成人工独立测试 |
| P4 | 在质量版本固定后做工具压力对照、认证性能及恢复验证；结合工程 CI 交付 | 区分替身/真实模型与 ASGI/TCP；固定负载/环境/时长/错误口径，比较吞吐和 p50/p95/p99；默认库只读、精确提交 CI 成功、失败保留 |

P1 不预先决定一定改提示或新增审阅器：先看当前默认基线。有更小且有效的来源表示/检索修复时优先验证；不按题号硬编码，不无限堆规则。不因任何单项通过就宣称整个项目达到企业级验收。

## 每轮写什么，如何恢复

稳定规则在 AGENTS；本节只保存最新目标/状态/方向；每个实验目录保存过程和证据。每轮执行后更新顶部入口和对应 continuation，不另造互相冲突的“最新状态”。实验记录至少包括：日期、目标、假设、冻结输入/配置/代码、预算、基线、操作及命令、所有失败、复测和回归、结果解释、局限、费用、下一项及停止原因。可以追加实验，不能覆盖历史冻结输出。

---

# 持续评测调优执行规则

用户于 2026-10-29 要求持续修复、复测，不在发现问题后仅给下一步就结束。此文件用于同一对话续跑和已创建的 `cisp` 长期任务。遵守用户授权及适用的 AGENTS.md。

每次执行先读取最新 `docs/engineering-delivery/*/continuation.json` 和对应报告，检查实际代码及证据，选择一个尚未闭环的问题。为该问题写下具体范围、通过条件、输入版本和预算，再冻结对照输入。一次运行持续完成以下循环：

1. 复现失败，记录基线和原始错误。
2. 根据证据定位原因，只修改与本问题有关的部分。
3. 使用同一冻结输入复测，再检查相邻功能与负例。
4. 未达到通过条件时继续分析和修复，保留失败轮次；不得修改题目、删除失败或降低标准来得到通过。
5. 通过后保存变更、验证、局限和下一项未完成工作；按本次授权范围继续推进可执行事项。

发现缺陷、写完代码、生成一份报告或完成一次试验，均不能单独视为闭环。停止当前问题的条件是：已满足事先写下的验收要求；需要尚未授权的外发、付费、部署等动作；缺少必要外部材料；或运行资源/工具限制使本轮确实无法继续。阻塞时记录已尝试的办法、具体阻塞和解除条件，继续处理不依赖该阻塞的工作。不得无限重试相同失败或扩大授权预算。若因系统中断而未完成，记录未完成状态，下次从该位置恢复，不将任务记成已完成。

每轮续跑记录包含：当前问题、验收条件、迭代结果、状态（in_progress / completed / blocked）、本轮费用、证据路径、下一项和阻塞。长期任务按既定时间唤醒；单次运行遵循上述循环，定时唤醒不等于全天连续运行。

默认业务库只读，写库和建索引用隔离实验路径；保护现有未提交改动。真实模型使用 DeepSeek Flash、显式关闭思考模式，先确认具体已批准预算及余量。开发探针、AI 审阅与独立人工测试分别标记。来源词面命中不等于答案充分支持，离线实验通过不等于生产集成或独立测试通过。

当前中文补充语料检索、OSCAL 引用定位和同主题负例的离线协议验证已完成。最新接续见 `docs/59-引用定位与真实评测闭环.md` 与 `docs/engineering-delivery/source-locator-loop-20261029/continuation.json`。18次真实调用全部消耗；原文复查两次否决 AI 满分。参数定义错误已在追加真实复测纠正，但回答新增“唯一固定要求”的过度概括，最新提示已修复、未真实复测；整体语义验收仍未通过。下次不得重用历史调用额度，应先核对定向回归和待批准的同题复测请求，继续不依赖外发的工作。

2026-10-30 接续更新：以 `docs/60-原文裁决门禁与CP9复测.md` 和 `docs/engineering-delivery/source-review-gate-20261030/continuation.json` 为最新位置。CP-9 同题追加2次真实调用后，经原文核对通过参数与强制动作检查；累计20次调用已全部消耗。原文裁决门禁和23项定向回归通过。继续复查发现 AT-2 拒答把“没有考试频率证据”扩大为“没有任何频率表述”，已修复回答/审阅提示、未真实复测；冻结请求为 at2-retest-request.json。历史多版本7接受/3拒绝不能作为十题准确率，八题整体尚未通过；不得重复已闭环的 CP-9 付费运行。

2026-10-30 本轮最新接续：docs/61-冻结新题批评测与检索对照.md 及 docs/engineering-delivery/nist-batch-20261030-live/continuation.json。计划1—4本轮开发范围完成，新增32题加AT-2回归共66次调用、保守0.0528381美元，调用数已耗尽。三组检索保留双语方案；33份AI辅助来源复查完成，3项引用分歧已裁决且原分保留。已推送codex/nist-evaluation-20261030，提交38a38c0；不要重复调用，不把开发结果视为独立人工验收。

2026-11-01 最新接续：docs/62-审阅校准与结构化来源集成.md 和 docs/engineering-delivery/integration-20261030/continuation.json。第6项隔离链路完成；第7项本机全量快照747通过3跳过、最终相关34通过、11浏览器、容器重启与合成库备份恢复通过；干净导出CI292通过13预期跳过。第5项第4版行号协议仍6/8，不能自动通过；保留1—4版全部失败，不重用已消耗授权。本阶段37次尝试、36响应，已知估算0.0308049美元另1次503费用未知。GitHub换行校验失败已修，ca30afa CI绿；最终运行时提交30bc190已推送，检查Actions41291222535实际结论。

最终确认：30bc190的Actions41291222535已success且远端分支头一致，第6—7项隔离/本机/远端工程范围完成；第5项语义门禁仍6/8，后续不得自动重用费用额度。

最新续跑：docs/64-审阅分数与风险证据一致性.md。增加显式来源风险矛盾与满分冲突的校验，保留一次误把引用问题当来源问题的失败；修正后v4仍6/8。用户授权的v5逐主张复核8次完成，保守估算0.0073866美元，组合评分5/8、两项漏判及一项证据契约无效，不启用自动验收。已推送e4e48b1，检查Actions41296572400。v5额度已用完；先研究不依赖新调用的可靠性改进，后续付费须冻结新范围和获得新授权。

最新接续：提交44a00c9加入重复/未知ID护栏，10项定向通过，原v5结果仍5/8；8次授权已用完。下一项调查两项漏判与空引用协议，不改历史标签。最新CI为41296712382。

最终CI：44a00c9的Actions41296712382已success。v5组合仍5/8，下一轮须明确新方案和预算；保留原标签和历史失败。

2026-11-02 接续：新增可选空来源行号协议，历史 v5 不启用，原成绩仍 5/8；13 项定向测试通过。离线反事实检查仅消除空来源编号异常，两项语义漏判仍在。记录见 docs/engineering-delivery/judge-calibration-20261102-protocol/continuation.md。本轮零付费调用，下一步冻结新审阅方案和预算，等待明确授权后才可真实复测。

2026-11-02 最新续跑：同源补参后，第11版及第12版两次重复均8/8，另有同一CP-9来源的6个人工智能合成预验题6/6，均非独立人工金标。第8版双审7/8、第10版7/8与输出截断中止均保留。用户3美元授权下本轮82次、已知估算0.079422美元；后续真实调用仍须在同范围和剩余总预算内、记录预算与回执。详见 docs/engineering-delivery/judge-nist-adversarial-20261102-live/continuation.md。CI曾因zip strict失败，7406e42修复并推送，需核验对应Actions。默认库哈希未变。

2026-11-02 最新提交 72a2699：增加空题集/空审阅臂拒绝及离线审计冻结哈希校验，定向回归13通过、Ruff通过；原第五版5/8、第十一版8/8、新合成6题6/6保持。已推送，最新Actions 41402634190进行中；勿将旧版成功冒称最新通过。详情 docs/engineering-delivery/judge-nist-adversarial-20261102-live/continuation.md。

2026-11-02 质量与性能并行推进：提交7209071已推送；固定长度负载替身8用户60秒238请求0失败，旧递归回显导致1.5GB隔离库的失败保留。质量对照原文复查发现两个AI漏判，v3相同13输入纠正前提与权限越界、引用与局部拒答保持，平均回答1042降至681字（开发结果非独立金标）。已更新回答提示，22项定向回归通过；本授权已知160次0.151161美元。当前新校准session26530运行，evaluation/judge-calibration-scope-v1，共24调用上限0.24美元，预算3美元内；勿重复运行dispatch锁。最新质量记录 docs/engineering-delivery/nist-answer-quality-20261102/continuation.md。

2026-11-02 最新质量接续 docs/engineering-delivery/nist-answer-quality-20261102/continuation.json：回答v3已应用并原文复查13份，7209071CI已success。审阅scope三版仍10/12且原AI标签存在措辞争议，原分保留；单独无歧义诊断两组各4/4，未代替旧题。最新提交fbb79e0已推送。3美元授权内216次、已知估算0.1960914美元。下一项扩展不同公开控制的回答质量与检索评测，不只压力测试。

2026-11-04 最新接续：docs/engineering-delivery/nist-quality-20261104/continuation.json。新控制12题加AT2回归原文辅助复查13/13；真实Flash与ASGI端点三组各3题分别验证普通追问、主题切换和错误前提诱导，均为开发证据。原争议12题仍10/12。离线审计4个篡改缺口先复现后修复，28定向通过，旧批次重新审计通过。3美元授权内累计270次、已知保守0.240855美元，无本授权未知费用。默认库只读哈希未变。下一项同主题不充分证据及持久化历史恢复；最新Git/CI须核实精确提交。

2026-11-04 接续追加：同主题缺少数值参数三题原文辅助复查3/3，6次调用0.0039324美元；总授权累计276次/0.2447874美元。流式答案与逐次追踪用量加入回执绑定，两个负例先失败后修复，30项定向通过，四组真实HTTP原记录当前审计通过。源码SessionStore逐请求新建图，因此旧多轮已通过SQL恢复，勿另造重复恢复功能；下一项跨线程指代隔离或真实进程重启续聊。详见nist-public-http-insufficient-20261104-live/continuation.md。

2026-11-04 参数存在性修复闭环：无控制编号中文4题基线原文复查3/4，失败把未规定的共享认证器更换时限说成待组织参数。只补原文明确设置参数才可称待赋值的规则，同4题首轮4/4、同输入另批复跑4/4，旧诱导和缺参数6题回归6/6。原失败和争议12题10/12均保留。累计323次/保守0.2726898美元（3美元总授权），默认库哈希未变。下一项更大公开语料候选池检索与回答质量，先冻结离线对照。当前已确认2b2b507对应CI41694255588成功；新修复提交CI需另查。

2026-11-04 混合候选池接续：1135677已推且CI41695158879成功，47项定向通过。1077课件+8公开NIST离线扩大实验基线自然4题仅2/4目标入前五；只补8份来源的中文检索摘要后4/4排名1，旧44题30→35命中且原命中无退化，8负例无NIST前五命中，默认库未变，0调用。仍9项旧开发诊断保留，含2题依赖资料作用域，不改题补金标编号。候选未更新默认索引。混合真实回答包已准备本机data/review_packets/nist-mixed-private-20261104，4课件片段的新外发范围待确认，最多8调用/0.08美元在原3美元内；没有授权文件或派发锁，勿擅自外发。累计323次/0.2726898美元。最新报告nist-large-pool-20261104-offline/continuation.md。

2026-11-04 用户新停止条件：持续执行至Codex五小时窗口剩余10%时保存现场并暂停goal，不使用重置券，不因额度重置自动恢复。在新付费批次前及阶段边界读取get_usage_limits实际值；已核实初始五小时剩88%、周剩90%，不能把DeepSeek美元余额或goal累计Token当作Codex额度。

2026-11-04 来源译述扩围：22段公开NIST原文翻译完成，实际0.0060228美元；翻译输入没有问题或标签，原文和参数继续作为引用证据。单块全文与单层分段失败均保留；短摘要+来源段+约120字符句段复用既有父文档去重，当前4自然题均排名1、旧44题42命中且原命中无退化、8负例无NIST前五。代码及输入冻结的replay.py复放通过。原两题依赖资料指代，保留失败。默认库和默认索引未更新。用户已批准4指定课件片段外发，真实混合原始证据只留private-local；当前回答候选仍复测中，不以单次4/4冒称完成。五小时剩10%停止规则持续有效。

2026-11-04 最新接续：见 docs/engineering-delivery/nist-quality-20261104/continuation.json 和 nist-mixed-quality-20261104/continuation.md。内存限流计数丢失TTL已两行修复，eb266af推送且CI41852859916成功。问题词/量词BM25三词过滤经冻结四臂消融：自然4排名1、旧44的42命中无丢失、8负例无NIST前五，既有课件180例174命中保持；同输入复放一致。真实原32题目标前二31→32，但候选回答仍31/32，参数范围保守拒绝保留；多版提示候选没有全部通过，因此恢复原已提交回答提示和0.3默认温度，只保留经验证的路由改动。当前默认回答在同4份批准课件片段的混合链路4/4；这不是32题泛化或人工金标验收。当前94定向通过，旧830通过4跳过只作为当时快照。累计887次/保守0.5732733美元，3美元授权内，无本授权未知费用。五小时刚核实剩15%，到10%保存现场暂停，不重置或自动恢复。当前无运行模型批次；下一项完成精确提交推送/CI，并继续参数逐主张证据契约，勿复用旧dispatch锁。


2026-11-04 额度停止现场：五小时窗口used90%，剩余10%，按用户条件暂停；不使用重置券，不自动恢复。提交35d2b47a275075defdda9a6852b69b9a20a353b0已确认远端一致；Actions41859222126实际状态completed/success。887次/保守0.5732733美元不变，无运行中付费批次，默认库哈希再次确认未变。下一轮读nist-mixed-quality-20261104/next-parameter-binding.md；最终额度现场保留本机，代码和公开实验主体已推送。
