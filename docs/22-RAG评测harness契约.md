# RAG 评测 harness 契约

更新时间：2026-10-02（Asia/Shanghai）。本文件定义实验结果能支持哪些结论，以及答案审阅与未来封存评测的门禁。

## 当前基线

- `docs/rag-complex-experiment/cases.json` 和离线选择器审计均标记为 `development`。从 `retrieval_gold` 派生的 36 项要求不是独立 holdout。
- `normalized_term_containment_proxy_v1` 只计数最终上下文是否包含配置的证据词。它不等于蕴含关系、答案正确率、引文正确率或泛化能力。
- 每次新产生的 screen、compare、context replay 和 offline audit 结果带 `run_manifest`：HEAD、工作树是否有改动、相关源码/提示词/配置/依赖锁哈希、语料/问题/向量索引/检索缓存哈希、Python 环境、安全配置及 provider 域名。API 密钥不进入清单。LLM 回调在 provider 返回时记录实际模型名和 system fingerprint。
- Answer quality、citation quality 默认写为 `not_scored_without_bound_human_review`。失败组继续保留，不能把错误、超时、schema 回退或无用量回执计成零成本或正确答案。
- `prepare` 不再覆盖已冻结的 `cases.json`。如确需另起实验，应指定一个全新目录。

## 双人答案审阅

先从被冻结的 `comparison.json` 导出匿名评审包。导出程序校验 comparison 与 cases 哈希一致；候选方法名被随机 review ID 替换，映射键放在单独的 `operator-private/` 目录。

```powershell
python scripts/rag_answer_review.py export `
  --comparison docs/rag-complex-experiment/comparison.json `
  --cases docs/rag-complex-experiment/cases.json `
  --output-dir docs/rag-complex-experiment/answer-review-20261002
```

只把 `reviewer/` 中的 packet 和 annotation template 分别交给两名独立审阅者。不要把 `operator-private/review-key.private.json` 给审阅者或放进共享目录。两人应独立填写每个原子要求的完整性、资料支持和引文准确性；第三名独立裁决者逐项填写最终标签。评分器拒绝缺项、重复项、未知候选、未裁决条目、同一审阅者重复身份或哈希不匹配。

标签口径：`complete` 表示回答覆盖要求的全部关键方面，`partial` 表示覆盖了部分方面，`missing` 表示未回答；`supported` 表示相关实质主张均获给定资料支持，`partial` 表示部分支持或有未支持扩展，`unsupported` 表示没有资料支持或与资料矛盾；`accurate` 表示引用编号和来源页正确且支持邻近主张，`inaccurate` 表示引用错误或不能支持主张，`missing` 表示需要资料依据但没有引用，`not_applicable` 仅用于确实不要求资料引用的项。`unsupported_claim_count` 按独立事实主张计数。资料支持评分不裁定教材或现行标准的外部技术真伪。

匿名化隐藏显式方法名并打乱候选顺序；答案风格或上下文仍可能泄露方法线索。审阅者如推测出方法，应写入 notes。这里记录的是方法标签盲审声明，不保证完全无法推测。

本轮已从既有冻结对照生成 [审阅包](rag-complex-experiment/answer-review-20261002/reviewer/review-packet.json) 与 [标注模板](rag-complex-experiment/answer-review-20261002/reviewer/review-annotations.template.json)，共 3 案例、7 个有效答案。再次导出须使用新目录；程序会拒绝覆盖已存在的包。

```powershell
python scripts/rag_answer_review.py score `
  --packet docs/rag-complex-experiment/answer-review-20261002/reviewer/review-packet.json `
  --key docs/rag-complex-experiment/answer-review-20261002/operator-private/review-key.private.json `
  --annotations <填写后的审阅 JSON> `
  --output <新的评分报告路径>
```

评分报告按隐藏方法还原后，输出逐要求完整率、严格资料支持率、引文准确率/出现率、无支持主张计数及审阅者原始一致率。它只做描述性比较；当前评审包仍是开发集，所以 `independent_generalization` 保持 blocked。声明为“独立人类”的身份和评审过程需要组织者核实，程序只能验证所填元数据和文件绑定。

## 封存集门禁

只有新建、未参与开发的问题集才能标为 `locked_test`。`validate_dataset_role()` 要求：

- 标明与开发数据独立，并提供 case ID、问题内容和来源页分组隔离记录；
- 冻结 cases 的规范 JSON SHA-256 与文件中的声明一致；
- 两名不同的人类审阅者均声明独立、对预测和另一位审阅者盲审，并有时间记录；
- 第三名不同的裁决者完成裁决；每个原子要求都有两份标签和一份裁决标签，标签文件哈希匹配；
- case ID、规范化问题和来源页不得与已知 `retrieval_*` fixtures、当前复杂问题开发集或离线选择审计重叠。

代码能检查精确问题文本和精确来源页重叠；近似改写、跨版本等价页、主题泄漏仍需人工审阅并留存隔离说明。没有满足这些条件的数据时，harness 必须拒绝 `locked_test`，而不是从已有 36 项里抽一部分改名。

## 本轮范围

本轮只更新 harness 与契约，没有调用外部模型、改业务库、生成新 gold 或重写旧实验结果。没有独立 RAG 封存集和人类答案标签，因此答案质量分数与泛化结论仍未验证。

## 2026-10-07 开发检索对照补充

新增20案例离线稀疏路径特征消融，选择既有train开发标签，每域按ID哈希取两项、先冻结再运行；不使用dev IDs、不生成新gold。40次查询、0模型调用，五父段/6000字符上下文预算，错误行和未知答案/引用状态保留，run_manifest复用本契约并绑定新脚本/split。两组前五来源证据命中分别19/20与20/20，仅支持该开发代理比较。20案例答案尚未生成或人工评分，既有3案例审阅包不能替代。详见[开发对照报告](26-RAG开发对照与错误分类.md)。


## 2026-10-14 历史排除材料可用性补充

`locked_test` 现在固定要求 `retrieval_gold.json`、`retrieval_holdout.json` 以及 `docs/rag-complex-experiment/cases.json`、`offline-selector-audit/cases.json` 四份已知历史输入可读、有效且至少有可比较的ID/规范化问题。额外发现的 `retrieval_*.json` 也不能因损坏或不可比较而静默忽略；只含切分ID的既有 `retrieval_gold_split.json` 不作为问题历史。候选集路径不能排除任何必需历史输入。公开候选缺少私人历史时，只能运行开发/工程测试，不能因此得到历史隔离证明。

Locked manifest 从磁盘读取候选集，复用原角色、两名人类声明、第三方裁决、冻结 cases/annotations 与已知历史重叠检查；候选和历史摘要对应真正比较的同一份字节。Locked模式拒绝不同解析路径落在同一输入标签、从而覆盖已检查摘要的情况。Development 原有可选输入缺失 `null` 行为保持，其未知输入不是隔离通过。

这些门禁只覆盖声明的当前四份材料及额外发现文件中的精确ID、规范化问题和来源页；不证明全部未知历史、主题隔离、近似改写或跨版本等价页，也不认证真实人类身份、来源许可或正确答案。四份历史的内容变更需重新检查；本轮不重写此前冻结的40次真实答案/开发指标或补填人类标签。当前真实独立人类审阅仍0、80评分与40裁决模板待填；结构测试的 test-only 声明不得作为真实评审证据。
