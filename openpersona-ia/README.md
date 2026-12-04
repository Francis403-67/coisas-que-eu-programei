# OPENpersona.ia

Aplicativo desktop para criar personas e conversar com modelos de IA executados
localmente pelo [Ollama](https://ollama.com/).

## Requisitos

- Linux com [Ollama](https://ollama.com/download) instalado e em execucao
- Python 3.10 ou superior

## Instalacao

```bash
git clone https://github.com/Francis403-67/coisas-que-eu-programei.git
cd coisas-que-eu-programei/openpersona-ia
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
```

Baixe pelo Ollama um modelo de conversa:

```bash
ollama pull qwen3.5:2b
```

Para analisar imagens, use um modelo com suporte visual:

```bash
ollama pull qwen3-vl:4b
```

## Executar

```bash
./openpersona-ia
```

Ou use o comando instalado `openpersona-ia`. No primeiro uso, crie um chat e
escolha o modelo no seletor.

## Funcionalidades

- Personas prontas: conversa rápida, programação, ensino e escrita.
- Histórico local em SQLite; instruções e preferências ficam no computador.
- Anexos de imagem com modelos que suportam visão.
- Pensamento do modelo, botão para parar a geração e proteção contra repetição.
- Exportação para Markdown ou texto e cópia de respostas.
- Temas claro/escuro/sistema, cor de destaque, tamanho do texto e fundo personalizáveis.

**Conversa rápida** desativa o pensamento estendido quando o modelo selecionado
suporta essa opção. Os demais chats mantêm o comportamento padrão do modelo.

## Testes

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
```

## Dados locais e privacidade

Conversas, preferências e imagens anexadas são guardadas em
`~/.local/share/chat-local/`. As mensagens são enviadas ao serviço Ollama local;
este aplicativo não usa uma API remota.

## Atenção 

Uso responsável

O OPENpersona.ia foi criado como uma ferramenta local de inteligência artificial, com foco em personalização e usos gerais, como conversação, estudos e auxílio à programação.

O projeto não foi desenvolvido para incentivar ou promover atividades ilegais ou prejudiciais.

Cada usuário é responsável pela maneira como utiliza o aplicativo e pelo cumprimento das leis aplicáveis.