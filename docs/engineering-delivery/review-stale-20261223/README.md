# 两个页面同时复习同一张卡

基线 105b8c527f818fef0f87f669d07e76ca0ac0117f。默认库 SHA256 为 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。使用临时 MySQL 和合成用户，不使用私有数据或模型。已有提交号去重保护网络重试，两个页面各自生成的提交号不同。假设同一到期快照可被重复消费。

冻结条件为前一轮 9 张卡完成 5 题后剩余的 demo-q-02-2。两个客户端任务同时提交相同选项、相同到期值和不同提交号。通过条件为 200 和 409 各一次，reps 从 1 到 2，两个新提交号仅一条回执，胜方原请求重试得到原结果，旧快照在再次到期时仍拒绝。普通练习继续允许主动重复。另用浏览器模拟冲突，须可以重新获取计划，不显示错误的作答反馈或得分。

## 失败复现

MySQL 8.0.44 临时实例，执行 python -B -m tests.mysql_analytics_e2e。加入断言后原代码失败，输出 Concurrent review [200, 200] reps 3 receipts 2。原接口忽略未识别的 expected_due，线程写锁保证了写入顺序，但第二个请求仍会对已更新的卡片执行一次新作答。

最小修复使用查询已取得的 DOUBLE due 作为快照条件。Java 传原始浮点到期秒给前端，提交时带回。按线程持锁复查回执，在首次提交路径验证当前到期值和是否已到期。普通练习不发这个字段。冲突返回 409，前端清掉旧队列并提示重新加载，不自动作答。

## 同输入复测与负例

- MySQL 8.0.44 联调结果为 Concurrent review [200, 409] reps 2 receipts 1。核对 learner_attempts 恰为 2 条（初始一次、胜方一次）。同一提交号重放返回原结果。将卡重新设为原到期秒加 0.125 后，旧请求仍被拒绝。重新读计划并提交新的小数时间成功。浏览器用拦截器把提交时间改为早一秒，经真实服务返回 409 后能清除旧题和分数并重新检查。原五题流程、服务异常和普通练习仍通过。
- Maven package 8 项通过。960 条排程输出 SHA256 与 [上一轮](../review-horizon-20261223/mixed.csv) 一致。Ruff 通过。pytest 沙箱内 14 项出现 setup 错误并报告缓存访问被拒，授权进程禁用缓存后 14 项通过，1 条 Starlette 弃用告警。默认库哈希不变，临时实例退出。
- 复现命令沿用 [服务环境](../../../learning-analytics/README.md#从仓库根目录复现)，先 mvn -B -ntp -f learning-analytics/pom.xml package，再执行 python -B -m tests.mysql_analytics_e2e 和 python -B -m pytest -q -p no:cacheprovider tests/test_public_http_receipts.py tests/test_submissions_store.py tests/test_trends_http.py。
- 工作区 SHA256 为 ReviewPlanner.java 817c1397f23a3cbcc4349d76358e5d11b8671dc81c58acacdf588e61fdd47a27，quiz/__init__.py e856a92adc51746d2ecbedb9edfac733437a1c76351c7926cdb841f0f0beef53，mysql_analytics_e2e.py f22a635bc9df822028aa2fb969e5acfa034a5c0271aba55562222a17c6737163。
- 边界为使用新版客户端、携带 expected_due 且成功更新到期值的复习。时间值不是唯一版本号，不能区分手动恢复完全相同的时间值。未带条件的普通练习沿用原语义。未加列或扩权。费用 ¥0。本地完成后核实对应 CI，下步检查题目归因变化使 FSRS 未推进的路径。
