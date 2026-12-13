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
- Use **Conversa → Ocultar conversa** para esconder um chat e **Conversas ocultas** para restaurá-lo. Use **Editar e reenviar** em uma pergunta para abrir uma ramificação com a edição.
- **Gerenciar modelos** lista os modelos locais e permite baixar um modelo acompanhando o tamanho e o progresso. A biblioteca de prompts, a memória de persona, as etiquetas e os projetos ajudam a organizar o trabalho.

### Geração

Use **Parar geração** para interromper uma resposta. Se a geração for interrompida ou a conexão cair, o trecho recebido fica no histórico. Use **Continuar** junto da última resposta ou **Continuar resposta**, disponível também no modo simples. Com **Recuperar travamentos**, o app tenta uma vez em modo direto quando o pensamento repete, excede o limite ou termina sem resposta. **Resposta direta** pede ao Ollama que use esse modo desde o início, de acordo com o suporte do modelo.

### Contexto e exclusão de mensagens

Em **Conversa → Reiniciar comportamento**, confirme para interromper a geração em andamento e começar um novo contexto com as instruções da persona. O marco no histórico é salvo com a conversa. Mensagens anteriores continuam visíveis e ficam fora das próximas gerações. Se a persona estiver vinculada à biblioteca, você pode também apagar a memória persistente que os chats vinculados compartilham.

Use **Excluir mensagem** junto de uma pergunta ou resposta para apagar só aquele item, apagar a partir dele ou limpar a conversa preservando a persona. A confirmação informa que backups já exportados conservam os dados anteriores. Anexos gerenciados pelo OP são removidos quando ficam sem referência. Para excluir enquanto uma geração está em andamento, pare a geração primeiro.

### Modo leve

Abra **Ferramentas → Modo leve** para ativar e personalizar os limites de contexto e de resposta, em tokens. Um contexto menor pode reduzir o uso de memória, mas deixa menos histórico disponível ao modelo. Um limite de resposta menor pode encerrar o texto mais cedo.

### OpenPersona Adaptive

Abra **Ferramentas → OpenPersona Adaptive** para ver CPU, RAM, GPUs, VRAM e os modelos instalados. Os dados aparecem conforme o sistema e o driver os disponibilizam. A detecção corre em segundo plano ao abrir a janela e, com o Adaptive ativo, sob demanda durante o uso.

Ative a função para escolher **Econômico**, **Equilibrado**, **Desempenho** ou **Automático**. O Automático estima se o modelo cabe na memória livre e ajusta os limites de contexto e resposta. Use **Recomendado** para seguir a estimativa ou informe limites personalizados. O OP respeita a capacidade de contexto conhecida do modelo, o modo leve e o perfil do modelo. A recomendação é uma estimativa e depende do driver, do modelo e do contexto. O OP mostra um modelo instalado sugerido e você escolhe qual usar.

A preferência vale para novas gerações do chat e das ferramentas de texto, é guardada no backup completo e começa desativada. **Restaurar padrões** volta a essas preferências na janela. Clique em **Aplicar** para gravar.

### Desempenho e pesquisa

Em **Ferramentas → Desempenho**, **Liberar memória** descarrega do Ollama um modelo que terminou de responder. **Histórico de desempenho** registra o tempo até o primeiro texto, a velocidade em tokens por segundo e, quando o driver informa o dado, o pico de VRAM. No Linux, **Monitor de GPU** também mostra o uso de VRAM, a atividade da placa e os dados de contexto e tokens que o Ollama disponibiliza.

Em **Ferramentas → Pesquisa e escrita**:

- **Rascunho e revisão** usa duas personas para redigir e revisar um texto.
- **Modo aula** alterna explicações, perguntas e comentários sobre suas respostas.
- **Caderno de pesquisa** reúne respostas fixadas e permite anotar e voltar à conversa.
- **Comparador de prompts** aplica instruções diferentes à mesma tarefa.
- **Leitura de PDFs locais** responde usando trechos de um PDF com texto selecionável e indica as páginas usadas.

### Aparência

