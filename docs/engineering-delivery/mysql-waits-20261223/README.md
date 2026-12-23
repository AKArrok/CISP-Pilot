# 2026-12-23 · Java 趋势并发下的答题等待

## 冻结

基线 067ed4c5835e0a646fbd48bd9140b58b9a6bcfbd，与跟踪分支相同。[上轮](../trend-transport-20261222/README.md)表明连接复用改善趋势读取，但作答 P50 上升且 P95 差异不确定。默认库 SHA256 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。既有 MySQL 6140、8224 均不连接。费用账本 987/1001 可复核，14 份待查，两笔未知预留。开始额度 86%，仅合成临时库，0 次付费、0 私有外发。

**问题**　当两个趋势读取与四个答题请求同时开始时，增加的延迟主要来自工作线程调度、InnoDB 行锁，还是其他操作？

- 相同 Spring、FastAPI 与新 MySQL 实例。四账号各写一个键，四请求同线程重放一个键，两种负载分别有或无两个同批趋势请求。每种预热一次，之后每种 24 批，每轮轮换四组顺序。固定公开 demo 题集，每批轮换题号，线程独立。只在临时应用副本装测量钩子。
- 记录客户端总耗时、AnyIO 调用到进线程的合计时长、SQLAlchemy 游标时间、其中 FOR UPDATE 查询时间、写就绪检查时间。SQL 含网络和调度，FOR UPDATE 含正常查询时间。各项可能嵌套，不能相加或以分位数相减估算锁等待。另读实例级 InnoDB 行锁等待次数及毫秒差值，核实是否发生真等待。
- 先通过持有测试账号线程锁制造已知阻塞，确认计数与查询探针生效。所有批次要求 HTTP 200、同键回执一致、每个有效键的四表计数恰好增加一次。读取只能看到本批前或本批后记录。输出仅含匿名编号、计数与耗时。全部轮次及失败均保留。
- 主要看多账号写入与混合读写的答题 P50/P95、锁计数和工作线程调度。先测量，若有明确可剥离开销，再冻结改法和负例。

## 首轮与计时修订

[baseline.jsonl](baseline.jsonl) 已知阻塞计数 1 次、131 ms，FOR UPDATE 131.69 ms。重放仅写 72 次等待 576 ms，混合 71 次 509 ms。四账号两组行锁均 0 次，作答 P95 从 48.35 升至 54.92 ms。未见 AnyIO 限制器满载。原探针遗漏 Starlette functools.partial，ready 字段缺失，原控制台显示的 0 不能当实际耗时。修订为解包后单列 readiness、身份检查、CSRF 与作答函数墙钟，保持测试输入不变，强制检查各段均被捕获。

## 修订后基线与候选

[dispatch.jsonl](dispatch.jsonl) 的阻塞对照 121 ms，探针 121.72 ms。四账号仅写/混合 P95 分别 41.01/53.75 ms，线程派发 2.27/3.95 ms，就绪检查 9.76/24.31 ms，SQL 游标 16.33/16.54 ms，两组 0 次行锁等待。重放组分别 72/67 次等待。没有观察到默认 AnyIO 容量令牌耗尽，不能据此排除操作系统调度影响。

候选只改 schema_status 的 MySQL 路径。原先在 Engine 上枚举库内所有真实表，再独立取连接读取版本。保留真实表、当前库、精确名称和多版本校验，改成同一个连接内查询目标表元数据与版本，不缓存或放松任何写入检查。负例在隔离库临时移开版本表、恢复后写入过期版本，再还原，核实每个阶段的就绪和写入门。复跑同一负载，先看改动后就绪与答题尾延迟、实际元数据查询。如两轮有环境差异，以配对测量为主。

[targeted.jsonl](targeted.jsonl) 新路径四账号混合组就绪 P95 19.30、整体 50.93 ms，未出现行锁等待。临时移开版本表和写入过期版本均阻止写入且无回执，原表恢复后重新开放。浏览器、账户、故障验收通过。再做同进程 40 对，各 4 账号作答和 2 个统计读，交替先后。要求就绪中位与 P95 下降，答题 P95 无明显恶化，仍保留四表验证。

## 配对验收

[paired.jsonl](paired.jsonl) 在每个写请求上区分 SHOW FULL TABLES 与精确元数据查询，320 次均命中相应路径。40 对各有两个独立学习线程组，4 个合成用户各自写一个新键，同时有 2 个趋势请求。预热和正对照不计时。每条路径 160 个作答、80 个读取，回执、作答总数、画像、知识点和复习卡计数均一致。没有发生 InnoDB 行锁等待，也没有在派发前观察到 AnyIO 令牌用尽。

| 时间（ms） | 原路径 P50 | 单连接 P50 | 原路径 P95 | 单连接 P95 |
|---|---:|---:|---:|---:|
| 作答总耗时 |47.59|46.28|56.51|51.47|
| 写前就绪检查 |11.71|10.47|21.01|19.27|
| 工作线程派发合计 |2.61|2.56|4.02|3.99|
| FOR UPDATE 查询 |0.80|0.77|1.72|1.61|

按每批平均值，就绪检查 29/40 对更快，端到端 31/40 对更快。用 Python Random(20261223) 先就绪再总耗时，各 2000 次有放回重抽 40 对，合并每路径的 160 个作答，取最近秩 P95。新减旧的 P95 差值第 2.5% 到 97.5% 分位区间分别为 [−6.65, +0.59] 和 [−19.76, +0.86] ms。区间均包含零。保留改动的依据是去掉完整表清单和额外借连接，满足本轮门槛，长期尾延迟收益仍不确定。不能把全部延迟归因于行锁或调度。单实例、合成小题库，探针也有开销。未直接测量 GIL、事件循环或磁盘等待。

## 复现

按 [Java 服务说明](../../../learning-analytics/README.md)准备合成环境与 JAR，使用空输出路径。测量代码只在一次性副本执行。旧版基线实现见 [探针](../../../tests/mysql_wait_metrics.py) 的 legacy_schema_status。探针以请求上下文归属计时，原服务不接受实验开关或返回内部指标。

```sh
python -B -m tests.mysql_wait_probe --output verify.jsonl
python -B -m tests.mysql_wait_probe --paired --output compare.jsonl
python -B -m tests.mysql_analytics_e2e
```

原始字段 total、server、dispatch、sql、ready、catalog、locking、auth、csrf、answer 均为纳秒，wait_ms 为 MySQL 实例级计数差（毫秒）。每批的 four writes 列为请求记录，warm- 开头为预热。旧轮次无 listed/targeted 标签。默认库指纹不变，只见原有两个 MySQL 进程。

本机 `pytest -q tests/test_readiness.py tests/test_write_readiness_gate.py tests/test_server_lifespan.py tests/test_alembic_fresh_sqlite.py` 在隔离路径 25 通过，Starlette/AnyIO 一条弃用警告。Ruff 通过。storage/db.py、tests/mysql_wait_metrics.py、tests/mysql_wait_probe.py、tests/mysql_analytics_e2e.py 的工作区 SHA256 依次为 cd17faf6b1edf4c024dc35d9b2fefbf87c2afb68f65bdfeac29bee0d669f2dba、7c8110ef591ffd892e54a3e2802fde4f721ad0e5b975aef7cb830a428e82456f、ba8a3bc7abd8ed9f2612382d2a824a7f1651f5c0594bf499a4d8ac024cfb3faf、894528907780c3019142c8616c2daa80e128176a5fd83dc3c66a8f03f550a6d2。
