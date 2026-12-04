"""The CI guard recognizes literal secrets and ignores calculated token values."""

import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CHECKER = PROJECT_ROOT / "scripts" / "check_secrets.py"


def run_check(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECKER), str(root)], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("name", ["settings.py", "README.md", "config.yaml", ".env"])
def test_ci_rejects_literal_secret_without_printing_value(tmp_path: Path, name: str) -> None:
    value = "fake" * 8
    (tmp_path / name).write_text(f'api_secret = "{value}"\n')

    result = run_check(tmp_path)

    assert result.returncode == 1
    assert f"{name}:1" in result.stdout
    assert value not in result.stdout + result.stderr


@pytest.mark.parametrize("name", ["config.yaml", ".env", ".env.example"])
def test_ci_rejects_unquoted_configuration_secret(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_text("JWT_SECRET=" + "fake" * 8 + "\n")
    assert run_check(tmp_path).returncode == 1


def test_ci_accepts_function_calls_and_secret_references(tmp_path: Path) -> None:
    (tmp_path / "auth.py").write_text(
        "token = create_access_token(user_id, role, SECRET)\n"
        "access_token=create_access_token(\n"
        "token = CONFIGURED_SIGNING_KEY\n"
    )
    (tmp_path / "config.yaml").write_text("JWT_SECRET: ${JWT_SECRET}\n")
    (tmp_path / ".env.example").write_text("JWT_SECRET=\n")
    assert run_check(tmp_path).returncode == 0


def test_ci_ignores_environment_dependencies(tmp_path: Path) -> None:
    dependency = tmp_path / ".venv"
    dependency.mkdir()
    (dependency / "config.py").write_text('token = "' + "fake" * 8 + '"\n')
    assert run_check(tmp_path).returncode == 0


def test_workflow_uses_the_tested_secret_guard() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "python3 scripts/check_secrets.py" in workflow


@pytest.mark.parametrize(
    "value",
    [
        "example_password_for_docs_only",
        "fake_access_token_for_docs_only",
        "fake_refresh_token_for_docs_only",
    ],
)
def test_ci_accepts_explicit_fake_documentation_examples(tmp_path: Path, value: str) -> None:
    docs = tmp_path / "docs" / "api"
    docs.mkdir(parents=True)
    (docs / "openapi.yaml").write_text(f'password: "{value}"\n')
    assert run_check(tmp_path).returncode == 0


def test_ci_still_rejects_literal_secrets_beside_documentation_examples(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    placeholder = "example_password_for_docs_only"
    literal = "private" * 5
    (docs / "openapi.yaml").write_text(f'password: "{placeholder}"\napi_secret: "{literal}"\n')
    result = run_check(tmp_path)
    assert result.returncode == 1
    assert "openapi.yaml:2" in result.stdout
    assert "openapi.yaml:1:" not in result.stdout


@pytest.mark.parametrize("name", ["production.py", "config.yaml", "docs/production.py"])
def test_ci_does_not_allow_documentation_placeholders_in_application_code(
    tmp_path: Path,
    name: str,
) -> None:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    value = "fake_access_token_for_docs_only"
    path.write_text(f'access_token = "{value}"\n')
    assert run_check(tmp_path).returncode == 1
