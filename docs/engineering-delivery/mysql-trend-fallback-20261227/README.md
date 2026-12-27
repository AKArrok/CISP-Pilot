# 双端目标写入故障期间的趋势读取与探测成本

## 实验前冻结

- 源码 bf6a328e7dfd3198278b80d3aa837124cef7a93a，[上轮 CI](https://github.com/AKArrok/CISP-Pilot/actions/runs/52064562001) 成功。原 JAR SHA256 3615577c5adee75677f22223a22c7d8692713a058865387a74464ef45721066f。默认库 SHA256 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。只用新建回环 MySQL、临时账号和合成线程，无模型调用和费用。
- 保持双入口默认严格准入。显式设置 ANALYTICS_TREND_FALLBACK=true 后，在两个 JVM 共用的目标账号失去 capacity 列 INSERT 权限时，完整就绪仍为 503。沿用同一公开登录会话，四次同号保存均为 503，只有前两次转发，两个入口各检查一次。要求三次趋势返回 200 且与故障前内容一致，其他用户 404，目标历史、计划和预估不得透传。恢复后原号重放只新增一个版本。
- 只允许通过 Java 真实趋势查询检查、没有排空且能明确识别读能力的节点降级。旧代理缺少能力信号、读权限也被撤销、读池故障和排空均不得绕过。复跑默认严格模式的旧演练与回归。
- 另起 3 个独立 Python 路由进程，使用真实 HTTP、两个 JVM、每 JVM 每池一个连接。目标不可用时每进程连续请求 4 次历史，最多向每端各探测一次。恢复后同时触发主入口检查，预期 3 次 HTTP 探测，使用合成表的短暂写锁使读检查重叠。用 performance_schema 记录 trend_reader 的 SELECT 增量，检查能否将重叠探测合并为一次数据库检查。未重叠的检查不得缓存先前成功，排空优先。连接数仍为读写账号各 2。单独记录失败和实验限制。

## 基线失败

[首次记录](baseline.json) 中三次趋势全部 503。3 个路由进程在写权限缺失时发出 6 次 HTTP 探测，读账号执行了 6 次 SELECT。恢复时有进程抛出 httpx.TransportError，收集结果被中断。复跑只补记该异常为 unavailable，仍要求三个进程均成功。

[补记进程返回值](baseline-counts.json) 显示恢复阶段三个进程均不可用，主备各 3 次检查，SELECT 共 6 次。暂时不能归因于探测重叠。增加恢复前两端单独就绪检查与数据库错误码汇总，计数从单独检查之后开始。

[直接检查](precheck.json) 两端均 503，发生在进程同时恢复之前。读账号观察到 1143，补查临时账号的列授权及新连接是否能执行所需投影。

[列授权复查](columns.json) 记录了恢复后的六列，包括 domain。新连接执行 SELECT 列投影 LIMIT 0 仍收到 1143，报错点为 domain。此前的 denied_columns 字段实际只提取到表名，已移除。为隔离此夹具问题，后续仅当临时库已列出 domain 且新连接报 1143 时，重载临时实例权限并再次执行同一投影，成功后才进入多进程实验。应用不执行重载，不对现有实例做任何操作。

[验证权限后的基线](verified-baseline.json) 两端直接检查都返回 200。三个进程最终都得到响应，但有一次访问转到备用，主备共 4 次 HTTP 就绪检查，趋势账号执行 4 次 SELECT。写失权阶段三次公开趋势仍为 503。保留此版演练脚本做同输入复验。

## 修改

Java 将原就绪检查拆为顺序执行的趋势与目标两步。只有读查询通过且未排空才声明趋势能力。每 JVM 使用 FutureTask 共享正在执行的检查，授权逐请求校验，结束后下次请求重新查库。FastAPI 通过默认关闭的开关选择是否接受明确的只读信号，优先完整就绪节点。降级只匹配 GET /internal/trends，在下一轮检查前失效，不能转发保存、历史、计划或预估。

## 复验结果

[同输入复测](retest.json) · [默认严格模式回归](strict.json) · [启用与回退](../../../learning-analytics/README.md#可选的趋势只读降级) · [测试脚本](../../../tests/mysql_trend_fallback.py)

采用相同演练脚本，SHA256 为 3dfbfa21639dc2dbfbedb3b2c1884cd73eef155d63cc9370549a40604b910294。JAR 和 Python 文件哈希在各轮 JSON 内。两轮本机 MySQL 8.0.44 都在临时库核实读授权后执行了前述重载。

|验证点|实际观察|
|---|---|
|失去目标单列写权限|两端完整就绪继续返回 503，启用降级后的趋势从 3 次 503 变为 3 次 200，逐次比对内容。其他用户 404|
|隔离其他操作|4 次保存均 503，发出 2 次 POST，两端各探测一次。历史、计划、预估均 503 且未转发，表内只有原版本|
|再撤销读权限|冷却后两端各探测一次，公开趋势 503，无业务转发|
|3 个路由进程的故障期|12 次历史请求全部阻断。前后均有 6 次 HTTP 探测，趋势账号 SELECT 从 6 次变为 4 次。检查是否重叠受调度影响|
|3 个进程同时恢复|使用合成表锁使检查重叠。基线主备合计 4 次 HTTP 探测及 4 次趋势 SELECT。复验主入口 3 次 HTTP 探测、1 次趋势 SELECT，备用 0 次，三个进程都收到 200|
|恢复写入|同号写入两次，表内版本 1、2 各一行，异号旧版本 409。开始和结束时读写账号各 2 条连接|
|关闭新开关|旧代理演练通过。缺写权限的节点收到 0 次业务请求，公开趋势 503。丢回执不重发，恢复后版本 1 至 4 各一行|

Windows、JDK 21，离线 Maven 验证 28 项通过。Python 定向 48 项通过，1 条 Starlette 弃用警告。相关 7 个 Python 文件 Ruff 通过。实验后默认库哈希与开始时一致，仅原有两个 mysqld 在运行。

```sh
mvn -B -ntp -f learning-analytics/pom.xml verify
python -B -m pytest -q tests/test_analytics_failover.py tests/test_trends_http.py
ruff check config.py storage/analytics_failover.py storage/trends_http.py tests/mysql_analytics_e2e.py tests/mysql_rolling_upgrade.py tests/mysql_trend_fallback.py tests/test_analytics_failover.py
python -B -m tests.mysql_trend_fallback --output retest.json
python -B -m tests.mysql_proxy_failover --output strict.json
```

本机 Maven 使用 -o 和现有依赖缓存。输出文件须不存在。复现基线需使用本轮测试驱动与 bf6a328 的应用、JAR。多进程实验使用独立 HTTP 客户端和同一套路由逻辑，恢复阶段业务请求为不执行趋势 SQL 的池状态查询。SELECT 数量来自读账号的 performance_schema 累计计数差，仅反映趋势读检查，未计入写池探测。公开登录链路另用一个 FastAPI 进程验证。尚未验证生产吞吐、多机容灾或多进程完整登录链路。下一项可定位授权表与实际读取不一致的最小复现，比较不同 MySQL 版本的结果。未改变默认功能、题集、模型或发布门槛。
