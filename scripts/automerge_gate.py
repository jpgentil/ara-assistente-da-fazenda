import base64
import json
import os
import sys
from fnmatch import fnmatch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AUTOMERGE_LABEL = "automerge"
CRITICAL_LABEL = "critico"
REQUIRED_CHECKS = ("Check", "Analyze")
REQUIRED_BASE = "main"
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


def request_json(
    method: str,
    url: str,
    payload: dict | None = None,
    allow_404: bool = False,
    allow_statuses: tuple[int, ...] = (),
):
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
        if exc.code in allow_statuses:
            try:
                parsed = json.loads(body) if body else {}
            except json.JSONDecodeError:
                parsed = {"message": body}
            return exc.code, parsed, ""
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
        fail(f"GitHub GraphQL failed. Details: {payload['errors']}")
    return payload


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


def latest_check_runs(runs: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for run in runs:
        name = run.get("name") or ""
        stamp = run.get("completed_at") or run.get("started_at") or ""
        previous = latest.get(name)
        previous_stamp = ""
        if previous is not None:
            previous_stamp = previous.get("completed_at") or previous.get("started_at") or ""
        if previous is None or stamp >= previous_stamp:
            latest[name] = run
    return latest


def required_check_state(runs: list[dict]) -> str:
    pending = False
    failed = False
    for name in REQUIRED_CHECKS:
        matching = [run for run in runs if run.get("name") == name]
        if not matching or any(run.get("status") != "completed" for run in matching):
            pending = True
            continue
        latest = latest_check_runs(matching)[name]
        if latest.get("conclusion") != "success":
            failed = True
    if failed:
        return "failed"
    if pending:
        return "pending"
    return "success"


def check_runs(repo: str, sha: str) -> list[dict]:
    return paginate(f"{API}/repos/{repo}/commits/{sha}/check-runs?per_page=100")


def enable_squash_automerge(node_id: str) -> bool:
    payload = graphql(
        """
        mutation($id: ID!) {
          enablePullRequestAutoMerge(input: {pullRequestId: $id, mergeMethod: SQUASH}) {
            clientMutationId
          }
        }
        """,
        {"id": node_id},
        allow_errors=True,
    )
    if payload.get("errors"):
        print("Native auto-merge is not available yet.")
        print(payload["errors"])
        return False
    return True


def squash_merge(repo: str, number: str, sha: str) -> bool:
    status, payload, _ = request_json(
        "PUT",
        f"{API}/repos/{repo}/pulls/{number}/merge",
        {"merge_method": "squash", "sha": sha},
        allow_statuses=(405, 409),
    )
    if status in (405, 409):
        print("Pull request is not mergeable yet.")
        print(payload.get("message") or payload)
        return False
    return bool(payload.get("merged"))


def resolve_pr_number() -> str:
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not event_path:
        fail("GITHUB_EVENT_PATH is missing.")
    with open(event_path, encoding="utf-8") as handle:
        event = json.load(handle)
    if event_name in {"pull_request", "pull_request_target"}:
        return str(event["pull_request"]["number"])
    if event_name == "workflow_run":
        pulls = event.get("workflow_run", {}).get("pull_requests") or []
        if not pulls:
            return ""
        return str(pulls[0]["number"])
    fail(f"Unsupported event {event_name}.")
    return ""


def blocked_reason(pr: dict, repo: str) -> str:
    head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
    if head_repo != repo:
        return "Fork pull requests never auto-merge."
    if pr.get("state") != "open":
        return "Pull request is not open."
    if pr.get("draft"):
        return "Draft pull requests never auto-merge."
    if (pr.get("base") or {}).get("ref") != REQUIRED_BASE:
        return "Pull request does not target main."
    if CRITICAL_LABEL in label_names(pr):
        return "Pull request has the critico label. Fix the critical error first."
    if AUTOMERGE_LABEL not in label_names(pr):
        return "Pull request does not have the automerge label."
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
    reason = blocked_reason(pr, repo)
    if reason:
        print(reason)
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

    state = required_check_state(check_runs(repo, head_sha))
    if state == "failed":
        print("Required checks Check and Analyze did not succeed. Not merging.")
        return
    if state == "pending":
        if enable_squash_automerge(pr["node_id"]):
            print("Required checks are still pending. Squash auto-merge enabled.")
        else:
            print("Required checks are still pending. Waiting for the next run.")
        return

    current = pr_payload(repo, number)
    reason = blocked_reason(current, repo)
    if reason:
        print(reason)
        return
    if current["head"]["sha"] != head_sha:
        print("Head SHA changed before merge. Waiting for the next run.")
        return
    if required_check_state(check_runs(repo, head_sha)) != "success":
        print("Required checks changed before merge. Waiting for the next run.")
        return
    if current.get("mergeable") is not True:
        print("Pull request is not mergeable yet.")
        return
    if squash_merge(repo, number, head_sha):
        print("Squash merged.")
        return
    print("Pull request is not mergeable yet.")


if __name__ == "__main__":
    main()
