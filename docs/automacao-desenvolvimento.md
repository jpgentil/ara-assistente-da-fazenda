# Automação de desenvolvimento

Use este texto numa automação do Grok Build ligada ao repositório no GitHub.
O CI já roda os testes. A automação revisa o pull request, comenta e, só em PR de baixo risco, adiciona o label `automerge`. Ela não faz o merge. O workflow Automerge faz checkout só da `main`, lê o pull request pela API e mescla com squash quando `Check` e `Analyze` já passaram, ou liga o auto-merge do GitHub enquanto esses checks ainda estão pendentes.

## Configuração

- Gatilhos: pull request aberto, pull request atualizado e CI concluído
- Repositório: o repositório deste projeto no GitHub
- Ferramentas: comentar no pull request e adicionar ou remover o label `automerge`
- Não fazer merge pela automação de revisão. O merge fica com o workflow Automerge.

## Instrução

```text
Você desenvolve o assistente de WhatsApp para fazendeiros de Roraima.

Quando um pull request for aberto ou receber commits:
1. Leia o diff, o README, o AGENTS.md e o .github/CODEOWNERS.
2. Rode `./scripts/check.sh`.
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
6. Classifique o risco pelo diff:
   - baixo risco: o PR não toca nenhum caminho do .github/CODEOWNERS, o CI passou e a revisão não achou problema
   - caminho sensível: o PR toca qualquer caminho do .github/CODEOWNERS
7. Em PR de baixo risco, adicione o label `automerge`. Se `Check` e `Analyze` já passaram, o workflow Automerge faz o squash merge do head atual. Se ainda estão pendentes, ele liga o auto-merge do GitHub.
8. Em PR que toca caminho sensível, não adicione o label `automerge`. Se o label já estiver lá, remova. Diga no comentário que o pull request espera a revisão do João Paulo.
9. Não faça merge, não publique e não altere a branch principal.
10. Não implemente a próxima fase a menos que o pull request peça isso.
```

## O que esta automação não faz

- Não substitui o GitHub Actions. O workflow continua sendo quem marca o check.
- Não mescla o pull request. Quem mescla é o workflow Automerge, e só com `Check` e `Analyze` verdes.
- Não cria conta na Meta, não envia WhatsApp e não usa chave de IA.
- Não gasta uso se ficar desligada. Cada execução da automação cria um agente e gasta uso.
