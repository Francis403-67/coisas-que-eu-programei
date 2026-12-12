# Openpersona.ia Windows Edition

Launcher experimental para **Windows 10 22H2 e Windows 11 de 64 bits**.

1. No GitHub, abra [Openpersona.ia Windows.cmd](Openpersona.ia%20Windows.cmd), clique em **Download raw file** e execute o arquivo baixado.
2. Tenha o **WinGet** disponível pelo [Instalador de Aplicativos da Microsoft](https://learn.microsoft.com/windows/package-manager/winget/). O launcher usa o WinGet para instalar Python 3.12 x64 e Ollama quando estiverem faltando. Se o Windows pedir permissão para instalar, revise a solicitação.
3. Aguarde o download do modelo `qwen3.5:2b` (cerca de 3 GB), a instalação das dependências e a abertura do OPENpersona.ia. O launcher reutiliza um modelo já baixado.

Se o WinGet estiver indisponível, instale [Python 3.12 x64](https://www.python.org/downloads/release/python-31210/) com o lançador `py` e [Ollama para Windows](https://ollama.com/download/windows) manualmente. Depois, execute o mesmo arquivo.

Use o mesmo launcher para abrir a instalação nas próximas vezes. Os arquivos do programa ficam em `%LOCALAPPDATA%\OPENpersona.ia\program\openpersona-ia`. O launcher baixa a versão da branch `main` na primeira instalação. Para preparar um executável com PyInstaller, siga o [README do projeto](../openpersona-ia/README.md).

O chat usa o Ollama local. A validação do launcher em Windows nativo ainda está pendente.

Na primeira abertura, o instalador pede confirmação em uma janela e mostra o progresso dos downloads no console. Ao concluir, pergunta se você quer abrir o OP.

A instalação também cria o atalho **OPENpersona.ia** com a logo na Área de Trabalho. Use o launcher se precisar iniciar o serviço local do Ollama.

Na aba **Jogos** estão o **Jogo da Velha** e o xadrez com persona convidada. O menu **Conversa** permite ocultar e restaurar chats. Em **Ferramentas**, os menus **Desempenho** e **Pesquisa e escrita** reúnem liberação de memória, histórico de desempenho, rascunho e revisão, modo aula, caderno de pesquisa, comparação de prompts e leitura de PDFs com texto selecionável. O histórico mostra o pico de VRAM quando o driver expõe o contador de memória dedicada.

No OP, use **Ferramentas → Atualizações** para verificar releases oficiais publicadas no GitHub. Para renovar uma instalação feita pelo launcher, feche o OP, renomeie apenas a subpasta `program\openpersona-ia` como cópia de segurança e rode o launcher atualizado. As conversas ficam fora dessa subpasta, em `%LOCALAPPDATA%\OPENpersona.ia`.
