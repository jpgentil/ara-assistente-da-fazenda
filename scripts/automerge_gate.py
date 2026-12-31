import base64
import json
import os
import sys
import time
from fnmatch import fnmatch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AUTOMERGE_LABEL = "automerge"
REQUIRED_CHECKS = ("Check", "Analyze")
NOTICE = (
    "Este pull request altera caminhos protegidos pelo CODEOWNERS. "
    "O label automerge foi removido. Precisa da revisão do João Paulo antes do merge."
)
NOTICE_MARKER = "Precisa da revisão do João Paulo antes do merge."
API = "https://api.github.com"


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def token() -> str:
    value = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not value:
        fail("GH_TOKEN is missing. Fix: pass github.token to the workflow step.")
    return value


def request_json(method: str, url: str, payload: dict | None = None, allow_404: bool = False):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token()}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8")
            parsed = json.loads(body) if body else {}
            return response.status, parsed, response.headers.get("Link", "")
    except HTTPError as exc:
        body = exc.read().decode("utf-8")
        if allow_404 and exc.code == 404:
            return exc.code, {}, ""
        fail(f"GitHub API {method} {url} failed: {exc.code} {body}")
        return exc.code, {}, ""


def paginate(url: str) -> list:
    items = []
    next_url = url
    while next_url:
        _, payload, link = request_json("GET", next_url)
        if isinstance(payload, list):
            items.extend(payload)
        elif isinstance(payload, dict) and "check_runs" in payload:
            items.extend(payload.get("check_runs") or [])
        else:
            fail(f"Unexpected paginated payload from {next_url}")
        next_url = ""
        for part in link.split(","):
            if 'rel="next"' in part:
                next_url = part.split(";")[0].strip().strip("<>")
    return items


def graphql(query: str, variables: dict, allow_errors: bool = False) -> dict:
    _, payload, _ = request_json(
        "POST",
        f"{API}/graphql",
        {"query": query, "variables": variables},
    )
    if payload.get("errors") and not allow_errors:
        fail(
            "GitHub GraphQL failed. "
            "Fix: turn on Allow auto-merge, then add the automerge label again. "
            f"Details: {payload['errors']}"
        )
    return payload.get("data") or {}


def parse_codeowners(text: str) -> list[str]:
    patterns = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        patterns.append(parts[0])
    return patterns


def pattern_matches(pattern: str, path: str) -> bool:
    normalized = path.lstrip("/")
    rule = pattern.strip()
    anchored = rule.startswith("/") or "/" in rule.rstrip("/")
    if rule.startswith("/"):
        rule = rule[1:]
    if rule.endswith("/"):
        if anchored:
            return normalized == rule[:-1] or normalized.startswith(rule)
        name = rule[:-1]
        return name in normalized.split("/")
    if not anchored:
        return any(fnmatch(part, rule) for part in normalized.split("/"))
    if "*" in rule:
        return fnmatch(normalized, rule)
    return normalized == rule or normalized.startswith(rule + "/")


def owned_paths(changed: list[str], patterns: list[str]) -> list[str]:
    hits = []
    for path in changed:
        if any(pattern_matches(pattern, path) for pattern in patterns):
            hits.append(path)
    return hits


def load_codeowners(repo: str, ref: str) -> str:
    query = urlencode({"ref": ref})
    status, payload, _ = request_json(
        "GET",
        f"{API}/repos/{repo}/contents/.github/CODEOWNERS?{query}",
        allow_404=True,
    )
    if status == 404:
        return ""
    return base64.b64decode(payload.get("content") or "").decode("utf-8")


def pr_payload(repo: str, number: str) -> dict:
    _, payload, _ = request_json("GET", f"{API}/repos/{repo}/pulls/{number}")
    return payload


def changed_files(repo: str, number: str) -> list[str]:
    files = paginate(f"{API}/repos/{repo}/pulls/{number}/files?per_page=100")
    return [item["filename"] for item in files]


def label_names(pr: dict) -> set[str]:
    return {item["name"] for item in pr.get("labels") or []}


def remove_label(repo: str, number: str) -> None:
    request_json(
        "DELETE",
        f"{API}/repos/{repo}/issues/{number}/labels/{AUTOMERGE_LABEL}",
        allow_404=True,
    )


def disable_auto_merge(node_id: str) -> None:
    graphql(
        """
        mutation($id: ID!) {
          disablePullRequestAutoMerge(input: {pullRequestId: $id}) {
            clientMutationId
          }
        }
        """,
        {"id": node_id},
        allow_errors=True,
    )


def comment_once(repo: str, number: str) -> None:
    comments = paginate(f"{API}/repos/{repo}/issues/{number}/comments?per_page=100")
    if any(NOTICE_MARKER in (item.get("body") or "") for item in comments):
        return
    request_json(
        "POST",
        f"{API}/repos/{repo}/issues/{number}/comments",
        {"body": NOTICE},
    )


def checks_ready(repo: str, sha: str) -> bool:
    runs = paginate(f"{API}/repos/{repo}/commits/{sha}/check-runs?per_page=100")
    states = {run["name"]: run.get("conclusion") for run in runs}
    return all(states.get(name) == "success" for name in REQUIRED_CHECKS)


def wait_for_checks(repo: str, sha: str) -> bool:
    for _ in range(40):
        if checks_ready(repo, sha):
            return True
        time.sleep(15)
    return checks_ready(repo, sha)


def enable_squash_automerge(node_id: str) -> None:
    graphql(
        """
        mutation($id: ID!) {
          enablePullRequestAutoMerge(input: {pullRequestId: $id, mergeMethod: SQUASH}) {
            clientMutationId
          }
        }
        """,
        {"id": node_id},
    )


def resolve_pr_number() -> str:
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not event_path:
        fail("GITHUB_EVENT_PATH is missing.")
    with open(event_path, encoding="utf-8") as handle:
        event = json.load(handle)
    if event_name == "pull_request":
        return str(event["pull_request"]["number"])
    if event_name == "workflow_run":
        pulls = event.get("workflow_run", {}).get("pull_requests") or []
        if not pulls:
            return ""
        return str(pulls[0]["number"])
    fail(f"Unsupported event {event_name}.")
    return ""


def main() -> None:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not repo:
        fail("GITHUB_REPOSITORY is missing.")
    number = resolve_pr_number()
    if not number:
        print("No pull request associated with this run.")
        return

    pr = pr_payload(repo, number)
    head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
    if head_repo != repo:
        print("Fork pull requests never auto-merge.")
        return
    if pr.get("state") != "open":
        print("Pull request is not open.")
        return
    if AUTOMERGE_LABEL not in label_names(pr):
        print("Pull request does not have the automerge label.")
        return

    base_sha = pr["base"]["sha"]
    head_sha = pr["head"]["sha"]
    patterns = parse_codeowners(load_codeowners(repo, base_sha))
    patterns.extend(parse_codeowners(load_codeowners(repo, head_sha)))
    hits = owned_paths(changed_files(repo, number), patterns)
    if hits:
        disable_auto_merge(pr["node_id"])
        remove_label(repo, number)
        comment_once(repo, number)
        print("Sensitive paths changed; automerge label removed.")
        for path in hits:
            print(path)
        return

    if not wait_for_checks(repo, head_sha):
        fail(
            "Required checks Check and Analyze did not succeed. "
            "Fix: wait for CI and CodeQL to pass, then rerun this workflow."
        )
    enable_squash_automerge(pr["node_id"])
    print("Squash auto-merge enabled.")


if __name__ == "__main__":
    main()
