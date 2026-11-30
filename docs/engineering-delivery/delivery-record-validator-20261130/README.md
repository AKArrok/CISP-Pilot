# 交付记录完整性校验器（delivery-record-validator-20261130）

## 问题与目标

`AGENTS.md`「执行与记录」要求每轮在 `docs/engineering-delivery/<本轮目录>/` 记录十二个必需小节（问题与目标、调优方向及假设、输入/源码版本及哈希、基线、实际动作、命令和原始证据、结果、失败归因、局限、费用、下一步及停止原因），但目前没有任何机制校验记录是否齐全，人工逐轮核对容易漏项。本轮目标：把该要求变成机器可校验的模板（`_RECORD_TEMPLATE.md`）与只读校验器（`scripts/delivery_record_validator.py`），聚焦测试覆盖正例与点名缺失项的负例，并如实报告真实历史记录的差距。验收条件：

1. 模板包含全部十二个必需小节，每节一行说明加一个最小示例；
2. 校验器对完整 fixture 记录退出 0，缺「费用」或「停止原因」的负例非零退出且逐条点名缺失项；
3. 校验器对被检查文件只读，历史记录差距只报告不改写；
4. `tests/test_delivery_record_validator.py` 在共享 venv 下全绿，`ruff check` 新文件通过。

## 调优方向及假设

方向是把 AGENTS.md 的自然语言记录要求固化为「模板 + 关键词校验器 + TDD 测试」。假设：按标题关键词匹配（大小写与中英文标点容错）即可覆盖真实记录的写法变体（如 `## Cost / 费用:`），且固定十二个必需小节的清单是稳定的执行规则，不会漂移。本方案只查形不查实——内容真实性仍靠评审与证据链接，本轮不做语义判断。

## 输入与源码版本及哈希

- 源码基线：worktree `agent/delivery-validator-20261130`，基于主仓 `8cfc41c`（`Run course evidence selection through the chat application`）。
- 参照的真实记录（只读）：`docs/engineering-delivery/cisp-coverage-20261128/README.md`、`LOCAL_CLOSEOUT.md`。
- 模板与测试均为本轮新建文件，无外部输入数据；`data/` 全程未读未写。
- 校验的冻结需求：AGENTS.md 第 16 行的十二项清单（本轮未修改 AGENTS.md，其 SHA256 以仓库当前版本为准）。

## 基线

现状基线：仓库中不存在记录模板，不存在记录完整性校验器，tests/ 中无相关测试；记录齐全性只能人工目测。以「校验器与测试文件不存在、任何目录的记录都无法机器校验」为基线状态。

## 实际动作

1. 按 TDD 先写 `tests/test_delivery_record_validator.py`（7 个用例：完整 fixture 通过、缺费用负例、缺停止原因负例、英文与标点容错、`--report`/`--file` 用法与只读、模板加本轮记录通过、历史目录只读检查），运行确认 Red。
2. 写 `docs/engineering-delivery/_RECORD_TEMPLATE.md`（十二节，各带说明与最小示例）。
3. 实现 `scripts/delivery_record_validator.py`：标题正则提取 + 关键词容错匹配，`--report out.json`、`--file` 覆盖主报告名，只读不改被检文件；跑到 Green。
4. 对真实历史目录跑只读检查，把差距写入本报告；未改写任何历史文件。
5. 跑聚焦测试与 ruff check，记录原始输出。ruff 命令因共享 venv 无该模块而改用系统 ruff 0.16.0（详见「命令与原始证据」）。

## 命令与原始证据

- Red（校验器未存在时）：`"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/test_delivery_record_validator.py -q -p no:cacheprovider` → `7 failed in 0.48s`（`No such file or directory: scripts/delivery_record_validator.py`）。
- Green：同命令 → `7 passed in 0.92s`。
- Ruff：共享 venv（Python 3.11.15）内无 ruff 模块，`"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m ruff check ...` 报 `No module named ruff`；按监督代理指引改用系统 ruff：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/delivery_record_validator.py tests/test_delivery_record_validator.py`（ruff 0.16.0）→ `All checks passed!`。未向 venv 安装任何依赖。
- 历史目录只读检查命令与差距见「结果」一节；`cisp-coverage-20261128/README.md` 的原始 JSON 输出存档于本目录 `history-gap-report.json`（`--report` 产物，退出码 1，stderr 点名全部缺失小节）。
- 校验自身：`"C:/Users/ASUS/miniconda3/Scripts/ruff" check`（ruff 0.16.0）对两个新 Python 文件 `All checks passed!`。

## 结果

- 全部 7 个聚焦测试通过（Green 摘录见上）；模板、脚本、测试、本报告四类交付物齐备。
- 校验器行为符合验收条件：完整记录退出 0；缺「费用」→ 退出 1 且 stderr 点名 `费用`；缺「停止原因」→ 退出 1 且点名 `停止原因`；`## Cost / 费用:` 变体通过；`--report` 写出的 JSON 不触碰被检文件。
- 对真实历史目录的只读检查差距（不改写历史，仅报告，退出码 1）：
  - `cisp-coverage-20261128/README.md`：按标题关键词匹配，十二个必需小节全部无标题命中（完整缺失清单与 JSON 见本目录 `history-gap-report.json`）。该记录实际以「候选与本机验证」「待批准真实复测」「收尾签收条件」等标题组织，正文里语义上覆盖了问题、费用上限、下一步与停止边界（如「本轮本机阶段外部调用及费用均为0」「等待明确授权」），但缺少机器可校验的标准标题，因此判缺。
  - `cisp-coverage-20261128/LOCAL_CLOSEOUT.md`（`--file LOCAL_CLOSEOUT.md`）：同样十二节全部无标题命中；正文含「剩余外发项」「待批准」等语义内容，但无标准小节标题。
  - `cisp-closeout-20261119/README.md`（追加样本）：缺 11 节，仅「基线」有标题命中（退出码 1）。
  - 未通过 ≠ 历史记录无效：本轮校验器只查标题形，不评判历史内容；差距如实列出，不粉饰、不回改，被检历史文件字节未变（`git status` 确认工作区无历史文件改动）。

