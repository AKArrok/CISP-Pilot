# 学习趋势服务

[单文件离线演示](../docs/engineering-delivery/java-mysql-20261222/demo.html) · [真实链路测试与执行计划](../docs/engineering-delivery/java-mysql-20261222/README.md)

刷题页按登录账号和当前线程查询近 7 / 30 个北京时间自然日。页面沿用原生 JS，FastAPI 处理登录、线程校验、作答及幂等，Java 21 + Spring Boot 3.5.14 提供独立的只读统计接口。数据仍由一个写入端维护。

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
- FastAPI 每进程最多 4 个在途趋势请求，超限快速返回 503。Java 连接池上限 4、取连接等待上限 1 秒、查询超时 2 秒。故障时可手动重试，主业务可继续。多实例环境需要另行评估总连接数。
- SQLite 或未同时配置端口、令牌时隐藏入口。选用同主机部署，独立容器的回环地址无法互通。默认 Python 镜像只包含前端和代理，没有启动 JVM。

Spring 初始化时先验证时间列为 DOUBLE，并以空标识执行实际只读查询以验证授权和连接。未达到条件会阻止统计服务启动，主应用仍可使用。HikariCP 保留 1 个空闲连接，上限仍为 4。旧 MySQL 需在批准的维护窗口升级精度后才能启动该服务。

FastAPI 在应用生命周期内复用到 Spring 的 HTTP 连接，每进程最多 4 条。每次独立构造请求，只传当前用户 ID 和服务密钥，避免转发客户端积累的 Cookie。[配对测试和端到端代价](../docs/engineering-delivery/trend-transport-20261222/README.md)记录了查询与答题延迟的差异。

## 从仓库根目录复现

准备已安装 CI 依赖的 Python 3.11、JDK 21（设置 JAVA_HOME）、Maven、Node.js、Playwright Chromium、PATH 内的 MySQL 8.0.44 服务端程序。可设置 PLAYWRIGHT_EXECUTABLE_PATH 指向本地 Chrome。无需现成数据库、模型密钥或私有课件。

```sh
mvn -B -ntp -f learning-analytics/pom.xml verify
npm ci --ignore-scripts --no-audit --no-fund
npx --no-install playwright install chromium
python -B -m tests.mysql_analytics_e2e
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
