# 2026-11-30 测试结构盘点（只读静态分析）：tests/ 全量结构清单与零覆盖模块

## 1. 问题与目标

仓库 `tests/` 下约有 163 个测试相关文件（含 115 个 `.py` 与 16 个 `.cjs`，另有 14 个 fixture JSON），从未做过机器可读的全量结构盘点。G 代理在跑全量回归基线（记录通过/失败状态），本轮与其分工不同：**只盘点结构**——每个测试文件覆盖什么领域、哪些产品模块有测试保护、哪些零覆盖、现有测试引用了哪些脚本/模块。目标：产出可复跑的只读盘点脚本、机器可读 JSON 结果、领域分布表与模块反向保护映射表，为后续补测优先级提供证据。

## 2. 验收条件

1. `scripts/test_structure_map.py` 只读扫描 `tests/` 全部 `.py`：文件名、字节数、函数/类计数（AST：def/async def/class）、顶层 `test_*` 函数计数、`Test*` 类及类内 `test_*` 方法计数。
2. 领域归类规则写进脚本，保守归类（文件名关键词 → 内容关键词，不匹配标 `unclassified`，不猜）。
3. import 分析：提取每个测试文件 import 的本地产品模块（agents/、data_ingest/、quiz/、retrieval/、scripts/、storage/ 与根级模块），输出「模块 → 保护它的测试」反向映射。
4. `tests/test_test_structure_map.py`（TDD，先 Red 后 Green）：fixture 全部为内嵌小段源码文本，不引用真实仓库测试文件；覆盖符号计数、test_* 计数、domain 归类（六类各至少 1 例）、import 提取、反向映射。
5. 对真实 `tests/` 运行一次，JSON 结果存本目录。
6. ruff check（系统 0.16.0）通过；data/ 只读（本轮未触碰）；零网络、零模型调用、零外部费用。

## 3. 输入及哈希

- 源基点：`8cfc41c`（worktree 分支 `agent/test-map-20261130`，基于主分支历史点，未 rebase、未合并后续主分支推进 c93164d，冲突留主会话）。
- 输入：`tests/` 目录全部 `.py`（115 个顶层 + 本轮新增 1 个 = 扫描 116 个）；`tests/fixtures/` 仅 JSON 不参与 AST 扫描；16 个 `.cjs`（Node 侧浏览器 E2E）不在 Python AST 盘点范围，已如实记为局限。
- 共享 venv：`D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe`（3.11.15）；系统 ruff：`C:/Users/ASUS/miniconda3/Scripts/ruff`（0.16.0）。

## 4. 基线（现状）

无任何机器可读的测试结构盘点。此前的测试认知只存在于各轮工程记录的口头描述中（如「55 项测试通过」），没有按文件/领域/模块的清单，零覆盖模块从未被系统列出。本轮为首次全量结构盘点，无旧结构数据可比对。

## 5. 实际动作与命令

1. 通读 `AGENTS.md`、`EVALUATION_LOOP.md` 顶部路线图、`tests/` 结构与两个代表文件（`tests/test_auth_profile_audit.py`、`tests/run_ci_suite.py`）确认测试形态（pytest 函数式 + unittest.TestCase 类式 + 命名约定）。
2. 调研全量 import 形态：`grep` 统计 `tests/*.py` 的本地包引用，确认 `from <pkg> import <name>`（如 `from scripts import audit_public_http`）与点式（`from retrieval.bm25 import BM25Index`，94 处）两种形态；确认根级模块 `config/domains/document_library/llms/server`。
3. TDD Red：先写 `tests/test_test_structure_map.py`（内嵌 fixture），运行确认失败 `ModuleNotFoundError: No module named 'scripts'`（实现未存在，Red 证据真实）。
4. 实现 `scripts/test_structure_map.py`，首轮 Green 前有 4 项失败，逐一归因修复：
   - 符号计数期望值笔误（fixture 实际 7 个函数：4 顶层 def + 3 方法，注释漏数 1 个）——修正测试期望为 7；
   - `from scripts import audit_public_http` 未解析出 `scripts.audit_public_http`——增加静态规则：`from <产品包> import <name>` 时以只读文件系统检查（`<pkg>/<name>.py` 或 `<pkg>/<name>/__init__.py` 存在）识别子模块，区分 `from storage import db`（子模块）与 `from storage import Base`（`__init__` 再导出符号），不做任何运行时导入验证；
   - `rate_limit` 下划线形式缺关键词——infra content 规则补 `rate_limit`，`cache` 已在 infra 规则中；
   - 收尾时另修两处实现缺陷：unittest.TestCase 属性形式基类（`ast.Attribute`）漏计——新增 `_inherits_testcase` 同时识别 Name/Attribute 两形态并补测试用例；删除 `extract_file_info` 内冗余三元分支与 RUNNER_HINTS 死代码。
