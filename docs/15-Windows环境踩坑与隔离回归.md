# Windows 环境踩坑与隔离回归记录

更新时间：2026-09-28。本文记录实际遇到的环境问题、已验证的排查结果和可重建的 Windows 测试入口。测试结论以当次命令的退出码和输出为准，不从安装成功推断测试通过。

## 运行边界

- `tests/run_isolated_suite.py` 在仓库下创建临时 SQLite，导入当前构建产物、升级 Alembic 后运行 pytest，并核对关键 JSON 的哈希。
- `tests/run_browser_e2e.py` 使用另一个临时 SQLite，等待 `/api/ready` 后运行四组浏览器 E2E。
- 两者都不应指向或迁移默认 `data/cisp_qa.db`。默认库需只读核对；真实迁移、导入另行授权。
- 这些门禁证明隔离环境中的可运行性，不证明归因的泛化准确率或默认库部署就绪。

## 本次踩坑

| 现象 | 已核实原因 | 处理与当前结论 |
| --- | --- | --- |
| `sqlalchemy.sql.elements.SQLCoreOperations` / `TypingOnly` 的 `AssertionError` | `python` 指向 Conda Python 3.13.13，所加载的 SQLAlchemy 为 2.0.23 | 临时依赖目录中的 SQLAlchemy 2.1.1 可导入，临时库已成功升级至 head；原错误是环境兼容问题，不能记作产品回归。 |
| 仓库 `.venv` 不能在 Windows 执行 | `.venv/pyvenv.cfg` 指向 `/home/asus/.../cpython-3.13-linux-x86_64-gnu` | 不复用或覆盖这份 Linux 虚拟环境。 |
| 本机 Python 3.11.15 可用，但缺项目依赖 | `C:\Users\ASUS\.local\bin\python3.11.exe` 缺 SQLAlchemy、pytest、FastAPI 等 | 单有兼容解释器不等于环境可运行。 |
| UV 离线解析失败 | 现有缓存缺 `langgraph` | 不能把离线解析失败写成依赖约束冲突。 |
| 配置的清华镜像返回 HTTP 403 | 当前配置的索引不可用 | 本次临时安装改用 `https://pypi.org/simple`；该地址能否访问取决于当次网络。 |
| pytest 收集时报 `No module named 'pymupdf'` | 基础 Conda 环境未安装该包 | UV 下载大 wheel 长时间无进展并被中止；`pip download` 从官方索引下载 19.8 MB wheel 后装进临时依赖目录，完整 pytest 已重跑通过。 |
| pytest 报 `.pytest_cache` 写入权限警告 | 仓库内已有缓存目录不可写 | 运行时可用 `PYTEST_ADDOPTS='-p no:cacheprovider'` 避免缓存写入；警告本身不是用例失败。 |

## 本次临时复现方式

以下命令只为定位问题；它把新包放在系统临时目录，并通过 `PYTHONPATH` 让测试子进程继承，不修改系统 Python。包版本会随索引变化，**不能把它当作已冻结的长期环境**。

```powershell
$env:UV_CACHE_DIR = Join-Path $env:TEMP 'cisp-uv-cache'
$env:UV_INDEX_URL = 'https://pypi.org/simple'
$target = Join-Path $env:TEMP 'cisp-py313-deps'
uv pip install --target $target 'sqlalchemy>=2.0' alembic jieba pymysql redis fsrs pymupdf
$env:PYTHONPATH = $target
$env:PYTEST_ADDOPTS = '-p no:cacheprovider'
python -B tests/run_isolated_suite.py
python -B tests/run_browser_e2e.py
```

每条测试脚本都应单独记录退出码。若仍缺包，先确认失败发生在依赖导入、测试收集、数据库迁移还是实际断言，不得笼统写“测试失败”。

本次安装到临时目录的关键版本为 SQLAlchemy 2.1.1、Alembic 1.20.0、PyMuPDF 1.28.2、jieba 0.42.1、fsrs 6.3.2、PyMySQL 1.2.3、redis 8.1.0；其他模块仍来自 Conda base，因此这不是自包含的锁定环境。`pymupdf` 的 wheel 曾改用以下命令单独取得，再通过 `pip install --no-deps --target $target <wheel路径>` 安装：

```powershell
python -m pip download --no-deps --index-url https://pypi.org/simple --dest (Join-Path $env:TEMP 'cisp-wheels') pymupdf
```

## 固定的 Windows 入口

仓库的 `requirements-windows-py311.lock.txt` 固定本轮通过门禁的 96 个 Python 包版本；`.venv-win/` 是专用 Windows 环境并已加入 `.gitignore`。运行：

```powershell
pwsh -File scripts/verify_windows.ps1
```

脚本在缺少 `.venv-win` 时使用 Python 3.11 创建它，再按锁定版本同步依赖，依次运行完整隔离 pytest 和四组浏览器 E2E；任一步失败即返回非零退出码。默认包源是本轮可访问的阿里云 PyPI 镜像；需要改用其他索引时传 `-IndexUrl`。浏览器 E2E 还依赖本机 Node.js 和可用的 Playwright 模块/浏览器，这些不在 Python 锁定文件中。

另建全新临时 Python 3.11 venv 后，已用该锁定文件和现有缓存离线恢复全部 96 个包；`uv pip check` 返回兼容，SQLAlchemy、Alembic、pytest、FastAPI、PyMuPDF 和 PyTorch 均可导入。本次本地 `.venv-win` 直接运行完整隔离回归得到 `229 passed, 4 warnings`，四组浏览器 E2E 通过。锁定文件固定版本，未固定 wheel 哈希；跨平台重建不在本轮验收范围。

