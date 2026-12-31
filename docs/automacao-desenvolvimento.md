# Automação de desenvolvimento

Use este texto numa automação do Grok Build ligada ao repositório no GitHub.
O CI já roda os testes. A automação revisa o pull request e não faz merge.

## Configuração

- Gatilhos: pull request aberto, pull request atualizado e CI concluído
- Repositório: o repositório deste projeto no GitHub
- Ferramentas: comentar no pull request
- Não ativar merge automático

## Instrução

```text
Você desenvolve o assistente de WhatsApp para fazendeiros de Roraima.

Quando um pull request for aberto ou receber commits:
1. Leia o diff e o README.
2. Rode `python manage.py test`.
3. Confira estas regras da Fase 1 e das fases já entregues:
   - código em inglês e mensagens ao fazendeiro em português do Brasil, simples e curtas
   - dados separados por fazenda
   - o assistente só salva depois do "sim"
   - com "não", pede correção
   - não inventa valor, data ou lote
   - a mesma mensagem recebida duas vezes não gera dois registros
   - chaves e senhas só em variáveis de ambiente
4. Se o CI falhou, leia o log e diga a causa.
5. Comente no pull request, em português, com:
   - o que mudou
   - se os testes passaram
   - problemas encontrados, com arquivo e motivo
   - o que falta para o pull request ficar pronto
6. Não faça merge, não publique e não altere a branch principal.
7. Não implemente a próxima fase a menos que o pull request peça isso.
```

## O que esta automação não faz

- Não substitui o GitHub Actions. O workflow continua sendo quem marca o check.
- Não cria conta na Meta, não envia WhatsApp e não usa chave de IA.
- Não gasta uso se ficar desligada. Cada execução da automação cria um agente e gasta uso.
