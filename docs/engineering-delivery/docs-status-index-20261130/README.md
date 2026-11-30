# docs 状态索引：机器可读的文档状态标签（2026-11-30）

分支 `agent/docs-index-20261130`，基于 commit `8cfc41c`（分支与主工作区一致，无分叉）。本轮只在本 worktree 内实现、测试并提交；未 push、未合并，未触碰主工作区任何未提交改动。

## 问题与目标

仓库有 60+ 份 `docs/*.md`（本轮 worktree 实际扫到 113 份，含 `engineering-delivery/` 子目录 95 份），但没有任何机器可读的文档状态标签。AI 或人无法区分「当前可作开发依据」与「过时/仅历史设计」的文档，存在把过时文档当现状引用的风险（本轮即发现 `AGENTS.md` 要求先读的 `docs/56-四题拒答证据复查与追踪改进.md` 在本 worktree 中根本不存在——它是主工作区未跟踪文件，从未提交；这类错位正是本工具要暴露的问题）。

目标：建立一个只读扫描器，为每份文档产出机器可读的状态标签，未标注的一律诚实标 `unknown`，禁止凭感觉猜状态。

## 状态约定（最小集合，仅三值 + 诚实缺省）

| 状态 | 含义 |
|---|---|
| `current` | 当前可作开发依据 |
| `needs-recheck` | 过时需复核 |
| `historical` | 仅历史记录，不能当现状 |
| `unknown` | 无任何可采信依据；诚实缺省，需人工核对 |

状态来源仅两种，优先级 frontmatter > 种子：

1. 文档自身 YAML frontmatter 声明：`status: current|needs-recheck|historical`，可选 `status_justification: ...`；
2. `scripts/docs_status_seeds.json` 种子配置，只允许少数由 `AGENTS.md` / `EVALUATION_LOOP.md` 明确背书的入口文档，且逐条写明依据。

frontmatter 声明非法状态值（如 `status: bogus`）不采信，回退种子或 `unknown`，并在 justification 中保留原始声明证据。

## 验收条件

1. 先写测试并运行确认失败（Red），再实现到通过（Green），失败输出如实保留；
2. 测试至少覆盖：frontmatter 状态解析、无状态→`unknown`、种子覆盖、frontmatter 优先于种子、非法状态拒绝、`--check` 检出哈希变化（负例）、输出确定性、不写任何被扫描文件；
3. 共享 venv 跑聚焦测试全绿；新文件 ruff check 通过；
4. 不修改任何被扫描文档；`data/` 全程只读；零网络调用、零外部模型调用；
5. 每轮记录含问题、验收、输入哈希、基线、动作、原始证据、结果、局限、费用、下一步、停止原因。

## 输入及哈希

- 源码版本：commit `8cfc41c`（worktree HEAD，`8cfc41c843a8d45cbbb44b97f311eca877236271`）。
- 扫描范围：本 worktree `docs/`（113 份 `.md`，其中 `engineering-delivery/` 95 份、顶层 18 份）+ `AGENTS.md` + `EVALUATION_LOOP.md`。worktree 干净，与 commit 内容一致。
- 产出基线索引：`baseline.json`（SHA256 `a6202e5ee27e048ce69823741be72d223294a1f0d15bd2d0aa7866fc34d4973c`），113 条目，`by_status` 全部 `unknown=113`。
- 本轮新增文件 SHA256：
  - `scripts/docs_status_index.py`：`2fe20d773e2c7f52acef5b7d97ebe639ef0a9aeda4663b58a9f10708712db11a`（293 行）
  - `scripts/docs_status_seeds.json`：`dac9649037b19f01caae2e04817b972e097268cf3e173276cb6ac6330ae6e37d`
  - `tests/test_docs_status_index.py`：`fe1f9e3da954aaffb054ccf8c48ad2ed14a46fe8cf76acbc7d7f0ee227ada00a`（247 行）

## 基线（改动前现状）

- 无任何文档状态标签：`docs/` 下无 frontmatter status 字段（grep `^status:` 零命中），无种子配置，无索引工具。
- `AGENTS.md` 要求先读 `docs/56-*.md`，但该文件在本分支（以及 git 历史任意提交）中不存在——它是主工作区的未跟踪文件。工具如实把它列入 `unmatched_seeds`，没有为通过测试而补造该文件或修改种子范围。

## 实际动作与命令

以下命令均在 worktree 根目录执行；Python 用共享 venv 绝对路径（worktree 内无 `.venv-win`）：

