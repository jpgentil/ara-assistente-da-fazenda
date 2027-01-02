import ast
import io
import sys
import tokenize
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".hypothesis",
    ".mypy_cache",
    ".ruff_cache",
    "htmlcov",
}
PYTHON_SUFFIXES = {".py"}
HASH_SUFFIXES = {".yml", ".yaml", ".toml", ".sh"}
HASH_NAMES = {".gitignore", ".gitleaks.toml", "CODEOWNERS"}
HTML_SUFFIXES = {".html"}
JS_SUFFIXES = {".js"}
CSS_SUFFIXES = {".css"}
SHEBANG_PREFIX = "#!"
ENCODING_MARKERS = ("coding:", "coding=")


class Finding:
    def __init__(self, path: Path, line: int, kind: str):
        self.path = path
        self.line = line
        self.kind = kind

    def message(self) -> str:
        rel = self.path.relative_to(ROOT)
        return (
            f"{rel}:{self.line}: {self.kind} is not allowed. "
            "Fix: delete it. Only a shebang or an encoding line may stay."
        )


def iter_files() -> list[Path]:
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        files.append(path)
    return files


def is_allowed_python_comment(line_no: int, text: str, first_lines: list[str]) -> bool:
    stripped = text.strip()
    if line_no == 1 and stripped.startswith(SHEBANG_PREFIX):
        return True
    if line_no <= 2 and any(marker in stripped.replace(" ", "") for marker in ENCODING_MARKERS):
        return True
    if line_no == 2 and first_lines and first_lines[0].startswith(SHEBANG_PREFIX):
        compact = stripped.replace(" ", "")
        return any(marker in compact for marker in ENCODING_MARKERS)
    return False


def python_findings(path: Path) -> list[Finding]:
    source = path.read_text(encoding="utf-8")
    findings = []
    first_lines = source.splitlines()[:2]
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for token in tokens:
            if token.type != tokenize.COMMENT:
                continue
            if is_allowed_python_comment(token.start[0], token.string, first_lines):
                continue
            findings.append(Finding(path, token.start[0], "comment"))
    except tokenize.TokenError as exc:
        findings.append(Finding(path, 1, f"unreadable Python ({exc})"))
        return findings

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        findings.append(Finding(path, exc.lineno or 1, "unreadable Python"))
        return findings

    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        docstring = ast.get_docstring(node, clean=False)
        if docstring is None:
            continue
        line = node.body[0].lineno if node.body else 1
        findings.append(Finding(path, line, "docstring"))
    return findings


def hash_findings(path: Path, allow_shebang: bool) -> list[Finding]:
    findings = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if allow_shebang and line_no == 1 and line.startswith(SHEBANG_PREFIX):
            continue
        if _hash_comment_outside_strings(line):
            findings.append(Finding(path, line_no, "comment"))
    return findings


def _hash_comment_outside_strings(line: str) -> bool:
    quote = ""
    escaped = False
    i = 0
    while i < len(line):
        char = line[i]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\" and quote != "'":
                escaped = True
            elif char == quote:
                quote = ""
            i += 1
            continue
        if char in {'"', "'"}:
            quote = char
            i += 1
            continue
        if char == "#":
            return True
        i += 1
    return False


class TemplateParser(HTMLParser):
    def __init__(self, path: Path):
        super().__init__(convert_charrefs=False)
        self.path = path
        self.findings: list[Finding] = []
        self._capture = None
        self._buffer: list[str] = []
        self._start_line = 1

    def handle_comment(self, data):
        self.findings.append(Finding(self.path, self.getpos()[0], "HTML comment"))

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self._capture = tag
            self._buffer = []
            self._start_line = self.getpos()[0]

    def handle_endtag(self, tag):
        if self._capture == tag:
            text = "".join(self._buffer)
            if tag == "script":
                self.findings.extend(js_findings(self.path, text, self._start_line))
            else:
                self.findings.extend(css_findings(self.path, text, self._start_line))
            self._capture = None
            self._buffer = []

    def handle_data(self, data):
        if self._capture:
            self._buffer.append(data)
        if "{#" in data:
            self.findings.append(Finding(self.path, self.getpos()[0], "Django template comment"))


def html_findings(path: Path) -> list[Finding]:
    parser = TemplateParser(path)
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    return parser.findings


def js_findings(path: Path, source: str, start_line: int) -> list[Finding]:
    findings = []
    i = 0
    line = start_line
    quote = ""
    while i < len(source):
        char = source[i]
        nxt = source[i + 1] if i + 1 < len(source) else ""
        if char == "\n":
            line += 1
            i += 1
            continue
        if quote:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = ""
            i += 1
            continue
        if char in {'"', "'", "`"}:
            quote = char
            i += 1
            continue
        if char == "/" and nxt == "/":
            findings.append(Finding(path, line, "JavaScript comment"))
            while i < len(source) and source[i] != "\n":
                i += 1
            continue
        if char == "/" and nxt == "*":
            findings.append(Finding(path, line, "JavaScript comment"))
            i += 2
            while i < len(source) and not (
                source[i] == "*" and i + 1 < len(source) and source[i + 1] == "/"
            ):
                if source[i] == "\n":
                    line += 1
                i += 1
            i += 2
            continue
        i += 1
    return findings


def css_findings(path: Path, source: str, start_line: int) -> list[Finding]:
    findings = []
    i = 0
    line = start_line
    quote = ""
    while i < len(source):
        char = source[i]
        nxt = source[i + 1] if i + 1 < len(source) else ""
        if char == "\n":
            line += 1
            i += 1
            continue
        if quote:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = ""
            i += 1
            continue
        if char in {'"', "'"}:
            quote = char
            i += 1
            continue
        if char == "/" and nxt == "*":
            findings.append(Finding(path, line, "CSS comment"))
            i += 2
            while i < len(source) and not (
                source[i] == "*" and i + 1 < len(source) and source[i + 1] == "/"
            ):
                if source[i] == "\n":
                    line += 1
                i += 1
            i += 2
            continue
        i += 1
    return findings


def collect() -> list[Finding]:
    findings: list[Finding] = []
    for path in iter_files():
        suffix = path.suffix.lower()
        if suffix in PYTHON_SUFFIXES:
            findings.extend(python_findings(path))
        elif suffix in HTML_SUFFIXES:
            findings.extend(html_findings(path))
        elif suffix in JS_SUFFIXES:
            findings.extend(js_findings(path, path.read_text(encoding="utf-8"), 1))
        elif suffix in CSS_SUFFIXES:
            findings.extend(css_findings(path, path.read_text(encoding="utf-8"), 1))
        elif suffix in HASH_SUFFIXES or path.name in HASH_NAMES:
            findings.extend(hash_findings(path, allow_shebang=suffix == ".sh"))
    return findings


def main() -> None:
    findings = collect()
    if findings:
        for finding in findings:
            print(finding.message(), file=sys.stderr)
        raise SystemExit(1)
    print("No comments check passed.")


if __name__ == "__main__":
    main()
