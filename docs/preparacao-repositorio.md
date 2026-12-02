# Preparação do repositório

Destino definido pelo usuário:
[LucasVSS04/YouTubeSafeKids-Python2.0](https://github.com/LucasVSS04/YouTubeSafeKids-Python2.0).
O clone usado como ponto de partida é um exemplo. O novo repositório usa um
histórico próprio, criado a partir do código preparado, sem importar os commits
do exemplo nem suas credenciais antigas.

## Pacote de código

O arquivo `artifacts/source-export/youtubesafekids-source.zip` contém o código e
a documentação atuais, incluindo alterações locais e testes. O pacote não inclui
`.git`, `.env`, credenciais identificadas, dependências instaladas, caches, logs,
checkpoints, corpus privados ou exportações de evidências. O próprio pacote é
ignorado pelo Git.

O pacote contém `.env.example`, com os campos privados em branco. Configure suas
próprias credenciais somente depois de extrair o código; não use as do exemplo.

## Origem do primeiro commit

O pacote foi extraído em uma cópia separada, inicialmente sem `.git`. Nessa cópia
foi inicializado o histórico próprio, com o destino acima como único remoto. O
clone original foi preservado, inclusive seu histórico local.

O commit inclui código, testes, documentação e `.env.example`. Configurações
privadas, dependências instaladas e dados locais permanecem fora do versionamento.
O README usa o endereço do repositório próprio nos comandos de instalação.

Não basta trocar o endereço remoto de uma pasta clonada para iniciar um histórico
limpo: ela ainda contém os commits do exemplo, inclusive arquivos sensíveis
antigos. O pacote sem `.git` evita importar esse histórico para o novo repositório.

## Verificação

Em 01/12/2026, uma cópia extraída do pacote passou em **124 testes Python e 20
testes JavaScript**, usando o ambiente de dependências já instalado na máquina.
`pip check` não encontrou dependências quebradas nesse ambiente. O ZIP também foi
conferido arquivo por arquivo contra o código atual, sem achados na busca pelos
padrões de credenciais verificados e pelos valores presentes no histórico do
`.env`. Isso não equivale a uma instalação nova das dependências nem a uma
execução de inferência com o checkpoint real.

Na pasta do projeto, os comandos de validação são:

```powershell
& ./venv/Scripts/python.exe -B -m unittest discover -s tests -q
node --test tests/frontend/educational_frontend.test.js
git diff --check
git diff --cached --check
```

As credenciais do exemplo, o modelo e os dados privados não são necessários para
os testes automatizados. A configuração para executar a aplicação está no
[README](../README.md).
