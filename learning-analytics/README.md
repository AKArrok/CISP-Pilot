# 学习趋势与到期复习服务

[单文件离线演示](../docs/engineering-delivery/java-mysql-20261222/demo.html) · [真实链路测试与执行计划](../docs/engineering-delivery/java-mysql-20261222/README.md)

刷题页按登录账号和当前线程查询近 7 / 30 个北京时间自然日。页面沿用原生 JS，FastAPI 处理登录、线程校验、作答及幂等，Java 21 + Spring Boot 3.5.14 提供只读统计与排程。可选的每日目标由 Java 单独写入新表，学习记录与 FSRS 仍由 Python 维护。

```text
浏览器  GET /api/stats/trend?thread_id=…&days=7
  │ 同源会话
FastAPI  校验线程归属，按登录态重建内部请求
  │ 127.0.0.1  GET /internal/trends?thread=…&days=7
Spring MVC  校验服务密钥和参数
  │ NamedParameterJdbcTemplate + HikariCP
MySQL 8  线程归属校验 + 范围扫描 + 按日期与知识域分组
  │
Java  补齐缺失日期，汇总知识域，按错误次数降序、域名升序排列
  │
FastAPI  校验连续日期、计数、两组汇总一致性，投影后返回
```

- 采用固定 UTC+8，包含今天，区间从首日零点起至明天零点前。查询不对 WHERE 中的时间列做日期转换。只统计有域、归因 confirmed、profile_applied=1 的作答，与画像一致。错题次数受练习量影响，不能直接推断掌握度。
- [一条查询](src/main/resources/trend.sql)用 LEFT JOIN 保留合法空线程。使用线程与所有者的字节比较，避免大小写不敏感排序规则引发误匹配。浏览器无权指定用户 ID。内部服务只绑定本机，禁用请求转发和代理，不传 Cookie。数据库账号限两张表的指定列。
- FastAPI 默认每进程最多向 Java 转发 4 个在途请求，HTTP 连接池跟随 ANALYTICS_MAX_IN_FLIGHT。目标保存和历史默认合计最多 2 个，满时返回 503。普通读取最多额外排队 2 个，等待上限 250 ms。Java 默认统计池上限 4，目标池另有 2 条连接。多实例需按进程数核算总连接数。
- SQLite 或未同时配置端口、令牌时隐藏入口。选用同主机部署，独立容器的回环地址无法互通。默认 Python 镜像只包含前端和代理，没有启动 JVM。

Spring 初始化时先验证时间列为 DOUBLE，并以空标识执行实际只读查询以验证授权和连接。未达到条件会阻止统计服务启动，主应用仍可使用。HikariCP 保留 1 个空闲连接，上限仍为 4。旧 MySQL 需在批准的维护窗口升级精度后才能启动该服务。

FastAPI 在应用生命周期内复用到 Spring 的 HTTP 连接，每进程最多 4 条。每次独立构造请求，只传当前用户 ID 和服务密钥，避免转发客户端积累的 Cookie。[配对测试和端到端代价](../docs/engineering-delivery/trend-transport-20261222/README.md)记录了查询与答题延迟的差异。

## 到期复习（独立开关）

[三种策略的交互对照](../docs/engineering-delivery/review-horizon-20261223/lab.html) · [归因与校准实测](../docs/engineering-delivery/review-eligibility-20261223/README.md) · [手机端](../docs/engineering-delivery/review-plan-20261223/mobile.png)

在启用趋势的基础上，FastAPI 与 Java 同时配置 `ANALYTICS_REVIEW_ENABLED=true`，并保持 FastAPI 的 `ENABLE_FSRS_REVIEW=true`。两端默认关闭新模式，原先只授权两张表的账号仍可使用趋势功能。需要先在获批库审核 [002_due_window.sql](mysql/002_due_window.sql)，旧库的 `learner_review_cards.due` 必须为 DOUBLE。新建表已采用 DOUBLE 时跳过 ALTER。索引为可选优化，优先在到期占比低的长队列测试。额外只读授权限以下列。

- [003_review_eligibility.sql](mysql/003_review_eligibility.sql) 中的 `review_candidates(thread_id,question_id,domain,due,lapses)` 和 [004_review_pending.sql](mysql/004_review_pending.sql) 中的 `review_pending_questions(thread_id,question_id)`。在获批环境中应由具有必要读取权限的专用视图所有者创建。应用只读账号无需直接查询题库、卡表、纠正或校准原文。旧版的 review_eligible_cards 可与这两个新视图共存，便于版本回退。
- 候选视图按线程匹配纠正，排除未确认、重复或待审题。无归因快照时只接受唯一有效的非启发式主标签。另一视图用 JSON_TABLE 展开校准证据，按当前线程去重后在窗口排名之前排除。[执行计划和两轮配对结果](../docs/engineering-delivery/review-pending-20261223/README.md)。提交端在持有线程锁时再次检查当前归因与校准状态。

