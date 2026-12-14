"""Every implemented Must requirement is checked by a test that exists.

Reads the tables of docs/traceability.md. A Must requirement counts as implemented
when its "Код" column names code; it counts as checked when its "Проверка" column
names at least one file under tests/ and every such file exists. The share of
checked among implemented must be 100 %. Requirements not implemented yet are
listed, not counted: there is nothing to check.

    python scripts/check_traceability.py [path/to/traceability.md]
"""

import re
import sys
from pathlib import Path

_PATH = re.compile(r"`(tests/[^`:]+?)(?:::[^`]*)?`")
_EMPTY = {"", "—", "-"}


def rows(text: str) -> list[dict[str, str]]:
    """Rows of every table whose header has ID, Приоритет, Код and Проверка."""
    found: list[dict[str, str]] = []
    header: list[str] | None = None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if header is None:
            if {"ID", "Приоритет", "Код", "Проверка"} <= set(cells):
                header = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        found.append(dict(zip(header, cells, strict=False)))
    return found


def check(matrix: Path, root: Path) -> int:
    must = [row for row in rows(matrix.read_text(encoding="utf-8")) if row["Приоритет"] == "Must"]
    if not must:
        print(f"{matrix}: no Must requirements read; is the table format still the same?")
        return 1
    implemented = [row for row in must if row["Код"] not in _EMPTY]
    checked = 0
    for row in implemented:
        paths = _PATH.findall(row["Проверка"])
        missing = [path for path in paths if not (root / path).exists()]
        if not paths:
            print(f"{row['ID'].strip('`')}: implemented, but no test is named")
        for path in missing:
            print(f"{row['ID'].strip('`')}: {path} does not exist")
        if paths and not missing:
            checked += 1
    if not implemented:
        print("No Must requirement is implemented yet; nothing to check")
        return 0
    pending = ", ".join(row["ID"].strip("`") for row in must if row["Код"] in _EMPTY) or "none"
    print(f"Must: {len(must)}, implemented: {len(implemented)}, not implemented yet: {pending}")
    print(f"Checked: {checked} of {len(implemented)} ({100 * checked // len(implemented)} %)")
    return 0 if checked == len(implemented) else 1


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/traceability.md")
    sys.exit(check(target, Path.cwd()))
