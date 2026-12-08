# OPENpersona.ia

[Português](README.md) · [English](README.en.md) · [日本語](README.ja.md)

Aplicativo desktop para criar personas e conversar com modelos de IA executados
localmente pelo [Ollama](https://ollama.com/).

## Requisitos

- Linux, Windows 10 22H2 ou Windows 11 de 64 bits, com [Ollama](https://ollama.com/download) instalado e em execução
- Python 3.10 ou superior

## Windows

1. Instale [Python 3.12 x64](https://www.python.org/downloads/) com o lançador `py` e [Ollama para Windows](https://ollama.com/download/windows).
2. Abra a pasta `openpersona-ia` e execute `iniciar-windows.cmd`. Na primeira execução, ele instala as dependências no ambiente `.venv`.
3. No app, use **Gerenciar modelos** ou rode `ollama pull qwen3.5:2b` no terminal. O app usa `http://127.0.0.1:11434`.

Para gerar o executável em um computador Windows, execute `build-windows.cmd`. Abra `dist\OPENpersona.ia\OPENpersona.ia.exe` e mantenha a pasta inteira ao copiá-lo. O pacote inclui Python e Qt. Instale Ollama e os modelos separadamente.

A leitura usa as vozes locais instaladas no Windows. Adicione os pacotes de voz desejados em **Configurações → Hora e idioma**. Use o backup completo para transferir conversas e anexos entre Linux e Windows.

## Instalação · Linux

### Instalador gráfico

Baixe o ZIP do repositório no GitHub, extraia-o e abra a pasta `openpersona-ia`. Com Python 3.10+ (incluindo `venv`) e Zenity ou KDialog instalados, execute:

```bash
python3 instalar-linux.py
```

No Ubuntu e no Debian, o suporte a ambientes virtuais do Python vem no pacote `python3-venv`.

O instalador baixa as dependências, prepara um ambiente isolado para sua conta e cria o atalho **OPENpersona.ia** no menu de aplicativos. Instale e inicie o Ollama separadamente. Para reinstalar a partir de uma versão mais nova, execute o instalador da nova pasta extraída. Ele troca o atalho depois que a instalação termina e conserva as instalações anteriores em `openpersona-ia/instalacoes`, dentro de `$XDG_DATA_HOME` (normalmente `~/.local/share`).

Em **Ferramentas → Atualizações**, consulte as releases oficiais no GitHub e abra a página da versão publicada. O verificador reconhece releases estáveis do app com tags no formato `openpersona-vX.Y.Z`, como `openpersona-v0.2.0`. Use **Ver mudanças na main** para consultar commits.

### Instalação pelo terminal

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

## Executar · Linux

```bash
./openpersona-ia
```

Ou use o comando instalado `openpersona-ia`. Na tela inicial, clique em **Gerenciar modelos** para baixar um modelo ou em **Criar conversa** se já tiver um instalado.

## Idioma da interface

Abra **Ferramentas → Idioma da interface**, escolha português, inglês ou japonês e reabra o aplicativo. As conversas salvas mantêm seu conteúdo.

## Funcionalidades

- Personas prontas e uma biblioteca para salvar, duplicar e reutilizar as configurações de uma persona em novos chats, com um modelo preferido por persona.
- Histórico local em SQLite, favoritos, busca por conversas e busca dentro de cada conversa.
- Respostas em Markdown com ações para copiar, ouvir e copiar código. A regeneração preserva a resposta anterior até a nova terminar com sucesso.
- Anexos com miniaturas e remoção individual. Use o seletor de arquivos, cole uma imagem ou arraste arquivos para o campo de mensagem. A exportação de conversas pode ser feita em Markdown ou texto.
- Leitura de respostas com vozes instaladas, voz por persona e opção de leitura automática.
- Em **Pedir à IA**, fixe ou desafixe uma resposta concluída. Em **Conversa → Respostas fixadas**, escolha uma resposta para voltar a ela, mesmo depois de reabrir o aplicativo.
- **Pedir à IA** oferece atalhos para resumir, explicar ou dar um exemplo. **Criar ramificação** abre outro chat com o histórico até a resposta escolhida.
- Modo simples para manter à vista o histórico, a seleção de modelo e a área de conversa.

### Geração

Use **Parar geração** para interromper uma resposta. Se a geração for interrompida ou a conexão cair, o trecho recebido fica no histórico. Use **Continuar** junto da última resposta ou **Continuar resposta**, disponível também no modo simples. Com **Recuperar travamentos**, o app tenta uma vez em modo direto quando o pensamento repete, excede o limite ou termina sem resposta. **Resposta direta** pede ao Ollama que use esse modo desde o início, de acordo com o suporte do modelo.

### Modo leve

Abra **Ferramentas → Modo leve** para ativar e personalizar os limites de contexto e de resposta, em tokens. Um contexto menor pode reduzir o uso de memória, mas deixa menos histórico disponível ao modelo. Um limite de resposta menor pode encerrar o texto mais cedo.

### Aparência

Em **Ferramentas → Aparência**, escolha entre Sistema, Claro, Escuro, Meia-noite, Sépia e Floresta. Ajuste a cor de destaque, a fonte, o tamanho do texto, o espaçamento e o lado da barra de chats. A imagem de fundo tem opacidade ajustável e três modos de encaixe.

As mudanças aparecem na hora. Use **Salvar**, **Cancelar** ou **Restaurar padrões**.

## Backup

**Exportar backup completo** inclui conversas, anexos, biblioteca de personas e preferências de voz e aparência, com a imagem de fundo. **Importar backup** adiciona as conversas e personas e aplica as preferências do arquivo. Backups antigos continuam importando conversas e anexos.

## Jogos

Escolha a **Dificuldade** e clique em **Nova partida** para aplicar o nível. No Xadrez, o Fácil oferece à IA até três lances legais sorteados. O Normal oferece todos, e o Difícil considera a próxima resposta do jogador antes de escolher os candidatos.

Abra **Jogos → Xadrez** para jogar contra um modelo local do Ollama. Escolha o modelo e, para jogar de pretas, mude **Jogar de** e clique em **Nova partida**. Clique na peça e depois na casa destacada para mover.

O tabuleiro valida os lances, incluindo roque, promoção e en passant. O modelo recebe a posição e os lances legais. Se ele não responder com um lance válido, use **Tentar lance novamente**. A partida fica disponível enquanto o app estiver aberto.

Em **Jogos → Estação em Dupla**, combine o símbolo do seu mapa com a cor informada pelo copiloto de IA para abrir três passagens e encontrar a saída. Cada setor tem 4 portas no Fácil, 9 no Normal ou 16 no Difícil, com 2, 3 ou 4 símbolos e cores, respectivamente. A chance de o copiloto indicar a cor errada em cada setor é de 0% no Fácil, 25% no Normal e 50% no Difícil. A mentira é revelada ao abrir a porta certa.

Em **Jogos → Museu das Coisas Perdidas**, escolha um dos três casos e interrogue a testemunha interpretada pelo modelo local. Você tem até sete perguntas no Fácil, cinco no Normal e três no Difícil. Use as pistas para identificar o objeto e a sala em um único palpite.

## Testes

Linux

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
```

Windows (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest
Remove-Item Env:QT_QPA_PLATFORM
```

## Dados locais e privacidade

Conversas, preferências e anexos ficam em `~/.local/share/chat-local/` no Linux e em `%LOCALAPPDATA%\OPENpersona.ia` no Windows. O Qt guarda o idioma da interface nas configurações do usuário. As mensagens são enviadas ao serviço Ollama local;
este aplicativo não usa uma API remota.

## Personalização

- Abra **Persona → Editor avançado de persona** para ajustar personalidade, comportamento e estilo. As instruções podem ser salvas na biblioteca de personas.
- Escolha um GIF como ícone da IA e marque **Animar avatar** para exibi-lo durante a conversa.
- Em **Ferramentas → Aparência**, importe ou exporte um tema JSON. O arquivo inclui cores, fonte e layout. Imagens de fundo podem ser transferidas pelo backup completo.
- Na tela inicial, abra **Organizar atalhos**. Marque os atalhos que deseja exibir e arraste para mudar a ordem.
- Para criar uma extensão de prompt, coloque um JSON em `~/.local/share/chat-local/extensions/` no Linux ou `%LOCALAPPDATA%\OPENpersona.ia\extensions` no Windows e reabra o app. O nome aparece como atalho e o texto entra no campo de mensagem para revisão.

```json
{"version": 1, "name": "Revisar texto", "prompt": "Ajude-me a revisar o texto a seguir."}
```

## Ferramentas e desafios no Linux

- **Monitor de GPU** mostra o tempo até o primeiro texto da geração e, ao receber as métricas finais do Ollama, a velocidade em tokens por segundo.
- **Memória da persona** permite editar ou apagar o texto usado nas conversas criadas a partir de uma persona salva.
- **Projetos** agrupa conversas, personas e prompts existentes. Marque os itens do projeto e dê dois cliques para abrir.
- **Comparar modelos → Comparação às cegas** embaralha as respostas. Escolha A ou B para revelar os modelos.
- Na **Estação em Dupla**, o **Modo detetive** pede a cor da porta do setor anterior a partir do segundo setor. No **Museu**, ative o **Modo desafio** e inicie uma nova partida para indicar qual pista da testemunha sustenta o palpite da sala.

## Uso responsável

O OPENpersona.ia foi criado como uma ferramenta local de inteligência artificial, com foco em personalização e usos gerais, como conversação, estudos e auxílio à programação.

O projeto não foi desenvolvido para incentivar ou promover atividades ilegais ou prejudiciais.

Cada usuário é responsável pela maneira como utiliza o aplicativo e pelo cumprimento das leis aplicáveis.
