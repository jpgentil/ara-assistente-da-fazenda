import json
import sys
from pathlib import Path


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def findings_from(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    messages = []
    for run in payload.get("runs") or []:
        for result in run.get("results") or []:
            rule = result.get("ruleId") or "unknown"
            text = ((result.get("message") or {}).get("text") or "").strip()
            location = ""
            locations = result.get("locations") or []
            if locations:
                physical = locations[0].get("physicalLocation") or {}
                artifact = (physical.get("artifactLocation") or {}).get("uri") or ""
                region = physical.get("region") or {}
                line = region.get("startLine")
                location = f"{artifact}:{line}" if line else artifact
            messages.append(f"{location} {rule}: {text}".strip())
    return messages


def main() -> None:
    if len(sys.argv) != 2:
        fail("Usage: python scripts/check_codeql_sarif.py codeql-results")
    root = Path(sys.argv[1])
    if not root.is_dir():
        fail(
            f"Missing CodeQL output directory {root}. "
            "Fix: rerun the CodeQL workflow and keep upload disabled until code scanning is on."
        )
    sarif_files = sorted(root.glob("*.sarif"))
    if not sarif_files:
        fail(f"No SARIF files in {root}. Fix: rerun CodeQL analysis.")
    findings = []
    for path in sarif_files:
        findings.extend(findings_from(path))
    if findings:
        print("CodeQL found issues. Fix each finding, then rerun the workflow.", file=sys.stderr)
        for item in findings:
            print(item, file=sys.stderr)
        raise SystemExit(1)
    print("CodeQL found no issues.")


if __name__ == "__main__":
    main()
