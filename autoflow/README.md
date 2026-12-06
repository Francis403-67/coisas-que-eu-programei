# AutoFlow

AutoFlow é um aplicativo de automação visual gratuito para Linux, com licença MIT. Monte fluxos conectando gatilhos, ações e regras. O aplicativo armazena seus fluxos, configurações e histórico em SQLite na sua máquina. A integração com o Ollama é opcional.

## Instalação

Os alvos de distribuição são **Ubuntu 22.04 ou posterior e Debian 12 ou posterior**. O empacotamento requer WebKitGTK 4.1 e GTK 3. Para usar a bandeja, a sessão gráfica precisa exibir ícones AppIndicator. Para distribuir em versões mais antigas, gere os pacotes na base Ubuntu 22.04 ou Debian 12. Pacotes produzidos em uma distribuição mais recente podem exigir sua versão de glibc.

### Pacote `.deb`

Instale o arquivo gerado para a arquitetura do seu sistema. Este comando usa o gerenciador de pacotes do sistema e instala as dependências de execução.

```bash
sudo apt install ./AutoFlow_0.1.0_amd64.deb
```

Abra **AutoFlow** pelo menu de aplicativos. O AutoFlow é executado com as permissões da sua conta.

### AppImage

```bash
chmod +x ./AutoFlow_0.1.0_amd64.AppImage
./AutoFlow_0.1.0_amd64.AppImage
```

Se o sistema não disponibilizar FUSE 2, execute com `./AutoFlow_0.1.0_amd64.AppImage --appimage-extract-and-run`.

## Desenvolvimento

Instale Node.js 22 e npm, e use uma versão estável recente do Rust via `rustup`. A instalação abaixo é necessária para quem vai compilar o desktop.

```bash
sudo apt update
sudo apt install build-essential pkg-config libwebkit2gtk-4.1-dev libxdo-dev \
  libayatana-appindicator3-dev librsvg2-dev patchelf
npm ci
npm run tauri dev
```

Para verificar e gerar os instaladores a partir da pasta do projeto:

```bash
cargo fmt --all -- --check
cargo test -p autoflow-core --locked
npm run build
APPIMAGE_EXTRACT_AND_RUN=1 npm run tauri build -- --bundles deb,appimage
```

Os instaladores ficam em `target/release/bundle/deb/` e `target/release/bundle/appimage/`. Com a opção `--debug`, ficam em `target/debug/bundle/`. O fluxo GitHub Actions compila e publica ambos como artefatos do job `linux`, usando Ubuntu 22.04 como base de compilação. Os testes do motor Rust podem rodar sem GTK ou WebKitGTK.

### Teste do desktop

Com `python3`, `webkit2gtk-driver` e uma sessão gráfica ou `xvfb`/`xauth` instalados, rode o teste com o binário já compilado. Ele usa dados temporários e verifica o editor, execução, simulação, histórico e transferência em JSON. Use `--ollama-model NOME` para também verificar uma proposta via Ollama local.

```bash
xvfb-run -a python3 scripts/smoke_desktop.py target/release/autoflow
```

## Primeiro fluxo

1. Em **Configurações**, clique em **Adicionar pasta**, selecione as pastas de origem e destino e salve.
2. Na **Visão geral**, clique em **Nova automação** ou escolha um dos **Modelos**. O editor salva as alterações automaticamente.
3. Arraste um bloco de ação para a área do fluxo ou clique no bloco na paleta. Arraste da saída do gatilho até a entrada à esquerda da ação. Selecione o bloco para configurar seus campos.
4. Clique em **Simular** para revisar o caminho percorrido e os erros encontrados em **Histórico**. Depois clique em **Executar** para rodar uma vez. Clique em **Ativar** para habilitar gatilhos automáticos. Um fluxo editado volta ao estado desativado até ser reativado.
5. Use **Pausar** para desativar os gatilhos de um fluxo ativo e solicitar a interrupção de sua execução atual. Use o botão de interrupção na lista **Automações** para interromper uma execução sem alterar a ativação do fluxo. Passos já concluídos mantêm seus efeitos.

Os botões na lista **Automações** também permitem editar, duplicar, excluir, importar e exportar. O JSON usa `format: autoflow` e `version: 1`. Uma importação ou cópia recebe um identificador novo e fica desativada até ser revisada. Excluir o fluxo preserva seu histórico.

### Gatilhos e ações

| Bloco | Comportamento |
| --- | --- |
| Horário específico | Executa na janela do minuto indicado, uma vez por data local, enquanto o AutoFlow estiver aberto. |
| Intervalo | Conta a partir da ativação ou da inicialização. Se o fluxo já estiver rodando, o próximo disparo aguarda. |
| Inicialização | Executa quando o processo inicia. Reabrir a janela pela bandeja mantém o mesmo processo. |
| Alteração de arquivo | Verifica a criação ou alteração de um arquivo ou dos arquivos diretamente dentro de uma pasta. O estado inicial é a referência. A checagem ocorre aproximadamente a cada segundo. Os próximos blocos podem usar `{{arquivo}}` e `{{evento}}` (`created` ou `modified`). |
| Execução manual | Inicia pelo botão **Executar**. Se houver vários gatilhos, escolha por onde começar no editor. |
| Copiar, mover, renomear | Para arquivos comuns. Informe o destino completo. Mover requer o mesmo sistema de arquivos. Renomear mantém a pasta de origem. |
| Criar pasta | Cria a pasta e os níveis intermediários dentro de uma pasta autorizada. |
| Organizar por extensão | Organiza arquivos diretamente na pasta em categorias como `pdf`, `png` ou `sem-extensao`. Mantém arquivos ocultos e subpastas no lugar. |
| Fazer backup | Copia um arquivo ou uma árvore de pastas para um destino novo. Para backups recorrentes, use um destino diferente a cada execução. |
| Abrir aplicativo | Abre Arquivos, Editor de texto ou Calculadora quando houver um executável conhecido instalado. |
| Exibir notificação | Envia uma notificação pelo serviço de notificações da sessão Linux. |
| Requisição HTTP | Suporta `GET`, `HEAD`, `POST`, `PUT` e `PATCH` para serviços em loopback. As três operações de escrita recebem um corpo JSON, e a resposta em UTF-8 pode ser atribuída a uma variável. |
| Aguardar | Aceita de 1 a 3.600 segundos. A espera pode ser interrompida. |
| Consultar Ollama | Executa um prompt no modelo local configurado e guarda a resposta em uma variável. |

