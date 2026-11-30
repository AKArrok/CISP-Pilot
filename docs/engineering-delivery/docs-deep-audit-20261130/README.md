# docs 深度审计：逐文档可信度信号与人工复核清单（只读）

2026-11-30。并行 sprint 第二波 docs 深度审计代理 F 轮。与代理 A（frontmatter status 基础设施）分工：A 建扫描器/种子，本轮做逐份内容深度审计，产出人工复核清单。全程零网络、零模型调用、零外部费用；`data/` 只读未触碰；未修改 docs/ 下任何现有文档、EVALUATION_LOOP.md、AGENTS.md 或任何 continuation.*。

## 问题与目标

docs/ 顶层 18 份文档形态不一：有的带 frontmatter，有的纯正文，有的带日期小节；EVALUATION_LOOP.md 顶部只回链 engineering-delivery 内的报告，顶层设计/评测文档没有任何机器可读的新鲜度或可信度判定。人工想知道"哪份文档现在还能信、哪份必须先人工重查"，只能逐份通读。

目标：新增只读审计脚本 `scripts/docs_deep_audit.py`，对 docs/ 顶层全部 .md（含 rag-complex-experiment/ 若存在，本 HEAD 不存在）逐份提取日期信号、内容信号、范围声明并给出保守可解释的四态判定（roadmap_backed / needs_manual_recheck / current_historical / undated），engineering-delivery 的 README 仅报告不判历史；先 Red 后 Green 覆盖四态判定逻辑；对真实 docs/ 跑一次并把清单存入本目录。

## 验收条件（执行前冻结）

1. 判定规则保守且可解释：roadmap_backed 仅认 EVALUATION_LOOP.md 第一个 `---` 分隔线之前（顶部小节）的 `docs/**.md` 回链；含近期日期（>= 2026-11-28，含）且含未定项词 → needs_manual_recheck；含近期日期但全是结论词 → current_historical；无日期信号 → undated；其余（有日期但非近期、或非近期含未定项）→ 一律 needs_manual_recheck，宁可多归入复核。
2. 测试在 temp 目录内自造小文档覆盖四态，不用真实 docs 冒充；先确认 Red 再 Green。
3. 真实运行输出 JSON 清单 + Markdown 报告，存入本目录；只读，被审文件字节不变。
4. 新文件通过 ruff check。

## 输入与源码版本及哈希

- Worktree：`agent/docs-deep-audit-20261130`，基线提交 `8cfc41c843a8d45cbbb44b97f311eca877236271`（基于 8cfc41c）。
- docs 顶层 .md：18 份（01-14、61-64）；文件名清单 SHA256 `cf147f52b080ba36e54f672d1165bfcdffab014572cc1822801f32c60a78eb9a`。
- EVALUATION_LOOP.md SHA256 `259f1e32a2834a495726ad3b67f97a67fcead7584c61200b0311d6743d344d8c`（顶部小节 = 第 145 行 `---` 之前）。
- docs/engineering-delivery 子目录 159 个，其中含 README.md 的 30 个（全部纳入 reporting_only）。
- docs/rag-complex-experiment/ 在本 HEAD 不存在，脚本保留对该目录的扫描分支。
- Python：共享 venv `D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe`（3.11.15，worktree 外绝对路径调用）。

## 基线（现状）

无逐文档可信度判定。docs/ 顶层文档均无 frontmatter（本轮实测 18/18 纯正文开头）；EVALUATION_LOOP.md 顶部 57 个 `docs/**.md` 回链全部指向 engineering-delivery 内文件，顶层文档 0 个被顶部引用；没有任何脚本或清单回答"这份文档现在可信吗"。

## 实际动作与命令（TDD 顺序）

1. 先写 `tests/test_docs_deep_audit.py`（12 个用例），运行确认 Red：

```text
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/test_docs_deep_audit.py -q
E   ImportError: cannot import name 'docs_deep_audit' from 'scripts' (unknown location)
1 error in 0.24s
```

