# 2026-12-26 · 离线三项核心加固：Responses `json_schema`、PDF 阅读顺序修复与题库质量审计清洗

## 问题与目标

承接 `163be79`（`main` CI Run `51932499183`）与三层替代盲审定位出的三大核心瓶颈，本轮在**零付费外部调用、默认库全程只读**的边界内完成三项离线工程加固：

1. **API 级严格 `json_schema` 约束（攻克 Q35 `"2":null` 键集漂移）**：核实 DeepSeek 官方接口文档确认 `POST /chat/completions` 仅支持 `json_object`、而 `POST /responses`（支持 `deepseek-flash`）原生支持 `text.format = {"type": "json_schema", ...}`；在不放宽 `agents/numbered_selection.py` `bind()` 严格 fail-closed 契约的前提下，新增按子句动态生成严格 Schema 的构造器与校验器，并在 `llms.py` 接入零重试、关闭思考、纳入预算/trace 记账的 `invoke_responses_structured`。
2. **课件 PDF 双栏与倒序阅读顺序修复（根除 `#53` 类错乱）**：复现 `安全工程与运营_V4.2.pdf` 第 23 页（`#53` 根因页）因 `page.get_text()` 按 PDF 底层内容流抽取导致左侧两段与右侧 `PA11 → PA01` 倒序穿插的问题；在 `data_ingest/tables.py` 实现页眉/正文/页脚分带 + 全宽通栏切分 + 无重叠双栏留白槽排序，并在 `data_ingest/parse_courses.py` 接入，对全部 10 份课件 658 页做只读零丢字前后对比。
3. **题库全量质量审计与隔离清洗（承接 96 题替代盲审发现）**：实现只读审计与隔离清洗工具 `scripts/audit_question_bank_quality.py`，对 1,360 题完整题库执行重复/近重复/答案矛盾/缺图/OCR 摸底，并在隔离路径产出应用 4 处已证实错标勘误后的清洗副本（不改 `data/questions.json` 与默认库 `data/cisp_qa.db`）。

## 基线、只读保护与费用

- 起点提交：`163be7991e0ea1abef00dc4a884933fff5473999`（`main` CI Run `51932499183`，`completed / success`）。
- 默认库 `data/cisp_qa.db` 前后 SHA256：`3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62`（全程只读，未修改；`data/kb_chunks.json` 与 `data/questions.json` 亦保持原样未覆盖）。
- 外部模型调用：**0 次 / ¥0**（DeepSeek ¥5 预算仍余约 ¥3.59）。

## 实际动作与原始验证证据

### 1. API 级严格 `json_schema` 与 Responses 客户端

- 代码改动：
  - `agents/numbered_selection.py`：新增 `SCHEMA_NAME`、`build_selection_schema(question, contexts)`（`additionalProperties: false`、`required: list(anchors.keys())`、`ranges.minItems: 1`、`source` 范围上界 `1..len(contexts)`、`explanation.maxLength: 360`）、`response_format(...)`（`/chat/completions` 形态）、`responses_text_format(...)`（DeepSeek `POST /responses` `text.format` 形态）与纯标准库校验器 `validate_selection_against_schema(...)`；`bind()` 原有严格 fail-closed 契约保持不变。
  - `llms.py`：新增 `invoke_responses_structured(...)`，强制 `api.deepseek.com` 走 `deepseek-flash` 与 `extra_body={"thinking": {"type": "disabled"}}`，显式 `max_retries=0`、`store=False`，接入 `current_budget` 与 `_start_service` 记账。
- 验证命令与结果：
  - `.venv-win/Scripts/python.exe -B -m pytest -q tests/test_numbered_selection.py tests/test_llm_nonretryable.py tests/test_llm_token_limit.py` → **27 passed**；
  - `ruff check agents/numbered_selection.py llms.py tests/test_numbered_selection.py` → **All checks passed**；
  - 离线 `openai.types.responses.ResponseFormatTextJSONSchemaConfig.model_validate(responses_text_format(...))` → 校验通过（`type='json_schema'`, `name='cisp_numbered_selection'`, `strict=True`）。
- **待单独批准的 3 次冻结真模型验证草案（本轮 0 次调用）**：
  - 范围：经 `POST https://api.deepseek.com/responses` + `text.format=responses_text_format(...)` 仅测 3 题——Q35（单子句键集漂移回归）+ `CISP-06-02` + `NEXT-SEALED-02`（空 `ranges` 约束）；
  - 上限：≤ 3 次调用、≤ ¥0.05、0 自动重试、显式关闭思考，逐笔保存原始回执与用量，验收标准为 Q35 严格 `bind()` 通过且 3/3 协议合规。