5. Green：聚焦测试 `25 passed`（`python -m pytest tests/test_test_structure_map.py -q`；与仓库 CI 形态一致，CI 用 `python -B tests/run_ci_suite.py` 普通模式，`-I` 隔离模式只用于运行本盘点主脚本本身）。
6. 真实运行：`python -I scripts/test_structure_map.py --root . --json docs/engineering-delivery/test-map-20261130/test_structure_map.json`，输出存档。
7. 零覆盖清单：用共享 venv 内联脚本对比「产品模块全集（111）」与「被 import 的模块集（80）」，得出 31 个零覆盖模块（见第 8 节）。
8. ruff check 通过（第 10 节）。

## 6. 原始证据

Red（首轮，实现未存在）：
```
E   ModuleNotFoundError: No module named 'scripts'
!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
```

Red→Green 中间轮（4 项失败，修复前）：
```
FAILED tests/test_test_structure_map.py::TestSymbolCounts::test_counts_functions_classes_and_test_items_from_mixed_source
FAILED tests/test_test_structure_map.py::TestDomainClassification::test_content_keywords_classify_when_filename_has_no_signal
FAILED tests/test_test_structure_map.py::TestImportAnalysis::test_extracts_local_modules_from_import_and_from_import
FAILED tests/test_test_structure_map.py::TestReverseMapping::test_builds_module_to_protecting_tests_mapping
4 failed, 20 passed in 0.68s
```

Green（最终，含 3 次断连恢复后补的 unittest.TestCase 用例）：
```
.........................                [100%]
25 passed in 0.76s
```

真实运行（完整摘要）：
```
root: .
files scanned: 116
total test items: 520
domain distribution:
  evaluation     files=37   test_items=176
  retrieval      files=34   test_items=163
  infra          files=18   test_items=49
  answer         files=16   test_items=109
  auth           files=10   test_items=18
  unclassified   files=1    test_items=5
module protection map (top 20 by protecting test count):
  config                                    29 test file(s)
  storage                                   22 test file(s)
  agents.graph                              19 test file(s)
  storage.models                            18 test file(s)
  llms                                      16 test file(s)
  agents                                    14 test file(s)
  retrieval.hybrid                          13 test file(s)
  server                                    12 test file(s)
  storage.db                                12 test file(s)
  scripts                                   10 test file(s)
  storage.cache                             10 test file(s)
  agents.memory                              8 test file(s)
  retrieval.bm25                             8 test file(s)
  quiz                                       6 test file(s)
  scripts.answer_unit_contract               6 test file(s)
  storage.repos                              6 test file(s)
  agents.sources                             5 test file(s)
  domains                                    5 test file(s)
  scripts.compile_nist_source_units          5 test file(s)
  quiz.stats                                  4 test file(s)
wrote docs/engineering-delivery/test-map-20261130/test_structure_map.json
```

零覆盖清单计算：
```
product modules total: 111
protected (imported by >=1 test): 80
uncovered: 31
```

## 7. 结果

### 领域分布表（按文件数降序）

| 领域 | 测试文件数 | 测试项数（顶层 test_* 函数 + Test* 类内 test_* 方法） |
|---|---|---|
| evaluation | 37 | 176 |
| retrieval | 34 | 163 |
| infra | 18 | 49 |
| answer | 16 | 109 |
| auth | 10 | 18 |
| unclassified | 1 | 5 |
| **合计** | **116** | **520** |

- 注：扫描对象为 `tests/` 全部 116 个 `.py`（含 harness/runner 类文件如 `run_ci_suite.py`、`eval_*.py`，它们多数无 `test_*` 符号或按内容归类）。unclassified 仅 1 个文件（`tests/test_load_fixture.py`，5 个测试项）。
- `.cjs`（16 个浏览器 E2E）不在 Python AST 范围，未计入上表。

### 零覆盖产品模块清单（31 个，未被任何测试直接 import）