## 失败归因

- Red 阶段 7 个用例全部失败：归因于校验脚本尚未创建（`FileNotFoundError`），属预期 TDD 流程。
- 中途 2 个用例失败：`test_complete_fixture_record_passes` 断言写了「stdout 含『问题与目标』」，但校验器成功输出是 JSON（`"missing": []`），断言与实际输出格式不符，修正断言而非改输出；`test_template_and_this_round_record_pass_validation` 失败因本报告当时尚未写完，属测试先行于交付记录的正常顺序。
- 模板小节「输入与源码版本及哈希」的关键词组含 `hash`/`sha256`，`Cost / 费用` 类英文变体靠关键词组覆盖；未发现误报绿案例。

## 局限

- 关键词匹配只能证明标题存在（查形不查实），不能证明小节内容真实、证据有效或哈希正确；内容质量仍需人工评审与独立证据。
- 历史记录按新标准多数不达标，但其中部分语义内容实际存在，只是标题措辞不同；校验器不重写历史，历史差距不等于历史无效。
- 英文关键词组是人工枚举的有限集合，真实记录若用其他措辞（如 `Expense`）可能漏匹配或误匹配，需随真实样例迭代。
- 本轮未接入 CI 强制（未改 `tests/run_ci_suite.py`，按边界不做），校验器目前是手动工具。

## 费用

本轮外部模型调用 0 次、外部费用 0；未读未写 `data/cisp_qa.db` 及整个 `data/`；无网络调用。仅消耗平台额度。

## 下一步

1. 将本模板用于后续每轮新记录，并在轮末运行 `python scripts/delivery_record_validator.py docs/engineering-delivery/<本轮目录>`，退出码入轮末自查清单（需用户确认后再接入 `tests/run_ci_suite.py`）。
2. 对更多历史目录跑只读检查（本轮抽查 `cisp-coverage-20261128` 与 `cisp-closeout-20261119` 均差距明显），汇总系统性缺失小节，评估是否需要单独一轮补写历史索引（不得改写历史原文）。
3. 若真实记录出现新措辞变体导致误判，扩展关键词组并补负例回归。

## 停止原因

四项交付物（模板、脚本、测试、记录）已完成且聚焦测试全绿、ruff 通过；接入 CI 与历史目录全量盘点超出本轮授权边界（不得修改 `tests/run_ci_suite.py`），故在本轮验收边界处停止。

## 验收后修复

监督代理 D 验收本轮交付为 PASS，但实测复现一个边界缺陷：当 `--report` 输出路径指向被检记录文件本身、且 `--file` 为默认 `README.md` 时，防覆盖护栏不触发，被检 `README.md` 被直接改写为 JSON 内容——「只读」承诺在该误用路径上失效（D 实测 md5 前后变化）。本机复现一致：`/tmp/drv-repro/round/README.md` 在 `--report` 指向自身后 md5 由 `fb39faf3e50349d7c7ddcc4adbdbed71` 变为 `53fd2dbb97fb18e6ee20e13c8b4a865b`。

按 TDD 修复（父提交 `73de0f5`，不 amend、不 force）：

1. 新增负例 `test_report_output_refuses_to_overwrite_the_checked_record`：`--report` 指向被检 `README.md` 时必须退出非零且被检文件字节不变。Red 摘录：`1 failed, 7 passed in 0.89s`，失败点 `assert 0 != 0`（校验器退出 0 且已改写文件）。
2. 最小修复：原护栏 `args.file != "README.md" and args.report.name == args.file` 在 `--file` 为默认值时短路失效；改为在写 report 前比对绝对路径 `args.report.resolve() == (args.delivery_dir / args.file).resolve()`，相同则 `parser.error` 退出非零，不写任何字节。未重构其他部分。
3. Green 摘录：`8 passed in 0.89s`；`"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/delivery_record_validator.py tests/test_delivery_record_validator.py`（ruff 0.16.0）→ `All checks passed!`。修复后三路实测：默认 `--file` 与显式 `--file FINAL.md` 的自覆盖均被拒绝且原文件 md5 不变；常规 `--report gap.json` 用法不受影响。
4. 修复 commit：`c0654c1`（`Refuse report output that would overwrite the checked record`，父提交 `73de0f5`）。

本轮修复外部调用 0 次、费用 0，未触碰 `data/` 与任何禁改文件。
