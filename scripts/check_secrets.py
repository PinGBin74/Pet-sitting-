"""Reject long literal credentials without treating calls or references as secrets."""

import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path

_ASSIGNMENT = r"""(?:api[_-]?key|secret|password|token)["']?\s*[:=]\s*"""
_QUOTED = re.compile(_ASSIGNMENT + r"""(["'])(?P<value>[A-Za-z0-9_-]{16,})\1""", re.I)
_PLAIN = re.compile(_ASSIGNMENT + r"(?P<value>[A-Za-z0-9_-]{16,})[ \t]*(?:#.*)?$", re.I)
_SUFFIXES = {".py", ".md", ".yaml", ".yml"}
_DOCUMENTATION_PLACEHOLDERS = {
    "example_password_for_docs_only",
    "fake_access_token_for_docs_only",
    "fake_refresh_token_for_docs_only",
}
_EXCLUDED = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


def source_files(root: Path) -> Iterator[Path]:
    for folder, directories, filenames in os.walk(root):
        directories[:] = [name for name in directories if name not in _EXCLUDED]
        for name in sorted(filenames):
            path = Path(folder) / name
            if not path.is_symlink() and (path.suffix in _SUFFIXES or name.startswith(".env")):
                yield path


def check(root: Path) -> int:
    found = False
    for path in source_files(root):
        plain_configuration = path.suffix in {".md", ".yaml", ".yml"} or path.name.startswith(
            ".env"
        )
        documentation = path.relative_to(root).parts[0] == "docs" and path.suffix in {
            ".md",
            ".yaml",
            ".yml",
        }
        patterns = (_QUOTED, _PLAIN) if plain_configuration else (_QUOTED,)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(
                not (documentation and match.group("value") in _DOCUMENTATION_PLACEHOLDERS)
                for pattern in patterns
                for match in pattern.finditer(line)
            ):
                # Never reproduce a credential in the CI log.
                print(
                    f"::error file={path},line={number}::{path}:{number}: Possible literal secret"
                )
                found = True
    if not found:
        print("No literal secrets found")
    return int(found)


if __name__ == "__main__":
    raise SystemExit(check(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")))
