# Reprodução controlada de evidências JSON — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preservar o inventário existente e produzir até três novas evidências JSON, uma para cada conjunto das capturas, com no máximo uma busca real por consulta.

**Architecture:** Usar o endpoint de busca e o `EvidenceExporter` já existentes, sem alterar código científico ou credenciais. Validar primeiro o exportador com mocks, executar as consultas sequencialmente e interromper imediatamente se a resposta indicar `ip_blocked` ou `request_blocked`.

**Tech Stack:** FastAPI, Python 3.12, `youtube-transcript-api==1.2.4`, BERTimbau local, JSON, PowerShell.

**Spec:** `docs/superpowers/specs/2026-11-23-reproducao-json-execucoes-design.md`

## Global Constraints

- Não ler nem reutilizar credenciais de `.env` legado.
- Credenciais e token de exportação somente em variáveis de ambiente do processo local.
- No máximo uma busca real por consulta e três candidatos por busca.
- Interromper as consultas restantes após `ip_blocked` ou `request_blocked`.
- Não usar proxies, cookies, tradução automática ou mecanismos de contorno.
- Não modificar BERTimbau, checkpoint, dataset, projeto científico ou TCC.
- Não fazer commits ou pushes.
- Identificar os arquivos como novas reproduções, nunca como execuções históricas recuperadas.

## Review Focus

- Servidor iniciado sem exportação habilitada: não executar busca real até corrigir a configuração.
- Chave ou checkpoint ausentes: parar sem consultar o `.env` legado.
- Primeiro resultado com bloqueio: não executar as outras duas consultas.
- Exportação criada com análise indisponível: preservar `None`, nunca converter em 0%.
- JSON contendo campo sensível: rejeitar a entrega e relatar sem imprimir o valor.

---

### Task 1: Pré-validação local

**Files:**
- Read: `app/core/config.py`
- Read: `app/api/endpoints/videos.py`
- Read: `app/services/evidence_exporter.py`
- Test: `tests/test_evidence_exporter.py`
- Test: `tests/test_evidence_export_endpoint.py`

**Interfaces:**
- Consumes: configuração `EVIDENCE_EXPORT_ENABLED`, `EVIDENCE_EXPORT_DIR`, `EVIDENCE_EXPORT_ACCESS_TOKEN`.
- Produces: confirmação de que a exportação funciona sem rede e não persiste segredos.

- [ ] Executar os testes locais do exportador com `PYTHONDONTWRITEBYTECODE=1`.
- [ ] Confirmar que o diretório `artifacts/evidence_exports` é gravável.
- [ ] Inventariar os JSONs existentes por ID, consulta, timestamp, títulos, status e scores, sem modificar os arquivos.
- [ ] Verificar somente a presença — nunca o valor — de chave, caminho do modelo e configuração de exportação.

### Task 2: Preparação segura do processo da aplicação

**Files:**
- No repository files modified.

**Interfaces:**
- Consumes: servidor local em `http://127.0.0.1:10000`, iniciado externamente com chave própria e checkpoint definitivo.
- Produces: endpoint pronto para exportar evidências autorizadas.

- [ ] Confirmar que a página local responde e que o controle de exportação está habilitado.
- [ ] Confirmar que o processo usa `EDUCATIONAL_MODEL_PATH` e `YOUTUBE_API_KEY` fornecidos externamente, sem ler seus valores.
- [ ] Se qualquer pré-condição falhar, parar e solicitar ao usuário que inicie a aplicação com as variáveis necessárias.

### Task 3: Exportações reais controladas

**Files:**
- Create at runtime: `artifacts/evidence_exports/<execution_id>.json`

**Interfaces:**
- Consumes: `GET /api/v1/videos/search/` com `export_evidence=true`, filtro Educacional `1.0` e token temporário.
- Produces: até três arquivos de evidência validados pelo exportador.

- [ ] Executar uma busca por `Sistema Solar para Crianças` e registrar o `execution_id`.
- [ ] Ler somente os códigos seguros `transcript_status` e `transcript_error`; se houver `ip_blocked` ou `request_blocked`, parar.
- [ ] Se não houver bloqueio, executar uma busca por `Looney Tunes em Português Brasil`.
- [ ] Repetir a verificação de bloqueio e, somente se segura, buscar `O Show da Luna números temas escolares`.
- [ ] Não repetir nenhuma consulta que falhar.

### Task 4: Validação e inventário final

**Files:**
- Read: `artifacts/evidence_exports/*.json`
- Create: `artifacts/evidence_exports/reproduction-inventory-2026-11-23.json`

**Interfaces:**
- Consumes: evidências existentes e novas exportações.
- Produces: inventário sem credenciais, distinguindo histórico, reprodução e falha.

- [ ] Validar JSON, campos obrigatórios, scores finitos e consistência das médias regionais.
- [ ] Verificar por nomes de campos e padrões que chaves, tokens e segredos não foram persistidos, sem imprimir valores encontrados.
- [ ] Comparar títulos e percentuais com as capturas e registrar correspondência exata, parcial ou ausente.
- [ ] Gravar o inventário por escrita atômica, sem alterar os JSONs de evidência.
- [ ] Executar novamente os testes locais do exportador e relatar arquivos, resultados, bloqueios e limitações.
