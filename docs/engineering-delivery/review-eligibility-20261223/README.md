# 复习队列与作答事务的归因一致性

## 运行前约定

基线 69e94ceedaabdea1975714beb80762a130730972，CI 51264241426 已通过。默认库 SHA256 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。MySQL 8.0.44 临时数据目录，Spring 只读身份，Python 写入端，合成用户与 demo 题，不接入原实例。无模型费用。账本 987/1001 可核验，未核对的 14 条与两项未知费用不消耗新预算。

复现输入固定为上一轮 stale_review 后的 demo-q-02-2。仅在临时库使该卡再次到期，读取排程后将全局归因由 confirmed 改为 probable。用原到期秒、选项 A 和两个不同提交号作答。分别观察响应、队列、作答记录数、回执数、FSRS 次数。

验收要求为两次都返回 409，作答、回执和卡片次数均无增量，重新排程不再选中。恢复 confirmed 后应可复习，成功提交和重放保持原语义。验证当前线程纠正可覆盖基础归因、其他线程纠正无效、待校准题跳过、旧库主标签规则和同域候选补足。普通练习继续允许处理未确认题。检查 Java 读账号不能读取答案和归因原始证据。保留 8 万张卡三策略回归和浏览器测试，不放宽门槛。

## 基线第一轮失败

SQL SHA256 181e745ba16617798707c12446edde6d67c12c295e3c845171f94494d30d940b，ReviewPlanner.java 817c1397f23a3cbcc4349d76358e5d11b8671dc81c58acacdf588e61fdd47a27，quiz/__init__.py e856a92adc51746d2ecbedb9edfac733437a1c76351c7926cdb841f0f0beef53。运行 python -B -m tests.mysql_analytics_e2e，A 两次为 422，计数 [3,3,3] 不变，但队列仍有该卡。demo-q-02-2 的 A 是错误选项，可能触发校准建档。保留原 A 输入，增设 B 正确选项两次，仍要求四个 409、零增量和空队列。

## 基线第二轮失败

同命令，AABB 响应 [422,422,200,200]，计数由 [3,3,3] 增至 [5,5,3]，队列仍有 1 张卡。A 触发校准建档但演示题的知识点未导入，报 knowledge_point_id must reference an existing knowledge point。B 两次都写入作答和回执，FSRS 没有推进。复习卡原时间值仍匹配，这是到期秒检查不足以识别的情况。

采用 MySQL 可合并视图将候选资格检查放在窗口排名之前，Spring 读账号仅获卡片投影，不获校准证据或纠正原因。事务侧在判分前复用有效归因与校准判断，原回执仍先返回。普通练习与校准流程不在此次变更范围。

## 同输入复测

8 项 Java 测试通过，MySQL 复现 AABB 四次均为 409，计数 [3,3,3] 保持不变，重取候选为 0。之前不同提交号并发仍是一胜一拒，Chrome 联调通过。排查时发现原校准查找只加载前 100 个待办并逐个解析知识点。以下追加一组第 101 个任务命中的边界，前 100 个均不关联目标卡。目标为读取计划和写入事务两边均排除目标，完成校准后放行。

## 第 101 项边界复现失败

同一临时环境追加 101 个待校准任务，当前线程纠正和其他线程隔离均通过。队列排除了目标，但提交结果 Calibration 101 200 [4,4,4]。原函数先加载 100 个任务，再逐条读取知识点，既有上限又产生多次查询。调整为 MySQL 条件筛选匹配任务后只取最早一个。SQLite 保留现有 JSON 兼容解析，取消人为截断。

## 通过与限制

复测 Calibration 101 409 [3,3,3]。跨线程纠正无效，当前线程纠正恢复候选，校准未完成时排除，释放后重放只入账一次。旧主标签的启发式和多主标签都被排除，唯一人工主标签保留。删除隔离同域队列的前五条归因，Java 正确补齐其后五题。读账号对原始卡表、校准证据、纠正原因、答案和题干的试读均被拒绝。旧校准函数的逐项知识点查询也已去除。Python 64/64，Starlette 弃用告警 1 条。Ruff 通过。

[执行计划、采样与首批输出](policy.json) SHA256 c7d391c4313659fd791c4d96adb0afb8b6104f8d29aeb7bcd6332c1a0e1864b1。原种子 20261223、8 万张卡增加 confirmed 快照以明确表示可计入画像，未改选题标签或独立参考；三策略 480 次通过。索引可见时稀疏 P95 为 1.194 ms，均匀半数到期 P95 为 3.952 ms，均为临时 MySQL 直查 30 次，不是接口延迟。均匀组空校准表的查找仍执行 250 次。下一步比较有待办时解析 JSON 的开销和逐线程预先展开的效果。

复现需 JDK 21、MySQL 8、Playwright 和 CI 依赖。依次在仓库根执行，输出用新文件名。

```sh
mvn -B -ntp -f learning-analytics/pom.xml package
python -B -m tests.mysql_analytics_e2e
python -B -m tests.mysql_review_policy --output policy.json
python -B -m pytest -q -p no:cacheprovider tests/test_public_http_receipts.py tests/test_submissions_store.py tests/test_trends_http.py tests/test_calibration_flow.py tests/test_calibration_profile.py tests/test_conservative_attribution.py tests/test_attribution_correction.py tests/test_review.py
```

本轮工作区 SHA256 分别为 review.sql 26bc31124988f8874d5bb8ee59f8d872bd0635387a1e89f6ddbfe6023cb4e2a9，003_review_eligibility.sql bce8afdfbec2409036fb59c1bd78f160cbbf9298f783fcc1f27f3658ba923b5a，ReviewPlanner.java 3d64760266d2727c4f5b1a62f097d0e5f52366f00b682a71f42a6be3a1fd557c，storage/repos.py 626c5ad34e34c76ab4df852f37b7d93122535706e0a332e828fbbbc84186a646，quiz/__init__.py 5ee3783eceb77339cfb27ac0f3850050f39a87c1144de3f93e9525863dc10c18。

默认库哈希未变，临时实例已退出。未部署。只保护携带 expected_due 的复习提交，不改变普通练习的校准路径。有效归因在两个已确认知识点之间变化时仍按当前有效知识点计分。视图需单独审核部署，旧权限集无法直接启用新版排程。