Em **Ferramentas → Aparência**, escolha entre Sistema, Claro, Escuro, Meia-noite, Sépia e Floresta. Ajuste a cor de destaque, a fonte, o tamanho do texto, o espaçamento e o lado da barra de chats. A imagem de fundo tem opacidade ajustável e três modos de encaixe.

As mudanças aparecem na hora. Use **Salvar**, **Cancelar** ou **Restaurar padrões**.

### Persona 67

O mascote fica oculto por padrão. Para ativá-lo, abra **Ferramentas → Aparência → Complementos → Preferências do mascote**, marque **Mostrar mascote** e confirme. No Mobile, a opção fica em **Configurações → Complementos**.

O **Persona 67**, apelidado de **Six Seven Kid**, aparece na tela inicial, nos primeiros passos, em Jogos, na tela de carregamento e em **Ferramentas → Sobre o OPENpersona.ia**. Clique no mascote para abrir seus atalhos. Para conversar, escolha **Persona 67 (oficial)** na biblioteca ou abra **Conversar com Persona 67** pelo menu do mascote e selecione um modelo local. A conversa usa o OpenPersona Guardian.

Em **Preferências do mascote**, ajuste visibilidade, tamanho, posição, modo 2D ou 3D e a presença na conversa. No modo 3D, arraste para girar e use a roda do mouse para ajustar o zoom. Você pode testar cada animação, desativá-las ou selecionar o modo econômico de 15 FPS. A visualização usa OpenGL e recorre a uma imagem estática do modelo original quando o 3D está indisponível. A animação pausa quando o mascote está oculto ou a janela está minimizada.

### OpenPersona Mobile

1. No computador, abra **Ferramentas → OpenPersona Mobile**. Selecione o endereço da sua rede privada e a porta. Para HTTPS, informe um certificado confiável no celular e a chave privada em PEM. O endereço IP ou o nome de acesso precisa constar no certificado.
2. Clique em **Iniciar servidor**, abra no celular o endereço do QR e digite o código temporário. No computador, selecione o pedido e clique em **Autorizar dispositivo**. Use **Desconectar dispositivo** para revogar uma sessão ou **Parar servidor** para encerrar o acesso.
3. Para um teste em uma rede privada de confiança, você pode permitir **HTTP local sem criptografia** e confirmar o aviso. O servidor começa desligado, e o HTTP não é habilitado automaticamente. Em uma VPN privada como Tailscale, selecione o endereço atribuído à interface e mantenha o pareamento ativo.

O navegador acessa as conversas visíveis do mesmo banco do desktop. Edições criam ramificações. A geração é compartilhada e o texto chega após a validação do Guardian. É possível anexar até quatro imagens PNG, JPEG ou WebP ou arquivos UTF-8 TXT e Markdown. Imagens e avatares do histórico são servidos quando estão no diretório de anexos do OP. Personas criadas pelo celular entram na biblioteca e nos backups do computador. Sessões expiram em até oito horas e são revogadas ao parar o servidor.

O Xadrez contra o Ollama funciona no navegador. Estação em Dupla, Museu das Coisas Perdidas e OpenPersona Society permanecem no desktop, assim como a administração dos modelos. Em contextos seguros, navegadores compatíveis podem oferecer a instalação como PWA. O aplicativo web precisa alcançar o computador para abrir conversas e gerar respostas.

Se o Mobile abrir no PC e falhar no celular, confira se ambos estão na mesma rede privada e se o navegador abriu o endereço com o protocolo e a porta mostrados no painel. Se a porta padrão falhar, pare o servidor, teste outra porta livre, como `8080`, e use o novo QR.

## Backup

**Exportar backup completo** inclui conversas, anexos, biblioteca de personas e preferências de voz e aparência, com a imagem de fundo. **Importar backup** adiciona as conversas e personas e aplica as preferências do arquivo. Backups antigos continuam importando conversas e anexos.

## Jogos

Escolha a **Dificuldade** e clique em **Nova partida** para aplicar o nível. No Xadrez, o Fácil oferece à IA até três lances legais sorteados. O Normal oferece todos, e o Difícil considera a próxima resposta do jogador antes de escolher os candidatos.

