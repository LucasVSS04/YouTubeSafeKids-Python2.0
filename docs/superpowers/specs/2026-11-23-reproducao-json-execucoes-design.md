# Reprodução controlada de evidências JSON

## Intenção

Produzir evidências JSON atuais relacionadas às três capturas fornecidas: Sistema Solar, Looney Tunes e O Show da Luna. Os arquivos serão identificados como novas reproduções e não como recuperação bit a bit das execuções históricas.

## Escopo

- Preservar e inventariar as evidências já existentes.
- Utilizar o `EvidenceExporter` existente e seu formato validado.
- Executar no máximo uma busca real por conjunto, mantendo três candidatos por consulta.
- Exportar consulta, ordem dos candidatos, ordem filtrada, metadados, status de transcrição, scores globais e regionais, frases e proveniência do modelo.
- Interromper as buscas restantes assim que ocorrer `ip_blocked` ou `request_blocked`.
- Registrar quais títulos das novas buscas correspondem ou não às capturas.

## Consultas propostas

1. `Sistema Solar para Crianças`
2. `Looney Tunes em Português Brasil`
3. `O Show da Luna números temas escolares`

As consultas 2 e 3 são aproximações derivadas dos títulos visíveis nas capturas. Elas não garantem os mesmos candidatos históricos.

## Segurança e preservação

- Credenciais continuam exclusivamente em variáveis de ambiente.
- Nenhuma chave ou token será exibido, copiado para arquivos ou registrado em logs.
- O token de exportação será temporário e usado apenas no processo local necessário à execução.
- Não serão usados proxies, cookies, tradução automática ou mecanismos de contorno do YouTube.
- Não haverá alteração do BERTimbau, checkpoint, dataset, projeto científico ou TCC.
- Não haverá treinamento, commit ou push.

## Abordagens consideradas

### Selecionada: exportador de evidências existente

Executar as buscas pelo contrato real da aplicação com `export_evidence=true`, aproveitando validação, sanitização, proveniência e escrita atômica já existentes.

### Rejeitada: salvar manualmente a resposta HTTP

Embora mais simples, não oferece o mesmo contrato validado nem a proveniência completa e aumenta o risco de arquivos incompletos.

## Validação

- Conferir que cada arquivo é JSON válido e não contém chaves sensíveis.
- Confirmar consistência entre score global, scores regionais, contagens e frases.
- Comparar títulos e percentuais atuais com os visíveis nas capturas.
- Relatar bloqueios ou indisponibilidades sem transformá-los em 0%.

## Resultado esperado

Um inventário das evidências históricas disponíveis e até três novos JSONs de reprodução, um por consulta, ou um relatório explícito de interrupção caso o YouTube bloqueie a obtenção de transcrições.
