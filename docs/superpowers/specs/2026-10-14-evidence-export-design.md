# Exportação de evidências de buscas — Especificação

## Objetivo

Permitir que uma busca do YouTube Safe Kids produza um JSON verificável com os dados já gerados pela própria requisição, destinado aos estudos de caso do TCC. A exportação não pode produzir inferências extras, modificar scores, alterar a ordenação ou expor credenciais.

## Escopo e limites

- A alteração é restrita ao projeto `YouTubeSafeKids-Python2.0`.
- O fluxo normal permanece inalterado quando `export_evidence=false`, que será o padrão.
- A exportação será opcional na rota existente `GET /api/v1/videos/search/`, por meio de `export_evidence=true`, e exigirá também `EVIDENCE_EXPORT_ENABLED=true` e um `EVIDENCE_EXPORT_ACCESS_TOKEN` configurado no processo servidor. Esses valores terão padrão desabilitado/nulo.
- Nenhuma rota adicional, chamada à API externa, recuperação de transcrição ou inferência será acionada exclusivamente pela exportação.
- O exportador recebe as listas produzidas pela requisição já em andamento: candidatos na ordem da fonte e vídeos processados/ordenados. Ele não chama `video_source`, `FilterManager` nem o classificador.
- TCC, projeto científico, checkpoint, parâmetros de inferência, estratégia de seleção e critérios de ordenação não serão modificados.

## Contrato da busca diagnóstica

Depois de buscar candidatos, processá-los e ordenar a lista normalmente, a rota, se solicitada, chama o exportador com uma cópia serializável dos dados já existentes. A resposta preserva `videos` e `total` como no fluxo normal e adiciona somente o objeto abaixo quando a exportação tiver sido solicitada e concluída:

```json
{
  "evidence_export": {
    "execution_id": "<uuid>",
    "filename": "<execution_id>.json"
  }
}
```

O identificador retornado é a referência que deve constar no nome ou na anotação da captura de tela. A interface o exibirá em uma faixa diagnóstica somente quando a exportação for solicitada. A captura e o JSON serão, assim, vinculados à mesma resposta.

Se a exportação for desabilitada, não autorizada ou falhar, a resposta normal de pesquisa continuará contendo os mesmos `videos` e `total` calculados. Quando a opção foi solicitada, o campo adicional `evidence_export` terá um estado público genérico (`disabled`, `unauthorized` ou `failed`), sem exceção, caminho interno, credencial ou mudança dos resultados. A falha detalhada será apenas registrada no log do servidor.

## Formato do JSON

O documento terá `schema_version`, `execution_id`, `created_at_utc`, `query`, `sampling_strategy`, `model`, `candidate_order`, `filtered_order` e `videos`.

- `candidate_order` registra os IDs na ordem retornada pela fonte.
- `filtered_order` registra os IDs após `processed_videos.sort(...)`.
- `videos` registra, por vídeo, ID, URL canônica `https://www.youtube.com/watch?v=<id>` quando o ID é válido, título, metadados disponíveis, posição original e filtrada, estado da transcrição e resultado do filtro Educacional.
- Para `status: ok`, o resultado preserva valores numéricos sem arredondamento: score global, scores regionais, quantidades por região e `individual_results` (texto, timestamps, região, rótulo e score *softmax* da classe Educacional).
- Para estados indisponíveis, o JSON preserva o estado, idioma e erro disponíveis e mantém os campos de score como `null`; não inventa pontuações.
- Informações ausentes permanecem como `null` e não são inferidas.

O objeto `model` será derivado exclusivamente de metadados locais já existentes no classificador/checkpoint, quando acessíveis sem carregar outro modelo; campos não disponíveis serão `null`. O exportador não serializará caminhos absolutos, variáveis de ambiente, chaves, tokens, cabeçalhos nem objetos de cliente.

## Integridade e segurança

Antes de persistir, o exportador deve:

