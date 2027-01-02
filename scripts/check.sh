#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

if [[ -x "${ROOT}/.venv/bin/python" ]]; then
  PYTHON="${ROOT}/.venv/bin/python"
else
  PYTHON="${PYTHON:-python3}"
fi

export DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:-ci-only-not-a-secret}"
export DJANGO_DEBUG="${DJANGO_DEBUG:-1}"
export EXTRACTION_PROVIDER="${EXTRACTION_PROVIDER:-fake}"
export TRANSCRIPTION_PROVIDER="${TRANSCRIPTION_PROVIDER:-fake}"

"${PYTHON}" -m ruff check .
"${PYTHON}" -m ruff format --check .
"${PYTHON}" -m mypy
"${PYTHON}" -m bandit -c pyproject.toml -q -r assistant config extraction herd messaging simulator transcription manage.py scripts
"${PYTHON}" -m pip_audit -r requirements.txt
"${PYTHON}" manage.py check
DJANGO_DEBUG=0 \
  DJANGO_SECRET_KEY="ci-deploy-check-secret-key-with-enough-length-0123456789" \
  DJANGO_ALLOWED_HOSTS="example.com" \
  DATABASE_URL="postgres://ci:ci@127.0.0.1:5432/ci" \
  WEBHOOK_TOKEN="ci-only-webhook-token" \
  WHATSAPP_VERIFY_TOKEN="ci-only-verify-token" \
  WHATSAPP_APP_SECRET="ci-only-app-secret" \
  WHATSAPP_ACCESS_TOKEN="ci-only-access-token" \
  WHATSAPP_PHONE_NUMBER_ID="ci-only-phone-number-id" \
  "${PYTHON}" manage.py check --deploy --fail-level WARNING
"${PYTHON}" manage.py test
"${PYTHON}" scripts/check_ci_hygiene.py
"${PYTHON}" scripts/check_no_comments.py
"${PYTHON}" scripts/check_single_reader.py

if command -v gitleaks >/dev/null 2>&1; then
  GITLEAKS=(gitleaks)
elif [[ -x /tmp/gitleaks-bin/gitleaks ]]; then
  GITLEAKS=(/tmp/gitleaks-bin/gitleaks)
else
  echo "gitleaks is missing. Install it, then rerun ./scripts/check.sh" >&2
  echo "Fix: ./scripts/install_gitleaks.sh && export PATH=\"/tmp/gitleaks-bin:\$PATH\"" >&2
  exit 1
fi

"${GITLEAKS[@]}" detect --source . --config .gitleaks.toml --redact --verbose --no-git
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  "${GITLEAKS[@]}" detect --source . --config .gitleaks.toml --redact --verbose
fi
