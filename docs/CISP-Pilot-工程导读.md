# CISP Pilot · 自评和实际作答冲突时怎么办？

[3 分 10 秒演示视频](engineering-delivery/resume-baseline-20261213/CISP-Pilot.mp4) · [全部实验与失败轮次](engineering-delivery/resume-baseline-20261213/README.md) · [诊断实现](../quiz/diagnosis.py)

## 同样十二题，谁没被问到？

打开[交互诊断实验](engineering-delivery/diagnostic-coverage-20261220/diagnostic.html)，选复核、稳定、自评错两域，点击「信息安全管理」。这个域是 802 名模拟学生的真实弱项，固定顺序下没有一人得到两次检验，会话换序后有 326 人。再看整体召回率，35.74% 和 35.81% 的差异不足以证明识别能力提高。最后回到首轮，说明为什么第一批样本尚不能排除召回下降 3 个百分点的风险。

实现见 [quiz/diagnosis.py](../quiz/diagnosis.py)。复核序列在会话内保持稳定，客户端不能提交策略。自评错误率、触发跨域探测的条件和题库供给共同限制了诊断效果。[原始曲线和判断标准](engineering-delivery/diagnostic-coverage-20261220/README.md)可离线复算。

## 在干净检出上跑一遍

Linux、Python 3.11.15，使用独立虚拟环境。在仓库根目录执行。公开演示不需要课程文件、私有题库或付费密钥。

```bash
python -m venv /tmp/cisp-demo-env
source /tmp/cisp-demo-env/bin/activate
python -m pip install --require-hashes -r requirements-build.lock.txt
python -m pip install --no-build-isolation --require-hashes -r requirements-ci.lock.txt
export PYTHON_DOTENV_DISABLED=1
python -B -m tests.eval_diagnostic_policy --version 7
python -B -m tests.demo_replay "$(mktemp -d)/run"
```

最后一条命令复制应用白名单并生成合成库，验证 4 并发、重启、原回执重放与跨账号拒绝后关闭服务。指标保存在新目录的 run/metrics.json。交互演示可进入该次输出的 run/app，用以下命令启动。只使用合成练习与诊断，问答依赖单独配置。

```bash
PYTHON_DOTENV_DISABLED=1 DATABASE_URL='' MYSQL_PASSWORD='' CISP_DB_PATH="$PWD/data/cisp_qa.db" \
REDIS_URL=redis://127.0.0.1:1 ENABLE_DENSE_RETRIEVAL=false CISP_PUBLIC_ORIGIN=http://127.0.0.1:9528 \
python -m uvicorn server:app --host 127.0.0.1 --port 9528
```

打开 http://127.0.0.1:9528，注册本地测试账号，创建会话，选择「刷题 → 入门诊断」，勾选两个知识域。前四题至少三题正确时观察第 5 题，随后故意答错一题观察复核。合成库每域仅两题，用完会触发回退。视频取自合成浏览器操作截图，配有无声图文讲解。

## 三条源码路径

```mermaid
flowchart LR
  U[浏览器] --> HTTP[FastAPI 与会话所有权]
  HTTP --> QA[LangGraph 问答]
  QA --> R[向量与 BM25 融合]
  R --> P[父文档去重与特征重排]
  P --> E[证据及输出约束]
  E --> A[带引用回答或拒答]
  HTTP --> D[入门诊断]
  D --> S[事务与提交回执]
  S --> B[掌握度与证据量]
  B --> D
  B --> T[练习或导师追问]
```

### 诊断为什么要复核自评？

[选域与停止](../quiz/diagnosis.py) · [七轮对照](../tests/eval_diagnostic_policy.py)

```mermaid
flowchart TD
  A[双域 12 题] --> B[两个焦点域交替各测两次]
  B --> C{至少三题正确?}
  C -->|否| D[原焦点域策略及周期控制题]
  C -->|是| E[探索未选域]
  E --> F{首次答错?}
  F -->|是| G[同域复核 平局时再测]
  F -->|否| H[计算剩余题量]
  G --> H
  H -->|控制题不足六道| E
  H -->|可成对复核| I[回到首轮较弱域]
  H -->|仅剩一题| J[验证首轮全对域]
```

图中每次作答后均先检查停止条件和题目可用性。其他题量或自评域数量继续使用原策略。固定知识域顺序存在顺序偏差，每域供题量与用户真实误区会影响表现。

