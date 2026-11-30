# docs 深度审计报告（只读）

- 生成时间：2026-11-30
- docs 根：D:\Users\ASUS\Desktop\学习资料\代码\CISP\.worktrees\docs-deep-audit\docs
- EVALUATION_LOOP：D:\Users\ASUS\Desktop\学习资料\代码\CISP\.worktrees\docs-deep-audit\EVALUATION_LOOP.md
- 近期日期阈值：2026-11-28（含）

## 分类统计

| 状态 | 数量 |
|---|---|
| needs_manual_recheck | 10 |
| reporting_only | 30 |
| undated | 8 |

- roadmap_backed 且含未定项词：0
- roadmap_backed 且无未定项词：0
- undated 且含结论词：6
- 含范围声明的文档：36

## 逐文档清单

| 文档 | 状态 | 字节 | 近期日期 | 未定项 | 结论词 | 范围声明 | 判定理由 |
|---|---|---|---|---|---|---|---|
| 01-技术选型.md | needs_manual_recheck | 4185 | - | 否 | 是 | - | 日期均为非近期，无法确证是否仍有效，宁可复核 |
| 02-PRD.md | undated | 3929 | - | 是 | 是 | - | 无任何 20xx-xx-xx 日期信号 |
| 03-架构设计.md | undated | 12999 | - | 是 | 是 | - | 无任何 20xx-xx-xx 日期信号 |
| 04-切片评测.md | undated | 4114 | - | 是 | 否 | - | 无任何 20xx-xx-xx 日期信号 |
| 05-检索测试集评测.md | needs_manual_recheck | 35204 | 2026-11-30 | 是 | 是 | 有 | 含近期日期且含未定项词 |
| 06-回答质量评测.md | undated | 4888 | - | 否 | 否 | - | 无任何 20xx-xx-xx 日期信号 |
| 07-模拟用户评测.md | undated | 8514 | - | 是 | 是 | - | 无任何 20xx-xx-xx 日期信号 |
| 08-诊断流程设计.md | needs_manual_recheck | 3816 | - | 否 | 否 | - | 日期均为非近期，无法确证是否仍有效，宁可复核 |
| 09-知识点首批人工审校.md | needs_manual_recheck | 1311 | - | 否 | 否 | 有 | 日期均为非近期，无法确证是否仍有效，宁可复核 |
| 10-用户画像准确度评测.md | undated | 5675 | - | 是 | 是 | - | 无任何 20xx-xx-xx 日期信号 |
| 11-知识点标签开发与外部验收.md | needs_manual_recheck | 10648 | - | 是 | 是 | - | 日期均为非近期且含未定项词 |
| 12-外部holdout双人盲审执行.md | needs_manual_recheck | 5270 | - | 是 | 是 | - | 日期均为非近期且含未定项词 |
| 13-归因纠错与画像重放.md | undated | 12459 | - | 是 | 是 | 有 | 无任何 20xx-xx-xx 日期信号 |
| 14-可复现可靠性门禁.md | needs_manual_recheck | 7417 | - | 是 | 是 | 有 | 日期均为非近期且含未定项词 |
| 61-冻结新题批评测与检索对照.md | needs_manual_recheck | 3777 | - | 是 | 是 | 有 | 日期均为非近期且含未定项词 |
| 62-审阅校准与结构化来源集成.md | needs_manual_recheck | 6461 | - | 是 | 是 | 有 | 日期均为非近期且含未定项词 |
| 63-隔离运行时验收与回退.md | needs_manual_recheck | 2369 | - | 是 | 是 | 有 | 日期均为非近期且含未定项词 |
| 64-审阅分数与风险证据一致性.md | undated | 2439 | - | 是 | 是 | - | 无任何 20xx-xx-xx 日期信号 |
| engineering-delivery/auth-limit-20261109/README.md | reporting_only | 2453 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/auth-profile-20261106-r4/README.md | reporting_only | 2298 | - | 是 | 是 | - | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/auth-profile-20261106-r6/README.md | reporting_only | 1195 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-citation-identity-20261111/README.md | reporting_only | 5472 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-closeout-20261119/README.md | reporting_only | 5906 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-course-preparation-20261111/README.md | reporting_only | 8395 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-course-real-20261111/README.md | reporting_only | 16221 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-coverage-20261128/README.md | reporting_only | 4520 | 2026-11-28 | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-excerpt-20261125/README.md | reporting_only | 3901 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-focus-20261126/README.md | reporting_only | 4074 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-followup-20261125/README.md | reporting_only | 3108 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-followup-holdout-20261111/README.md | reporting_only | 3952 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-independent-holdout-20261111/README.md | reporting_only | 11767 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-lines-20261125/README.md | reporting_only | 3431 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-pdf-visibility-audit-20261112/README.md | reporting_only | 2607 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-pdf-visibility-shapes-20261116/README.md | reporting_only | 1008 | - | 否 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-recall-20261116/README.md | reporting_only | 6883 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-review-retrieval-20261116/README.md | reporting_only | 2405 | - | 否 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-source-conditions-20261112/README.md | reporting_only | 13988 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/cisp-source-grade-veto-20261112/README.md | reporting_only | 2325 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/concise-regression-20261110/README.md | reporting_only | 11575 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/data-platform-v1/README.md | reporting_only | 7086 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-20261106/README.md | reporting_only | 31767 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-platform-reference-20261109/README.md | reporting_only | 15344 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-platform-v1/README.md | reporting_only | 6278 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-platform-v2/README.md | reporting_only | 5928 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-resume-20261106/README.md | reporting_only | 32372 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-window2-20261107/README.md | reporting_only | 29761 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/evaluation-window3-20261107/README.md | reporting_only | 20421 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
| engineering-delivery/live-platform-four-20261110/README.md | reporting_only | 7813 | - | 是 | 是 | 有 | engineering-delivery README 仅报告，不判历史可信度 |
