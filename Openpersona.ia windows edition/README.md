# Openpersona.ia Windows Edition

Launcher experimental para **Windows 10 22H2 e Windows 11 de 64 bits**.

1. Instale [Python 3.12 de 64 bits](https://www.python.org/downloads/release/python-31210/) com o lançador `py` e instale [Ollama para Windows](https://ollama.com/download/windows).
2. No GitHub, abra [Openpersona.ia Windows.cmd](Openpersona.ia%20Windows.cmd), clique em **Download raw file** e execute o arquivo baixado.
3. Na primeira abertura, o launcher baixa o OPENpersona.ia e instala suas dependências. No app, abra **Gerenciar modelos** para baixar um modelo local.

Use o mesmo launcher para abrir a instalação nas próximas vezes. Os arquivos do programa ficam em `%LOCALAPPDATA%\OPENpersona.ia\program\openpersona-ia`. O launcher baixa a versão da branch `main` na primeira instalação. Para preparar um executável com PyInstaller, siga o [README do projeto](../openpersona-ia/README.md).

O chat usa o Ollama local. A validação do launcher em Windows nativo ainda está pendente.