```mermaid
flowchart LR
  X[提交答案] --> Y{已有相同提交?}
  Y -->|是| R[返回原回执]
  Y -->|否| W[事务内记录作答]
  W --> M[按域汇总答对数和尝试数]
  M --> Q{至少两次?}
  Q -->|否| L[证据不足]
  Q -->|是| P[平滑掌握度低于 0.6 时判弱]
```

域级平滑估计为（答对数 + 1）/（作答数 + 2）。一次答错时估计为 1/3，证据仍不足。再答对一次时为 2/4，符合当前判弱条件。该规则与长期复习卡分别维护。

[第七轮模拟结果](engineering-delivery/resume-baseline-20261213/diagnosis-v7.json)中，种子 5200–6199 每个场景共 1,000 名模拟学生，每人十域中两弱。波动作答且自评两域全错时，弱域召回从 0 到 21.9%，平均多问 2.142 题，误报从 4.4375% 增至 6.8375%。自评准确时，召回从 75.8% 降至 73.05%。面试重点是这个取舍，不能据此声称提高考试通过率。

### 为什么首条相关结果靠前，证据却变少？

[融合](../retrieval/hybrid.py) · [排序和折叠](../retrieval/rank_features.py) · [分组证据](engineering-delivery/resume-baseline-20261213/replay-v3.json)

历史 100 题的缓存回放中，融合、重排、版本折叠三组 Hit@5 都是 98%。重排把 MRR@10 从 0.89767 提高到 0.94444。加入同标题版本折叠后，父文档 Recall@5 从 97.5% 降至 87%。少掉的 21 条来源中，20 条仍有单页包含所有必要术语。术语共现无法证明语义等价，需逐条裁决。仅在有授权本机资产时运行 `python -B -m tests.eval_cached_retrieval`，只读缓存，不生成向量。

[后续同题消融](engineering-delivery/evidence-recovery-20261214/paired.json)中，保留跨版本证据后，历史 100 题 Hit@5 仍为 98%，父文档 Recall@5 从 87% 到 90%，前五覆盖所有标注来源的题数从 76 到 82。代价是本机缓存回放 P95 从 3.74 升到 5.76 毫秒。仅重排、未折叠时 Recall@5 为 97.5%，因此改进只相对于旧折叠策略成立。

### 引用为什么还要查到行

运行 `python -B -m tests.demo_course_guard`。这个[合成示例](../tests/demo_course_guard.py)的手册只有两行。第一行规定蓝组九时提交，第二行规定绿组十时提交。选段器选了第一行，解释却把第二行的时间安到了蓝组。引用编号和页码都能核实。

[应用入口](../agents/course_evidence.py)在渲染时逐问项检查解释。[渲染器](../scripts/course_excerpt_answer.py)去掉空白，找出说明中出现在未选行、却没有出现在所选行的连续六字片段。命中后只展示对应原文和出处，保留条件限定并记录事件。关系问项要等独立核对完成后再检查。非法选段依然会被拒绝。

这一检查可能误伤常用语，也可能漏掉改写或只改一个数字的错误。以下结果使用不同分母。

|环节|观察|局限|
|---|---|---|
|[标题排序](engineering-delivery/flash-retention-20261215/identifier.json) · 187fac6|保护正文中精确的字母数字术语，10 题中目标页进入前六的题数由 9 增至 10|只改动 1 题，另两组历史 80、100 题的平均召回不变|
|[回答检查](engineering-delivery/flash-retention-20261215/guard.json) · 5eaae94|同一批已曝光题中有 3 题触发原文降级，另 7 题输出逐字一致|命中表明有文字重合，不能据此认定 3 题都有事实错误|
|[评审校准](engineering-delivery/flash-retention-20261215/judge.json) · 5eaae94|24 个合成样例中，原评审放过了未经证实的考试频率断言。候选评审完成 23 个，均符合预设标签|1 项 HTTP 522，候选未通过完整验收。可用 `python -B -m tests.eval_course_judge` 离线重算|

### 如何证明重复提交没有重复更新？

[事务入口](../storage/submissions.py) · [实验脚本](../tests/demo_replay.py) · [逐请求延迟](engineering-delivery/resume-baseline-20261213/receipt-benchmark.json)

