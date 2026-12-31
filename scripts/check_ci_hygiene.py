import re
import sys
from pathlib import Path

WORKFLOWS = Path(".github/workflows")
USES_RE = re.compile(r"^\s*uses:\s*(\S+)", re.MULTILINE)
SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
PERMISSIONS_RE = re.compile(r"^permissions:\s*$", re.MULTILINE)
CONTENTS_READ_RE = re.compile(r"^\s+contents:\s*read\s*$", re.MULTILINE)


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def check_workflow(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if not PERMISSIONS_RE.search(text) or not CONTENTS_READ_RE.search(text):
        fail(
            f"{path}: set top-level `permissions:` with `contents: read`. "
            "Add extra scopes only on the job that needs them."
        )
    for match in USES_RE.finditer(text):
        ref = match.group(1).strip().strip("\"'")
        if ref.startswith("./"):
            continue
        if not SHA_RE.match(ref):
            fail(
                f"{path}: pin `{ref}` to a full 40-character commit SHA. "
                "Example: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
            )


def main() -> None:
    if not WORKFLOWS.is_dir():
        fail("Missing .github/workflows. Add the CI workflows before merging.")
    files = sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))
    if not files:
        fail("No workflow files found under .github/workflows.")
    for path in files:
        check_workflow(path)
    print("CI hygiene checks passed.")


if __name__ == "__main__":
    main()
