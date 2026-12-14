"""The CI guard counts implemented Must requirements and the tests named for them."""

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CHECKER = PROJECT_ROOT / "scripts" / "check_traceability.py"

HEADER = (
    "| ID | Требование | Приоритет | Источник | Решение | Код | Проверка | Состояние |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
)


def run_check(tmp_path: Path, rows: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "tests" / "test_real.py").write_text("")
    matrix = tmp_path / "traceability.md"
    matrix.write_text("# Матрица\n\n" + HEADER + rows, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(CHECKER), str(matrix)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_implemented_must_with_existing_test_passes(tmp_path: Path) -> None:
    result = run_check(
        tmp_path,
        "| `FR-01` | A | Must | S | — | `src/a.py` | `tests/test_real.py::test_x` | Проверено |\n"
        "| `FR-02` | B | Must | S | — | — | — | Записано |\n",
    )

    assert result.returncode == 0, result.stdout
    assert "Checked: 1 of 1 (100 %)" in result.stdout
    assert "not implemented yet: FR-02" in result.stdout


def test_implemented_must_without_test_fails(tmp_path: Path) -> None:
    result = run_check(
        tmp_path, "| `FR-01` | A | Must | S | — | `src/a.py` | ручная проверка | Реализовано |\n"
    )

    assert result.returncode == 1
    assert "FR-01: implemented, but no test is named" in result.stdout


def test_named_test_that_does_not_exist_fails(tmp_path: Path) -> None:
    result = run_check(
        tmp_path,
        "| `FR-01` | A | Must | S | — | `src/a.py` | `tests/test_gone.py` | Проверено |\n",
    )

    assert result.returncode == 1
    assert "FR-01: tests/test_gone.py does not exist" in result.stdout


def test_should_requirements_are_not_counted(tmp_path: Path) -> None:
    result = run_check(
        tmp_path,
        "| `FR-01` | A | Must | S | — | `src/a.py` | `tests/test_real.py` | Проверено |\n"
        "| `FR-12` | C | Should | S | — | `src/c.py` | — | Реализовано |\n",
    )

    assert result.returncode == 0, result.stdout


def test_unreadable_table_fails_instead_of_passing_empty(tmp_path: Path) -> None:
    result = run_check(tmp_path, "")

    assert result.returncode == 1
    assert "no Must requirements read" in result.stdout