Abra **Jogos → Xadrez** para jogar contra um modelo local do Ollama. Escolha o modelo e, para jogar de pretas, mude **Jogar de** e clique em **Nova partida**. Clique na peça e depois na casa destacada para mover.

O tabuleiro valida os lances, incluindo roque, promoção e en passant. O modelo recebe a posição e os lances legais. Se ele não responder com um lance válido, use **Tentar lance novamente**. A partida fica disponível enquanto o app estiver aberto.

Em **Jogos → Estação em Dupla**, combine o símbolo do seu mapa com a cor informada pelo copiloto de IA para abrir três passagens e encontrar a saída. Cada setor tem 4 portas no Fácil, 9 no Normal ou 16 no Difícil, com 2, 3 ou 4 símbolos e cores, respectivamente. A chance de o copiloto indicar a cor errada em cada setor é de 0% no Fácil, 25% no Normal e 50% no Difícil. A mentira é revelada ao abrir a porta certa.

Em **Jogos → Museu das Coisas Perdidas**, escolha um dos três casos e interrogue a testemunha interpretada pelo modelo local. Você tem até sete perguntas no Fácil, cinco no Normal e três no Difícil. Use as pistas para identificar o objeto e a sala em um único palpite.

No Xadrez, use **Convidar persona** para escolher uma persona salva ou um chat. Ao final, a persona pode analisar a partida completa. Em **Jogo da Velha**, dispute três em linha contra um modelo local. Em **Ilha das Engrenagens**, monte uma máquina em turnos com a IA, combinando os símbolos das peças.

### OpenPersona Society

Na aba **Jogos**, abra **OpenPersona Society** e escolha **Nova sociedade**. Defina a semente, a população inicial de 5, 10, 15 ou 20 habitantes, o orçamento e se quer incluir personas salvas. Clique no mapa ou na lista para inspecionar moradores e edifícios.

- **Observador** acompanha a cidade autônoma. **Prefeito** constrói em terrenos livres junto às ruas, ajusta impostos e propõe investimentos. **Modo livre** também permite ajustar recursos, adicionar moradores e disparar eventos.
- O Python resolve movimentação, necessidades, produção, comércio, eleições e eventos. Um único modelo local escolhe ações em JSON. Os modos **Econômico**, **Equilibrado** e **Avançado** controlam a frequência mínima de chamadas. A pausa cancela pedidos pendentes e o jogo segue por regras locais se o Ollama falhar.
- Nas conversas, o modelo escolhe temas da cidade fictícia e o jogo formula falas curtas a partir de fatos da partida. A simulação mantém até 40 moradores, 160 acontecimentos e 180 dias de estatísticas.
- **Salvar** e **Carregar** usam um SQLite local de sociedades. **Gerenciar partidas** permite configurar o autossalvamento, renomear e excluir partidas, além de exportar ou importar a sociedade como JSON.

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

### OpenPersona Guardian

Em **Ferramentas → OpenPersona Guardian**, consulte as proteções, os contadores locais de respostas corrigidas e bloqueadas e as categorias monitoradas. Você pode limpar os contadores ou usar **Reiniciar comportamento** para começar um novo contexto da persona.

O Guardian inclui regras nas solicitações e avalia os textos no próprio computador antes de exibir, ler em voz alta ou salvar. Se detectar um problema, pede uma nova resposta uma vez. Se a tentativa falhar, mostra um aviso do aplicativo. A proteção também atua nos diálogos dos jogos e nas decisões estruturadas do Society. Os contadores guardam totais, sem registrar os textos retidos.

Se a mensagem contém apenas uma provocação dirigida à persona, o chat pode responder localmente para reduzir a tensão, sem consultar o modelo. A validação usa padrões de linguagem e contexto. Pode deixar passar ofensas indiretas, gírias, misturas de idiomas ou formulações novas, e pode interpretar mal sátiras, ficção ou citações. A resposta aparece depois da validação, o que aumenta o tempo até o primeiro texto visível. Históricos antigos são preservados.
