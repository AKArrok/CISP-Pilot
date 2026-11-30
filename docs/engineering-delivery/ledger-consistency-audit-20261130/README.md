# 路线图顶部记录与账本一致性只读审计（2026-11-30）

并行 sprint 审计代理 E，分支 `agent/ledger-consistency-audit-20261130`，基于 `8cfc41c`。

## 问题与目标

EVALUATION_LOOP.md 顶部路线图每条记录都引用报告文件和数字（回执数、估算费用、开放案例）。历史上出现过「旧记录被当成现状」「审阅把题设当成回答断言」这类可信度问题。本轮目标：只读审计路线图顶部（第 1-118 行）记录与其引用的 `docs/engineering-delivery/...` 文件、`cisp-coverage-20261128/continuation.json` 的一致性，产出机器可读差异清单；不修改任何现有文件，不为通过而改写路线图、题设或账本。

## 验收条件（先写清再运行）

1. 新增只读脚本 `scripts/roadmap_consistency_audit.py`：解析路线图顶部条目；核对引用文件存在性；对 cisp-coverage-20261128 相关条目抽取 continuation.json 字段与行内数字核对；输出 JSON 差异清单，每条标 `ok` / `missing_file` / `number_mismatch` / `unverifiable`；行内无可核对数字或账本无对应字段时标 `unverifiable`，不编造结论；发现 `missing_file` 或 `number_mismatch` 时退出码非零。
2. 新增 `tests/test_roadmap_consistency_audit.py`，fixture 全部在 `tmp_path` 自建（不冒充真实历史目录），至少覆盖三种情况：引用文件不存在→`missing_file`；行内数字与 JSON 不符→`number_mismatch`；一致→`ok`。
3. 对真实 `EVALUATION_LOOP.md` + `cisp-coverage-20261128/continuation.json` 运行一次，差异清单存为本目录 `findings.json`，README 逐条列出差异与建议（只建议，不代改）。
4. 新文件通过 Ruff 检查；测试全绿；只加本轮新建路径，不 push。

## 输入及哈希（审计对象 = HEAD 8cfc41c 版本）

- 仓库 HEAD：`8cfc41c843a8d45cbbb44b97f311eca877236271`（worktree `D:/Users/ASUS/Desktop/学习资料/代码/CISP/.worktrees/ledger-audit`，新建于本分支 `agent/ledger-consistency-audit-20261130`）。
- `EVALUATION_LOOP.md`：206 行，SHA256 `259f1e32a2834a495726ad3b67f97a67fcead7584c61200b0311d6743d344d8c`。审计范围为其顶部第 1-118 行（路线图节），其后按日期记录属历史，不在本轮核对范围。
- `docs/engineering-delivery/cisp-coverage-20261128/continuation.json`：105 行，SHA256 `8da99b1ffa2acc07d9f024768e6e0e69ec07f37d68b9cd90d059c52e7d5b5b4a`。
- 说明：本仓库检出中 `data/cisp_qa.db` 不存在（`git ls-files` 未跟踪，本机工作区亦无此文件），本轮零数据库访问、零网络、零模型调用，无库哈希可记。

## 基线

审计开始前 worktree 为 `8cfc41c` 干净检出，`git status` 无任何改动；主仓库工作区未触碰。审计前后 worktree 内除本目录与两个新增源文件外无任何变更（见下文「实际动作」末尾的 status 复核）。

## 实际动作与命令

1. 新建 worktree（主仓库目录下执行）：
   `git worktree add "D:/Users/ASUS/Desktop/学习资料/代码/CISP/.worktrees/ledger-audit" -b agent/ledger-consistency-audit-20261130 8cfc41c`
2. TDD Red：先写 `tests/test_roadmap_consistency_audit.py`（9 个用例：missing_file、number_mismatch、ok、开放案例数核对、无可核对数字→unverifiable、非 delivery 链接忽略、损坏 continuation.json、退出码与 `--json` 输出、真实仓库只读冒烟），首跑报 `ModuleNotFoundError: No module named 'scripts.roadmap_consistency_audit'`（Red 确认）。
3. Green：实现 `scripts/roadmap_consistency_audit.py`。首跑 4 个失败，其中 2 个为测试自身断言写错（title 字段误当文件名断言；dispatched/receipts 字段顺序反了），修正测试后 9 项全部通过。
   - 测试命令：`"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/test_roadmap_consistency_audit.py -q` → `9 passed in 0.11s`。
4. 真实运行（只读，`-I` 隔离模式）：
   - 人类可读：`python.exe -I scripts/roadmap_consistency_audit.py --repo-root .` → 退出码 1，输出见下节摘录。
   - JSON：`python.exe -I scripts/roadmap_consistency_audit.py --repo-root . --json`（Windows 控制台默认 GBK，Python 子进程需 `-X utf8` 保证 stdout 为 UTF-8；本轮用 `sys.executable -I -X utf8` 经 subprocess 捕获后写入）。
