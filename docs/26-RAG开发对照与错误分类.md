# RAG 开发对照与错误分类

本报告保留各日期的冻结执行记录。**截至2026-10-16：20案例检索代理对照与40份真实回答生成已完成，人工答案/引用质量及外部独立审核尚未完成。** 最新执行与逐组用量见文末“2026-10-16：开发评测交付汇总”；准备阶段的未授权/未执行表述是当时状态。

2026-10-07，M5 离线检索切片。运行结果：[results.json](engineering-delivery/rag-development-20261007-verified/results.json)，冻结案例：[cases.json](engineering-delivery/rag-development-20261007-verified/cases.json)。

## 数据与比较范围

复用 retrieval_gold.json 的来源页和证据词标签，仅从 retrieval_gold_split.json 的 train IDs 中选取；每个知识域按 sha256(id) 排序取前两项，共十个知识域、20 个案例。选择规则先于运行结果确定，输入顺序反转不会改变选择。不使用 split 的 dev IDs，不把这些既有训练开发标签称为独立封存集，也不新增人类标签。

两组均执行实际 HybridRetriever 稀疏路径：BM25（含既有 OOV 混词兜底）、单路 RRF、父段去重与父段恢复。唯一组间开关是 ENABLE_FEATURE_RERANKING。dense、远程 rerank、learned ranking、查询改写、查询变体及证据子代理关闭。检索缓存读写被禁用，防止读取旧结果或修改共享缓存。初始化加载既有本地向量文件以遵守实际构造入口，但不执行向量语义召回。显式传入 JSON 题库数量进行资产校验，不打开业务数据库。

已有课件和案例仅用于本地评测，未取得公开再分发许可；本报告不授权发布课件、语料或冻结案例。没有外部模型调用，没有新增计费或人工审阅声明。

## 固定预算与记录

模型调用上限0，检索查询上限40，两组每案例一次；每查询最多10个结果。复用 cap_contexts，最多5个父段、合计6000字符，不依据 gold 挑选上下文。比较循环时限60秒，每次同步查询前后检查；不包含索引初始化/清单哈希，也不能抢占已经运行的同步CPU查询，不称硬实时超时。

错误行始终保留。检索调用异常或证据未解析为 evaluation_error；时限或次数用尽为 budget_exhausted；有效运行中十个结果无相关父段为 retrieval_miss；十个结果内有证据但最终上下文不匹配来源页与全部证据词为 context_evidence_missing。保留异常类型，不把异常详情中的潜在敏感信息输出到结果。

completed 仅表示检索执行成功，不代表检索命中或答案正确。报告同时给出 planned/completed/failed；Recall@5 仅针对完成项，完全未完成时为 null。另给每个计划项的前五命中数比例，确保失败行不会被悄悄排除。每案例的答案状态为 not_generated_offline，引用状态为 not_scored_without_bound_human_review，泛化状态继续 blocked。

## 实际结果

| 组 | 计划/完成/失败 | 检索前五命中 | 最终上下文来源页与证据词代理命中 | 错误分类 |
|---|---|---|---|---|
| 稀疏路径，关闭特征重排 | 20 / 20 / 0 | 19/20（0.95） | 19/20（0.95） | 1项context_evidence_missing |
| 稀疏路径，开启特征重排 | 20 / 20 / 0 | 20/20（1.00） | 20/20（1.00） | 无代理缺口 |

唯一差异为 regulation_gbt22239_parts：关闭特征时首个相关父段排名6，未进入5段上下文；开启后排名5，进入上下文。没有据此调整排序权重或问题选择。这里是既有开发标签上的单次消融结果，不能称答案正确率提升5个百分点、引文准确率100%、独立泛化或完整向量RAG效果。

每组20行均保留逐案例问题、排名、来源页、检索指标、上下文大小及错误分类。run_manifest复用现有harness，绑定HEAD/dirty状态、相关源码/提示词/依赖锁、KB/问题/向量/缓存输入哈希、Python/平台与安全配置；新脚本和split也绑定在input_sha256。两组特征开关单列arm_overrides。运行不改冻结的旧实验。

## 验证与剩余工作

