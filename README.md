# CISP Pilot · 信息安全备考助手

[English](README.en.md) · [项目展示](https://akarrok.github.io/CISP-Pilot/) · [中文讲解 · 3:39](https://akarrok.github.io/CISP-Pilot/showcase/pilot.mp4) · [工程手册](REFERENCE.md) · [实验记录](EVALUATION_LOOP.md)

**对照课件核实回答，用诊断题检验自评，再把薄弱知识点排进复习计划。**

[![CISP Pilot，十个知识域的诊断覆盖](docs/showcase/cover.png)](https://akarrok.github.io/CISP-Pilot/)

**离线体验**　下载并解压仓库，用浏览器打开 [docs/index.html](docs/index.html)。可以切换诊断策略、检查引用、回放作答和观看动画，无需服务器、模型密钥或私人课件。GitHub 文件页只显示 HTML 源码。

## 同样最多十二题，谁没被问到两次？

你觉得自己最弱的是软件开发，实际短板却在信息安全管理。如果系统总按同一顺序复核，等轮到这个知识域时，题量可能已经用完了。

我们用同一批 4,000 名模拟学生比较两种顺序。他们的作答表现稳定，自评的两个薄弱域都错了。其中 802 人在信息安全管理上有弱项。

| 观察项 | 固定顺序 | 会话内固定的随机顺序 |
| --- | ---: | ---: |
| 这 802 人里至少被问到两次的人数 | 0 | 326 |
| 十域双题覆盖率的最大差距 | 66.50 个百分点 | 5.98 个百分点 |
| 整体弱域召回率 | 35.74% | 35.81% |

[![固定顺序与会话换序，逐域比较至少获得两题的比例](docs/showcase/coverage.gif)](https://akarrok.github.io/CISP-Pilot/engineering-delivery/diagnostic-coverage-20261220/diagnostic.html)

换序让不同知识域获得复核的机会更均衡。整体弱域召回率的配对差为 +0.075 个百分点，95% 区间为 [−0.985, +1.135]，仍不足以说明识别能力提高。换序默认关闭，真实学习效果尚未验证。

[交互实验](https://akarrok.github.io/CISP-Pilot/engineering-delivery/diagnostic-coverage-20261220/diagnostic.html) · [首次实验与复核](docs/engineering-delivery/diagnostic-coverage-20261220/README.md) · [匿名汇总](docs/engineering-delivery/diagnostic-coverage-20261220/confirm.json) · [诊断实现](quiz/diagnosis.py)

## 页码正确，解释为什么还会错？

> 合成手册第 3 页写着「蓝组每天九时提交日报。绿组每天十时提交日报。」

问蓝组几点提交，示例回答选中了第一行，却把第二行的「十时」写给了蓝组。页码检查会放过这个错误。[行级检查](scripts/course_excerpt_answer.py)发现解释借用了未选行的连续文字，撤下解释，保留原文和出处。它仍可能误伤常用语，漏掉改写。

在 **100 道已曝光历史题** 中，95 题召回标注来源，88 题选中该来源。程序撤下 23 题的可疑解释后，同模型严格评审通过数从 **87 降至 84**。7 题协议拒绝仍计入分母。独立人工验收尚未完成。

[逐题回放](https://akarrok.github.io/CISP-Pilot/engineering-delivery/qa-splits-20261219/walkthrough.html) · [合成反例](tests/demo_course_guard.py) · [评测方法与局限](docs/engineering-delivery/qa-splits-20261219/README.md)

## 从一次请求到一张复习卡

![会话校验后的两条路径，上方是问答与引用核验，下方是作答事务与可选的学习分析](docs/showcase/pipeline.svg)

| 路径 | 实现与可复查的结果 |
| --- | --- |
| [问答](agents/) | FastAPI 通过 SSE 返回结果。LangGraph 编排问答，[检索层](retrieval/) 用 RRF 合并 BM25 与向量结果。可在 [32 道公开题](https://akarrok.github.io/CISP-Pilot/engineering-delivery/retrieval-lab-20261220/lab.html)上逐个屏蔽词项，观察来源排名变化。 |
| [作答](docs/engineering-delivery/mysql-mixed-20261222/README.md) | 作答、画像、FSRS 复习卡和回执在一个事务内提交。本机合成实验第三轮，96 个提交号各并发提交 4 次，最终记入 96 次。回执写入故障时整笔回滚。 |
| [趋势](docs/engineering-delivery/java-mysql-20261222/README.md) | 6 万条合成记录，MySQL 7 天查询的访问行数从 56,470 降到 506，P95 从 47.28 降到 0.98 ms。批插千条的中位耗时从 15.12 升到 17.76 ms。本机单连接，写入不含提交。 |
| [复习](learning-analytics/README.md) | 可选的 Java 21 与 Spring Boot 服务查询趋势、编排到期卡片。用 [30 天模拟](https://akarrok.github.io/CISP-Pilot/engineering-delivery/review-horizon-20261223/lab.html)比较跨域覆盖和等待时间。 |

## 在本地复算

在仓库根目录用 Python 3.11 和标准库复算公开问答记录，不会发送模型请求。

```bash
python -B -m scripts.qa_scorecard
```

想实际答题，可按[合成演示步骤](docs/CISP-Pilot-工程导读.md#在干净检出上跑一遍)创建临时环境。完整问答需要另行准备有权使用的资料、索引和服务配置。详见[配置与测试](REFERENCE.md#快速开始)、[展示数据来源](https://akarrok.github.io/CISP-Pilot/showcase/sources.html)和[字幕](https://akarrok.github.io/CISP-Pilot/showcase/pilot.vtt)。