开启后 Spring 启动检查列类型和查询授权。若未准备好，请关闭两端新开关后再启动。表变更、回退及权限调整不会自动执行。

1. 在「刷题」选择「到期复习」。默认按域轮换，也可选最早到期或兼顾多域。一次获取最多 5 题。无卡时只提示空队列。计划在当前页面内存中保留，退出、切线程或改模式会清空。
2. `GET /api/review/plan?thread_id=…&order=balanced` 由 FastAPI 验证归属，再用登录身份请求 `/internal/review`。也支持 `order=oldest` 和 `order=mixed`。后者保留最早四题，第五题优先选还未覆盖的域中最早到期的题，最多比原第五题晚到期 24 小时。复用趋势连接池，同进程共享 4 个请求名额。
3. [MySQL 查询](src/main/resources/review.sql)在同一语句中核实归属、排除未来卡、缺题、待审和重复题。窗口函数给每个域按时间、累计错次和题号排序。每批总共只有 5 个位置，三种策略都遵循域内顺序，补域时也只考虑未选域的第一题，因此每域保留前 5 张就够了。数据库只向 Java 返回候选元数据。
4. [Java 排程器](src/main/java/com/cisp/analytics/ReviewPlanner.java)将候选放进一个全局队列或多个域队列，按轮取队首。FastAPI 以当前题库再过滤无效项目，排除标准答案、解析。若题库变更使候选无效，这一批可能不足 5 题。
5. 通过原 `/quiz/answer` 提交。新版复习页把 Java 返回的到期秒 `due` 原样作为 `expected_due` 传回。先重放已有回执，再在线程写锁内检查新提交的卡仍到期且时间未变，条件不符返回 409 并提示重新加载。FSRS 和回执在同一事务中更新。普通练习不传该条件。到期秒相同的两个状态无法据此区分。

## 七天复习量预估

`GET /api/review/outlook?thread_id=…` 使用相同开关、会话校验及最小授权。[共用查询](src/main/resources/review-scope.sql)限定合格候选，[日期聚合](src/main/resources/outlook.sql)只返回当前已到期和七个自然日的新到期数。MySQL 不需要加载时区表。Java 以同一时刻计算北京时间边界，按当天结束时能够复习估算。

[ReviewOutlook](src/main/java/com/cisp/analytics/ReviewOutlook.java) 比较从每天开始的剩余需求与可用天数，返回最低日容量和限制日期。每天未使用的额度不能留给以后。用户切换容量直接使用同一份预估。新作答可能改变未来安排。[算法说明、截图和演示](../docs/engineering-delivery/review-outlook-20261223/README.md)。

## 滚动升级

两个常驻实例、一次增加一个新实例时，所有新旧实例都按峰值 3 预留连接。统计与目标账号各预算 3 条时，每实例各 1 条。总预算只有 2 条时先减少重叠实例数，或经授权调整预算。仅给新进程设置峰值无法收回旧进程持有的连接。

1. Java 设置 `ANALYTICS_ROLLOUT_ENABLED=true` 启用管理接口，默认关闭。仅限回环管理客户端使用原有 `X-Analytics-Key`。勿向公网代理管理路径。
2. 新实例接流前请求 `GET /internal/rollout/ready`，确认返回 200 和 ready=true。该检查访问趋势池和已启用的目标池，验证查询权限，并用普通 `EXPLAIN INSERT` 检查目标写入列权限，不产生新回执。连接繁忙或排空时返回 503。不要把瞬时就绪失败当作进程死亡。磁盘、锁等待和实际事务提交仍需另用授权测试账号验证。
3. 用稳定的本机代理将新流量切至已就绪节点，然后对旧实例调用 `POST /internal/rollout/drain`。重复调用安全。旧节点拒绝新业务，原有请求可继续。检查 draining=true 且 inFlight=0 后才停止进程，在 MySQL 确认连接已释放，再替换下一实例。若计数未归零则等待并排查。
4. 排空不可逆，若要回退，切回其他就绪实例，或重新启动原版本并复查。未支持排空的历史版本应先在代理摘流并核实在途请求结束。[隔离演练](../docs/engineering-delivery/mysql-rollout-20261226/README.md)。