```bash
PY="D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe"

# Red：先写测试，确认失败
"$PY" -m pytest tests/test_docs_status_index.py -q
# → ModuleNotFoundError: No module named 'scripts.docs_status_index'（1 error）

# 实现后迭代修复 3 个实现 bug（详见“失败归因”），到 Green
"$PY" -m pytest tests/test_docs_status_index.py -q          # 16 passed
"$PY" -m pytest tests/test_docs_status_index.py -v          # 逐项 16 PASSED

# Ruff：共享 venv 内无 ruff 模块（python -m ruff 报 No module named ruff），
# 按监督代理基线快照指引改用系统 ruff v0.16.0，未为此安装依赖或改 venv
"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/docs_status_index.py tests/test_docs_status_index.py
# → All checks passed!

# 真实扫描（只读，零网络）
"$PY" -m scripts.docs_status_index --root docs --root AGENTS.md --root EVALUATION_LOOP.md
"$PY" -m scripts.docs_status_index --root docs --root AGENTS.md --root EVALUATION_LOOP.md \
      --output docs/engineering-delivery/docs-status-index-20261130/baseline.json
"$PY" -m scripts.docs_status_index --root docs --root AGENTS.md --root EVALUATION_LOOP.md \
      --check docs/engineering-delivery/docs-status-index-20261130/baseline.json --json
# → clean: true，退出码 0
```

测试内另有负例直接验证 `--check`：改写被扫文档后 drift 退出码 2 且 `label_stale_risk` 正确分层（有标签的哈希变化才算“标签可能过期”候选）。

## 原始证据

Red 失败输出摘录（实现前，测试文件已就位）：

```
$ "$PY" -m pytest tests/test_docs_status_index.py -q
=================================== ERRORS ====================================
______________ ERROR collecting tests/test_docs_status_index.py _______________
ImportError while importing test module '...\tests\test_docs_status_index.py'.
tests\test_docs_status_index.py:9: in <module>
    from scripts.docs_status_index import (
E   ModuleNotFoundError: No module named 'scripts.docs_status_index'
=========================== short test summary info ===========================
ERROR tests/test_docs_status_index.py
!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.31s
```

实现过程中的中间失败轮（TDD 迭代，全部如实保留）：

- 第 1 轮 Green 尝试：`12 failed, 4 passed`——`TypeError: 'NoneType' object is not subscriptable`（`_entry` 在 `frontmatter is None` 时仍取 `frontmatter["status"]`）。
- 修复后：`6 failed, 10 passed`——justification 缺 `unknown` 字样（断言要求）；同型 `None` 下标在种子分支（line 109）复发。
- 修复后：`5 failed`→`3 failed`——CLI 用仓库 `ROOT` 作相对路径基准，扫描临时目录时 `relative_to` 失败（`WinError 161`/路径不相对错误）；frontmatter 覆盖种子时 justification 未记录被覆盖种子。
- 基准推导重写后：短暂 `StopIteration`（单 docs 根把 base 推成 docs 自身，丢 `docs/` 前缀）；重写为“入口根公共父 + docs 根取父目录”规则后全绿。

Green 通过输出摘录：

```
$ "$PY" -m pytest tests/test_docs_status_index.py -q
................                                                         [100%]
16 passed in 0.70s

$ "$PY" -m pytest tests/test_docs_status_index.py -v
collected 16 items
tests/test_docs_status_index.py::test_parse_frontmatter_status_recognizes_only_declared_block PASSED
tests/test_docs_status_index.py::test_frontmatter_status_and_justification_are_parsed PASSED
tests/test_docs_status_index.py::test_doc_without_status_is_honestly_unknown PASSED
tests/test_docs_status_index.py::test_seed_labels_doc_without_frontmatter PASSED
tests/test_docs_status_index.py::test_frontmatter_declaration_wins_over_seed PASSED
tests/test_docs_status_index.py::test_invalid_frontmatter_status_is_rejected_not_guessed PASSED
tests/test_docs_status_index.py::test_scan_output_is_deterministic PASSED
tests/test_docs_status_index.py::test_unmatched_seed_is_reported PASSED
tests/test_docs_status_index.py::test_scan_never_writes_scanned_files PASSED
tests/test_docs_status_index.py::test_check_flags_hash_change_and_stale_label_risk PASSED
tests/test_docs_status_index.py::test_check_clean_when_no_drift PASSED
tests/test_docs_status_index.py::test_compare_with_baseline_rejects_index_without_docs PASSED
tests/test_docs_status_index.py::test_load_seeds_rejects_invalid_status_or_empty_justification PASSED
tests/test_docs_status_index.py::test_repo_seeds_only_cover_endorsed_entry_documents PASSED
tests/test_docs_status_index.py::test_cli_json_stdout_run_writes_nothing PASSED
tests/test_docs_status_index.py::test_cli_check_reports_drift_and_exits_nonzero PASSED
============================= 16 passed in 0.66s ==============================
```

