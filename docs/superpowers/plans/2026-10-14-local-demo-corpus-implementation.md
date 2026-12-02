# Corpus local — plano de implementação

> Execução: superpowers:executing-plans, nesta sessão e cópia autorizada.

**Goal:** adicionar fonte local verificável sem alterar processamento científico.
**Architecture:** adaptador fornece o contrato atual; rota escolhe fonte antes de
instanciar YouTube; interface e exportador recebem proveniência aditiva.
**Tech Stack:** Python, FastAPI, JSON, unittest, JavaScript, testes Node existentes.
**Spec:** ../specs/2026-10-14-local-demo-corpus-design.md

## Restrições globais

- Sem rede YouTube, coleta, commits, push, mudanças no TCC ou projeto científico.
- Manter classificador, filtro, amostragem, scores, ordenação e padrão 3 do YouTube.
- Fixtures sintéticas exclusivamente nos testes; corpus real privado e vazio.

## Registro de execução

Implementação na cópia autorizada, sem worktree adicional: as integrações dependem
das alterações preexistentes não commitadas, que foram preservadas. As aprovações
intermediárias e commits das skills foram substituídos pela autorização expressa
do usuário para prosseguir se o desenho não mudasse o processamento científico.
Nenhum módulo científico foi editado nesta tarefa.

Tarefas 1–3 completas. Verificação: 124/124 testes Python, 20/20 Node, diff-check e
ignore corretos. Revisão independente realizada conforme requesting-code-review;
três achados corrigidos e testados: rastreabilidade de fragmentos, conflito/duplicação
no CSV e justificativa de indisponibilidade. Sem achados pendentes dessa revisão.
Integração com checkpoint real preservada, mas demonstração científica ainda
depende do cadastro do corpus real. Guia: `docs/local-demo-corpus.md`.

## Foco de revisão

Consulta inexistente/ambígua, caminhos relativos maliciosos, timestamps inválidos,
CSV incompleto e seleção de três influenciada pelos scores devem ser cobertos.

## Tarefa 1 — carregar e validar entradas

Criar `app/services/local_demo_corpus.py` e `tests/test_local_demo_corpus.py`.
Interface: `LocalDemoCorpus(root).search_videos(query, video_duration=None)` async
retorna lista de candidatos compatível; `list_corpora()` lista consultas;
`load_corpus(query)` retorna dados validados e proveniência.

- [x] Escrever e executar testes que falham por adaptador ausente: associação e
  tempos preservados, >10 candidatos, validação estrita, sem timestamps/sem dados.
- [x] Implementar validação, hashes e candidatos sem inventar resultados.
- [x] Executar testes e corrigir falhas.

## Tarefa 2 — rota, UI e exportação

Modificar `app/core/config.py`, `app/api/endpoints/videos.py`,
`app/services/evidence_exporter.py`, `app/templates/index.html`,
`app/static/js/main.js`; adicionar testes endpoint e frontend.
`get_video_source(mode='youtube')` seleciona fonte; rota `/corpora/` lista consultas.
Exportador aceita `source_context=None` e acrescenta candidate_source e corpus.

- [x] Escrever e executar testes de rota HTTP local com rede bloqueada, ordenação
  calculada, seleção por posição e exportação integral; normal inalterado.
- [x] Implementar parâmetros, erros 404/422 e seleção first_3_original_positions.
- [x] Adicionar seletor de modo, lista local, identificação e seleção de cartões.
- [x] Testar emissão de parâmetros e apresentação local com testes Node.
- [x] Executar suíte completa.

## Tarefa 3 — sobreposição e operação

Criar `app/services/corpus_overlap.py`, testes, `docs/local-demo-corpus.md`,
`data/demo_corpus/README.md`; modificar `.gitignore`.
Interface: `compare_original_dataset(video_ids, csv_path)` retorna relatório
por ID; CLI `python -m app.services.corpus_overlap --query ... --dataset ...`.

- [x] Testar presença, ausência verificada, linhas incompletas e fonte ausente.
- [x] Implementar leitura somente de IDs/URLs, hash da fonte e persistência
  opcional de relatório local independente do manifesto.
- [x] Documentar cadastro completo, transcrições, autorização, versão, execução,
  exportação, auditoria de scores e pendências Sistema Solar.
- [x] Verificar ignore do corpus e suites Python/Node; revisão final sem commit.