## 可选的双入口切换

默认仍使用单一回环端口。对同库、同密钥、同功能配置的两个受信任本机入口，先完成两端 Java 更新并启用滚动管理，再给 FastAPI 增加不同的 `ANALYTICS_STANDBY_PORT`。例如主入口 `ANALYTICS_PORT=9071`，备用 `ANALYTICS_STANDBY_PORT=9072`。两个端口可以直连不同 JVM，也可用独立回环代理。确保每个入口的检查和业务指向同一实例，代理不重试 POST，不改写状态码，保留以下响应头。不要公开管理接口。不能把两个端口都放在同一个会被停掉的代理进程上。

- 每个 FastAPI worker 在首次接流和切换前验证就绪。启用目标功能时还要求 `X-Analytics-Goals: true`。检查只带服务密钥，不携带用户身份。检查成功只反映当时的状态，不会定时轮询已接流节点。代理改指向前仍须先检查新节点。
- 连接故障、502、504 或带 `X-Analytics-Draining: true` 的 503 会暂时摘下该入口。冷却 2 秒后由请求触发一次主入口检查，检查期间其他请求可继续走备用。无可用入口时返回 503。普通业务 503、限流、鉴权或版本冲突不触发转发。
- 接流后，Java 仅对 MySQL 授权拒绝（1044、1045、1142、1143）或 SQLState 类 08 的连接异常，在内部 503 加 `X-Analytics-Dependency: mysql`。代理应透传，FastAPI 不对外返回该头。目标池繁忙、单纯借连接超时、锁等待和死锁不触发此规则。旧 JVM 或丢弃标记的代理仍沿用普通 503 行为。
- 单个 worker 在同一次接流中，按方法和内部路径计数。30 秒内连续两次带标记失败后，下一次请求重新检查就绪。其他路径的成功不清除该记录。优先使用已通过检查的主入口，主入口不可用才探测未在冷却中的备用。两端都失败时从本轮探测结束起冷却 2 秒，默认期间快速返回 503。各 worker 独立计数。详见[接流后故障演练](../docs/engineering-delivery/mysql-runtime-20261227/README.md)。
- 每次最多访问两个业务入口。GET 可以切换一次。POST 仅在连接尚未建立时允许切换。若发送后丢失回执，使用**相同的提交号、版本和内容**重放，避免将旧操作当成新目标。反向代理自身也应关闭写重试。
- 回退到单入口时，先确认主入口健康，再移除备用变量并重启 FastAPI。旧 JVM 缺少能力响应头，启用目标时不能作为双入口的接流对象。此功能不处理整机故障或数据库主从切换。[故障验证](../docs/engineering-delivery/mysql-proxy-20261227/README.md)。

### 可选的趋势只读降级

默认关闭。启用双入口和目标功能后，在 FastAPI 设置 `ANALYTICS_TREND_FALLBACK=true` 并重启。代理须保留就绪响应的 `X-Analytics-Trends`、`X-Analytics-Goals`、原始状态码和 JSON。Java 先在读池执行实际趋势查询，再检查目标池。读检查通过但目标检查失败时，完整就绪仍返回 503。未排空且两个能力头均为 true、响应体明确包含 `ready=false` 和 `draining=false` 的节点可临时承接趋势。缺失信号时保持严格准入。

优先使用完全就绪的节点。没有这样的节点时，仅允许已通过上述检查的入口处理 `GET /internal/trends`，仍执行用户身份及线程归属校验。目标保存、历史、计划和预估继续返回 503。冷却后由下次请求重新检查。撤掉该变量并重启 FastAPI 可恢复严格行为。

每个 worker 仍独立发送 HTTP 探测。同一 JVM 只合并时间重叠的数据库检查，不跨实例共享结果，不缓存已完成的检查。两个入口都不可用时，一轮最多有 2 × worker 数次就绪请求。连接预算应按未发生合并的情况配置。[三进程演练与限制](../docs/engineering-delivery/mysql-trend-fallback-20261227/README.md)

## 多实例连接预算

可选启动参数。以两个同时在线的 JVM、统计账号总共分配 4 条、目标账号总共分配 2 条为例，两个进程均设置以下变量。

```ini
ANALYTICS_PEAK_INSTANCES=2
ANALYTICS_READ_CONNECTION_BUDGET=4
ANALYTICS_GOAL_CONNECTION_BUDGET=2
```

