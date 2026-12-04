# 当前代码 Linux CI 门禁

任务 M7；2026-10-12。当前工作树的新干净代码/测试快照已通过本地 Ubuntu WSL 离线 CI，不等于远程 GitHub workflow 或 Docker 服务验收。

## 实际结果

| 检查 | 实际结果 |
|---|---|
| CI Python | 3.11.15，复用已安装隔离环境 |
| requirements-ci.lock.txt | 70包版本全部一致；本轮未重新安装依赖 |
| pip check | 退出0 |
| Ruff | 快照内 ruff check . 退出0 |
| 完整离线 pytest | 654 passed、14 skipped、2 warnings；199.52秒；退出0 |
| Skip审计 | 全部且仅原14项资产缺失节点，无额外skip |
| 来源绑定 | 225文件摘要，运行前后与当前源文件一致 |
| 默认业务库 | 前后SHA256均3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62 |

两项警告为既有Starlette anyio别名和jieba pkg_resources弃用，保留原日志，不称零警告。654项通过不与之前Windows645/4skip/十组、Linux613/14或新增33项定向相加。

## 执行及隔离范围

WSL持久工作目录为 `/home/asus/cisp-engineering-20261007/ci-current-20261012-djvdn_79`，快照位于其 `source`。实际CI入口是 `/home/asus/cisp-engineering-20261007/ci/bin/python -B tests/run_ci_suite.py`，cwd指向该source。source9个根文件加agents/quiz/retrieval/storage/data_ingest/alembic/static/scripts/tests；完整清单见source-hashes.json。拒绝源symlink，不复制data/.env/docs/.git，排除__pycache__/pyc/node_modules，不包含付费课程结果或用户业务记录。仓库内测试fixtures用于既有离线契约测试，不能作为独立人类gold。

子进程使用重新构造的最小env，不继承密钥；PYTHON_DOTENV_DISABLED=1、PYTHONDONTWRITEBYTECODE=1，CISP_DB_PATH指向新工作目录内ci-only.db；DATABASE_URL/MySQL密码/模型密钥为空，provider和Redis仅回环不可用地址，tracing关闭。未运行 prepare_rag_answer_run.main、实际provider、付费API或网络安装。

此前完整CI证据早于共享LLM重试修补和新增评测工具，本轮覆盖这些代码。gpt-6.1-sol medium current_linux_ci_review只读核对新增测试/资产skip/导入及workflow，无静态阻断；它没有执行测试、模型、读.env/默认DB或写文件。真实命令、导出和证据核对由root执行。本轮没有生产源码修改。

## 首轮证据未能归档

首轮新 `/tmp/cisp-ci-current-20261012-1l4lg52k` 会话39801已返回pip/lint/suite均0和进程退出0；随后读取suite.log返回FileNotFoundError，无法保存完整日志/来源清单。原因未查明，不把缺失日志的首轮升级成可审计完整验收，也不推断失败或未结束。改为新的持久目录，并在第二轮同一WSL进程结束前导出白名单日志/摘要；因此进行一次必要离线重跑。第二轮会话16111实际退出0，上表仅依据第二轮持久导出。未重启活跃进程、未重复模型调用或删除任何原目录。

## 证据及仍未完成项

[汇总](engineering-delivery/linux-ci-current-20261012/summary.json)、[完整回归日志](engineering-delivery/linux-ci-current-20261012/suite.log)、[代码与测试摘要](engineering-delivery/linux-ci-current-20261012/source-hashes.json)、[安装版本审计](engineering-delivery/linux-ci-current-20261012/installed.json)、[本轮证据索引](engineering-delivery/20261012-linux-ci-current.json)。导出仅七份JSON/日志，无SQLite/.env或源码目录。

本轮只读docker info仍因dockerDesktopLinuxEngine管道不存在而退出1；未自动启动/重置Docker、修改全局配置或发布镜像。当前镜像的新UI/retry重建与容器启动/重启待验收；远程CI未运行，不自动push触发。M5真实答案质量、外部holdout仍需真实人类盲审及裁决，M8本人决策/讲解未完成。下一项环境恢复后推进容器门禁，或在不冒充人工审核的前提下推进本人讲解材料。goal/automation继续ACTIVE，10-18复核截止不变。
