# YouTube Safe Kids

<p align="center">
  <img src="app/static/img/logo.svg" alt="YouTube Safe Kids" width="100" height="100">
</p>

Aplicação web em FastAPI para pesquisar vídeos do YouTube e analisar o conteúdo
educacional das transcrições. A versão atual habilita somente o filtro
**Educacional**, com um classificador BERTimbau local. Outros filtros presentes
no código são legados e não fazem parte do fluxo ativo.

Repositório: [LucasVSS04/YouTubeSafeKids-Python2.0](https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0).

## Funcionalidades

- Busca real pela YouTube Data API, com chave configurada no ambiente.
- Demonstração com corpus local, sem consultas às APIs do YouTube nesse modo.
- Análise educacional por frase, por região temporal e por vídeo.
- Interface que distingue scores do modelo e contagens de rótulos previstos.
- Exportação opcional de evidências em JSON, protegida por token.

O score educacional não é uma garantia de segurança infantil. Sem checkpoint ou
transcrição utilizável, a aplicação informa a indisponibilidade da análise.

## Requisitos

- Python **3.12**, versão usada para verificar esta cópia e suas dependências.
- Dependências de [requirements.txt](requirements.txt).
- Node.js **18 ou superior** para executar os testes do frontend.
- Chave da YouTube Data API para buscas reais.
- Checkpoint educacional local para realizar inferência. Os pesos não são
  distribuídos neste repositório nem baixados automaticamente.

## Instalação no Windows (PowerShell)

```powershell
git clone https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0.git
cd YouTubeSafeKids-Python2.0
python -m venv venv
& ./venv/Scripts/python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edite o `.env` local com uma chave própria em `YOUTUBE_API_KEY`. Se uma credencial
própria já esteve no histórico do Git, revogue-a no serviço de origem e use uma
nova. Não reutilize credenciais encontradas no exemplo clonado.
O `.env` e as dependências instaladas são ignorados pelo Git.

Para executar inferência, descomente `EDUCATIONAL_MODEL_PATH` e configure o
diretório do checkpoint definitivo. Ele precisa conter os arquivos do modelo e
do tokenizador, `config.json` e `training_metadata.json`. A validação exige duas
classes (`Educacional` e `Não educacional`), `input_mode=sentence` e
`max_length=128` nos metadados de treinamento. O carregamento usa
`local_files_only=True`.

Inicie o servidor **a partir da raiz do projeto**:

```powershell
& ./venv/Scripts/python.exe -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 10000
```

Abra [http://127.0.0.1:10000](http://127.0.0.1:10000).
A documentação da API fica em [http://127.0.0.1:10000/docs](http://127.0.0.1:10000/docs).
Para desenvolvimento, acrescente `--reload` ao comando.

As configurações são lidas do ambiente do processo. A opção `--env-file .env`
carrega explicitamente o arquivo local; importar a aplicação não carrega o `.env`
automaticamente. Também é possível definir as variáveis diretamente no ambiente.

## Instalação no Linux/macOS

```bash
git clone https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0.git
cd YouTubeSafeKids-Python2.0
python3 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
# Edite .env antes de iniciar.
./venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 10000
```

## Corpus local e exportação

O modo de demonstração usa conjuntos cadastrados em `data/demo_corpus/`, com
manifesto, transcrições reais e proveniência. Esses dados são privados e não
acompanham o clone. Consulte o [procedimento de cadastro e execução](docs/local-demo-corpus.md).
Sem um conjunto local cadastrado, não há corpus disponível para demonstração.

Para habilitar exportações, defina `EVIDENCE_EXPORT_ENABLED=true` e um token
próprio em `EVIDENCE_EXPORT_ACCESS_TOKEN`. Os arquivos gerados ficam em
`artifacts/evidence_exports/`, fora do versionamento. Informe o token pela
interface somente quando for exportar.

## Testes

Os testes usam dados artificiais e substituem integrações externas; não exigem
chave real nem checkpoint de produção.

```powershell
& ./venv/Scripts/python.exe -B -m unittest discover -s tests -q
node --test tests/frontend/educational_frontend.test.js
git diff --check
```

No Linux/macOS, substitua `./venv/Scripts/python.exe` por `./venv/bin/python`.
Os testes JavaScript usam o executor nativo do Node.js e não exigem `npm install`.
`package.json` e `package-lock.json` registram uma dependência de código legado;
quando necessário para esse código, restaure-a com `npm ci`.

## Estrutura

```text
app/
  api/endpoints/     Rotas de busca, corpus e exportação
  core/              Configurações, logs e cliente YouTube
  filters/           Gerenciador e filtro educacional; filtros legados
  services/          Transcrições, classificador, scores, corpus e evidências
  static/            CSS, JavaScript e imagens
  templates/         Interface principal
  main.py            Aplicação FastAPI
tests/               Testes Python e JavaScript
docs/                Procedimentos e registros técnicos
data/demo_corpus/    Corpus privados; somente o README é versionado
```

Os logs locais ficam em `logs/app.log` e não são versionados. Ambientes virtuais,
`node_modules`, caches, checkpoints, transcrições privadas e exportações devem
permanecer fora dos commits. Alterar o `.gitignore` não remove arquivos de commits
antigos; veja as [notas de segurança](docs/repository-security.md).

O histórico deste repositório começa com uma cópia do código atual, sem importar
os commits do exemplo clonado. Consulte a [preparação do código](docs/preparacao-repositorio.md).

## Contribuição

Crie uma branch, faça alterações com testes e abra um pull request. Antes de
enviar, revise `git diff --cached` e confirme que nenhum segredo ou dado privado
foi incluído.

## Origem e créditos

Este projeto deriva de [ravarmes/YouTubeSafeKids-Python](https://github.com/ravarmes/YouTubeSafeKids-Python),
de Rafael Vargas Mesquita. Os créditos de autoria do projeto original são
preservados aqui. O README original mencionava licença MIT; esta cópia não
contém um arquivo `LICENSE` do projeto.
