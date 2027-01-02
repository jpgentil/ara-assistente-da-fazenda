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
- Com `não`, pede a correção. Se ainda estiver pedindo o valor da despesa, `não` cancela e responde `Não salvei nada.`
- Pergunta o que faltar e não inventa valor, data ou lote
- Despesa sem lote citado entra como gasto geral da fazenda
- Ignora a mesma mensagem se ela chegar de novo
- Se algo falha no meio, desfaz tudo e processa a mensagem quando ela for reenviada. Se a conversa já andou, pede para a pessoa repetir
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

`tests.unit` cobre funções isoladas: datas, JSON da extração, respostas, adaptadores e regras de campos faltando. `tests.unit.test_values` gera números, lotes e datas com Hypothesis, sempre os mesmos, e confere que o lido é o que foi escrito.

`tests.golden` confere a tabela `tests/golden/expense_questions.json`: perguntas de fazendeiro e a resposta certa. Se a pergunta traz um filtro que o assistente não entende, ele não pode mostrar um total. Cada erro que escapar vira uma linha nova nessa tabela. A tabela `tests/golden/records.json` faz o mesmo para os registros: a confirmação precisa repetir a data e o número que o fazendeiro disse.

`tests.dynamic` sobe o servidor e conversa por HTTP com o webhook, o simulador e o endpoint do WhatsApp. Os testes de `herd` seguem os três exemplos da Fase 1 dentro do Django.

No GitHub, o workflow `.github/workflows/ci.yml` roda `./scripts/check.sh` em cada pull request e em cada push na `main`. O workflow `.github/workflows/codeql.yml` roda a análise CodeQL em cada pull request, em cada push na `main` e uma vez por semana. O resultado vai para a aba Security, e o check `Analyze` falha quando há achado.

## Webhook interno

```bash
curl -X POST http://127.0.0.1:8000/webhooks/messages \
  -H "Content-Type: application/json" \
  -d '{"external_id":"msg-1","from_phone":"5595991000001","text":"Pesei o lote 1 hoje, deu média de 412 quilos"}'
```

Se `WEBHOOK_TOKEN` estiver preenchido, envie o cabeçalho `X-Webhook-Token`. O GET `/webhooks/whatsapp` compara `hub.verify_token` com `WHATSAPP_VERIFY_TOKEN`. Fora do desenvolvimento, `WEBHOOK_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN` e `WHATSAPP_PHONE_NUMBER_ID` são obrigatórios, e os dois tokens do webhook precisam ser diferentes. O `POST /webhooks/whatsapp` só aceita o corpo se o cabeçalho `X-Hub-Signature-256` bater com o HMAC-SHA256 feito com `WHATSAPP_APP_SECRET`. O webhook só grava a mensagem e responde 200; o worker processa e responde só para o telefone de quem mandou, pela Cloud API em `https://graph.facebook.com/<versão>/<phone_number_id>/messages`. A versão padrão é `v27.0` e pode ser trocada em `WHATSAPP_GRAPH_VERSION`. O simulador local não chama a Meta.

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

Com `DJANGO_DEBUG=1` e sem `DATABASE_URL`, o desenvolvimento usa SQLite. Com `DATABASE_URL`, usa PostgreSQL.

Com `DJANGO_DEBUG=0`, `DATABASE_URL` é obrigatória e precisa apontar para PostgreSQL. Sem ela o processo não sobe.

- `DATABASE_URL`: `postgres://` ou `postgresql://`. Usuário e senha com `@`, `:`, `/` ou `%` precisam ir codificados (`%40`, `%3A`, `%2F`, `%25`).
- `DATABASE_SSLMODE`: opcional. Em produção o padrão é `require`. Para conferir o certificado, use `verify-ca` ou `verify-full` na URL (`?sslmode=verify-full`) ou nesta variável. Produção recusa `disable`, `allow` e `prefer`.
- `EXTRACTION_PROVIDER=fake` ou `openai`
- `TRANSCRIPTION_PROVIDER=fake` ou `whisper`