5. 把完整 53 条差异清单连同审计上下文（时间、HEAD、输入哈希）写入 `docs/engineering-delivery/ledger-consistency-audit-20261130/findings.json`（69,169 字节）。
6. Ruff：共享 venv 内无 ruff 模块（`python -m ruff` 报 `No module named ruff`），按监督代理指引改用系统 ruff：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/roadmap_consistency_audit.py tests/test_roadmap_consistency_audit.py` → `All checks passed!`（ruff 0.16.0）。
7. 复核：`git status --short` 仅含三个新建路径（脚本、测试、本记录目录）；`git diff` 对既有文件为空。

## 原始证据（真实运行输出摘录）

```
$ python.exe -I scripts/roadmap_consistency_audit.py --repo-root .
roadmap entries: 53 | ok: 47 | missing_file: 0 | number_mismatch: 2 | unverifiable: 4
line 27 [unverifiable] 11月29日本机收尾核对完成，真实门禁未通过
line 33 [unverifiable] 11月29日关系证据二次核对离线通过
line 37 [unverifiable] 11月28日三批CISP最终验收已冻结并通过本机预检
line 45 [number_mismatch] 11月28日B2范围正反对照通过，A1找回原PDF关系证据
    dispatched: roadmap=7 continuation=None
    max_calls: roadmap=3 continuation=None
    max_cny: roadmap=0.145152 continuation=0.338688
line 47 [number_mismatch] 11月28日关系证据与追问范围受控复测完成，定向门槛仍开放
    dispatched: roadmap=14 continuation=None
    receipts: roadmap=14 continuation=None
    max_calls: roadmap=7 continuation=None
    max_cny: roadmap=0.338688 continuation=0.677376
