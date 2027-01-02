# Automação de desenvolvimento

Use este texto numa automação do Grok Build ligada ao repositório no GitHub.
O CI já roda os testes. A automação revisa o pull request, comenta e, só em PR de baixo risco, adiciona o label `automerge`. Ela não faz o merge. O workflow Automerge roda quando CI, CodeQL ou Critical terminam, faz checkout só da `main`, lê o pull request pela API e mescla com squash só quando `Check`, `Analyze`, `Critical` e `CodeQL` existem e passaram no head atual. Se algum falta, falhou ou ainda roda, ele não mescla.

## Configuração

- Labels: `automerge` e `critico`
- Gatilhos: pull request aberto, pull request atualizado e CI concluído
- Repositório: o repositório deste projeto no GitHub
- Ferramentas: comentar no pull request e adicionar ou remover os labels `automerge` e `critico`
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
   - a resposta cobre exatamente o que foi perguntado: lote, tipo de despesa e período
   Teste na prática: mande ao assistente pelo menos 5 perguntas que não estão nos testes do PR e compare com a conta feita à mão.
4. Se o CI falhou, leia o log e diga a causa. Se os checks ainda estão rodando, espere terminarem antes de comentar.
5. Comente no pull request, em português, com:
   - o que mudou
   - se os testes passaram
   - problemas encontrados, com arquivo e motivo
   - o que falta para o pull request ficar pronto
6. Procure erro crítico. É crítico tudo que:
   - mostra ou salva valor, data, lote ou quantidade errados
   - mostra ou mistura dados de outra fazenda, ou mostra valores a quem não pode ver
   - salva sem o "sim", ou salva duas vezes a mesma mensagem
   - perde ou altera dados já salvos
   - expõe chave, senha ou token
   Erro crítico nunca é "ponto pequeno", nem fica para outro PR. Adicione o label `critico`, remova `automerge` e comente a mensagem enviada, a resposta recebida e a resposta certa.
   Se o PR já tem o label `critico`, repita o caso que falhou no head atual. Só remova o label se ele passou e existe um teste para ele.
   Em PR de correção, confira se ele diz a causa raiz e se procurou o mesmo erro nos outros tipos de registro. Se não, peça isso no comentário.
7. Classifique o risco pelo diff:
   - baixo risco: o PR não toca nenhum caminho do .github/CODEOWNERS, o CI passou e a revisão não achou problema
   - caminho sensível: o PR toca qualquer caminho do .github/CODEOWNERS
8. Em PR de baixo risco, adicione o label `automerge`. O workflow Automerge mescla o head atual quando todos os checks passarem. Não ligue o auto-merge do GitHub.
9. Em PR que toca caminho sensível, não adicione o label `automerge`. Se o label já estiver lá, remova. Diga no comentário que o pull request espera a revisão do João Paulo.
10. Não faça merge, não publique e não altere a branch principal.
11. Não implemente a próxima fase a menos que o pull request peça isso.
```

## Trava de erro crítico

O workflow `.github/workflows/critical-gate.yml` cria o check `Critical`, que falha enquanto o pull request tiver o label `critico`. O Automerge também recusa pull request com esse label.

Para o check bloquear o merge, adicione `Critical` aos checks obrigatórios da regra `proteger-main`, em Settings > Rules. Faça isso só depois que o workflow estiver na `main`: um pull request aberto antes disso fica esperando o check até ser atualizado com a `main`.

## Automação corretora

Crie uma segunda automação, separada da revisora.

- Gatilho: label `critico` adicionado a um pull request. Se a ferramenta não aceitar label como gatilho, use comentário novo no pull request e deixe a instrução conferir o label.
- Ferramentas: escrever na branch do pull request, abrir pull request e comentar
- Sem permissão para fazer merge nem para remover o label `critico`

```text
Você corrige erros críticos do assistente de WhatsApp para fazendeiros de Roraima.

1. Se o pull request não tem o label `critico`, ou vem de um fork, pare.
2. Leia o AGENTS.md e o último comentário da revisão com a mensagem enviada, a resposta recebida e a resposta certa.
3. Conte os commits da branch com a linha `Critical-Fix: true`. Se já há 2, não tente de novo: comente o que foi tentado, chame o João Paulo e pare.
4. Reproduza o erro. Se não conseguir, comente o que tentou e pare.
5. Escreva primeiro um teste que falha por causa do erro. Se for pergunta de fazendeiro, adicione uma linha em `tests/golden/expense_questions.json`.
6. Corrija a causa com a menor mudança possível. Procure o mesmo erro em casos parecidos.
7. Nunca altere nem apague resposta esperada que já existe em `tests/golden/`, não enfraqueça teste e não mexa em `.github/` nem em `scripts/`.
8. Rode `./scripts/check.sh`. Só suba se passar.
9. Suba um commit na branch do pull request com a linha `Critical-Fix: true` na mensagem. Se o pull request já foi mesclado, abra um novo a partir da `main` com o label `critico`.
10. Comente o teste criado, a causa e a correção. Não remova o label: quem remove é a revisora, depois de conferir.
11. Não faça merge e não altere a `main`. O merge espera o João Paulo.
```

## O que esta automação não faz

- Não substitui o GitHub Actions. O workflow continua sendo quem marca o check.
- Não mescla o pull request. Quem mescla é o workflow Automerge, e só com todos os checks verdes.
- Não cria conta na Meta, não envia WhatsApp e não usa chave de IA.
- Não gasta uso se ficar desligada. Cada execução da automação cria um agente e gasta uso.
