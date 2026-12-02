# Demonstração com corpus local

A fonte local substitui apenas a obtenção dos candidatos e transcrições. O mesmo
`EducationalFilter` executa reconstrução, seleção estratificada de até nove
frases, BERTimbau supervisionado, médias regionais, média global e ordenação.
Não existem scores no corpus; campos de resultados pré-calculados são rejeitados.
Nenhum arquivo de treinamento, checkpoint, dataset, Zero-Shot ou LaTeX foi alterado.

## Arquivos desta implementação

Novos: `app/services/local_demo_corpus.py`, `app/services/corpus_overlap.py`,
`tests/test_local_demo_corpus.py`, `tests/test_local_demo_endpoint.py`,
`tests/test_corpus_overlap.py`, este guia, `data/demo_corpus/README.md`, desenho e
plano em `docs/superpowers/`.
Integrações modificadas: `app/core/config.py`, `app/api/endpoints/videos.py`,
`app/services/evidence_exporter.py`, `app/templates/index.html`,
`app/static/js/main.js`, `tests/frontend/educational_frontend.test.js`, `.gitignore`.
Alterações preexistentes foram mantidas. Não foram feitos commit ou push.

## Cadastro de entradas reais

1. Defina a consulta e a versão do conjunto antes de executar a classificação.
   Sugestão: `sistema_solar`, consulta `Sistema Solar para Crianças`, versão `1`.
2. Em uma etapa futura autorizada, obtenha aproximadamente 10 candidatos ou mais.
   Registre a consulta exata, data/hora/fuso e método de coleta. Preserve IDs, URLs
   canônicas e posições originais, inclusive candidatos sem transcrição.
3. Registre separadamente o momento de coleta de metadados de cada vídeo; não
   mescle estatísticas de outra coleta sem alterar esses registros e a versão.
4. Obtenha a transcrição completa por meio autorizado, pelo YouTube ou ferramenta
   externa. Registre origem, método/versão da ferramenta, idioma, data, autorização,
   completude e confiabilidade dos timestamps. A declaração `authorized=true`
   documenta a responsabilidade do cadastrador; guarde a comprovação pertinente.
5. Copie os segmentos reais, sem selecionar frases pelo score e sem reescrever
   falas a partir de título/descrição. Não inclua credenciais em nenhum campo.
6. Valide o conjunto e gere o relatório de sobreposição antes da demonstração.
   Guarde entradas e relatórios privados; o `.gitignore` protege a raiz padrão.
   Para uma raiz personalizada, providencie proteção equivalente.

Layout:

```text
data/demo_corpus/
  README.md
  sistema_solar/
    manifest.json
    transcripts/
      <ID_REAL>.json
    overlap-v1.json                 # relatório opcional
```

Estrutura do manifesto (os valores entre `<...>` são marcadores para preencher,
não representam vídeos nem transcrições e não passam na validação):

```json
{
  "schema_version": 1,
  "corpus_id": "sistema_solar",
  "version": "1",
  "query": "Sistema Solar para Crianças",
  "collected_at": "<DATA_ISO_COM_HORA_E_FUSO>",
  "collection_method": "<METODO_REAL_E_VERSAO>",
  "videos": [
    {
      "id": "<ID_REAL_DE_11_CARACTERES>",
      "url": "https://www.youtube.com/watch?v=<MESMO_ID_REAL>",
      "title": "<TITULO_REAL>",
      "channel_title": "<CANAL_REAL>",
      "original_position": 1,
      "metadata_collected_at": "<DATA_ISO_COM_HORA_E_FUSO>",
      "metadata": {},
      "transcript": {
        "status": "ok",
        "file": "transcripts/<MESMO_ID_REAL>.json",
        "provenance": {
          "source": "<ORIGEM_REAL>",
          "obtained_at": "<DATA_ISO_COM_HORA_E_FUSO>",
          "method": "<FERRAMENTA_OU_METODO_E_VERSAO>",
          "language": "pt-BR",
          "authorized": true,
          "timestamps_reliable": true,
          "is_complete": true
        }
      }
    }
  ]
}
```

`metadata` admite somente: `description`, `thumbnail`, `published_at`, `duration`
(ISO 8601), `duration_seconds`, `view_count`, `like_count`, `comment_count`, `tags`
(lista de textos), `category_id`. Guarde apenas os campos disponíveis; não use
zero para substituir estatística desconhecida. Não há exigência de exatamente 10.
Datas devem incluir fuso, por exemplo o deslocamento `-03:00` quando aplicável.
IDs e URLs são validados estruturalmente; a existência real e correspondência do
conteúdo devem ser conferidas durante o cadastro, sem rede pelo carregador.