2. 再写 `scripts/docs_deep_audit.py`，逐步修复 Green 过程中暴露的真实缺陷（全部保留）：
   - 缺陷一：日期正则用 `\b` 边界，中文也是 `\w`，"执行开始于2026-11-29"紧贴汉字会漏提取。改为无边界正则 + 真实日历校验（排除 2026-99-99 之类）。
   - 缺陷二：结论词"通过"会命中"未通过"（未定项）。所有词组加 `(?<!未)` 前瞻排除。
   - 缺陷三：frontmatter 检测只认 `---\n`，Windows 编辑器常见 CRLF 写入会漏判。接受两种换行，frontmatter 块拆分与 status 提取均按 `\r?\n---`。
   - 缺陷四：subprocess 冒烟用 `text=True` 在 GBK 控制机解码 help 输出报 UnicodeDecodeError，改为 bytes + `errors="replace"`。
   - 测试侧修正：`_audit` 辅助函数最初传 `tmp_path`（仓库根）而非 `docs/` 目录导致全部空清单；改为显式传 `root/"docs"`，并让 loop 路径自动探测。fixture 全部自造小文档，断言用 docs/ 后相对短名避免平台路径前缀差异。

3. Green（最终）：

```text
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -m pytest tests/test_docs_deep_audit.py -q
............                                                             [100%]
12 passed in 0.22s
```

4. ruff：共享 venv 内无 ruff 模块（`python -m ruff` 报 No module named ruff，协调者已确认），按指示改用系统 ruff，未安装任何依赖、未改 venv：

```text
"C:/Users/ASUS/miniconda3/Scripts/ruff" check scripts/docs_deep_audit.py tests/test_docs_deep_audit.py
All checks passed!   （ruff 0.16.0）
```

5. 对真实 docs/ 运行一次（-I 隔离模式，不落 pyc）：

```text
"D:/Users/ASUS/Desktop/学习资料/代码/CISP/.venv-win/Scripts/python.exe" -I scripts/docs_deep_audit.py \
  --docs-root docs --loop EVALUATION_LOOP.md \
  --out-dir docs/engineering-delivery/docs-deep-audit-20261130
docs 深度审计完成: 共 48 份，{"needs_manual_recheck": 10, "undated": 8, "reporting_only": 30}
```

输出 `audit_result.json`（SHA256 `198f4bcad46e8c81ca586b11e8b70d4612bef42b16755d80f55a9ec8eecd1c8b`）与 `audit_report.md`（逐文档表格）已存入本目录。审计前后被审文件字节不变（只读约束有专项测试 `test_readonly_no_modification` 覆盖）。

## 结果（真实 docs/ 四态计数）

| 状态 | 数量 | 说明 |
|---|---|---|
| needs_manual_recheck | 10 | 顶层 18 份中 10 份，需人工逐份复核 |
| undated | 8 | 顶层 18 份中 8 份，无任何 20xx-xx-xx 日期信号 |
| current_historical | 0 | 本 HEAD 无"近期日期且纯结论"文档 |
| roadmap_backed | 0 | 顶部小节 0 个顶层文档回链；ED README 中 22/30 被回链但仅 reporting_only |
| reporting_only | 30 | engineering-delivery README，仅报告不判历史 |

补充信号：undated 且含结论词 6 份；含范围声明 36 份（含 ED README）。

### 代表性发现

1. **roadmap_backed 为 0 不是 bug**：EVALUATION_LOOP.md 顶部（`---` 前）57 个 `docs/**.md` 回链全部指向 engineering-delivery 内报告，顶层 18 份文档一份都没被顶部引用——即路线图从不背书顶层设计/评测文档的现状。其中 docs/61、62、64 只在分隔线之后的历史小节被点名（"最新接续：docs/62-…"等），按规则不算 roadmap_backed，且三份均含未定项词落入 needs_manual_recheck。
2. **docs/05-检索测试集评测.md 是唯一含近期日期的顶层文档**：文中 `qwen3.7-text-embedding-flash` 免费额度"至 2026-11-30"，且大量"召回失败/留作后续课题"类未定项 → needs_manual_recheck（含近期日期且含未定项词），是本轮最高优先级人工复核对象。
3. **docs/13-归因纠错与画像重放.md 无日期**却自称运行规则与灰度口径（undated 且含结论词且含范围声明）——其"运行规则"可能与当前代码不一致，无法从文档本身确认新鲜度。
4. **docs/02/03/04/06/07/10（PRD、架构、切片、回答质量、模拟用户、用户画像评测）全部无日期信号**：8 份 undated 中 6 份含结论词（如 02-PRD 含"通过/完成"类表述），文档自称结论但没有任何时间锚，人工无法判断其结论对应哪个代码版本。
5. **docs/14-可复现可靠性门禁.md 日期停在 2026-09-24**（`229 passed`），距今两个月余，且含"失败/未通过"词 → needs_manual_recheck；其门禁数字不能代表当前代码状态。
6. **docs/12-外部holdout双人盲审执行.md 明示 `blocked`**（2026-09-18），未定项 → needs_manual_recheck，与 AGENTS.md"旧状态不能覆盖新指令"的告诫一致。

