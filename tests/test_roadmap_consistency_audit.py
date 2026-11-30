"""路线图与账本一致性只读审计的 fixture 测试。

fixture 全部在 tmp_path 内自建，不使用任何真实历史目录冒充；
真实仓库数据只在 test_real_repository_head_only 中以只读方式核对
（存在性 + 形状），不断言真实差异结论，避免把本测试绑死在某个账本版本上。
"""

import json
from pathlib import Path

import pytest

from scripts.roadmap_consistency_audit import (
    REF_SECTIONS,
    ROADMAP_HEADER_LINES,
    AuditOutcome,
    audit_roadmap,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def write_roadmap(path: Path, entries: list[str]) -> None:
    """写入一个最小路线图：只有条目行，足够让解析器识别。"""
    lines = ["# 当前目标与续跑路线图", "", "## 总目标与本轮入口", ""]
    lines.extend(entries)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_fixture(root: Path) -> Path:
    """在 tmp_path 中自建假 delivery 目录与路线图。"""
    delivery = root / "docs" / "engineering-delivery"
    delivery.mkdir(parents=True)
    return delivery


def test_missing_report_file_is_flagged(tmp_path: Path) -> None:
    delivery = make_fixture(tmp_path)
    # continuation 存在，但条目引用的 RESULTS.md 不存在。
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    (coverage / "continuation.json").write_text("{}", encoding="utf-8")
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。5次/5回执。见[实测](docs/engineering-delivery/"
            "cisp-coverage-20261128/FINAL_MISSING_RESULTS.md)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["outcome"] == AuditOutcome.MISSING_FILE.value
    assert finding["missing_files"] == [
        "docs/engineering-delivery/cisp-coverage-20261128/FINAL_MISSING_RESULTS.md"
    ]
    assert "FINAL_MISSING_RESULTS" in finding["text"]


def test_number_mismatch_between_roadmap_and_continuation(tmp_path: Path) -> None:
    delivery = make_fixture(tmp_path)
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    continuation = {
        "final_multiturn_live": {
            "report": "FINAL_REACCEPTANCE_MULTITURN_RESULTS.md",
            "receipts": 29,
            "dispatched": 29,
            "estimate_cny": 0.096786,
        }
    }
    (coverage / "continuation.json").write_text(
        json.dumps(continuation, ensure_ascii=False), encoding="utf-8"
    )
    # 报告文件本身存在（文件核对应 ok），但行内数字与 continuation 不一致。
    (coverage / "FINAL_REACCEPTANCE_MULTITURN_RESULTS.md").write_text(
        "# 多轮结果\n", encoding="utf-8"
    )
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。30次/29回执，估算0.096786元。见[实测](docs/engineering-delivery/"
            "cisp-coverage-20261128/FINAL_REACCEPTANCE_MULTITURN_RESULTS.md)和[续接]"
            "(docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["outcome"] == AuditOutcome.NUMBER_MISMATCH.value
    numbers = {item["field"]: item for item in finding["number_checks"]}
    assert numbers["dispatched"]["roadmap"] == 30
    assert numbers["dispatched"]["continuation"] == 29
    assert numbers["receipts"]["roadmap"] == 29
    assert numbers["receipts"]["continuation"] == 29
    assert numbers["estimate_cny"]["roadmap"] == pytest.approx(0.096786)


def test_consistent_entry_is_ok(tmp_path: Path) -> None:
    delivery = make_fixture(tmp_path)
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    continuation = {
        "final_multiturn_live": {
            "report": "FINAL_REACCEPTANCE_MULTITURN_RESULTS.md",
            "receipts": 29,
            "dispatched": 29,
            "estimate_cny": 0.096786,
        }
    }
    (coverage / "continuation.json").write_text(
        json.dumps(continuation, ensure_ascii=False), encoding="utf-8"
    )
    (coverage / "FINAL_REACCEPTANCE_MULTITURN_RESULTS.md").write_text(
        "# 多轮结果\n", encoding="utf-8"
    )
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。29次/29回执，估算0.096786元。见[实测](docs/engineering-delivery/"
            "cisp-coverage-20261128/FINAL_REACCEPTANCE_MULTITURN_RESULTS.md)和[续接]"
            "(docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["outcome"] == AuditOutcome.OK.value
    assert finding["number_checks"], "ok 条目也应带逐字段核对明细"
    for check in finding["number_checks"]:
        assert check["match"] is True


def test_open_case_counts_are_checked(tmp_path: Path) -> None:
    delivery = make_fixture(tmp_path)
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    continuation = {
        "original_open_live": {
            "report": "ORIGINAL_OPEN_RESULTS.md",
            "receipts": 30,
            "estimate_cny": 0.166652,
            "quality_open": ["a", "b", "c", "d", "e", "f", "g"],
        }
    }
    (coverage / "continuation.json").write_text(
        json.dumps(continuation, ensure_ascii=False), encoding="utf-8"
    )
    (coverage / "ORIGINAL_OPEN_RESULTS.md").write_text("# 结果\n", encoding="utf-8")
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。30次/30回执，估算0.166652元，剩5道待修。见[实测报告]"
            "(docs/engineering-delivery/cisp-coverage-20261128/ORIGINAL_OPEN_RESULTS.md)"
            "和[续接](docs/engineering-delivery/cisp-coverage-20261128/continuation.json)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["outcome"] == AuditOutcome.NUMBER_MISMATCH.value
    numbers = {item["field"]: item for item in finding["number_checks"]}
    assert numbers["open"]["roadmap"] == 5
    assert numbers["open"]["continuation"] == 7


def test_entry_without_checkable_numbers_is_unverifiable(tmp_path: Path) -> None:
    delivery = make_fixture(tmp_path)
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    (coverage / "continuation.json").write_text("{}", encoding="utf-8")
    (coverage / "SOME_NOTE.md").write_text("# 说明\n", encoding="utf-8")
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。见[记录](docs/engineering-delivery/cisp-coverage-20261128/SOME_NOTE.md)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["outcome"] == AuditOutcome.UNVERIFIABLE.value
    assert finding["number_checks"] == []


def test_non_delivery_links_are_ignored(tmp_path: Path) -> None:
    make_fixture(tmp_path)
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。见[AGENTS](AGENTS.md)与[外部](https://example.com/x.md)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert findings == []


def test_broken_continuation_json_is_reported(tmp_path: Path) -> None:
    delivery = make_fixture(tmp_path)
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    (coverage / "continuation.json").write_text("{ not json", encoding="utf-8")
    (coverage / "SOME_NOTE.md").write_text("# 说明\n", encoding="utf-8")
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。3次/3回执，估算0.01元。见[记录](docs/engineering-delivery/"
            "cisp-coverage-20261128/SOME_NOTE.md)和[续接](docs/engineering-delivery/"
            "cisp-coverage-20261128/continuation.json)。"
        ],
    )
    findings = audit_roadmap(roadmap, repo_root=tmp_path)
    assert len(findings) == 1
    assert findings[0]["outcome"] == AuditOutcome.UNVERIFIABLE.value


def test_exit_code_and_json_output(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    from scripts.roadmap_consistency_audit import main

    delivery = make_fixture(tmp_path)
    coverage = delivery / "cisp-coverage-20261128"
    coverage.mkdir()
    (coverage / "continuation.json").write_text(
        json.dumps({"final_multiturn_live": {"receipts": 29, "estimate_cny": 0.096786}}),
        encoding="utf-8",
    )
    (coverage / "FINAL_REACCEPTANCE_MULTITURN_RESULTS.md").write_text("# t\n", encoding="utf-8")
    roadmap = tmp_path / "EVALUATION_LOOP.md"
    write_roadmap(
        roadmap,
        [
            "- **条目A**。29次/29回执，估算0.096786元。见[实测](docs/engineering-delivery/"
            "cisp-coverage-20261128/FINAL_REACCEPTANCE_MULTITURN_RESULTS.md)。"
        ],
    )
    rc = main(["--repo-root", str(tmp_path), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["findings"]
    assert payload["summary"]["missing_file"] == 0
    assert payload["summary"]["number_mismatch"] == 0

    # 引用文件不存在时退出码非零。
    roadmap.write_text(
        "# 当前目标与续跑路线图\n\n## 总目标与本轮入口\n\n"
        "- **条目A**。见[实测](docs/engineering-delivery/cisp-coverage-20261128/GONE.md)。\n",
        encoding="utf-8",
    )
    rc = main(["--repo-root", str(tmp_path), "--json"])
    assert rc == 1


def test_real_repository_head_only_smoke() -> None:
    """只读冒烟：真实仓库在 HEAD 版本上可解析，且不产生文件改动。"""
    roadmap = REPO_ROOT / "EVALUATION_LOOP.md"
    assert roadmap.exists()
    continuation = (
        REPO_ROOT / "docs" / "engineering-delivery" / "cisp-coverage-20261128" / "continuation.json"
    )
    assert continuation.exists()
    findings = audit_roadmap(roadmap, repo_root=REPO_ROOT)
    assert findings, "真实路线图顶部应能解析出条目"
    allowed = {outcome.value for outcome in AuditOutcome}
    for finding in findings:
        assert finding["outcome"] in allowed
        assert 1 <= finding["line"] <= ROADMAP_HEADER_LINES
        assert finding["section"] in REF_SECTIONS