Arquivo de transcrição com tempos: objeto `video_id` e `segments`, lista integral
de objetos `text` (fala real), `start` (segundos reais) e `duration` (segundos reais).
O adaptador conserva os números e a ordem dos segmentos. Hash SHA-256 identifica
os bytes originais, inclusive formatação e quebra de linha. Arquivos UTF-8 com ou
sem BOM são aceitos. Não são aceitos caminhos absolutos ou fora do conjunto.

Sem tempos confiáveis: use `timestamps_reliable=false`, `is_complete` conforme
a fonte, e `limitation` descrevendo a restrição. O arquivo contém apenas
`video_id` e `text` real. O texto fica preservado, mas os fragmentos analisáveis
ficam vazios e `transcript_status=timestamps_unavailable`. Não há inferência,
score nem região inventada. O resultado educacional existente é `no_transcript`;
a interface explica a ausência de timestamps.

Transcrição indisponível: use `status=unavailable` (ou `no_transcript`,
`unsupported_language`, `request_error` quando pertinente), `file=null` e
documente a tentativa em `obtained_at`, `method` e `limitation`. Em `source`,
informe a fonte consultada. Para transcrição parcial ou sem tempos, `limitation`
é obrigatório. `is_generated` é opcional; omissão permanece desconhecida.

## Validar e verificar sobreposição

Na raiz da aplicação, usando o ambiente virtual existente:

```powershell
& ./venv/Scripts/python.exe -B -m app.services.corpus_overlap --query "Sistema Solar para Crianças" --dataset "C:/Users/user/Desktop/paper-jbcs-youtubesafekids/data/educational_raw/dataset_topicos_educacionais.csv" --output "data/demo_corpus/sistema_solar/overlap-v1.json"
```

O comando valida o corpus inteiro, lê somente IDs/URLs do CSV, registra hashes
da fonte e do manifesto, e classifica cada ID como `present_in_original`,
`absent_from_original` ou `not_verifiable`. Não altera o dataset nem lê scores
para escolher exemplos. Aceita colunas `video_id` ou `Link`; nomes diferentes
devem ser convertidos para um arquivo de auditoria separado, documentando origem.
O relatório só é escrito em arquivo novo dentro da raiz do corpus. Para raiz
personalizada use `--corpus-dir`. Não reutilize relatório após alterar manifesto.
Cabeçalhos duplicados, IDs conflitantes, linhas irregulares e identificadores
inválidos tornam a fonte incompleta. IDs verificáveis encontrados permanecem
registrados como presentes; os demais ficam inconclusivos.
O relatório é independente do JSON de evidências; arquive ambos pelo hash comum
do manifesto. Presença no dataset original não distingue fold/treino/teste.

Na inspeção de 14/10/2026, o CSV original tinha 3.000 linhas, 274 IDs verificáveis
distintos e 10 linhas sem ID verificável. SHA-256:
`5703634cd0ab6293b82cd4d865aa6f7427ce08cef2c1e95b52d85dd7c0060ef1`.
Assim, essa fonte isolada permite comprovar presenças, mas não ausência definitiva.
Nenhum vídeo do Sistema Solar foi comparado: o corpus real ainda não existe.

## Executar a demonstração

Configure `EDUCATIONAL_MODEL_PATH` no processo com o checkpoint definitivo já
usado pela aplicação. Não mude o checkpoint nem seus metadados. O classificador
existente exige duas classes, entrada `sentence`, max_length=128 e carrega
modelo/tokenizador com `local_files_only=True`. Sem modelo válido, a análise
fica `model_error`; não há substituição por scores de exemplo.

```powershell
$env:DEMO_CORPUS_DIR = "data/demo_corpus"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
& ./venv/Scripts/python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 10000
```

Abra `http://127.0.0.1:10000`, escolha **Demonstração com corpus local** e selecione
a consulta cadastrada nas sugestões do campo de busca. A API também aceita:
`GET /api/v1/videos/search/?query=...&mode=local&filter_weights=...`.
`GET /api/v1/videos/corpora/` lista consultas, versões e contagens locais.
Consulta inexistente retorna 404; corpus inválido ou ambíguo retorna 422, sem
fallback. Correspondência ignora caixa/espaços e normaliza Unicode; mantém acentos.

