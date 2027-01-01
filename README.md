# Assistente da fazenda

Protótipo da Fase 1: o fazendeiro manda texto ou áudio, o assistente confirma e só então salva pesagem, vacina ou despesa.

O código está em inglês. As mensagens ao fazendeiro estão em português simples.

## O que esta fase faz

- Recebe mensagens num formato interno em `POST /webhooks/messages`
- Deixa o WhatsApp isolado em `messaging/adapters/whatsapp.py`
- Simula a conversa no navegador ou no terminal, sem conta na Meta
- Transcreve áudio por uma interface; o padrão é um transcritor falso
- Extrai os dados em JSON validado; o padrão é um extrator falso
- Repete o que entendeu e salva só depois do `sim`
- Com `não`, pede a correção
- Pergunta o que faltar e não inventa valor, data ou lote
- Despesa sem lote citado entra como gasto geral da fazenda
- Ignora a mesma mensagem se ela chegar de novo
- Separa os dados por fazenda
- Usa o papel da pessoa na fazenda: dono, gerente ou funcionário
- Mostra e corrige os registros no Django admin

As fases de aviso diário, resumo semanal e painel web ainda não entram aqui.

## Como rodar

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

Com o servidor no ar, abra `http://127.0.0.1:8000/` para o simulador.

Telefone de teste: `5595991000001`

Admin: `http://127.0.0.1:8000/admin/`

Simulador no terminal:

```bash
python manage.py simulate
```

Testes e checagens:

```bash
./scripts/install_gitleaks.sh
export PATH="/tmp/gitleaks-bin:$PATH"
./scripts/check.sh
python manage.py test
python manage.py test tests.unit
python manage.py test tests.golden
python manage.py test tests.dynamic
```

`tests.unit` cobre funções isoladas: datas, JSON da extração, respostas, adaptadores e regras de campos faltando.

`tests.golden` confere a tabela `tests/golden/expense_questions.json`: perguntas de fazendeiro e a resposta certa. Se a pergunta traz um filtro que o assistente não entende, ele não pode mostrar um total. Cada erro que escapar vira uma linha nova nessa tabela.

`tests.dynamic` sobe o servidor e conversa por HTTP com o webhook, o simulador e o endpoint do WhatsApp. Os testes de `herd` seguem os três exemplos da Fase 1 dentro do Django.

No GitHub, o workflow `.github/workflows/ci.yml` roda `./scripts/check.sh` em cada pull request e em cada push na `main`. O workflow `.github/workflows/codeql.yml` roda a análise CodeQL em cada pull request, em cada push na `main` e uma vez por semana. O resultado vai para a aba Security, e o check `Analyze` falha quando há achado.

## Webhook interno

```bash
curl -X POST http://127.0.0.1:8000/webhooks/messages \
  -H "Content-Type: application/json" \
  -d '{"external_id":"msg-1","from_phone":"5595991000001","text":"Pesei o lote 1 hoje, deu média de 412 quilos"}'
```

Se `WEBHOOK_TOKEN` estiver preenchido, envie o cabeçalho `X-Webhook-Token`. O GET `/webhooks/whatsapp` compara `hub.verify_token` com `WHATSAPP_VERIFY_TOKEN`. Fora do desenvolvimento, `WEBHOOK_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN` e `WHATSAPP_PHONE_NUMBER_ID` são obrigatórios, e os dois tokens do webhook precisam ser diferentes. O `POST /webhooks/whatsapp` só aceita o corpo se o cabeçalho `X-Hub-Signature-256` bater com o HMAC-SHA256 feito com `WHATSAPP_APP_SECRET`. Depois de gravar a mensagem, o adaptador responde só para o telefone de quem mandou, pela Cloud API em `https://graph.facebook.com/<versão>/<phone_number_id>/messages`. A versão padrão é `v27.0` e pode ser trocada em `WHATSAPP_GRAPH_VERSION`. O simulador local não chama a Meta.

Áudio no formato interno:

```json
{
  "external_id": "msg-2",
  "from_phone": "5595991000001",
  "audio": {
    "id": "audio-vaccine",
    "mime_type": "audio/ogg"
  }
}
```

O transcritor falso reconhece os ids `audio-weighing`, `audio-expense` e `audio-vaccine`. No simulador, o botão de áudio usa o texto digitado como transcrição falsa.

## Banco e provedores

Sem `DATABASE_URL`, o desenvolvimento usa SQLite. Com `DATABASE_URL`, usa PostgreSQL.

- `EXTRACTION_PROVIDER=fake` ou `openai`
- `TRANSCRIPTION_PROVIDER=fake` ou `whisper`

Chaves ficam só no ambiente. Veja `.env.example`.

## Exemplos

- `Pesei o lote 1 hoje, deu média de 412 quilos`
- `Comprei 20 sacos de sal, 1.900 reais, vence dia 10`
- `Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias`

Se faltar um dado, o assistente pergunta. `vence dia 10` vira a data completa na confirmação, e o registro só entra depois do `sim`.

A despesa de sal acima não cita lote, então a confirmação fala em despesa geral da fazenda. Se a mensagem citar um lote, a despesa fica nesse lote.