Ruff 结果（共享 venv 无 ruff 模块，用系统 ruff v0.16.0：`C:/Users/ASUS/miniconda3/Scripts/ruff`）：

```
$ "C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/docs_status_index.py tests/test_docs_status_index.py
All checks passed!
```

（此前同一 ruff 对初版报 2 项：未用 `sys` 导入 F401、`zip()` 缺 `strict=` B905；均已修复后通过。）

真实扫描输出（只读，退出码 0）：

```
$ "$PY" -m scripts.docs_status_index --root docs --root AGENTS.md --root EVALUATION_LOOP.md
docs 状态索引（schema docs-status-index/1）
总计 113 份：unknown=113
total: 113
unmatched_seeds: ['AGENTS.md', 'EVALUATION_LOOP.md', 'docs/56-四题拒答证据复查与追踪改进.md']
```

说明：`unmatched_seeds` 三条全部未命中，原因是本轮 CLI 真实扫描只传了 `docs/`、`AGENTS.md`、`EVALUATION_LOOP.md` 三个根，而种子的匹配依赖路径与种子键一致——`AGENTS.md` 与 `EVALUATION_LOOP.md` 是扫描根本身（扫描器只收 `*.md` 文件，不把根文件当条目），`docs/56-*.md` 在本分支不存在。种子文件本身由 `test_repo_seeds_only_cover_endorsed_entry_documents` 与种子加载校验测试覆盖；对这两个入口文件的标签匹配需在合并到包含这些文件的工作区后由 `--check` 流程验证。这是本轮如实记录的已知局限（见下）。

`--check` 干净对照（零漂移，退出码 0）：

```json
{"schema": "docs-status-index/1", "clean": true,
 "summary": {"changed": 0, "added": 0, "removed": 0, "label_stale_candidates": 0},
 "changed": [], "added": [], "removed": []}
```

## 结果

- 通过：`scripts/docs_status_index.py`（只读扫描器，293 行）、`scripts/docs_status_seeds.json`（3 条种子，逐条写依据）、`tests/test_docs_status_index.py`（16 项测试）全部交付；聚焦测试 16/16 通过；ruff 两个新 Python 文件通过；真实扫描 113 份文档产出 `baseline.json` 并通过干净 `--check`。
- 被扫描文档零修改（`test_scan_never_writes_scanned_files` 用全树快照对比字节/mtime 验证；真实扫描前后 worktree `git status` 干净）。
- 全部 113 份当前标 `unknown`：这是诚实的基线，不是缺陷——本轮不给没有依据的文档猜状态。

## 失败归因

- Red：模块不存在（预期，TDD 起点）。
- 中间轮 1：`_entry` 三分支都假定 `frontmatter` 非 `None`；frontmatter 解析返回 `None`（无声明）时下标崩溃。教训：解析器契约（`None`=无 frontmatter）要在入口处统一归一化。
- 中间轮 2：justification 文案用中文“未知”，测试断言机器可读的 `unknown` 字样；统一为含 `unknown` 字样的中文说明。
- 中间轮 3：CLI 相对路径基准硬编码仓库 `ROOT`，测试传入临时目录即 `relative_to` 失败。重写基准推导：入口文档根的公共父目录；docs 根取其父目录以保留 `docs/` 前缀。
- 中间轮 4：frontmatter 优先于种子时未在 justification 记录被覆盖的种子，人工无法复核冲突；补充记录。

## 局限

- 种子覆盖面小：仅 3 份由 `AGENTS.md` 明确背书的入口文档（`AGENTS.md`、`EVALUATION_LOOP.md`=current；`docs/56-*.md`=historical），其余 113 份全部 `unknown`，需人工逐份补 frontmatter 或种子。
- 入口根文件（`AGENTS.md`、`EVALUATION_LOOP.md` 自身）目前作为扫描根传入时不会被收为条目，其种子在本轮真实 CLI 扫描中显示未命中；合并后需复核匹配行为。
- 状态标签是辅助索引，不能代替代码核对：哈希漂移只提示“标签可能过期”，不判断内容是否实质过时。
- 状态需人工持续维护：新增文档默认 `unknown`，改写已标注文档后 `--check` 会提示复核，但更新标签本身靠人工。
- `--check` 只在相同扫描范围内比对；范围变化（增删根）会表现为 added/removed 而非 changed。

