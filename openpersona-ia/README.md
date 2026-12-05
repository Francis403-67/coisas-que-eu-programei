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

- Personas prontas e uma biblioteca para salvar, duplicar e reutilizar as configurações de uma persona em novos chats.
- Histórico local em SQLite, favoritos, busca por conversas e busca dentro de cada conversa.
- Respostas em Markdown com ações para copiar, ouvir e copiar código. A regeneração preserva a resposta anterior até a nova terminar com sucesso.
- Anexos de imagem com modelos que suportam visão, exportação para Markdown ou texto e backup JSON das conversas.
- Leitura de respostas com vozes instaladas, voz por persona e opção de leitura automática.
- Modo simples para manter à vista o histórico, a seleção de modelo e a área de conversa.

### Geração

Use **Parar geração** para interromper uma resposta e **Continuar resposta interrompida** para retomá-la. Com **Recuperar travamentos**, o app tenta uma vez em modo direto quando o pensamento repete, excede o limite ou termina sem resposta. **Resposta direta** pede ao Ollama que use esse modo desde o início, de acordo com o suporte do modelo.

### Aparência

Em **Aparência**, escolha entre Sistema, Claro, Escuro, Meia-noite, Sépia e Floresta. Ajuste a cor de destaque, a fonte, o tamanho do texto, o espaçamento e o lado da barra de chats. A imagem de fundo tem opacidade ajustável e três modos de encaixe.

As mudanças aparecem na hora. Use **Salvar**, **Cancelar** ou **Restaurar padrões**.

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