- `DATABASE_POOL_SIZE`: máximo de conexões do app em cada processo. O padrão é 4.
- `WORKER_CONCURRENCY`: quantas mensagens cada worker trata ao mesmo tempo. O padrão é 20.

Chaves ficam só no ambiente. Veja `.env.example`.

Backup do PostgreSQL, sem depender do provedor:

```bash
pg_dump --format=custom --file="farm-$(date +%F).dump" "$DATABASE_URL"
```

Agende esse comando, por exemplo no cron, e guarde o arquivo fora da máquina do app. Para restaurar: `pg_restore --clean --dbname="$DATABASE_URL" farm-AAAA-MM-DD.dump`.

## Blocos e escala

Com PostgreSQL, a mensagem do WhatsApp passa por cinco blocos. Cada um entrega ao próximo um dado já salvo.

| Bloco | O que faz | Como cresce |
| --- | --- | --- |
| Receber | Confere a assinatura, grava a mensagem e a tarefa juntas e responde 200 | Mais processos web |
| Fila | Guarda as tarefas no PostgreSQL, em ordem para cada telefone | PostgreSQL maior |
| Entender | Chama a transcrição e a IA sem conexão nem transação abertas | Mais workers ou `WORKER_CONCURRENCY` maior |
| Decidir | Salva registro, resposta e tarefa de envio em uma transação curta | Junto com o bloco anterior |
| Responder | Envia ao WhatsApp, com novas tentativas próprias | Mais workers de envio |

O webhook não responde ao fazendeiro sozinho. Em produção, deixe pelo menos um worker sempre ligado, em um processo separado do web:

```bash
python manage.py process_messages
```

Para crescer, ligue mais workers. Também dá para separar os blocos:

```bash
python manage.py process_messages --queues messages
```

```bash
python manage.py process_messages --queues replies maintenance --concurrency 5
```

A fila `maintenance` precisa estar em pelo menos um worker. Ela recupera tarefas de um worker que caiu e escreve no log, a cada minuto, quantas mensagens esperam e há quantos segundos espera a mais antiga. Se esse tempo cresce, ligue mais workers.

Cada worker abre até `DATABASE_POOL_SIZE` conexões do app, mais até 4 da fila. A soma de todos os processos precisa caber no `max_connections` do PostgreSQL. A fila usa `LISTEN/NOTIFY`, então um pooler externo precisa estar em modo de sessão.

Se a IA ou o envio falha, o sistema tenta mais 4 vezes, com espera de 3, 9, 27 e 81 segundos. As próximas mensagens da mesma pessoa esperam. Se a IA não voltar, a pessoa recebe `Não consegui ler uma mensagem sua. Pode mandar de novo?`. Se um worker cai no meio de um envio, a mesma resposta pode chegar duas vezes, mas o registro não é salvo de novo.

Com SQLite não há fila: o webhook do WhatsApp processa na hora. O simulador e o webhook interno também respondem na hora, nos dois bancos.

## Exemplos

- `Pesei o lote 1 hoje, deu média de 412 quilos`
- `Comprei 20 sacos de sal, 1.900 reais, vence dia 10`
- `Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias`

Se faltar um dado, o assistente pergunta. `vence dia 10` vira a data completa na confirmação, e o registro só entra depois do `sim`.

O que o assistente entende nas respostas:

- Número: `1900`, `1.900`, `1.900,50`, `412,5` ou `412.5`. O ponto separa o milhar só em grupos de três, e há no máximo duas casas depois da vírgula
- Data: `hoje`, `ontem`, `anteontem`, `10/11`, `10/11/2026`, `dia 5`, `5 de novembro` ou `1º de novembro de 2025`
- Lote: `lote 2`, ou só `2` quando ele pergunta o lote. Em `não é do lote 1, é do lote 2`, vale o lote 2

