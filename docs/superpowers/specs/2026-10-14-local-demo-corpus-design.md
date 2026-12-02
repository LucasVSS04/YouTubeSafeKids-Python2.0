# Corpus local de demonstração

Objetivo: repetir estudos de caso com entradas verificáveis, sem requisições ao
YouTube, preservando o checkpoint supervisionado e todo o processamento atual.
Autorização: a solicitação permite implementar após inspeção se não houver mudança
científica. Execução nesta cópia, preservando alterações preexistentes; sem commits.

## Inspeção e decisão

`videos.get_video_source` instancia YouTube sob demanda. `search_videos` recebe
lista de dicionários, chama `FilterManager.process_video`, ordena com
`_video_sort_key` e exporta. `YouTubeAPI` fornece metadados e fragmentos
`text/start/duration`. `EducationalFilter` reconstrói e amostra via
`process_transcript`, infere com `EducationalClassifier` (arquivos locais), calcula
médias regionais e global. Esses componentes científicos permanecerão intactos.
`main.js` renderiza cartões e envia a opção de exportação; `EvidenceExporter`
valida os scores antes de persistir atomicamente.

Alternativas: cache transparente arrisca misturar fontes; endpoint duplicado
duplica o processamento. Escolha: adaptador de entrada explícito, via
`mode=youtube|local`, padrão `youtube`, e `DEMO_CORPUS_DIR`.

## Contrato e dados

`data/demo_corpus/<slug>/manifest.json`, com schema_version=1, corpus_id,
version, query, collected_at (ISO com fuso), collection_method, videos.
Cada vídeo registra ID de 11 caracteres, URL canônica correspondente, título,
canal, original_position (positivo único), metadata_collected_at e metadata
(somente campos de entrada conhecidos). Transcrição declara status,
provenance (source, obtained_at, method, language, authorized, timestamps_reliable,
is_complete, limitation quando aplicável) e file relativo ao diretório do conjunto.
O arquivo contém video_id e segments de text/start/duration; sem tempos confiáveis,
contém text e não produz fragmentos para análise. Transcrições indisponíveis não
produzem scores. Não aceitar scores de entrada, caminhos fora do conjunto,
IDs duplicados, datas sem fuso, proveniência incompleta ou autorização ausente.
O carregador valida toda a entrada antes de processar. Erros são explícitos,
sem fallback para YouTube ou outra consulta. Correspondência normaliza apenas
espaços, Unicode e maiúsculas; não remove acentos nem usa aproximações.

Hashes SHA-256 do manifesto e arquivos de transcrição vinculam os resultados às
entradas. Proveniência acompanha cada vídeo, sem incluir transcrições integrais
adicionais no exportador. Corpus privado ignorado no git por padrão; nenhum vídeo
ou transcrição de demonstração será inventado ou coletado nesta execução.

## Fluxo, seleção e evidências

Processar todos os candidatos; preservar ordenação científica. Apresentar por
padrão os primeiros 3 IDs pela ordem original, reordenados pela regra existente.
API retorna todos os resultados e display_order; exporta todos e documenta a
seleção como first_3_original_positions. Sem escolher vídeos por score.
Interface identifica o modo e conjunto; miniaturas externas são desativadas em
modo local. Links aos vídeos permanecem para abertura explícita pelo usuário.
Resposta normal mantém videos/total; exportação recebe campos aditivos de fonte,
corpus e transcrição, preservando execution_id e o identificador de elemento
evidence-export-status/evidence_export_id existente quando presente.

## Sobreposição

Utilitário offline compara IDs do manifesto com CSV do dataset original,
colunas video_id ou Link (URLs YouTube verificáveis). Ausência só é conclusiva
se todas as linhas forem verificáveis. Caso contrário, not_verifiable;
present_in_original prevalece quando encontrado. Registrar hash, nome da fonte,
contagens e estado por vídeo. Caminho absoluto da fonte não é exportado.
A fonte identificada por leitura é
paper-jbcs-youtubesafekids/data/educational_raw/dataset_topicos_educacionais.csv,
com coluna Link. Corpus ainda ausente: não há comparação individual possível.
Não ler rótulos para selecionar exemplos, não ajustar modelos.

## Aceitação

Testes offline com fixtures sintéticas em diretórios temporários: validação,
associação, tempos, indisponibilidade, consultas não cadastradas, conjunto >10,
seleção sem scores, inferência pelo filtro existente com classificador de teste,
ordenação e exportação, rota real sem construção do cliente YouTube ou rede.
Regressão completa Python e Node. Execução real do checkpoint com transcrições
reais depende da futura coleta autorizada e não será alegada como realizada.