### needs_manual_recheck 人工复核清单（10 份）

| 文档 | 触发信号 |
|---|---|
| docs/01-技术选型.md | 日期 2026-08-29 非近期，无法确证选型结论仍有效 |
| docs/05-检索测试集评测.md | 近期日期 2026-11-30 + 未定项（召回失败、后续课题） |
| docs/08-诊断流程设计.md | 日期 2026-11-01 非近期 |
| docs/09-知识点首批人工审校.md | 审校版本 manual-v1-2026-09-12，非近期 |
| docs/11-知识点标签开发与外部验收.md | 日期 2026-09-15/17/23 + 未定项 |
| docs/12-外部holdout双人盲审执行.md | holdout 显式 blocked + 未完成 |
| docs/14-可复现可靠性门禁.md | 门禁数字停在 2026-09-24 + 未定项词 |
| docs/61-冻结新题批评测与检索对照.md | 2026-10-30 + 未定项（语义验收未完成） |
| docs/62-审阅校准与结构化来源集成.md | 2026-10-30/11-01 + 未定项（第5项未通过、待验证） |
| docs/63-隔离运行时验收与回退.md | 2026-11-01 + 未定项 |

undated 8 份（02、03、04、06、07、10、13、64）同样建议人工确认其内容是否仍与当前代码一致，只是缺时间锚不能自动判"过期"。

## 失败归因

- Red 阶段 1 error（模块不存在）：预期 TDD 流程，非缺陷。
- Green 过程 11 failed → 逐项归因：4 个真实脚本缺陷（\b 边界、未通过误命中、CRLF frontmatter、subprocess 解码）+ 测试辅助函数传参错误（tmp_path vs tmp_path/docs）+ 断言形态（绝对路径 vs 相对短名）。全部修复并保留失败轮次记录于本 README。
- 真实运行 roadmap_backed=0：经独立验证（head -145 EVALUATION_LOOP.md | grep docs/）确认顶部小节确实只回链 engineering-delivery，判定正确，非脚本缺陷。

## 局限

1. 关键词/日期启发式不能替代人工阅读：结论词与未定项词是弱信号（如"通过"可能出现在否定句），四态判定只为排人工复核优先级，不是可信度结论。
2. 只审 HEAD（8cfc41c）版本，不追踪文档历史演进；git 历史中的改写不会被发现。
3. roadmap_backed 只认顶部小节（第一个 `---` 前）回链；分隔线后历史小节中的"最新接续：docs/62-…"类引用不含 markdown 链接语法，不被计入。
4. engineering-delivery 只取各目录 README.md，30/159 目录；目录内其他报告文件未纳入（按任务范围"仅报告不判历史"）。
5. undated 意味着无日期信号，不等于旧：设计类文档（如 03-架构设计）可能长期稳定，需人工区分"设计基准"与"状态快照"两类。
6. 近期阈值 2026-11-28 为本轮任务指定参数，换日期需重新运行。

## 费用

外部模型调用 0 次；网络请求 0 次；平台额度消耗 0（本轮只读本地文件）。共享 venv 与系统 ruff 均为既有安装，未新增任何依赖。

## 下一步

1. needs_manual_recheck 的 10 份顶层文档按上表逐份人工复核（建议从 docs/05 开始，唯一近期日期且含具体未闭环项）。
2. undated 且含结论词的 6 份（02/03/04/07/10/13）由人工确认设计基准 vs 状态快照属性；若属状态快照，补日期锚。
3. 与代理 A 的 frontmatter status 标签打通：本脚本已提取 `frontmatter_status` 字段，A 侧打标后可联合判定（本 HEAD 全部顶层文档无 frontmatter，字段为空）。
4. EVALUATION_LOOP.md 顶部可考虑回链 1-2 份当前有效的顶层设计文档，让 roadmap_backed 不恒为 0（属建议，未改动该文件）。

## 停止原因

任务四项验收条件全部满足（四态测试 12 passed、真实运行清单落盘、ruff 通过、记录完成），deadline 前完成；无遗留执行中实验。后续人工复核超出本轮"只读审计"授权范围，留待用户安排。