先验证 HTTP 回执内容一致，再查 SQLite 实际作答数。8f0be5e 的 Windows 单进程合成运行中，88 次提交得到同一回执，作答记录只有一条，另一个账号两次均收到 404。重启前后各 40 次预热后重放的 P95 为 30.29 和 36.975 毫秒。该结果不覆盖跨主机部署或模型生成延迟。

## 简历与面试使用边界

### 两分钟演示顺序

1. 打开[离线回放](engineering-delivery/qa-splits-20261219/walkthrough.html)，选择第 40 题。系统召回了标注来源，也选中了该页，却少选了一行关键限制。去掉缺乏选段支持的说明后，答案不再完整。这是检索命中、引用身份和答案支持性三项指标需要分开看的原因。
2. 切换到第 97 题。为避免漏掉续行，实验曾尝试补入紧邻原文。第一次同模型评审给出更高分，再次评审时结论翻转。在合成案例中，下一行还可能换了主体，因此未启用该方案。当前页面会提示用户核对保留的引文。
3. 切换到“热读优先”，说明如何避免先跑的请求承担全部预热成本。每轮用相同的 96 个问题和固定模型回执，成功请求单算延迟，失败保留在总请求数中。

原始材料留在本机。公开代码可核查[检索与选段](../tests/eval_qa_windows.py)、[评审配对](../tests/eval_qa_verdict.py)、[浏览器出处](../tests/browser_structured_sources_e2e.cjs)及[HTTP 实验](../tests/eval_qa_http.py)。从公开汇总重算无需密钥，重放真实问题则依赖本机私有资产。

### 为什么选段协议要动态声明编号，还要隔离 Java 慢写入？

1. **编号选段协议（14/15 拒绝归因与离线修复）**：[12 月 20 日配对实验](engineering-delivery/selection-contract-20261220/README.md)中，7 个原失败样例有 6 个恢复可渲染，第 35 题仅 1 个子句却多输出了 `"2": null`。根因假设指向系统提示中写死的“两项示例”。[agents/numbered_selection.py](../agents/numbered_selection.py) 已改为在用户消息动态声明必需编号键集合、移除固定两键示例，同时保留 `bind()` 严格拒收多余键的 fail-closed 契约；[scripts/course_excerpt_answer.py](../scripts/course_excerpt_answer.py) 的 `COURSE_COMPOSED_PARTS_SYSTEM` 也同步并入字段级 `COURSE_SELECTION_EMPTY_RANGES_BAN`。该修复目前仅通过离线单测，真实模型复测待新冻结批授权。
2. **Java 21 / Spring Boot + MySQL 8 统计、排程与连接池隔离（默认关闭）**：[learning-analytics/](../learning-analytics/README.md) 以独立只读连接池（`ANALYTICS_READ_POOL_SIZE`，默认 4）和独立目标写池（`ANALYTICS_GOAL_POOL_SIZE`，默认 2）接入 MySQL 8，经 [storage/trends_http.py](../storage/trends_http.py) 鉴权代理，避免把浏览器 Cookie 或用户 ID 透传到上游。核心验证包括：
   - **索引与翻页**：6 万行合成作答 7 天查询 P95 `47.28 → 0.98 ms`（扫描行 `56,470 → 506`），2 万行目标历史主键游标翻页读取 `19,906 → 6` 行；
   - **并发与隔离**：目标保存用 `FOR SHARE NOWAIT` + 公平信号量 + 会话级 `innodb_lock_wait_timeout=1` 隔离慢写，120 批交替负载（360 次读 / 120 次写）下满载时普通趋势、计划、预估仍全部返回 200；
   - **进程崩溃恢复**：在提交前强制终止一次性 MySQL 子进程，恢复后只保留已提交第 1 版、回滚未提交第 2 版，原 Java 与 FastAPI 会话无需重启即可通过原提交号安全重放（[详细记录](engineering-delivery/mysql-recovery-20261224/README.md)）。
   - **边界**：默认关闭，未迁移默认业务库 `data/cisp_qa.db`；多 worker 部署需按进程数对齐 `ANALYTICS_MAX_IN_FLIGHT` / `ANALYTICS_GOAL_MAX_IN_FLIGHT` 与 Java 池大小；默认 Python Docker 镜像不包含 JVM，双服务编排见 [docker-compose.yml](../docker-compose.yml) 的 `analytics` profile。

### 结果缓存怎样影响用户等待时间？

