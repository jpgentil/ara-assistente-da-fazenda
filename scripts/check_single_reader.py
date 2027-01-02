import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
READERS = {"extraction/values.py", "extraction/dates.py"}


def findings(source: str) -> list[int]:
    constants = (node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Constant))
    return [
        node.lineno
        for node in constants
        if isinstance(node.value, str) and ("\\d" in node.value or "[0-9]" in node.value)
    ]


def main() -> int:
    failed = False
    for folder in ("assistant", "extraction"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            name = path.relative_to(ROOT).as_posix()
            if name in READERS:
                continue
            for line in findings(path.read_text(encoding="utf-8")):
                failed = True
                print(
                    f"{name}:{line}: digits are read only in extraction/values.py and "
                    "extraction/dates.py. Fix: use or extend a reader there.",
                    file=sys.stderr,
                )
    if failed:
        return 1
    print("Single reader check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
