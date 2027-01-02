# AGENTS.md

Read `README.md` before changing behavior. Run `./scripts/check.sh` before opening a pull request. CI runs that same script.

| Rule | Enforced by |
| --- | --- |
| Code in English; farmer-facing messages in simple pt-BR | `python manage.py test` (`herd.tests`, `tests.unit`, `tests.dynamic`) |
| Data isolated per farm | `herd.tests.Phase1AssistantTests.test_records_stay_on_the_user_farm` |
| Save only after `sim` | `herd.tests` and `tests.dynamic.test_live_webhook` |
| On `não`, ask for a correction | `herd.tests.Phase1AssistantTests.test_no_asks_for_correction_and_does_not_save` |
| Never invent value, date, or lot | `tests.unit.test_service_rules` and `herd.tests.Phase1AssistantTests.test_missing_lot_is_asked_and_nothing_is_invented` |
| Each record type is declared once in `assistant/records.py`; `assistant/service.py` names no record type | `tests.unit.test_records` |
| Spoken numbers and lots are read only in `extraction/values.py`, and dates only in `extraction/dates.py` | `scripts/check_single_reader.py` |
| A number, date, or lot that can be read in two ways is asked again, never chosen; the answer, the opening message, and the question read it the same way | `tests.unit.test_values` and `tests.golden` with `tests/golden/records.json` |
| Every record type passes the same conversations: each missing field, correction, `sim`, repeated message, lot of another farm | `tests.unit.test_records` |
| A spending answer covers exactly what was asked; an unknown filter never shows a total | `tests.golden` with `tests/golden/expense_questions.json` |
| Do not change expected answers in `tests/golden/` to make a change pass; only add cases | Review by `@jpgentil` through `.github/CODEOWNERS` |
| A date said without a year is the latest past one for what happened and the next one for due dates; an event is never saved in the future | `tests.golden` with `tests/golden/records.json` |
| Duplicate messages are idempotent | `herd.tests.Phase1AssistantTests.test_duplicate_external_id_does_not_create_two_records` |
| A message that fails leaves nothing half done and is processed when it is delivered again, unless the conversation already moved on | `herd.test_delivery.DeliveryTests` |
| Messages from one person are handled one at a time | `herd.test_delivery.SimultaneousDeliveryTests` on PostgreSQL |
| No external call while a database transaction is open; ask for it through `assistant.external.ExternalCalls` | `assistant.http.urlopen_https` and `tests.unit.test_external_calls` |
| The WhatsApp webhook only stores the message and its job; AI calls and replies run in the worker, without holding a connection | `tests.unit.test_message_queue` on PostgreSQL |
| Queued messages from one person keep their order, and a dead worker loses or repeats no record | `tests.unit.test_message_queue` on PostgreSQL |
| A value the database cannot store is asked again before the confirmation | `herd.test_delivery.DeliveryTests.test_value_that_does_not_fit_is_asked_again_before_the_confirmation` |
| One open pull request at a time may change the conversation flow; do not stack pull requests | Review |
| Secrets only in environment variables | Gitleaks in `./scripts/check.sh` |
| Lint and format | `ruff check` and `ruff format --check` |
| Types in `assistant/` and `extraction/` | `mypy` |
| Static security analysis | Bandit |
| Dependency vulnerabilities | `pip-audit -r requirements.txt` |
| Django production settings | `manage.py check --deploy --fail-level WARNING` with `DJANGO_DEBUG=0` |
| Workflow least privilege and pinned actions | `scripts/check_ci_hygiene.py` |
| CodeQL on pull requests, pushes to `main`, and the weekly schedule; findings fail `Analyze` and appear in Security | `.github/workflows/codeql.yml` and `scripts/check_codeql_sarif.py` |
| No comments or explanatory docstrings in code, templates, YAML, TOML, shell, JS, or CSS | `scripts/check_no_comments.py` |
| Sensitive paths need review from `@jpgentil` | `.github/CODEOWNERS` plus branch protection `Require review from Code Owners` |
| Review automation comments every PR and adds `automerge` only when the diff misses CODEOWNERS paths | `docs/automacao-desenvolvimento.md` |
| Auto-merge only with label `automerge`, never on forks, never on CODEOWNERS paths, and only into `main`; the Gate runs after CI, CodeQL, and Critical finish, checks out `main`, and never runs pull request code | `.github/workflows/automerge.yml` and `scripts/automerge_gate.py` |
| A pull request with the `critico` label fails `Critical` and never auto-merges | `.github/workflows/critical-gate.yml` and `scripts/automerge_gate.py` |
| Auto-merge only when `Check`, `Analyze`, `Critical`, and `CodeQL` all exist and succeed on the current head and no other check failed or is running; never enable native auto-merge; after merging, start CI and CodeQL on `main` | `scripts/automerge_gate.py` |
| Do not push to `main` | Repository process; this file does not grant merge rights |
| Strip comments before finishing | `.cursor/skills/no-comments/SKILL.md` and `.cursor/skills/comment-sicko/SKILL.md` |
| Turn a repeated mistake into a check | `.cursor/skills/correct/SKILL.md` |
| Fix a bug with a failing test first | `.cursor/skills/tdd/SKILL.md` |
| Adversarial review keeps only proven findings | `.cursor/skills/interrogate/SKILL.md` |
| Prove the change on the real artifact | `.cursor/skills/principle-prove-it-works/SKILL.md` and `.cursor/skills/ara-verify/SKILL.md` |
| Parse external data at the boundary | `.cursor/skills/principle-type-system-discipline/SKILL.md` and `.cursor/skills/principle-boundary-discipline/SKILL.md` |
| Tests assert observable behavior | `.cursor/skills/principle-test-behavior-not-implementation/SKILL.md` |
| Stack work in checkable units | `.cursor/skills/principle-sequence-verifiable-units/SKILL.md` |
| Encode a repeated lesson as a check | `.cursor/skills/principle-encode-lessons-in-structure/SKILL.md` |
| Fix the root cause | `.cursor/skills/principle-fix-root-causes/SKILL.md` |
| Put each business rule in one place instead of one more branch | `.cursor/skills/principle-model-the-domain/SKILL.md` |
| Simplify before adding, and delete the old path in the same change | `.cursor/skills/principle-subtract-before-you-add/SKILL.md` and `.cursor/skills/principle-migrate-callers-then-delete-legacy-apis/SKILL.md` |
| Duplicate inbound messages stay idempotent | `.cursor/skills/principle-make-operations-idempotent/SKILL.md` |