### Lógica

- **Definir variável** guarda texto. Use `{{nome}}` nos campos que recebem texto, caminhos e valores. `arquivo`, `evento`, `erro` e `iteracao` são nomes reservados.
- **Comparar valores** guarda `true` ou `false`. Igualdade, diferença e `contém` comparam texto. As operações de ordem comparam números.
- **Condição SE / SENÃO** percorre a saída **Sim** ou **Senão**.
- **Repetir** percorre o caminho a partir da saída **Corpo** de 1 a 100 vezes, depois percorre a saída **Próximo**. O corpo termina quando seu caminho acaba. `{{iteracao}}` começa em 1. Conexões circulares são rejeitadas. Cada execução está sujeita a um orçamento de 2.000 passos.
- A saída **Erro** permite tratar uma falha e continuar. Conecte-a ao bloco **Tratar erro** ou a outra ação. `{{erro}}` contém a mensagem registrada. Sem uma conexão de erro, a execução termina com falha.

### Blocos de texto, dados e histórico

- **Formatar texto** remove espaços nas pontas ou converte letras entre maiúsculas e minúsculas.
- **Calcular** aceita ponto ou vírgula decimal e guarda o resultado em uma variável.
- **Obter data e hora** oferece um formato para nomes de arquivos. Use a variável no caminho de destino de um backup.
- **Extrair valor de JSON** aceita um caminho como `/itens/0/nome`. Deixe o caminho vazio para guardar o JSON inteiro.
- **Registrar mensagem** acrescenta um passo ao histórico. Use `{{nome}}` para incluir uma variável.

### Ollama

Com o Ollama rodando na máquina e um modelo local instalado, abra **Configurações** e clique em **Testar conexão**. Selecione ou digite um modelo da lista e salve. Em **Assistente de IA**, experimente “Organize minha pasta Downloads todos os dias às 18 horas”. O editor abre a proposta para revisão. **Aprovar e salvar** cria o fluxo desativado. Simule a proposta, confira os caminhos autorizados e ative ou execute quando estiver pronto. Somente modelos já instalados podem ser usados, e o motor aceita apenas os tipos de blocos conhecidos.

### Execução em segundo plano e privacidade

- **Executar em segundo plano** mantém o processo na bandeja ao fechar a janela. Para encerrar o motor use **Sair do AutoFlow** no menu da bandeja. A inicialização opcional instala uma entrada de sessão em `$XDG_CONFIG_HOME/autostart`, normalmente `~/.config/autostart`.
- Mover, renomear, organizar e enviar requisições HTTP de escrita exigem confirmação manual ou aprovação recorrente ao ativar. Alterações no fluxo ou nas pastas autorizadas revogam a aprovação. Importação, duplicação e propostas chegam desativadas. Os destinos existentes são protegidos contra sobrescrita.
- O AutoFlow restringe caminhos de blocos às pastas autorizadas e recusa travessia com `..`. Cópias e backups usam arquivos temporários na pasta de destino. O organizador move cada arquivo separadamente, então uma falha ou interrupção pode deixar parte dos arquivos já organizados.
- A simulação percorre o grafo e registra os passos previstos sem gravar arquivos, abrir aplicativos, aguardar ou consultar serviços. As verificações de arquivo combinam o estado do disco com as alterações previstas nos blocos anteriores. As respostas de HTTP e Ollama são marcadores de simulação. Permissões, mudanças no disco e respostas de serviços podem alterar o resultado real.
- HTTP e Ollama aceitam apenas conexões loopback e não seguem redirecionamentos. O aplicativo não tem telemetria. O SQLite fica no diretório de dados do usuário, normalmente `~/.local/share/org.autoflow.desktop/autoflow.sqlite3`. Exporte em JSON quando quiser transportar um fluxo. Os registros locais podem incluir caminhos e mensagens de blocos.

## Arquitetura

| Área | Responsabilidade |
| --- | --- |
| `src/` | Interface React e TypeScript, editor React Flow, telas de histórico, modelos, preferências e revisão de propostas. |
| `src-tauri/` | Janela Tauri, diálogos nativos, bandeja, autostart, importação e exportação JSON e comandos do desktop. |
| `core/src/model.rs` | Tipos, validação dos blocos, conexões e limites do grafo. |
| `core/src/engine.rs` e `scheduler.rs` | Execução dos blocos, roteamento, agendamento, cancelamento e histórico das execuções. |
| `core/src/files.rs` e `network.rs` | Operações de arquivo e acesso restrito aos serviços HTTP e Ollama locais. |
| `core/src/store.rs` | Persistência SQLite com transações para execuções, passos, configurações e horários. |

## Referências de desenvolvimento

- [Pré-requisitos do Tauri](https://v2.tauri.app/start/prerequisites/)
- [Distribuição do Tauri em AppImage](https://v2.tauri.app/distribute/appimage/)
- [Testes de desktop com WebKitWebDriver](https://tauri.app/develop/tests/webdriver/manual-setup/)

## Licença

[MIT](LICENSE)
