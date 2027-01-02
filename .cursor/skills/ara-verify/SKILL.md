---
name: ara-verify
description: "Verify the farm assistant against the real simulator and webhook. Use after a conversation-flow change, before declaring the work done."
---

# ARA verify

Local verification skill for this repository. It follows `principle-prove-it-works`: check the running system, not a self-report.

## Setup

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Test phone: `5595991000001`.

## Flows

Use a new `external_id` for each message.

1. Weighing: post `Pesei o lote 1 hoje, deu média de 412 quilos`, answer the missing heads, confirm the reply asks for `sim ou não`, then send `sim`. The weighing exists only after `sim`.
2. Vaccine: post `Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias`, send `não`, send the correction, then `sim`. Nothing is saved on `não`.
3. Expense: post `Comprei 20 sacos de sal, 1.900 reais, vence dia 10`, answer the missing fields, confirm, then `sim`.
4. Duplicate: post the same `external_id` twice. The reply matches and only one inbound row exists.
5. Simulator: open `/`, send one of the examples, and confirm the page shows the assistant reply.

Webhook example:

```bash
curl -X POST http://127.0.0.1:8000/webhooks/messages \
  -H "Content-Type: application/json" \
  -d '{"external_id":"verify-1","from_phone":"5595991000001","text":"Pesei o lote 1 hoje, deu média de 412 quilos"}'
```

The WhatsApp webhook on PostgreSQL only queues the message. Run `python manage.py process_messages` beside the server to see the reply.

Also run `python manage.py test tests.dynamic` and `./scripts/check.sh`. Report the replies and the saved rows.