- `agents/`：`course_evidence`、`usage`
- `data_ingest/`：`build_index`、`parse_courses`
- `quiz/`：`calibration`（`quiz/__init__` 为门面，另有 `test_calibration_profile.py` 但其 import 的是 scripts/fixture，未直接 import quiz.calibration）
- `storage/`：`data_http`、`diagnostics`、`evaluation_http`、`request_traces`、`submissions`
- `scripts/`（21 个）：`audit_business_profile`、`audit_card_materialization`、`audit_db_readiness`、`build_taxonomy`、`create_blind_review_packet`、`create_external_adjudication_packet`、`eval_flash_small`、`evaluate_attribution`、`freeze_atomic_judge`、`import_to_db`、`migrate_data_catalog`、`migrate_evaluation`、`prepare_auth_limit_profile`、`regression_battery`、`run_rag_answer_comparison`、`score_blind_review`、`serve_evaluation`、`verify_data_catalog`
- 根级：`document_library`
- （`quiz/__init__`、`storage/__init__` 记为包门面本身，不计零覆盖缺陷，但如实列出。）

### 模块反向保护映射（Top 20）

见第 6 节原始证据。完整映射在 `test_structure_map.json` 的 `module_protection` 键。

## 8. 失败归因

- Red 首轮的 4 项失败全部归因于实现缺口与 fixture 笔误，非环境问题：(a) `from <pkg> import <name>` 形态未解析（实现缺口）；(b) `rate_limit` 下划线关键词缺失（规则缺口）；(c) 符号计数期望值 6→7（fixture 注释漏数，测试自身笔误，非实现错）；(d) 同 (a) 的映射断言连带失败。全部修复后 Green，失败轮次完整保留在第 6 节。
- 本轮经历了 3 次平台连接中断（非任务失败），每次恢复先以 `git status`/`git log`/读文件核对落盘进度再继续，未出现丢改动；中断不产生额外失败。

## 9. 局限

- **静态分析不等于执行覆盖**：import 反向映射只证明「测试引用了模块」，不证明运行时分支覆盖；零覆盖清单只指「无直接 import 保护」，被间接经门面（如 `quiz/__init__`）、HTTP 端到端或 runner 脚本触达的模块不计入保护。零覆盖 ≠ 零执行。
- **领域归类是启发式**：文件名关键词优先、内容关键词次之，六域规则保守，多域命中时按固定顺序取先；归类结果不能替代人工判断测试意图。
- **符号计数是结构计数**：`test_*` 函数与类内方法计数不区分参数化测试（`@pytest.mark.parametrize` 会展开为 N 个用例但只计 1 个函数），故「测试项数」≤ 实际用例数。
- `.cjs`（16 个 Node 侧浏览器 E2E）与 `tests/fixtures/` JSON 不在本盘点 AST 范围。
- 本轮 worktree 基于主分支历史点 8cfc41c，主分支已推进至 c93164d（含大量新合并）；主会话合并时清单需重跑一次以反映新增测试。

## 10. 费用

- 外部模型调用 0 次、网络请求 0 次、费用 0 元。仅消耗平台额度（本轮只读盘点 + 聚焦测试运行）。
- data/ 未触碰（只读盘点未打开任何 data/ 文件）。

## 11. 下一步

- 将零覆盖清单与 G 代理的全量回归基线对照：优先补测「零直接 import 保护 + 在 G 基线中无对应测试文件」的产品模块（候选：`storage.submissions`、`storage.diagnostics`、`storage.request_traces`、`quiz.calibration`、`agents.usage`、`agents.course_evidence`）。
- 主会话合并本分支后重跑 `scripts/test_structure_map.py --json` 更新基线（主分支 c93164d 的新增测试未包含在本清单）。
- 考虑为 `scripts/` 下 21 个零覆盖运维脚本按使用频率分级：高频改动的（如 `regression_battery`、`verify_data_catalog`）优先补测，一次性迁移脚本（`migrate_data_catalog`、`migrate_evaluation`）可不补。
- 防漂移检查：本轮改善的实际失败是「结构不可见」——零覆盖模块从未被系统列出，补测优先级缺乏证据；验证方式即本清单 + G 基线对照。

## 12. 停止原因

既定四件套（脚本 + 测试 + 真实运行结果 JSON + 记录 README）已全部完成并自洽，聚焦测试 25 通过、ruff 通过、真实运行已存档，验收条件 1–6 全部满足。按任务边界（不跑全量回归、不 push、不合并主分支），本轮到此收尾；主分支合并与清单重跑留待主会话。