pytest tests/test_rag_development.py tests/test_complex_rag_probe.py tests/test_retrieval_gold.py：17 passed,2.42s退出0。新增七项检查20项均衡选择、不因输入顺序变化、split重叠/重复ID拒绝、失败保留及null评分、时限无调用、40查询硬次数限制、上下文截断与检索命中区分、未解析证据保留两组错误。脚本最终运行退出0，40次检索，0外部调用。Ruff与whitespace通过。未改生产服务，不重复此前428项pytest或九组浏览器。

首轮和补充预算版本使用不同输出目录保存，没有覆盖；最终有效版本为 rag-development-20261007-verified，前两版属于过程档案。默认库哈希不变，只读审计复用同哈希的20261007-chat-default-db-readonly.json。证据索引：[20261007-rag-development.json](engineering-delivery/20261007-rag-development.json)。

M5仍在进行：20案例的答案生成对照、绑定人工答案/引用审阅尚未完成；已有3案例/7答案审阅包不替代本20案例。下一步先实现M6请求追踪/实际用量未知值和调用预算，再在既有外发授权范围内制定有预算的答案执行。独立holdout的人类双盲/裁决门禁不由agent替代。

## 2026-10-10：答案执行前的本地上下文封存

新增 [prepare_rag_answer_run.py](../scripts/prepare_rag_answer_run.py)，复用上述实际离线评估入口，捕获其 cap_contexts 后的两组上下文。执行 `--output-dir docs/engineering-delivery/rag-answer-prepared-20261010` 实际退出 0，保留新目录，不覆盖旧实验。冻结及准备 cases.json 字节摘要均为 `b84eee76394c19dc8a4846566549f22d6502bc4c7351d3a473ab3cdc5059f803`；20案例、两组、40份实际检索上下文全部封存。最多5父段/6000字符，实际最大2545字符，全部 answer_status=not_generated/human_quality=not_reviewed。

[拟执行计划及哈希](engineering-delivery/rag-answer-prepared-20261010/answer-run-plan.json)、[实际准备日志](engineering-delivery/20261010-answer-prepare.log)。原离线路径禁用 dense/remote rerank/rewrite/query variants，并用禁止调用守卫 patch provider getters；没有外部模型调用。results 的 provider_calls=0 是字段声明，不是独立供应商调用遥测。本次仍复现19/20与20/20开发代理结果，不新增效果结论，也不是完整向量RAG。

拟答案阶段为40次最终回答，模型 deepseek-v4-flash，每回答最多8192输出token/60秒/尝试1，整轮最多2400秒；仅作为提议，没有执行器或付费执行。两组使用相同问题、最终提示和固定上下文上限；未来发送的上下文只应包含需用的来源及text，不能把本地封存的额外metadata/embedding_text全部直接外发。缺失回执保持未知，价格未绑定，不预称费用。

[docs/19](19-复杂问题完整RAG对照.md) 旧授权仅覆盖当时八个筛查问题与最多三个对照问题，不能据此外发本20案例课件。计划明确 execution_allowed=false；本轮不请求扩大课件发送或进行隐式模型执行。下一步先完成有预算执行器的离线验证，使最终拟外发内容与执行方式具体可审查，再取得本次新范围明确授权。课件/冻结案例保持本地私有，不公开再分发。封存不替代答案生成、两名人类审阅或裁决。

实际 gpt-6.1-sol / medium 独立只读检查哈希、40行/状态/上限、真实检索路径和授权门禁，无本地准备阻断；未执行脚本/API/测试或读.env/业务库。Ruff通过，主线程另核对唯一(case,arm)、来源字段、哈希/链接、默认业务库不变。Docker只读 info 仍报告engine pipe不存在，未重启/重置。没有生产服务变化，不重复全量门禁或付费API。

[本轮封存证据](engineering-delivery/20261010-answer-preparation.json)。


## 2026-10-16：开发评测交付汇总

本节汇总已有冻结产物，未重新调用模型、检索或运行测试。它将检索、回答执行、人工答案与引用质量分开验收，供M8演示使用；不把执行成功当作答案正确。