每实例实际池上限取原配置和对应账号总预算除以峰值实例数向下取整的较小值。该例每实例统计池 2、目标池 1。未配置预算时保留原行为。启用后必须提供峰值和读预算，启用目标时还要给出目标预算。每个启用的池若分不到一条连接则启动失败。

按滚动升级时新旧进程并存的最大数量设置峰值。手动核对账号限制和 MySQL 总上限，预留 Python、维护和其他服务的连接。配置不修改数据库限额，不能自动识别超出预估的副本。预算按进程静态分配，空闲份额不会动态借出。[实测与限制](../docs/engineering-delivery/mysql-replicas-20261226/README.md)。

## 保存每日目标（独立开关）

### 故障排查

如果 MySQL 进程异常退出，先检查应用存活与主库就绪，再用自有测试账号读取趋势、七天预估和目标历史。主库就绪后 Java 连接仍可能正在恢复。原先保存过目标的线程若出现 goal=null，应等待目标可读再确认版本。提交结果未知时，复用原提交号及完整请求，避免改用新号覆盖别处的修改。出现 409 时停止重发，按当前版本重新确认。

[单机中断与恢复实验](../docs/engineering-delivery/mysql-recovery-20261224/README.md) 通过测试脚本自动初始化临时目录。脚本不会接入正在运行的数据库。只在测试进程中使用强制退出，切勿对业务实例执行。

- 内部 `GET /internal/review/goal/pool` 只接受现有服务密钥头 `X-Analytics-Key`，目标未启用返回 404。FastAPI 不代理此路径。采样 Hikari 的 active、idle、waitingForConnection 以及 Java 准入队列 queued。rejectedReads 与 rejectedWrites 是本进程自启动起的准入拒绝次数，未包含 FastAPI 拒绝和执行中的 SQL 错误。采样值独立读取，不能当作同一时间点的原子快照。
- 多进程与连接池配额：Java 读池由 `ANALYTICS_READ_POOL_SIZE`（默认 4）、目标池由 `ANALYTICS_GOAL_POOL_SIZE`（默认 2，允许 1–32）配置；FastAPI 每进程在途名额由 `ANALYTICS_MAX_IN_FLIGHT`（默认 4）和 `ANALYTICS_GOAL_MAX_IN_FLIGHT`（默认 2）配置。若 FastAPI 启动 `W` 个 worker，应确保 `W * ANALYTICS_MAX_IN_FLIGHT` 与 `W * ANALYTICS_GOAL_MAX_IN_FLIGHT` 匹配对应 Java 连接池与 MySQL `max_connections` 预算，否则跨进程争用会削弱单进程内的慢写隔离效果。每日目标容量 `capacity` 上限为 `10000`；上游返回 `400` 或 `404` 时原样映射为 `400`/`404` 并携带 `Cache-Control: no-store`，不再伪装为 `503`。
- `003_review_eligibility.sql` 与 `004_review_pending.sql` 使用 `SQL SECURITY DEFINER` 视图。运维中变更、重命名或删除视图创建者账号（definer）会导致视图访问报 MySQL `ERROR 1449`，须提前重建视图并同步校验最小列权限。
- 目标池满时，预估仍展示试算，goal 为 null，历史读取返回 503。Java 写入最多等待 300 ms 获取准入许可，事务与重复键回执查询共用一次许可。目标连接的 InnoDB 行锁与元数据锁会话等待各为 1 秒，取连接上限 1 秒，驱动读超时 2.5 秒，事务超时 3 秒。各阶段上限不能推导出端到端延迟保证。
- 遇到 503 先核实当前目标，保留同一提交号和原内容以便手动重试。Retry-After 是建议间隔，服务器不自动重发写入。版本冲突返回 409，需要刷新后确认。[复现实验](../docs/engineering-delivery/goal-resilience-20261224/README.md)。

每次保存以 `FOR SHARE NOWAIT` 校验线程归属。排他锁占用时返回 503，原提交可以使用同一提交号重试。版本或提交内容冲突才返回 409。[两条连接被占满的复现和双 JVM 验证](../docs/engineering-delivery/goal-contention-20261223/README.md)。

七天计划默认只提供试算。在获批的 MySQL 8 实例中审核 [005_review_goals.sql](mysql/005_review_goals.sql)，核对线程主键的类型和字符集。表与权限不自动创建。既有分析身份保持只读。额外为专用账号配置以下权限。