运行 `python -B -m scripts.qa_scorecard` 可重算[分项实验](engineering-delivery/qa-splits-20261219/README.md)。先看缓存读路径。Redis 不可用时，旧内存实现读取一个键就扫描所有键。改为读取时只核对当前键、写入时定期清扫。在本机 3 万个合成背景键和 100 道历史题下，三轮单线程热检索 P95 中位数从 1.103 降到 0.0738 毫秒，完整结果指纹一致。写入时清扫仍可能暂时阻塞其他请求。

再看经过鉴权、LangGraph、SSE 和 SQLite 的回环 HTTP。固定已保存的模型响应后，同一批 96 题冷热各跑三轮，成功请求的首字 P95 中位数分别为 42.476 与 34.400 毫秒。每组 89 次完成，7 次模型选段违约，按同模型评审有 80 题满足严格标准。这里比较的是新实现的冷热状态。线上生成时间、真实并发用户和跨进程缓存要分别测量。

### 如何证明倒排索引值得做

先打开[公开检索实验](engineering-delivery/retrieval-lab-20261220/lab.html)。选第 16 题，屏蔽「员工」后培训条款从第二升到第一。再重置并屏蔽「培训」，同一目标掉到第四。索引专门为中文查询增加了双语检索元数据，它不能替代英文原文作答。32 题的 205 次逐词屏蔽中，有 5 题至少一次掉出前二。用 `python -B -m scripts.public_retrieval_lab` 可直接复算。

原实现对每个查询扫描全部文档。语料固定时，BM25 中每个词对每篇文档的贡献也固定。构建时把这些贡献按词排进连续数组，查询时只累加命中的文档。保留查询中的重复词和加法顺序，以免出现浮点差异。第一版用 Python 元组，索引分配翻了一倍。改成整数文档号和双精度权重后，预分词索引构建后持有的分配从 5.26 降至 3.50 MB，代价是构建中位时间增加 107 ms，峰值略升。

[180 道历史题及 1152 次接口回放](engineering-delivery/selection-contract-20261220/README.md#http-实测)逐题检查排名、分数和最终响应。正文检索 P95 从 8.55 ms 到 1.49 ms，整条本机 HTTP 未命中缓存时从 113.08 到 96.58 ms。命中时绕过检索，P95 从 84.50 升到 90.29 ms。两条路径都使用固定模型回执。运行 `python -B -m scripts.postings_scorecard` 可用匿名计时重算。

可据个人实际职责选用以下项目描述。提交历史、模拟实验与个人独立贡献应分开说明。

- 参与 CISP 智能学习系统开发，围绕自评偏差设计跨域复核实验，按误报、召回及题量对比七轮诊断策略。
- 将 BM25 全表扫描改为紧凑倒排索引，180 道历史题两路检索结果逐字段一致，固定回执的本机 HTTP 回放中，缓存未命中请求的 P95 从 113 ms 降至 97 ms。
- 通过混合检索消融与来源级追踪，定位前五命中率保持 98% 时不同版本页面折叠造成的召回损失。
- 为课程问答加入逐行证据检查，在 10 道开发题中识别出 3 道同模型双审未标出的解释越界风险，按问项回退至带出处的原文。
- 在合成 SQLite 环境验证并发提交、重启回放与账号隔离，检查 HTTP 回执和实际落库次数。
- 为可选学习统计与到期复习服务引入 Java 21 / Spring Boot 3.5 + MySQL 8 双连接池架构，完成 6 万行趋势覆盖索引优化（7 天 P95 `47.28 → 0.98 ms`）、2 万行主键游标翻页（`19,906 → 6` 行）、`FOR SHARE NOWAIT` 与信号量慢写隔离（120 批 / 360 读 / 120 写）及临时 MySQL 进程强杀恢复验证（默认关闭、仅合成数据）。
- 沿 100 道历史题追踪检索、证据选段与引用展示，定位前端截取前四条来源导致的漏链，在本机 Chrome 回放中将漏链响应从 19/93 降至 0/93。
- 将内存降级缓存的全表过期扫描改为按键读取和定期回收，3 万背景键下本机热检索 P95 的三轮中位数从 1.103 降至 0.074 毫秒，验证检索结果指纹一致。

尚未通过全部发布门禁。当前报告不提供生产容量、独立人工评测或真实学习收益证明。