单入口 `pwsh -File scripts/verify_windows.ps1` 也已单独跑通：依赖同步显示 `Checked 96 packages`，完整隔离 pytest `229 passed, 1 warning`，四组浏览器 E2E 均通过，退出码 0。另用 `uv pip sync --offline --dry-run` 核对锁定文件，结果为 `Would make no changes`。此脚本的同步使用当前可访问的包源；已有完整缓存时可离线重建。

## 2026-09-28 验证结果

- 首次全量运行停在 SQLAlchemy 导入；补依赖后第二次全量运行停在 `pymupdf` 测试收集，均不能算测试用例失败。
- 暂时排除 `tests/test_chunking.py` 和 `tests/test_table_chunking.py` 的诊断运行：`209 passed`。它仅用于定位剩余缺包，不能代替全量结果。
- 补齐 PyMuPDF 后，未排除任何测试文件的 `tests/run_isolated_suite.py`：`229 passed, 1 warning in 27.39s`，退出码 0；警告来自 jieba 对 `pkg_resources` 的使用。
- `tests/run_browser_e2e.py`：readiness、profile、归因纠错和在线纠错四组 E2E 均通过，退出码 0。服务指向临时 `e2e.db`。
- 验证后默认 `data/cisp_qa.db` 的大小和写入时间未变化；这些结果不构成默认库迁移、导入或外部泛化验收。

## 2026-09-29：pytest 默认临时目录权限

在受限沙箱直接运行定向 pytest 时，9 个使用 `tmp_path` 的用例均在 setup 阶段报 `PermissionError: C:\Users\ASUS\AppData\Local\Temp\pytest-of-ASUS`；尚未执行产品断言。显式设置 `--basetemp` 到可访问的隔离临时目录并经当次自动权限审查后，同一组测试 `10 passed, 1 warning`。因此遇到这种报错应先核对临时目录权限与测试是否进入断言，不应称为产品回归。本次没有修改默认业务库。

2026-09-30 跑 Windows 单入口门禁时，第一次自动权限审查在执行前超时，不能据此判定命令不安全或测试失败。按工具提示仅重试一次后获批并完整执行，得到 `237 passed, 1 warning` 和四组浏览器 E2E 通过。记录审查超时与实际测试退出码时应分开。

## 长期修复方向与验收

独立 Windows 虚拟环境和版本快照已建立；本轮本地门禁通过，干净临时环境已离线恢复并通过依赖检查。后续升级依赖时，应重新运行两条隔离门禁，再刷新锁定文件并记录新旧版本差异。默认业务库的迁移与导入、远程 CI、外部双人盲审仍是各自独立的待办；不能因本地环境可重建而把它们标为完成。

## 2026-09-30：评测同步 LLM 证书信任链

复杂 RAG 筛查的同步 LangChain/OpenAI httpx2 调用报 CERTIFICATE_VERIFY_FAILED（self-signed certificate in certificate chain），部分路由/变体静默回退，因此评测必须把该次运行标为 invalid。使用环境已有 truststore==0.10.4，在实验进程调用 inject_into_ssl()，采用 Windows 系统信任链；同一通用 RTO/RPO 结构化路由调用成功。保留 TLS 校验，没有 verify=False、证书安装或代理修改，也没有修改生产 llms.py。独立 embedding-flash 无缓存通用查询返回 1024 维。精排的 403 AllocationQuota.FreeTierOnly 是独立的额度问题，证书修复不能消除。详见 docs/19-复杂问题完整RAG对照.md。

## 2026-09-30：推理 token 导致实验回答截断

真实课件三组对照最初使用 extra_body.max_tokens=1600，九个最终调用均 finish_reason=length；部分 output_token_details.reasoning 已占满 1600，不能把空白/未完答案当作检索失败。保留原 comparison 哈希副本后，三组统一使用 8192 总输出 token（含推理）及 60 秒回答超时，题目与五段/6000 字符资料上限不变，预算修订写入报告。最终七组 valid；另两组分别为子代理 JSON schema 超限与规划接口超时，不因输出额度修正而删除失败。最终完整隔离回归 260 passed, 1 warning。未改变生产 LLM 的默认输出预算或 TLS 客户端。

## 2026-10-01：直接 pytest 的默认临时目录权限

上下文选择定向测试直接调用 pytest 时，9 passed、1 setup error；错误为已有 C:/Users/ASUS/AppData/Local/Temp/pytest-of-ASUS 的目录枚举 PermissionError，并非案例证据匹配失败。使用既有 tests/run_isolated_suite.py 将 TEMP/TMP 和测试数据库置于工作区新建临时目录后，完整回归通过，最终 265 passed, 1 warning。未修改系统临时目录权限或删除旧目录，未改业务库。

## 2026-10-04：手工验证的父子进程编码

两周交付验证中，手工仅设置 `PYTHONIOENCODING=utf-8` 后，完整测试虽然通过，但一个 `subprocess.run(..., text=True)` 的后台读取线程仍以 Windows 默认 GBK 解码 UTF-8 子进程输出，产生 UnicodeDecodeError 警告。该环境变量控制输出编码，不会单独改变父进程文本解码默认值。

最终验证进程同时设置 `PYTHONUTF8=1` 与 `PYTHONIOENCODING=utf-8`，并使用新 `--basetemp`（绕过已知默认临时目录权限问题）。干净代码副本 `255 passed, 14 skipped, 1 warning`，有本地资产完整隔离回归 `269 passed, 1 warning`；只剩既有 Starlette/AnyIO 弃用警告。没有修改系统区域、临时目录权限或删除旧目录。实际命令与日志见 `PROJECT_STATE.md` 2026-10-04 条目和 `docs/engineering-delivery/`。