- `threads` 的 `id,owner_user_id` 两列可读。
- `review_goal_revisions` 的 `thread_id,version,submission_id,capacity` 四列可读和插入，`created_at` 只读，不需要更新或删除。已启用旧版本的实例需要先补齐时间列的读取权限。

两端均需启用到期复习及 `ANALYTICS_GOALS_ENABLED=true`，仅在 Java 进程设置 `ANALYTICS_GOAL_USER`、`ANALYTICS_GOAL_PASSWORD`。目标账号使用同一 JDBC 地址和独立 HikariCP 池，最多两条连接。回退时关闭目标开关并重启，保留历史。配置错误时不应复用分析账号。

`POST /api/review/goal` 接收 thread_id、expectedVersion、capacity、submissionId。容量 0 表示恢复默认，版本从 0 开始，成功后加一。网络异常用原请求体和同一提交号确认。409 时刷新并让用户确认，禁止自动覆盖。目标存储不可用时七天预估仍可展示。保存容量只改变预估默认选择，不限制实际练习。

[版本并发、回执与回滚实测](../docs/engineering-delivery/review-goals-20261223/README.md)。

通过 `GET /api/review/goal/history?thread_id=...` 查询最近五次变更，时间戳以秒计。下一页用响应的 `nextBefore` 作为 `before`，为空时结束。服务端按线程与版本主键逆序读取，最多取六条。恢复操作把旧容量和当前计划的版本号一起提交，成功后产生新版本。期间发生并发写入时，用户需要重新确认。[翻页及历史恢复实测](../docs/engineering-delivery/goal-history-20261223/README.md)。

## 从仓库根目录复现

准备已安装 CI 依赖的 Python 3.11、JDK 21（设置 JAVA_HOME）、Maven、Node.js、Playwright Chromium、PATH 内的 MySQL 8.0.44 服务端程序。可设置 PLAYWRIGHT_EXECUTABLE_PATH 指向本地 Chrome。无需现成数据库、模型密钥或私有课件。

```sh
mvn -B -ntp -f learning-analytics/pom.xml verify
npm ci --ignore-scripts --no-audit --no-fund
npx --no-install playwright install chromium
python -B -m tests.mysql_analytics_e2e
python -B -m tests.mysql_review_policy --output policy-run.json
python -B -m tests.mysql_analytics_mix --output mixed-run.jsonl
python -B -m tests.mysql_analytics_smoke --output mysql-run.json
```

[集成测试](../tests/mysql_analytics_e2e.py)使用新的临时目录、随机端口和短期口令，校验数据目录，创建最小列权限账号。可将 QA_SCREENSHOT_DIR 指向已有空目录，QA_TREND_AGGREGATES 指向新 JSON 文件。脚本结束后关闭本次创建的服务。[基准](../tests/mysql_analytics_smoke.py)独立启动第二个临时实例，输出路径不可已存在。仅在一次性合成库还原 FLOAT 列。

## 接入条件

核心 Alembic 版本为 `d5e6f7a8b9c0`。启用前在获准的 MySQL 库单独审核[可选变更](mysql/001_attempt_window.sql)。先核对列类型与同名索引，已是 DOUBLE 时可跳过 ALTER，已有等价索引时避免重复创建。DDL 可能重建表或等待锁，应先验证备份与恢复并安排维护窗口。已有 FLOAT 精度损失无法通过修改类型修复。停用时先移除 FastAPI 的 ANALYTICS_PORT 并重启，再停 Java，保留 DOUBLE。删除索引需单独评估与批准。仓库不会自动在现有库执行变更。

| 进程 | 环境变量 | 用途 |
|---|---|---|
| 两者 | `ANALYTICS_PORT`、`ANALYTICS_TOKEN` | 同一回环端口及至少 32 字符的随机 ASCII 密钥，外部注入 |
| FastAPI | `DATABASE_URL` | 已完成迁移并导入授权数据的 MySQL |
| Java | `ANALYTICS_JDBC_URL` | 同一库的 JDBC 地址，正式连接配置受信任的 TLS 和服务器身份验证 |
| Java | `ANALYTICS_DB_USER`、`ANALYTICS_DB_PASSWORD` | 独立只读账号，勿复用写账号 |

只读账号所需列为 `threads(id, owner_user_id)` 和 `learner_attempts(thread_id, domain, correct, attribution_status, profile_applied, answered_at)`。配置后使用 `java -jar learning-analytics/target/learning-analytics-1.0.0.jar`，按主项目说明启动 FastAPI，登录选择线程后进入「刷题」。集成测试的临时自签名配置仅限隔离回环测试。