1. confirmar que cada `individual_results` corresponde à contagem de frases analisadas;
2. recalcular as médias de cada região a partir de `educational_class_score` sem alterar os valores;
3. recalcular a média simples das regiões disponíveis e compará-la ao score global, com tolerância numérica explícita;
4. confirmar que as ordens exportadas correspondem às listas recebidas;
5. rejeitar valores não finitos e tipos não serializáveis;
6. aplicar uma lista de exclusão recursiva para chaves sensíveis, incluindo nomes que contenham `key`, `token`, `secret`, `password`, `credential` e `authorization`;
7. gravar primeiro em arquivo temporário no diretório de destino e publicar por substituição atômica somente após `flush` e `fsync`.

Falha de validação ou gravação não gera arquivo parcial. A falha é comunicada pelo endpoint sem vazar detalhes internos ou segredos.

## Persistência

O diretório padrão será `artifacts/evidence_exports`, relativo à raiz do projeto, configurável por `EVIDENCE_EXPORT_DIR`. Cada execução válida criará um único arquivo `<execution_id>.json`. O diretório é criado sob demanda, será incluído no `.gitignore` e a configuração não será incluída no payload exportado.

## Testes offline

Os testes usarão fontes, classificadores e vídeos sintéticos, sem rede e sem checkpoint real. Eles deverão comprovar:

- estrutura e campos obrigatórios do JSON;
- preservação de precisão de scores;
- validação de médias regionais e global;
- preservação de ordem original e ordem filtrada;
- representação de indisponibilidade sem score zero;
- exclusão de credenciais em qualquer profundidade;
- ausência de arquivo publicado após erro de validação/gravação;
- retorno inalterado da busca normal quando `export_evidence=false`;
- manutenção da resposta de busca quando a exportação falhar ou estiver desabilitada;
- exibição do identificador de exportação pela interface somente na modalidade diagnóstica habilitada.

## Arquivos previstos

| Arquivo | Mudança |
|---|---|
| `app/services/evidence_exporter.py` | Novo serviço puro de montagem, validação, sanitização e persistência atômica. |
| `app/api/endpoints/videos.py` | Parâmetro opcional, captura da ordem original e invocação condicional após a ordenação existente. |
| `app/core/config.py` | Configuração `EVIDENCE_EXPORT_DIR`, sem credenciais. |
| `app/filters/educational.py` | Exposição somente leitura de metadados do checkpoint já carregado, sem criar inferência. |
| `app/static/js/main.js` e `app/templates/index.html` | Controle visível apenas no ambiente habilitado e exibição pública do identificador/estado da exportação. |
| `.gitignore` | Exclusão do diretório de evidências do versionamento. |
| `tests/test_evidence_exporter.py` | Testes unitários offline do contrato e da persistência. |
| `tests/test_backend_initialization.py` ou teste de endpoint dedicado | Teste de integração do parâmetro opcional e de não regressão do fluxo normal. |

## Critérios de aceitação

1. `export_evidence=false` não cria arquivo nem altera o conteúdo atual de `videos` e `total`.
2. `export_evidence=true` salva exatamente um JSON íntegro construído após a lista ser processada e ordenada pela mesma requisição.
3. O JSON contém todos os campos documentais exigidos quando presentes no payload e `null` quando ausentes.
4. O JSON não contém credenciais nem scores inventados.
5. Os testes são executáveis sem rede, API do YouTube ou modelo real.
6. A exportação somente funciona quando `EVIDENCE_EXPORT_ENABLED=true` e o cabeçalho `X-Evidence-Export-Token` coincide com `EVIDENCE_EXPORT_ACCESS_TOKEN`; a interface diagnóstica não é exibida em ambiente desabilitado.
7. Uma falha de exportação preserva a resposta normal e retorna apenas estado público genérico.
8. `artifacts/evidence_exports/` fica fora do versionamento Git.
9. Não há commits, pushes ou alterações fora da aplicação.