### 2. PDF 阅读顺序重排修复

- 代码改动：
  - `data_ingest/tables.py`：新增 `order_page_text_blocks(text_blocks, page_width, page_height)` 与 `extract_page_text_ordered(page)`，并让 `body_text_without_tables(...)` 复用该阅读顺序（保持不传页宽高时的向后兼容）。
  - `data_ingest/parse_courses.py`：`extract_pdf()` 将正文抽取从原始 `page.get_text()` 切换为 `extract_page_text_ordered(page)`，表格剔除正文同步传入 `page.rect.width, page.rect.height`。
- 全库 10 份课件 658 页只读前后对比证据：
  - **块数与字符守恒**：`658 / 658` 页 `Block-count mismatches = 0`、`Char-preservation mismatches = 0`（100% 无丢字）；
  - **内容流纵向倒序页（>=3 次 >80pt 上跳）**：从 **40 页降至 0 页**；
  - **双栏正文带自动识别**：全库检出 **33 页**；
  - **`#53` 根因页端到端复测**（`extract_pdf("安全工程与运营_V4.2.pdf")` 第 23 页）：标题与左侧两段文字完整连续位于前 11 行，右侧 `PA01` 位于 L12、`PA11` 位于 L32（彻底消除原先 `PA11 → PA01` 倒序与左右穿插）。
- 单测与静态检查：
  - `.venv-win/Scripts/python.exe -B -m pytest -q tests/test_parse_courses_ingest.py tests/test_pdf_visibility_audit.py` → **16 passed**；
  - `ruff check data_ingest/tables.py data_ingest/parse_courses.py tests/test_parse_courses_ingest.py` → **All checks passed**。

### 3. 题库全量质量审计与隔离清洗

- 代码改动：新增 `scripts/audit_question_bank_quality.py` 与 `tests/test_question_bank_quality_audit.py`（强制禁止写入输入目录，脱敏导出不含任何私有题干/选项）。
- 全量真实题库（`data/questions.json`，1,360 题，只读）隔离运行结果（脱敏汇总见 [bank-cleanse-summary-20261226.json](bank-cleanse-summary-20261226.json)，私有明细与清洗副本仅存本机 `data/experiments/question-bank-cleanse-20261226/`）：
  - **输入 1,360 题 → 隔离清洗输出 1,105 题**（`changelog_sha256: 68736f0c604f2486…`）；
  - **完全重复题组**：182 组，精准去重 **254 题**（占全库 18.7%），其中 **44 组存在同题不同标准答案的自相矛盾**；
  - **近重复题对**：164 对，其中 **57 对标准答案矛盾**；
  - **缺图不可作答题**：检出并剔除 **1 题**（`700题_b2_105`）；
  - **结构/OCR 缺陷题**：标记 **27 题**；
  - **已证实错标勘误**：应用 96 题替代盲审实锤的 **4 处**答案键勘误（`51CTO_六套_71 → A`、`51CTO_五套_96 → A`、`700题_b2_124 → D`、`700题_b2_212 → B`）；
  - **清洗后复检**：`audit_question_bank(cleansed)` 证实完全重复组 = **0**、完全重复答案矛盾组 = **0**、缺图题 = **0**。
- 单测与静态检查：
  - `.venv-win/Scripts/python.exe -B -m pytest -q tests/test_question_bank_quality_audit.py` → **3 passed**；
  - `ruff check scripts/audit_question_bank_quality.py tests/test_question_bank_quality_audit.py` → **All checks passed**。

## 局限与未完成项

- `POST /responses` 严格 `json_schema` 尚未发起真模型调用（遵守付费前单独报批规则），`release_gate` 仍维持 `false`。
- PDF 阅读顺序修复已彻底解决双栏穿插与内容流纵向倒序，但对 `安全工程与运营_V4.2` 第 23 页右下角三色图例（红=风险过程、黄=工程过程、绿=保证过程）这类依赖矢量矩形填充色表达的语义关系，纯文本抽取仍不包含颜色标签；若需完整还原图例颜色归属，需在后续版本引入矢量色块匹配或视觉多模态解析。
- 题库 44 组历史完全重复答案矛盾与 57 对近重复答案矛盾目前仅记录在本机私有审计报告 `data/experiments/question-bank-cleanse-20261226/audit-private.json`，未擅自覆盖未经核实的答案键；`data/questions.json` 与 `data/cisp_qa.db` 均保持原状，是否切换到清洗副本须由用户决定。
