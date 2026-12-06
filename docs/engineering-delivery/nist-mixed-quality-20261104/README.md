# 混合语料质量与检索闭环（2026-11-04）

> **本记录为 2026-12-06 治理补齐（doc-governance-r1）**，非当时原始记录。内容依据本目录既有证据文件（continuation.md、budget-ledger.json、full32-metrics.json、redacted-results.json）与 Git 历史（提交 35d2b47，2026-11-04）实际提取，未重新验证；无法从现有文件确定的事实一律标 unknown。若本 README 与目录内原始证据文件冲突，以原始文件为准。

## 问题与目标

改善 NIST 混合语料（公开翻译来源 + 已批准私有课件片段）条件下的检索与回答质量问题：BM25 逻辑词（「是否」「所有/必须」组合）干扰导致目标页排名失败，以及内存限流 TTL 丢失、路由误判等运行缺陷。依据：continuation.md「已验证并准备交付的改动」一节逐项列出上述修复。

## 调优方向及假设

从 BM25 主题特征中排除逻辑词（组合三词过滤），保留原始问题完整交给回答模型；假设不变量为相关性门限、标准答案与来源均不变，缓存命名空间升级避免复用旧排序。依据：continuation.md「检索」条目。其他假设细节（当时完整的假设清单）在现有证据文件中无独立记载，unknown。

## 输入与源码版本及哈希

- 本目录基线提交：`35d2b47`（2026-11-04，Git log --follow 实测；其远端 Actions 41859222126 completed/success，依据 continuation.md 第 34 行）。
- 默认库 `data/cisp_qa.db` 前后 SHA256：`3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`（依据 continuation.md 第 29 行）。本轮治理补齐时 data/ 只读，未读取。
- 目录内证据文件 SHA256（2026-12-06 实测）：
  - `continuation.md`：`34628e04b62c245cfb750a78424a422b9c2622d698c2e5299422495a36b5a66f`
  - `budget-ledger.json`：`b7792543e95989aebf23f44a7b5fafbb2522402bed1aa3fc10c1e54695932762`
  - `full32-metrics.json`：`1166891cd4ee279ca187f1f28bf6ab8cbebc70899bc70baf874a84b24b382128`
  - `redacted-results.json`：`6635dda082a8ef334ac57f72bd346a095dc496fcee4b926911260a911115cda7`
- 完整冻结输入（题集、提示、配置文件）的哈希清单在现有证据文件中无独立记载，unknown。

## 基线

改动前现状（依据 continuation.md）：原问题「告知是否需要考虑多语言用户？」被误判为闲聊；BM25 单独过滤「是否」或「所有/必须」仍未通过；线程限流内存降级计数器第二次递增丢失 TTL 使 60 秒窗口永久不恢复；更早本机完整快照 830 通过 4 跳过。当时更详细的量化基线在现有证据文件中无独立记载，unknown。

## 实际动作

依据 continuation.md「已验证并准备交付的改动」一节（逐条对应，未重新验证）：

1. 线程限流：虚拟时钟复现 1 失败 1 通过，修复后真实线程端点 20 次放行、21 次拒绝、61 秒恢复；两行修复提交 `eb266af`，CI41852859916 成功。
2. 路由：修改意图边界规则，同题 3 次正确进入知识问答，未按控制编号硬编码。
3. 检索：冻结四组消融，从 BM25 主题特征排除逻辑词；完整消融及 180 条结果在 `bm25-function-words-20261104` 目录。
4. 回答候选：多轮候选复测出现参数范围泛化、排除性断言、漏活动及影响说明、引用缺「定位」字样等失败，**未自动晋级默认**；恢复已提交回答提示与 0.3 默认温度。
5. 评测证据：批次摘要区分护栏与执行状态，AI 审阅与答案 SHA256 绑定，结构化回执保留工具参数子类型字段。
6. 额度停止：五小时窗口 used 90% 时按用户条件暂停，不使用重置券（continuation.md 末段）。

## 命令与原始证据