Na dúvida ele pergunta de novo e não escolhe. Exemplos: `1,900`, `-300`, `lote 1 ou lote 2`, `ontem ou hoje`.

A despesa de sal acima não cita lote, então a confirmação fala em despesa geral da fazenda. Se a mensagem citar um lote, a despesa fica nesse lote.

## Como acrescentar um tipo de registro

Cada tipo é declarado uma vez em `assistant/records.py`: campos, perguntas, o que é obrigatório, texto da confirmação e da resposta final. A conversa, a validação do que a IA devolve e a lista de campos do prompt vêm dessa declaração. `assistant/service.py` não muda.

1. Modelo em `herd/models.py`, com a migração, e a tela em `herd/admin.py`.
2. Permissão em `herd/permissions.py`.
3. Declaração em `assistant/records.py`.
4. Exemplo em `SAMPLES`, em `tests/unit/test_records.py`. Sem ele o teste falha. Com ele, o tipo passa pelas mesmas conversas dos outros.
5. Frases que o extrator falso reconhece, em `extraction/fake.py`, e, se for preciso, uma regra nova no prompt em `extraction/openai_provider.py`.

## Papéis na fazenda

Cada pessoa entra numa fazenda como dono, gerente ou funcionário. O papel vale só naquela fazenda: o mesmo telefone pode ser funcionário numa e dono em outra.

Se o cadastro não informar o papel, o primeiro usuário da fazenda vira dono e os seguintes viram funcionário. No admin dá para gravar o papel na mão, inclusive mais de um dono.

No WhatsApp, nesta fase:

- Dono e gerente registram pesagem, vacina e despesa, e consultam totais e listas de despesa da fazenda.
- Funcionário registra pesagem, vacina e despesa. Na confirmação, vê o valor que acabou de informar. Não vê total, lista nem resumo financeiro. A resposta é `Você não pode fazer isso nesta fazenda. Fale com o responsável.`

Telefone sem vínculo ativo ouve `Não encontrei este telefone. Fale com o responsável da fazenda.` e não grava nada.

## Consultas de despesa

Dono e gerente podem perguntar o total ou pedir a lista. A resposta cobre só o que foi perguntado e só da fazenda em uso.

Filtros que o assistente entende hoje:

- Total geral, por exemplo `Qual o total das despesas?` ou `quanto gastei?`
- Mês: `esse mês`, `mês passado`, `novembro`, `novembro passado`, `dezembro de 2025`. `janeiro passado` perguntado em janeiro usa janeiro do ano anterior.
- Ano: `esse ano`, `ano passado`, `2026`
- Dia: `hoje`, `ontem`, `anteontem`, `dia 10`, `10/11`, `10/11/2026`, `5 de novembro`. `quanto gastei 10/11?` é consulta daquele dia, não registro.
- Semana: `essa semana`, `semana passada`
- Lote pelo número, por exemplo `total de despesas do lote 3`
- Tipo de despesa já gravado, por exemplo `quanto gastei com diesel?`

Lote que não existe nesta fazenda responde `Não achei esse lote nesta fazenda. De qual lote?` e não mostra total de outro lote.

Se a pergunta traz um período que o assistente não entende, ele não mostra um total. A resposta é `De qual período? Diga um dia, uma semana, um mês ou um ano.` Exemplos: `trimestre`, `desde novembro`, `últimos 30 dias`, `de novembro a dezembro` e `passado` sozinho.

Se a pergunta traz outro filtro que o assistente não entende, ele também não mostra um total. A resposta é `Ainda não sei separar as despesas desse jeito. Pergunte por um lote, um tipo de despesa, um dia, uma semana, um mês ou um ano.` Exemplos: lote por extenso (`lote um`) e dois lotes na mesma pergunta.

O total diz o recorte perguntado, por exemplo `Total de novembro de 2026: R$ 70.`, `Total do Lote 3: R$ 500.` ou `Total de ração, Lote 3, novembro de 2026: R$ 500.`
