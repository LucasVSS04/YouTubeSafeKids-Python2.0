# Repository Preparation Implementation Plan

> **For agentic workers:** Execute this maintenance plan inline, following superpowers:verification-before-completion. Steps use checkbox syntax for tracking.

**Goal:** Preparar o código atual e publicá-lo somente em `LucasVSS04/YouTubeSafeKids-Python2.0`, com histórico próprio.

**Architecture:** Preservar as alterações preexistentes e os arquivos locais. Extrair o ZIP limpo em uma cópia separada e inicializar nela o novo histórico, sem o Git do exemplo clonado.

**Tech Stack:** Git, Python/FastAPI, unittest, Node.js test runner.

**Spec:** A primeira etapa preparou somente arquivos locais. Posteriormente, o usuário criou `https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0` e autorizou expressamente o commit e o envio para esse destino. O remoto do exemplo clonado não pode receber alterações.

## Global Constraints

- Preservar arquivos locais, corpus privados e exportações.
- Não divulgar valores de credenciais; documentar a rotação necessária nas contas.
- Não alterar o comportamento da aplicação nesta preparação.
- Usar somente `https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0.git` para envio.
- Criar o commit a partir de um histórico novo; não enviar os commits do clone.
- Preservar o histórico do clone e excluí-lo do ZIP destinado ao futuro repositório.

## Review Focus

- `.env` e dependências já rastreados precisam sair do índice, mesmo com ignore.
- O README deve usar o carregamento explícito do `.env`, conforme a configuração atual.
- Corpus reais e evidências devem continuar ignorados, incluindo subdiretórios.
- Não alegar rotação de credenciais, limpeza retroativa ou inferência real sem prova.
- O ZIP deve refletir os arquivos atuais, incluir `.env.example` e excluir `.git` e dados privados.

### Task 1: Configuração e documentação

- [x] Atualizar `.gitignore`; criar `.env.example` sem credenciais.
- [x] Atualizar `README.md` e registrar o incidente histórico em `docs/repository-security.md`.
- [x] Conferir caminhos, variáveis e comandos contra o código existente.

### Task 2: Limpeza do índice e snapshot

- [x] Retirar `.env`, dependências, logs e caches apenas do índice do Git.
- [x] Confirmar que arquivos privados são ignorados e cópias locais continuam presentes.
- [x] Revisar a lista de arquivos e varrer o conteúdo público em busca de segredos.

### Task 3: Verificação e revisão

- [x] Executar `venv/Scripts/python.exe -B -m unittest discover -s tests -q` (124 testes aprovados, também na cópia extraída).
- [x] Executar `node --test tests/frontend/educational_frontend.test.js` (20 testes aprovados, também na cópia extraída).
- [x] Executar `git diff --check` e `git diff --cached --check` (sem erros).
- [x] Revisar os arquivos destinados ao pacote e registrar limitações materiais.

### Task 4: Entrega local inicial

- [x] Criar o ZIP de código-fonte sem metadados Git, dependências ou dados privados.
- [x] Conferir o conteúdo e os hashes do pacote contra os arquivos atuais.
- [x] Documentar o caminho do pacote e registrar que nenhum commit ou push foi feito nessa etapa.

## Resultado da etapa local inicial

- Pacote: `artifacts/source-export/youtubesafekids-source.zip`.
- Inventário e hashes: `artifacts/source-export/manifest.json`, fora do versionamento.
- Cópias locais de credenciais, ambientes virtuais, corpus e evidências preservadas.
- Nenhum repositório criado, commit realizado ou arquivo enviado nessa etapa.
- O remoto e o histórico da pasta clonada permanecem como estavam; iniciar o novo
  repositório a partir do ZIP extraído em outra pasta evita importar o histórico.

### Task 5: Publicação no destino autorizado

- [ ] Conferir que o destino existe e inspecionar suas branches.
- [ ] Atualizar o README com o endereço próprio e gerar novamente o pacote limpo.
- [ ] Extrair o pacote em uma cópia separada, inicializar `main` e configurar somente o remoto autorizado.
- [ ] Conferir os arquivos, executar os testes e verificar o commit antes do envio.
- [ ] Criar o commit inicial, enviar sem force push e comparar o SHA remoto ao local.