**实验与输入。** 仍为十域20个既有训练开发案例，两组仅切换特征重排；源案例SHA256为 `b84eee76394c19dc8a4846566549f22d6502bc4c7351d3a473ab3cdc5059f803`。离线检索使用稀疏路径，dense/远程重排/改写/变体关闭；不是完整向量RAG对比。两组上下文于10月10日固定，问题、公共回答提示及每回答最多5段/6000字符的限制相同。用户随后明确授权该20题、最多40次DeepSeek回答，10月12日实际执行；原准备plan的 `execution_allowed=false` 保留为授权前提议；comparison也保留 `prepared_execution_allowed=false` 与 `human_authorization=not_established_by_cli_confirmation`。真正的人类授权依据是[用户直接答复记录](engineering-delivery/20261012-answer-authorization.json)，其plan摘要与实际执行的 `operator_confirmed_plan_sha256` 相同；CLI确认摘要本身不是授权证明。

**检索代理结果（10月7日冻结运行）。** 关闭特征组前五及最终上下文代理命中均19/20；开启组均20/20。唯一差异案例的相关父段由第6进入第5，关闭组保留一项 `context_evidence_missing`。标签检查来源页和证据词，不能证明回答完整、引用支持或泛化。

**真实回答执行（10月12日冻结运行）。** [原始comparison](engineering-delivery/rag-answer-runtime-20261012/comparison.json)有20案例、每例两组，原case/inputs/plan摘要及上下文均可追溯至[封存计划](engineering-delivery/rag-answer-prepared-20261010/answer-run-plan.json)。请求模型为deepseek-v4-flash，响应model均为deepseek-flash；每行一次attempt，finish_reason均stop。`valid`仅是执行器有效响应状态；40行的 `human_quality` 仍为 `not_reviewed`。按(case_id, arm)核对40个唯一组合，实际发送的source/page/text与封存上下文一致；封存对象中的检索元数据不计入发送字段。comparison的 `dataset_sha256` 是运行数据绑定值，不能与原冻结cases文件字节摘要混称。

| 组 | 回答/有效/无效 | 已观察输入token | 已观察输出token | 已观察总token | 调用耗时累计（秒） | 单次最大（秒） |
|---|---|---|---|---|---|---|
| sparse_without_features | 20 / 20 / 0 | 28,714 | 35,642 | 64,356 | 216.435 | 24.828 |
| sparse_with_features | 20 / 20 / 0 | 31,374 | 32,431 | 63,805 | 197.300 | 22.812 |
| 合计 | 40 / 40 / 0 | 60,088 | 68,073 | 128,161 | 413.735 | 24.828 |

三类usage在本批40行均有回执，最大输出4320 token，低于每回答8192上限；本批无invalid或预算跳过行。以上是原运行记录的观测值，逐次耗时累计不是进程总墙钟，也不是延迟基准。每组只执行一次，没有质量评分或重复采样，不能由这些差值声称节省费用、提速或方案优胜。价格未绑定，费用保持 `unknown_unbound_pricing`，不把token当账单。[原执行汇总](engineering-delivery/20261012-answer-real-summary.json)与[授权、预算和原始日志](37-有预算答案执行与外发范围.md)保留完整边界。

**人工质量门禁（10月16日核对）。** [盲审题包](engineering-delivery/rag-answer-review-20261012/reviewer/review-packet.json)含40个隐藏组别候选；[评分模板](engineering-delivery/rag-answer-review-20261012/reviewer/review-annotations.template.json)的两个人类独立声明仍为false、80行评分仍为待选枚举/未知计数，40行裁决也未填写，adjudicator.completed=false。因此完整性、依据支持、引用准确率和无依据主张率均未形成可发布测量值，保留未知；没有生成原子人工金标或代填评分。operator-private映射钥匙不交给盲审者，本轮也未读取或揭盲。后续流程直接复用[人工审阅规范](36-人工答案审阅导出与未知值.md)，不额外生成一套评分表。

**外部泛化门禁。** [外部holdout模板](../tests/fixtures/profile_accuracy_external_holdout.template.json)仍为0题，双人独立审核及裁决未满足；既有20题是development，内部测试通过或代理审查不能替代独立人类。现有报告可用于解释实验设计、输入绑定、预算和失败保留，不能用于宣称答案准确率提升或对外泛化。

本轮只集成报告和证据入口，不上传课件、题包或回答；既有DeepSeek执行授权与236文件私有CI上传授权各自保持原范围。默认业务库只读，旧schema及840条无精确点历史作答未迁移或回填。本轮核对记录见[交付汇总证据](engineering-delivery/20261016-evaluation-delivery.json)。
