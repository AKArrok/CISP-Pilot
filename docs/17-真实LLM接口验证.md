# 真实 LLM 接口验证

日期：2026-09-29。使用仓库 `.venv-win`、`.env` 中已配置的凭据和项目 `llms.py` 工厂，实际向 `api.deepseek.com` 发起两次 OpenAI 兼容模型请求。未输出密钥，输入均为通用安全常识问题，不含默认业务库、用户作答或本地课件片段；没有调用默认业务库。

| 客户端 | 配置模型 | 通用问题 | 实际回答 | 延迟 | 返回用量 |
| --- | --- | --- | --- | ---: | --- |
| `get_simple_llm()` | `deepseek-v4-flash` | 一句话解释最小权限原则 | “最小权限原则是指只授予用户或程序完成任务所必需的最少访问权限，并限制其范围与时间。” | 2143 ms | 输入 42、输出 199，其中 reasoning 174 |
| `get_answer_llm()` | `deepseek-v4-flash` | 只列出 CIA 三属性中文名称 | “机密性、完整性、可用性” | 1923 ms | 输入 44、输出 166，其中 reasoning 158 |

两次调用都明确配置了不重试和 20 秒请求超时，并分别传入 `max_tokens=80`、`max_tokens=100`。返回的 `usage_metadata.output_tokens` 大于所传数值，且包含 reasoning token；因此不能把客户端设置直接当作本次账单 token 的已验证硬上限。这个现象需在成本控制中单独核实，不据两道简单问题推断项目问答质量或泛化准确率。

尝试用本地课件切片及项目回答提示词做一次带资料的回答调用时，自动审批认为尚无明确的本地材料外发授权，拒绝该动作；请求没有发出，也未通过间接方式绕过。随后仅用通用问题验证回答模型客户端。因此本轮**验证了真实外部模型连接、凭据、模型返回与用量元数据**，没有验证完整 RAG 检索、资料外发、流式问答或生产服务质量。上一轮的本地 HTTP API 测试验证了服务路由，但其归因纠错请求不调用 LLM，两种证据必须分开看。

## 2026-09-30：显式 token 上限字段修正

只读检查本机锁定的 `langchain_openai` 请求载荷发现：向 `ChatOpenAI` 传 `max_tokens=80` 会被转换为 `max_completion_tokens=80`。DeepSeek 的 [Chat Completions API 文档](https://api-docs.deepseek.com/api/create-chat-completion/) 指定字段为 `max_tokens`；因此上节的 80/100 不是已验证送达 DeepSeek 的上限。`llms.py` 现在仅在调用方显式给出 `max_tokens` 时，通过 `extra_body` 发送该字段，不改变未指定上限的现有生产调用。两个工厂的请求载荷检查与重复设置冲突检查共 3 个用例通过。

以不含本地资料的“请只输出：好”再次真实调用 `get_simple_llm(max_tokens=80)`：实际请求载荷含 `extra_body.max_tokens=80`，没有 `max_completion_tokens`；DeepSeek 返回“好”、`finish_reason=stop`、输入 35/输出 12 token（其中 reasoning 10），耗时约 1032 ms。该一次实测与字段修正相符，但不证明所有输入的费用上界；项目未给默认问答调用设 token 上限。Windows 单入口隔离回归 `237 passed, 1 warning`，四组浏览器 E2E 通过。默认业务库保持只读，外部 holdout 门禁未变化。