line 51 [unverifiable] 11月28日逐问项作答及覆盖审阅候选离线通过，等待真实复测授权
```

`--json` 摘要：`{"ok": 47, "missing_file": 0, "number_mismatch": 2, "unverifiable": 4}`，退出码 1。

## 结果（差异计数与逐条列表）

共解析 53 条路线图顶部条目（全部含 `docs/engineering-delivery/` 链接的记录行）：

- 引用文件存在性：53/53 的引用文件全部存在，`missing_file: 0`。
- cisp-coverage-20261128 账本核对：19 条匹配到 continuation.json 顶层键，其中 17 条全部数字一致（`ok`）。
- `number_mismatch: 2`（详见下）。
- `unverifiable: 4`（详见下）；其余 30 条为非 coverage 账本条目，仅完成文件存在性核对（`ok`）。

### number_mismatch（2 条）

1. **EVALUATION_LOOP.md 第 45 行**「11月28日B2范围正反对照通过，A1找回原PDF关系证据」（topic `gate_probe`）：
   - `max_cny`：路线图行内「最多3次、0.145152元」，continuation.json `gate_probe.max_cny = 0.338688`。
   - `dispatched=7`、`max_calls=3` 在 `gate_probe` 键下无对应字段（标记无法核对，未计为不符）。
   - 人工复核：路线图行内 0.145152 元是 GATE_PROBE_RESULTS.md 尾段「后续A1单题恢复实测……人民币上限0.145152元」的下一批冻结上限，而 continuation.json `gate_probe.max_cny=0.338688` 是 gate_probe 批自身的人民币峰值上限（FOLLOWUP_RESULTS.md 记「最多7次、0.0508032美元，人民币高峰未缓存价上限0.338688元」）。两边数字各自与来源报告一致，属于「行内的下一批上限」与「账本的本批上限」口径不同；脚本的「行内下一批上限 ↔ 账本本批上限」默认映射在这里失真。该行 7次/7回执、估算0.0035217美元与账本一致，无实质账目错误。
2. **第 47 行**「11月28日关系证据与追问范围受控复测完成，定向门槛仍开放」（topic `followup`）：
   - `max_cny`：路线图行内「冻结最多7次、0.338688元」，continuation.json `followup.max_cny = 0.677376`。
   - `receipts=14` 在 `followup` 顶层键无对应字段（`followup.result.receipts=14` 存在，嵌套一级；`dispatched=14`、`max_calls=7` 同样无顶层字段）。
   - 人工复核：与第 45 行同型。0.338688 元是 followup 报告尾段给出的「下一批 gate_probe 最多7次……0.338688元」上限，账本 `followup.max_cny=0.677376` 是 followup 批自身上限；口径不同，非账目错误。行内 14次/14回执、估算0.0088272美元与账本一致（`followup.result` 内 receipts=14、estimate_usd=0.0088272）。

### unverifiable（4 条，未发现错误，只说明无法机械核对）

3. **第 27 行**「11月29日本机收尾核对完成」：行内写法为「复算148次回执」「11个未达标案例」等，不匹配脚本预设的「N次/M回执、估算X元」句式，脚本抽不出可核对数字。人工抽查 LOCAL_CLOSEOUT.md：148 次回执与报告一致（80+28+40=148），continuation.json `local_closeout.original_open_cases=11` 与「11个未达标案例」一致。
4. **第 33 行**「11月29日关系证据二次核对离线通过」：引用 RELATION_RECHECK.md，行内有「最多23次、1.112832元」，但 continuation.json 中该数字位于 `relation_recheck` 键（键锚词 RELATION_RECHECK_RESULTS.md），本行锚词 RELATION_RECHECK.md 没有独立顶层键，脚本判无匹配键。人工抽查：1.112832 元与 `relation_recheck.max_cny` 一致。
5. **第 37 行**「11月28日三批CISP最终验收已冻结并通过本机预检」：引用 FINAL_ACCEPTANCE_PREPARATION.md，行内有「最多148次、2.72元」，continuation.json 无该报告的独立顶层键（`final_acceptance` 锚定 RESULTS 而非 PREPARATION），脚本判无匹配键。人工抽查：148 次、2.72 元与 `final_acceptance.max_calls=148`、`max_cny=2.72` 一致，也与 FINAL_ACCEPTANCE_PREPARATION.md 一致。
6. **第 51 行**「11月28日逐问项作答及覆盖审阅候选离线通过」：引用本目录 README.md，行内「两批合计最多34次、0.2467584美元」为 preparation 阶段合计上限；continuation.json 无 README.md 对应顶层键（`egress` 键 max_usd=0.2467584、total_calls=34 实际一致，但脚本锚定机制未覆盖该映射）。人工抽查一致。

### 建议人工修正的路线图行（只建议，不代改）

- **无需要修正的实质数字错误**。两条 `number_mismatch` 经人工复核均为「行内下一批冻结上限 vs 账本本批上限」的口径差，路线图行文本身与其引用报告一致；建议后续在续写路线图时统一句式（如明确写「下一批最多X次、Y元」），并考虑在 continuation.json 为 preparation/next-batch 冻结上限增加显式键（如 `next_batch_max_cny`），使机器可直接核对，避免每次依赖人工口径判断。
- **脚本改进建议（下一步）**：① `_pick_topic` 支持「同一报告文件名出现在多个顶层键时按行内日期/最新键优先」及 `followup.result` 这类一级嵌套；② 下一批上限（「最多X次、Y元」）与账本本批上限分开字段输出，不再默认映射，减少假阳性。

## 失败归因

- Red 阶段 4 个测试失败中 2 个是测试断言自身错误（上述），2 个是脚本以当前工作目录解析引用路径导致 fixture 内文件判缺失——修正为以 `repo_root` 解析后通过。
- 真实运行两条 mismatch 的根因是脚本把「行内下一批冻结上限」机械映射到「账本本批上限」字段，属审计器口径假设错误，非路线图数据错误；已在 README 中如实区分。

## 局限

1. 本审计只核对形与数（文件存在、行内数字与账本字段相等），不能证明语义正确：如「29次/29回执」与账本一致不代表该轮评测语义合格，报告内的质量结论未被验证。
2. 账本字段覆盖有限：只机械核对 receipts/dispatched、estimate_cny、max_calls、max_cny、开放案例数（open/local_open/quality_open）等；美元估算（estimate_usd）因路线图多行混用「美元/元」口径本轮未纳入 mismatch 判定，仅在字段存在时记录。
3. 审计对象是 HEAD `8cfc41c` 的版本；用户主工作区可能有未提交改动，差异结论以 HEAD 为准，不代表主工作区现状。
4. `unverifiable` 不等于有问题：4 条均经人工抽查与报告一致，机械核对无法覆盖这些句式；反之 `ok` 也不等于语义正确。
5. 路线图顶部范围取第 1-118 行（到「资源」行为止）；若后续路线图改版，需更新 `ROADMAP_HEADER_LINES`。

## 费用

外部调用 0：零模型调用、零网络、零数据库访问；仅本地文件读取与 pytest/ruff 运行。

## 下一步

- 将上述脚本改进（嵌套键、下一批上限独立字段、`--json` 在 Windows GBK 控制台的 UTF-8 处理已在 README 记录）留给后续轮次；如其他 sprint 需要可复用本脚本对其他 continuation 目录扩展锚定映射。
- 路线图本身无需数据修正；若用户认可，可由维护者决定是否统一「下一批上限」句式。

## 停止原因

任务全部完成：脚本、测试（Red→Green）、真实审计运行、findings.json、README 记录、Ruff 检查均已交付；未 push（按边界要求），等待提交后由并行 sprint 汇总。
