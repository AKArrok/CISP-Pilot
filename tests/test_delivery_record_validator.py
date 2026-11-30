"""Delivery record completeness must be machine-checkable per AGENTS.md, read-only for history."""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VALIDATOR = REPO / "scripts" / "delivery_record_validator.py"
PYTHON = sys.executable

COMPLETE_RECORD = """# 本轮记录

## 问题与目标
修复检索漏答。

## 调优方向及假设
假设行号协议可固定选段。

## 输入与源码版本及哈希
基线 51a2f597284920e3c1644febdeb5772c49a859c5，输入 SHA256 3d6d78663b9378d8791f1692afcdd702c9476866d5458c3492f307766e9d5b62。

## 基线
基线定向回放 2/5 通过。

## 实际动作
先复现，再加行号协议。

## 命令与原始证据
pytest 输出 5 passed，回执见 out.json。

## 结果
复测 5/5 通过。

## 失败归因
04-02 仍失败，归因于审阅未区分题干。

## 局限
本机回放不能证明真实模型质量。

## 费用
本轮外部调用及费用均为 0。

## 下一步
等授权后跑真实批次。

## 停止原因
真实批次需单独授权。
"""


def run_validator(record_dir, extra_args=()):
    return subprocess.run(
        [PYTHON, str(VALIDATOR), str(record_dir), *extra_args],
        capture_output=True, text=True, encoding="utf-8", check=False)


def write_record(root, text=COMPLETE_RECORD, name="README.md"):
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")
    return root


def test_complete_fixture_record_passes(tmp_path):
    result = run_validator(write_record(tmp_path / "round"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"missing": []' in result.stdout


def test_missing_cost_section_fails_and_names_it(tmp_path):
    text = COMPLETE_RECORD.replace("## 费用\n本轮外部调用及费用均为 0。\n\n", "")
    result = run_validator(write_record(tmp_path / "round", text))
    assert result.returncode != 0
    assert "费用" in result.stdout


def test_missing_stop_reason_section_fails_and_names_it(tmp_path):
    text = COMPLETE_RECORD.replace("## 停止原因\n真实批次需单独授权。\n", "")
    result = run_validator(write_record(tmp_path / "round", text))
    assert result.returncode != 0
    assert "停止原因" in result.stdout


def test_english_and_punctuation_tolerance_accepts_variants(tmp_path):
    text = COMPLETE_RECORD.replace("## 费用", "## Cost / 费用:")
    result = run_validator(write_record(tmp_path / "round", text))
    assert result.returncode == 0, result.stdout


def test_report_flag_checks_named_file_and_writes_readonly_report(tmp_path):
    record_dir = write_record(tmp_path / "round")
    (record_dir / "FINAL.md").write_text(COMPLETE_RECORD, encoding="utf-8")
    before = (record_dir / "README.md").read_bytes()
    report = tmp_path / "gap.json"
    result = run_validator(record_dir, ["--report", str(report), "--file", "FINAL.md"])
    assert result.returncode == 0, result.stdout
    assert (record_dir / "README.md").read_bytes() == before
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["missing"] == [] and payload["file"] == "FINAL.md"


def test_template_and_this_round_record_pass_validation():
    result = run_validator(REPO / "docs" / "engineering-delivery" / "delivery-record-validator-20261130")
    assert result.returncode == 0, result.stdout


def test_report_output_refuses_to_overwrite_the_checked_record(tmp_path):
    """--report pointing at the checked file itself must fail without writing a byte."""
    record_dir = write_record(tmp_path / "round")
    before = (record_dir / "README.md").read_bytes()
    result = run_validator(record_dir, ["--report", str(record_dir / "README.md")])
    assert result.returncode != 0
    assert (record_dir / "README.md").read_bytes() == before


def test_historical_record_checked_readonly_without_rewrite():
    """History keeps its gaps; the check must report them, never edit the file."""
    history = REPO / "docs" / "engineering-delivery" / "cisp-coverage-20261128"
    if not history.exists():
        return
    before = (history / "README.md").read_bytes()
    result = run_validator(history)
    assert (history / "README.md").read_bytes() == before
    payload = json.loads(result.stdout[result.stdout.index("{"):]) if "{" in result.stdout else {}
    missing = payload.get("missing", [])
    assert result.returncode != 0
    assert missing and all(isinstance(item, str) for item in missing)
