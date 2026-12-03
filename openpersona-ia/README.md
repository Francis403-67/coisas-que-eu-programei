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

O OPENpersona.ia foi criado como uma ferramenta local de inteligência artificial, com foco em personalização e uso geral. O projeto não foi feito para incentivar atividades ilegais. Cada pessoa é responsável pelo uso que faz de seu próprio programa
