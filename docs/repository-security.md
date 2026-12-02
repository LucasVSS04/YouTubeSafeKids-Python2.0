# Credenciais e dados locais

Na preparação de 01/12/2026, o arquivo `.env` já estava versionado no histórico
do repositório de exemplo clonado. Foram identificados valores
com formato de chave Google/YouTube e token Hugging Face, sem testar a validade
dessas credenciais e sem registrar seus valores neste documento.

O `.env` foi retirado do versionamento da versão atual e permanece na máquina.
Isso não revoga as credenciais e não apaga os valores dos commits antigos.

## Credenciais para o seu repositório

Não reutilize as credenciais do exemplo. Configure somente chaves e tokens
próprios, obtidos nas suas contas dos serviços. Não foi verificada a titularidade
das credenciais encontradas, e nenhuma alteração nessas contas foi realizada.

Se alguma credencial exposta for sua:

1. No Google Cloud Console, em **APIs e serviços > Credenciais**, substitua a
   chave usada pela YouTube Data API e revogue a chave antiga. Configure as
   restrições adequadas à aplicação.
2. Nas configurações de **Access Tokens** do Hugging Face, revogue o token
   exposto. Crie outro somente se o fluxo que será usado realmente exigir um.
3. Atualize apenas o `.env` local ou as variáveis do ambiente de execução.
   Nunca copie os novos valores para código, testes, documentação ou commits.

A rotação depende de acesso administrativo às contas de origem. Credenciais de
terceiros devem ser tratadas pelo titular; esta preparação não acessa essas contas.

## Histórico

Os commits do exemplo foram preservados apenas na pasta clonada original. O
repositório [LucasVSS04/YouTubeSafeKids-Python2.0](https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0)
tem um histórico próprio, iniciado com o código preparado sem os commits antigos.

O pacote de código sem a pasta `.git`, descrito em
[preparação do repositório](preparacao-repositorio.md), foi usado como origem do
novo histórico. Assim os commits antigos com credenciais não são importados para
o novo repositório. Isso não remove os
valores do histórico original nem substitui sua revogação pelos titulares.

## Arquivos mantidos somente na máquina

- `.env` e outras configurações privadas, exceto `.env.example`.
- Ambientes virtuais, `node_modules`, caches e checkpoints de modelos.
- Logs e exportações em `artifacts/evidence_exports/`.
- Corpus reais, transcrições e relatórios em `data/demo_corpus/`, exceto o README
  público da raiz.

Arquivos anteriormente rastreados foram removidos apenas do índice do Git,
preservando as cópias locais. Antes de cada envio, confira `git status` e a lista
dos arquivos preparados com `git diff --cached --name-status`.
