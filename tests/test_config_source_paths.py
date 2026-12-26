import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.mark.parametrize("explicit_paths", [False, True])
def test_source_paths_after_relocation(tmp_path, explicit_paths):
    app_dir = tmp_path / "relocated app"
    app_dir.mkdir()
    shutil.copyfile(Path(__file__).resolve().parents[1] / "config.py", app_dir / "config.py")
    other_cwd = tmp_path / "other cwd"
    other_cwd.mkdir()
    env = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot")
        if key in os.environ
    }
    env.update(PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
    expected = {
        "course": str(app_dir / "data" / "raw" / "courses"),
        "exam": str(app_dir / "data" / "raw" / "exams"),
    }
    if explicit_paths:
        expected = {
            "course": str(tmp_path / "外部 课程"),
            "exam": str(tmp_path / "外部 试题"),
        }
        env.update(CISP_COURSE_DIR=expected["course"], CISP_EXAM_DIR=expected["exam"])

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); import config, json; "
            "print(json.dumps({'course': config.COURSE_DIR, 'exam': config.EXAM_DIR}))",
            str(app_dir),
        ],
        cwd=other_cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    assert json.loads(result.stdout) == expected
    assert not (app_dir / "data").exists()