O padrão é `mode=youtube`, preservando a busca real e seu limite padrão de três.
No modo local, o backend processa **todos** os candidatos. A interface apresenta
os três primeiros por `original_position`, ordenados pela regra científica
existente. `display_order` e `display_selection=first_3_original_positions`
registram o critério; um vídeo com score maior fora dos três não entra no cenário.
`video_duration` não altera o conjunto local fixo. IDs/posições e versão devem ser
fixados antes da inferência, sem escolha manual por conveniência dos scores.

O modo local não instancia o cliente YouTube nem obtém transcrições na rede.
Miniaturas remotas são preservadas no snapshot, mas desativadas na renderização.
Links para vídeos abrem somente por ação explícita do usuário. A página existente
usa recursos de estilo/fontes de CDNs; isso é independente das APIs YouTube e não
constitui uma distribuição totalmente offline de todos os recursos visuais.

## Exportação e conferência

Reutilize `EVIDENCE_EXPORT_ENABLED`, `EVIDENCE_EXPORT_DIR` e
`EVIDENCE_EXPORT_ACCESS_TOKEN` do exportador já existente, definidos no ambiente.
Marque a exportação na interface e informe o token local. Não salve o token no
manifesto ou no relatório. O acesso e a persistência atômica permanecem iguais.

O JSON inclui `candidate_source`, `mode`, `corpus` (ID, versão, consulta, coleta,
método, manifest_sha256), `candidate_order`, `filtered_order`, `display_order`,
`display_selection` e todos os candidatos processados. Cada vídeo tem
`original_position`, `candidate_position`, `filtered_position`, metadados,
`metadata_provenance` com snapshot e data, `transcript_provenance` com origem,
idioma, data, autorização, completude, limitação, arquivo e hash.
`analysis` mantém scores de cada frase, timestamps reconstruídos, índices dos
fragmentos, scores regionais e global calculados nesta execução.
No export local, a reconstrução existente é usada para conferir as frases contra
os fragmentos antes de adicionar `source_fragment_indices`; essa conferência
não executa novamente o classificador.
`execution_id` permanece; `evidence_export_id` é um alias aditivo do mesmo ID,
também disponível na resposta após uma exportação criada.

Para auditar:

1. Compare ID e URL do manifesto com `videos[].id` do JSON; a transcrição deve
   declarar o mesmo `video_id`. Confira título/canal com a coleta registrada.
2. Confira os SHA-256 do manifesto e arquivo de transcrição com `Get-FileHash`.
3. Use `source_fragment_indices` de cada resultado de frase para localizar a
   fala e os intervalos originais; a reconstrução existente pode unir fragmentos.
4. Confira média dos `educational_class_score` por região, depois média das
   regiões disponíveis; o próprio exportador rejeita inconsistência nessas médias.
5. Confira candidate_order, filtered_order e os três IDs da seleção exibida.
   Registre checkpoint e execution_id. Não trate softmax como probabilidade
   calibrada nem o corpus como avaliação final supervisionada independente.

## Testes e pendências para Sistema Solar

Testes Python: `./venv/Scripts/python.exe -B -m unittest discover -s tests -q`.
Testes JavaScript: `node --test tests/frontend/educational_frontend.test.js`.
Fixtures, classificador de teste e scores artificiais ficam exclusivamente nos
testes temporários. A rota HTTP local foi verificada bloqueando conexões de rede
e a construção do cliente YouTube. Os testes usam reconstrução, amostragem,
cálculo e exportador de produção, com a inferência substituída apenas nos testes.
Ainda não houve execução científica do checkpoint com um corpus real neste fluxo.

Verificação final desta implementação: **124 testes Python e 20 testes Node
aprovados**, `git diff --check` sem erro e ignore dos arquivos privados conferido.
A revisão independente identificou três pontos corrigidos com cobertura: índices
de fragmentos no export local, CSVs conflitantes/duplicados sem falsa conclusão de
ausência, e justificativa obrigatória para transcrição indisponível. A suíte ainda
emite a advertência preexistente de depreciação do TemplateResponse; as mensagens
de erro dos testes de falha simulada são esperadas. Não houve chamadas reais ao
YouTube, coleta de vídeos/transcrições, commit ou push.

Antes da primeira demonstração: realizar coleta autorizada dos candidatos,
obter as transcrições reais completas com tempos e proveniência, conferir IDs,
resolver/documentar as 10 linhas não verificáveis se for preciso afirmar ausência,
validar o conjunto, gerar auditoria e executar com o checkpoint real configurado.
Não usar o corpus para ajustar hiperparâmetros, trocar modelo ou selecionar frases
pelos scores. Não alterar TCC/slides antes de revisar essas evidências reais.