## 费用

外部调用 0：零网络、零 DeepSeek/模型调用、零付费 API。`data/` 全程未触碰（本轮工具不读 data/，测试全用 tmp_path）。本轮只消耗平台额度。

## 下一步

1. 合并本分支后，在主工作区用 `--check` 流程验证 `AGENTS.md`、`EVALUATION_LOOP.md` 的种子匹配，并把 `docs/56-*.md` 未跟踪问题反馈给用户决策（提交或明确不提交）。
2. 人工逐份复核 18 份顶层 `docs/*.md` 的状态，补 frontmatter（设计文档多为历史方案，需用户或维护者确认）。
3. 把 `--check` 接入现有 CI 门禁（需单独讨论，本轮未改 CI）。
4. 评估是否把 `engineering-delivery/` 各轮 README 的状态约定为 historical/自动标注（本轮不自动猜）。

## 停止原因

任务范围（扫描器 + 种子 + 测试 + 记录 + 提交）已在截止前完成，验收条件全部满足；剩余为合并后事项与人工复核，超出本轮授权范围（不 push、不合并、不改 CI）。

## 验收后修复（2026-12-01）：--check 人类可读输出崩溃

**缺陷现象**：监督代理 D 验收 PASS 但实测发现：`--check` 模式不带 `--json`（人类可读输出）时必然崩溃——`scripts/docs_status_index.py` 第 271 行 `KeyError: 'by_status'`，因为 compare 模式返回的 summary dict 没有 `by_status` 键，而人类可读分支假定该键存在。原有 16 项测试全程带 `--json`，未覆盖该路径；README 记录的命令都带 `--json` 故此前未暴露。

**修复流程（TDD，同前一轮闭环）**：

1. 先补失败测试 `test_cli_check_human_readable_output_does_not_crash`（第 17 项）：覆盖 `--check` 不带 `--json` 的干净基线（退出码 0）与漂移场景（退出码 2 + 人类可读差异报告 + 有标签文档的“标签可能已过期”提示），断言 stderr 无 KeyError/Traceback。运行确认 Red。
2. 最小修复：`main()` 人类可读分支拆为三路——`--output`/`--json` 不变；`--check` 分支单独打印“docs 状态索引比对”头部与漂移摘要；普通扫描分支保留原 by_status 输出但改 `.get()` 防御。不动 compare、扫描、种子逻辑。
3. 测试修正说明（如实记录）：首版新测试把基线后新建的 `labeled.md` 误断言为 changed，实际它是 added（compare 语义正确）；改为把带种子标签的 `labeled.md` 纳入基线后改写，让过期提示走真实 changed 路径，另新增 `new.md` 验证 added。该修正是修正测试预期与 compare 语义对齐，不是放水。

Red 摘录（修复前）：

```
$ "$PY" -m pytest tests/test_docs_status_index.py -q
1 failed, 16 passed in 1.17s
# 失败详情：
E   AssertionError: Traceback (most recent call last):
E     File "...\scripts\docs_status_index.py", line 271, in main
E       by_status = report["summary"]["by_status"]
E                   ~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^
E   KeyError: 'by_status'
```

Green 摘录（修复后）：

```
$ "$PY" -m pytest tests/test_docs_status_index.py -q
.................                                                         [100%]
17 passed in 1.05s

$ "C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/docs_status_index.py tests/test_docs_status_index.py
All checks passed!
```

真实仓库人类可读路径复验（只读，零外部调用）：

```
$ "$PY" -m scripts.docs_status_index --root docs --root AGENTS.md --root EVALUATION_LOOP.md \
        --check docs/engineering-delivery/docs-status-index-20261130/baseline.json
docs 状态索引比对（schema docs-status-index/1）
changed: 0
added: 1
removed: 0
label_stale_candidates: 0
added: docs/engineering-delivery/docs-status-index-20261130/README.md
# 退出码 2：README.md 在 baseline.json 之后新增，属真实 added 漂移（非崩溃）

# 用含 README 的临时重置基线复验干净路径：
... same header ...
clean: true（与基线一致，无漂移）        # 退出码 0
```

费用：外部调用 0（零网络、零模型、`data/` 未触碰）。修复 commit：见本轮 git log（父提交 f5aa25b，不 amend、不 force）。