- 原始命令行原文在现有证据文件中无独立记载，unknown；可用证据为目录内四份文件：
  - `continuation.md`（本目录主记录，含额度停止现场记录）
  - `budget-ledger.json`（费用账本：3 美元授权、多批次已知估算）
  - `full32-metrics.json`（32 题批次摘要：`requests_done: 32`、`http_failure_count: 0`、`target_top2_count: 31`、`ai_source_accepted_count: 31`、p50 2.312s、已知费用估算 0.0362415 美元、`production_acceptance: false`）
  - `redacted-results.json`（脱敏逐题结果：batch/case_count/accepted/结构审计/AI 来源审阅，reviewer 标注「Codex AI review; not independent human gold」）
- `full32-metrics.json` 的 `source_miss_ids` 为 `["at-2-new-08"]`；`scope` 字段明确「not dense/TCP/production/independenthuman」。

## 结果

- 检索离线覆盖（依据 continuation.md）：自然 4 题均排名 1；旧 44 题保住原 42 个前五命中；8 条无关负例仍无 NIST 前五；180 条课件证据问题前五 174/180 保持；两个依赖资料指代的失败仍保留。
- 完整候选版 32 题（依据 full32-metrics.json）：目标进前二 31/32，AI 原文复查 31/32，残留 `at-2-new-08` 一项；查询变体两批各 3 次未找回目标，失败保留。
- 定向回归 94 项通过、Ruff 通过（依据 continuation.md）；未宣称当前全量通过。
- 回答候选未晋级默认；旧争议 12 题审阅仍 10/12。生产验收未通过（full32-metrics.json `production_acceptance: false`）。

## 失败归因

- 原因 1：候选提示扩大复测出现参数范围泛化、对非穷尽示例的排除性断言等失败，最后一版公开 12 题 8/12，混合 4 题 4/4 不足以覆盖公开失败，故不晋级（continuation.md「回答候选没有自动晋级」）。
- 原因 2：原 32 题首次批次第 21 会话 429 停止，最终定位为 TTL 丢失缺陷，修复后同版本 32 次 HTTP 请求完成。
- 原因 3：两个依赖资料指代的混合语料失败仍保留，未宣称修复。
- 其余当时失败轮次的明细在现有证据文件中无逐条记载，unknown。

## 局限

- 本 README 为 2026-12-06 治理补齐，未重新运行任何验证；所有结论转述自目录内既有证据文件，可信度以原始文件为准。
- 原始证据为 AI 审阅与保守估算，非独立人工金标；依赖本机课件，不能宣称公开无私有依赖复现（continuation.md 自述）。
- 本机回放/定向回归不证明真实 TCP、密集向量、Redis 多进程、云端 SLA 或生产泛化（continuation.md 第 29 行）。
- 治理补齐时未读取 data/ 与 private-local 内容。

## 费用

依据本目录 `budget-ledger.json`（2026-12-06 只读实测首键）：3 美元总授权；账本含 anchor_calls 323、anchor_known_estimate_usd 0.2726898 及多批次条目（public-translation 22 次/0.0060228 美元、mixed-baseline 8 次/0.0045564 美元等）。continuation.md 记录累计 887 次派发、保守峰值估算 0.5732733 美元、当前授权未知费用为零。完整逐批数字以 `budget-ledger.json` 原文为准；本治理补齐轮（2026-12-06）外部模型调用 0 次、网络 0 次。

## 下一步

原始记录的续跑指令（依据 continuation.md 末段）：继续时先读 `nist-quality-20261104/continuation.json` 和 `EVALUATION_LOOP.md`，核对分支和精确 head CI；剩余工作转向逐主张的参数绑定与可复核证据契约，避免无限堆提示；下一轮读 `nist-mixed-quality-20261104/next-parameter-binding.md`（**该文件在本目录不存在，unknown 是否曾存在于其他位置**）。治理视角：本目录已被后续多轮取代（如 project-closeout-20261206 收官），当前执行不应以本记录为现状依据。

## 停止原因

原始轮停止原因（依据 continuation.md 末段）：五小时窗口 used 90%、剩余 10%，按用户条件暂停，不使用重置券、不自动恢复；提交 `35d2b47` 远端一致，无运行中付费批次。本治理补齐轮停止原因：P0 清单（4 项）全部处理完毕，按派发边界（小而准、不做全量 P2 归档）停止。
