from PySide6.QtCore import QLibraryInfo, QLocale, QSettings, QTranslator

LANGUAGES = {"pt": "Português", "en": "English", "ja": "日本語"}
_language = "pt"


def saved_language() -> str:
    value = QSettings("OPENpersona", "OPENpersona.ia").value("interface_language", "pt")
    return value if value in LANGUAGES else "pt"


def save_language(language: str):
    if language not in LANGUAGES:
        raise ValueError("Unknown interface language")
    settings = QSettings("OPENpersona", "OPENpersona.ia")
    settings.setValue("interface_language", language)
    settings.sync()


def configure_language(app, language: str):
    global _language
    _language = language if language in LANGUAGES else "pt"
    locale = QLocale({"pt": "pt_BR", "en": "en_US", "ja": "ja_JP"}[_language])
    QLocale.setDefault(locale)
    translator = QTranslator(app)
    if translator.load(locale, "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)


def tr(source: str) -> str:
    if _language == "pt":
        return source
    translations = _MESSAGES.get(source)
    return translations[0 if _language == "en" else 1] if translations else source


# Portuguese source, English, Japanese. Placeholders are filled after translation.
_MESSAGES = {
    source: (english, japanese)
    for source, english, japanese in (
        line.split("|") for line in """
Museu das Coisas Perdidas|Museum of Lost Things|失くし物の博物館
A melodia esquecida|The forgotten melody|忘れられた旋律
A viagem impossível|The impossible journey|ありえない旅
O brilho misterioso|The mysterious glow|謎の輝き
Caixa de música|Music box|オルゴール
Sala dos Relógios|Clock Room|時計の間
Cristal azul|Blue crystal|青い結晶
Galeria de Minerais|Mineral Gallery|鉱物展示室
Bússola antiga|Antique compass|古い方位磁針
Sala dos Mapas|Map Room|地図の間
Uma chave dava corda à peça de madeira. Ao abrir a tampa, ouvi uma canção. Na sala, dezenas de pêndulos marcavam as horas.|A key wound up the wooden object. When I opened the lid, I heard a tune. Dozens of pendulums marked the hours around me.|木製の品は鍵でぜんまいを巻く仕組みでした。ふたを開けると曲が流れ、部屋では何十もの振り子が時を刻んでいました。
A luz atravessava as facetas da peça e tingia a parede da cor do céu. Ao redor havia rochas e geodos etiquetados.|Light passed through the facets and painted the wall the color of the sky. Labeled rocks and geodes surrounded me.|光がいくつもの面を通り抜け、壁を空の色に染めました。周りには説明札の付いた岩石や晶洞がありました。
A peça de latão gasto tinha uma agulha que apontava para o norte. Nas paredes vi continentes e rotas marítimas desenhadas.|The worn brass object had a needle pointing north. I saw continents and sea routes drawn on the walls.|使い込まれた真鍮の品には北を指す針がありました。壁には大陸と航路が描かれていました。
Descubra a peça desaparecida e a sala onde foi parar. Você tem um único palpite.|Find the missing object and the room it ended up in. You have one guess.|消えた品とその行き先を推理しましょう。解答は1回です。
O que você viu ou ouviu?|What did you see or hear?|何を見たり聞いたりしましたか？
Perguntar|Ask|質問する
Objeto|Object|品物
Sala|Room|部屋
Dar palpite|Submit guess|解答する
Testemunha · Eu estava no museu quando a peça sumiu. O que quer saber?|Witness · I was at the museum when the object disappeared. What would you like to know?|目撃者 · 品物が消えたとき、私は博物館にいました。何が知りたいですか？
Escolha uma opção|Select an option|選択してください
Perguntas restantes · {n}|Questions left · {n}|残りの質問 · {n}
Não me lembro disso. Pode perguntar sobre a peça ou a sala?|I don’t remember that. Could you ask about the object or the room?|覚えていません。品物か部屋について質問してもらえますか？
A testemunha está respondendo…|The witness is answering…|目撃者が答えています…
Testemunha|Witness|目撃者
Agora escolha o objeto e a sala.|Now choose the object and the room.|品物と部屋を選んでください。
Sem resposta. Confira o Ollama e tente novamente. Você manteve a pergunta.|No reply. Check Ollama and try again. You still have the same number of questions.|応答がありません。Ollamaを確認して再試行してください。質問回数は減っていません。
Caso resolvido!|Case solved!|事件解決！
O palpite estava incorreto.|Incorrect guess.|残念、不正解です。
Dificuldade|Difficulty|難易度
Fácil|Easy|かんたん
Normal|Normal|ふつう
Difícil|Hard|むずかしい
A dificuldade vale a partir da próxima partida.|Difficulty applies when you start a new game.|難易度は次のゲームから適用されます。
Fácil oferece até três lances sorteados à IA. Difícil considera a resposta do adversário.|Easy gives the AI up to three randomly selected moves. Hard considers the opponent's reply.|かんたんでは候補をランダムに最大3手選びます。むずかしいでは相手の応手も考慮します。
Portas por setor · Fácil 4, Normal 9, Difícil 16.|Doors per sector · Easy 4, Normal 9, Hard 16.|区画ごとの扉の数 · かんたん4、ふつう9、むずかしい16。
Limite de perguntas · Fácil 7, Normal 5, Difícil 3.|Question limit · Easy 7, Normal 5, Hard 3.|質問回数 · かんたん7回、ふつう5回、むずかしい3回。
Editor avançado de persona|Advanced persona editor|ペルソナ詳細編集
Personalidade|Personality|性格
Comportamento|Behavior|振る舞い
Estilo de resposta|Response style|回答スタイル
Animar avatar|Animate avatar|アバターを動かす
Avatares (*.png *.jpg *.jpeg *.bmp *.webp *.gif)|Avatars (*.png *.jpg *.jpeg *.bmp *.webp *.gif)|アバター (*.png *.jpg *.jpeg *.bmp *.webp *.gif)
Organizar atalhos|Organize shortcuts|ショートカットを整理
Importar tema|Import theme|テーマを読み込む
Exportar tema|Export theme|テーマを書き出す
Não foi possível ler o arquivo de tema.|Could not read the theme file.|テーマファイルを読み込めませんでした。
Não foi possível salvar o arquivo de tema.|Could not save the theme file.|テーマファイルを保存できませんでした。
Monitor de GPU|GPU monitor|GPUモニター
Últimos 60 segundos|Last 60 seconds|直近60秒
Contexto do Ollama indisponível.|Ollama context unavailable.|Ollamaのコンテキストを取得できません。
{model} · Contexto carregado: {capacity} tokens|{model} · Loaded context: {capacity} tokens|{model} · 読み込み済みコンテキスト: {capacity} トークン
Nenhum contexto informado pelo Ollama.|Ollama reported no context.|Ollamaからコンテキスト情報がありません。
{model} · Última geração: {prompt} tokens de entrada + {generated} gerados|{model} · Last generation: {prompt} input tokens + {generated} generated|{model} · 前回の生成: 入力 {prompt} トークン + 生成 {generated} トークン
Atividade da GPU|GPU activity|GPU使用率
Uso total da placa, incluindo outros aplicativos.|Total GPU usage, including other applications.|ほかのアプリを含むGPU全体の使用状況です。
O driver não disponibilizou métricas da GPU.|The driver did not expose GPU metrics.|ドライバーがGPUの測定値を公開していません。
Projetos|Projects|プロジェクト
Novo projeto|New project|新しいプロジェクト
Conversas|Chats|会話
Personas|Personas|ペルソナ
Prompts|Prompts|プロンプト
Memória da persona|Persona memory|ペルソナの記憶
Salve uma persona na biblioteca primeiro.|Save a persona in the library first.|先にペルソナをライブラリに保存してください。
Escreva o que lembrar em conversas iniciadas com esta persona. Apague o texto para limpar.|Write what to remember in chats started with this persona. Clear the text to erase it.|このペルソナで始めた会話で覚えておく内容を入力してください。消去するには空欄にします。
{model} · Primeiro texto em {seconds} s|{model} · First text in {seconds} s|{model} · 最初のテキストまで {seconds} 秒
Gere uma resposta para medir a velocidade.|Generate a reply to measure speed.|回答を生成すると速度が表示されます。
Comparação às cegas|Blind comparison|ブラインド比較
Escolher resposta {letter}|Choose answer {letter}|回答 {letter} を選ぶ
Escolhida: {letter}|Chosen: {letter}|選択した回答: {letter}
Cor da porta do setor anterior|Door color from the previous sector|前の区画の扉の色
Confirme a cor da porta do setor anterior antes de escolher.|Confirm the previous sector’s door color before choosing.|選ぶ前に前の区画の扉の色を確認してください。
Porta aberta no setor {sector} · {color}|Door opened in {sector} · {color}|「{sector}」で開けた扉 · {color}
Modo desafio|Challenge mode|チャレンジモード
Comece uma nova partida para aplicar o modo desafio.|Start a new game to apply challenge mode.|新しいゲームを開始するとチャレンジモードが適用されます。
Pista que indica a sala|Clue that points to the room|部屋を示す手がかり
Marque os itens do projeto. Dê dois cliques para abrir.|Check items to add them to the project. Double-click to open.|チェックするとプロジェクトに追加されます。ダブルクリックで開きます。
Perfil do modelo|Model profile|モデルプロファイル
Usar Modo leve global|Use global Light mode|全体の軽量モードを使う
Respostas rápidas|Quick replies|短い回答
Conversas longas|Long conversations|長い会話
Resumir conversa|Summarize conversation|会話を要約する
Gerar resumo|Generate summary|要約を生成
Inserir resumo no rascunho|Insert summary into draft|下書きに要約を入れる
Anexar texto|Attach text|テキストを添付
Escolha um arquivo UTF-8 de até 64 KiB.|Choose a UTF-8 file up to 64 KiB.|64 KiB以下のUTF-8ファイルを選んでください。
Editar e reenviar|Edit and resend|編集して再送
Buscar mensagens e prompts do projeto|Search project messages and prompts|プロジェクト内のメッセージとプロンプトを検索
Pico de VRAM durante a geração: {amount} GiB|Peak VRAM during generation: {amount} GiB|生成中の最大VRAM使用量: {amount} GiB
Caderno de pistas|Clue notebook|手がかりノート
Guardar última pista|Save latest clue|最後の手がかりを保存
Pista guardada.|Clue saved.|手がかりを保存しました。
Nenhuma pista guardada.|No saved clues.|保存された手がかりはありません。
Atualizações|Updates|アップデート
Versão instalada · {version}|Installed version · {version}|インストール済みバージョン · {version}
Verifique se há uma versão oficial no GitHub.|Check GitHub for an official release.|GitHubに正式リリースがあるか確認します。
Verificar agora|Check now|今すぐ確認
Abrir versão no GitHub|Open release on GitHub|GitHubでリリースを開く
Ver mudanças na main|View changes on main|mainブランチの変更を見る
Consultando o GitHub…|Checking GitHub…|GitHubを確認しています…
Não foi possível consultar o GitHub. Tente novamente.|Could not check GitHub. Try again.|GitHubに接続できませんでした。もう一度お試しください。
Ainda não há versões oficiais publicadas para o OPENpersona.ia.|No official OPENpersona.ia releases have been published yet.|OPENpersona.iaの正式リリースはまだ公開されていません。
Versão publicada · {version}|Published version · {version}|公開済みバージョン · {version}
Nova versão disponível · {version}|New version available · {version}|新しいバージョンがあります · {version}
Você já tem a versão mais recente. Versão publicada · {version}|You already have the latest version. Published version · {version}|最新版を使用しています。公開済みバージョン · {version}
Idioma da interface|Interface language|表示言語
O novo idioma será aplicado ao reabrir o aplicativo.|The new language will apply when you reopen the app.|アプリを再起動すると新しい言語が適用されます。
Buscar conversas...|Search chats…|チャットを検索…
☆ Favoritar conversa|☆ Favorite chat|☆ お気に入りに追加
★ Remover dos favoritos|★ Remove from favorites|★ お気に入りから削除
+ Novo chat|+ New chat|＋ 新しいチャット
Novo chat|New chat|新しいチャット
Conversa|Chat|チャット
Reiniciar comportamento|Reset persona behavior|ペルソナの振る舞いをリセット
Reiniciar contexto|Reset context|コンテキストをリセット
A próxima geração começará com as instruções da persona e contexto novo. As mensagens antigas continuarão no histórico.|The next reply will use the persona's instructions in a fresh context. Earlier messages will remain in the history.|次の回答はペルソナの指示と新しいコンテキストで始まります。以前のメッセージは履歴に残ります。
Apagar a memória persistente de todos os chats vinculados à persona|Clear persistent memory for all chats linked to this persona|このペルソナに紐づく全チャットの永続メモリを消去する
Contexto da persona reiniciado.|Persona context reset.|ペルソナのコンテキストをリセットしました。
Interrompendo a geração para reiniciar o contexto…|Stopping generation to reset the context…|コンテキストをリセットするため生成を停止しています…
Não foi possível reiniciar o contexto.|Could not reset the context.|コンテキストをリセットできませんでした。
Ações ▾|Actions ▾|操作 ▾
Excluir mensagem|Delete message|メッセージを削除
Mensagens a excluir|Messages to delete|削除するメッセージ
Excluir somente esta mensagem|Delete this message only|このメッセージのみ削除
Excluir esta mensagem e todas as posteriores|Delete this message and all later messages|このメッセージと以降のメッセージを削除
Limpar todas as mensagens da conversa|Clear all messages in this chat|このチャットの全メッセージを消去
Escolha as mensagens para excluir. A persona será preservada. Backups já exportados conservam os dados anteriores.|Choose which messages to delete. The persona is kept. Previously exported backups retain the earlier data.|削除するメッセージを選んでください。ペルソナは保持されます。エクスポート済みのバックアップには以前のデータが残ります。
Aguarde ou pare a geração antes de excluir mensagens.|Wait for generation to finish or stop it before deleting messages.|メッセージを削除するには、生成の終了を待つか停止してください。
Não foi possível excluir as mensagens.|Could not delete the messages.|メッセージを削除できませんでした。
Mensagens excluídas da conversa.|Messages deleted from the chat.|チャットからメッセージを削除しました。
A conversa mudou durante a geração. A resposta foi descartada.|The chat changed during generation. The reply was discarded.|生成中にチャットが変更されたため、回答を破棄しました。
Renomear chat|Rename chat|チャット名を変更
Renomear conversa|Rename chat|チャット名を変更
Nome da conversa:|Chat name:|チャット名：
Criar atalho na Área de Trabalho|Create desktop shortcut|デスクトップにショートカットを作成
Exportar conversa|Export chat|チャットをエクスポート
Ocultar conversa|Hide chat|チャットを非表示にする
Conversas ocultas|Hidden chats|非表示のチャット
Restaurar conversa|Restore chat|チャットを再表示する
Nenhuma conversa oculta.|No hidden chats.|非表示のチャットはありません。
Pare a geração antes de ocultar esta conversa.|Stop generation before hiding this chat.|このチャットを非表示にする前に、生成を停止してください。
Envie ou remova os anexos antes de ocultar esta conversa.|Send or remove attachments before hiding this chat.|このチャットを非表示にする前に、添付ファイルを送信または削除してください。
Conversa ocultada. Você pode restaurá-la em Conversas ocultas.|Chat hidden. You can restore it from Hidden chats.|チャットを非表示にしました。「非表示のチャット」から再表示できます。
Conversa restaurada.|Chat restored.|チャットを再表示しました。
A conversa deste atalho está em Conversas ocultas.|This shortcut points to a chat in Hidden chats.|このショートカットのチャットは「非表示のチャット」にあります。
Copiar última resposta|Copy last reply|最後の回答をコピー
Ouvir última resposta|Read last reply aloud|最後の回答を読み上げ
Regenerar resposta|Regenerate reply|回答を再生成
Excluir chat|Delete chat|チャットを削除
Parar áudio|Stop audio|読み上げを停止
Continuar resposta|Continue reply|回答を続ける
Modelo|Model|モデル
Gerenciar modelos|Manage models|モデルを管理
Persona|Persona|ペルソナ
Ferramentas|Tools|ツール
Jogos|Games|ゲーム
Salvar persona|Save persona|ペルソナを保存
Aparência|Appearance|外観
Configurar voz|Voice settings|音声設定
Exportar backup completo|Export full backup|完全バックアップをエクスポート
Importar backup|Import backup|バックアップをインポート
Xadrez|Chess|チェス
Estação em Dupla|Station Co-op|協力ステーション
Modo simples|Simple mode|シンプルモード
Sair do modo simples|Exit simple mode|シンプルモードを終了
Sem ícone|No icon|アイコンなし
Escolher imagem|Choose image|画像を選択
Remover|Remove|削除
Nome|Name|名前
Ícone da IA|AI icon|AIアイコン
Instrucoes|Instructions|指示
Temperatura|Temperature|温度
Resposta direta|Direct reply|直接回答
Recuperar travamentos|Recover stalled replies|応答停止から復旧
Pede ao Ollama para responder sem pensamento estendido.|Ask Ollama to reply without extended reasoning.|Ollamaに長い推論を省いて回答するよう求めます。
Tenta novamente em modo direto se o pensamento se repetir, ultrapassar o limite ou terminar sem resposta.|Retry in direct mode if reasoning repeats, exceeds the limit, or ends without a reply.|推論が繰り返される、上限に達する、または回答がない場合は直接回答モードで再試行します。
Geração|Generation|生成
Voz da persona: padrão|Persona voice: default|ペルソナの音声：既定
Voz da persona|Persona voice|ペルソナの音声
Buscar nesta conversa...|Find in this chat…|このチャット内を検索…
Anterior|Previous|前へ
Próximo|Next|次へ
Pensamento do modelo|Model reasoning|モデルの推論
Pensamento não disponível|Reasoning unavailable|推論は表示できません
Pensamento do modelo (em tempo real)|Model reasoning (live)|モデルの推論（リアルタイム）
Escreva uma mensagem ou arraste uma imagem…|Write a message or drop an image…|メッセージを入力するか画像をドロップ…
Anexar imagens|Attach images|画像を添付
Limpar anexos|Clear attachments|添付をクリア
Nenhuma imagem anexada|No images attached|画像の添付なし
Enviar|Send|送信
Parar geração|Stop generation|生成を停止
Conecte o Ollama|Connect to Ollama|Ollamaに接続
Inicie o Ollama no seu computador. Depois, abra Gerenciar modelos para tentar a conexão novamente.|Start Ollama on your computer, then open Manage models to retry the connection.|パソコンでOllamaを起動し、「モデルを管理」から接続を再試行してください。
Baixe seu primeiro modelo|Download your first model|最初のモデルをダウンロード
Abra Gerenciar modelos e escolha um modelo do Ollama para conversar.|Open Manage models and choose an Ollama model to chat with.|「モデルを管理」を開き、会話に使うOllamaモデルを選んでください。
Comece uma conversa|Start a conversation|会話を始める
O modelo selecionado acima está pronto para o seu primeiro chat.|The selected model is ready for your first chat.|上で選択したモデルでチャットを始められます。
Criar conversa|Create chat|チャットを作成
Chat em branco|Blank chat|空のチャット
Conversa rápida|Quick chat|クイックチャット
Programador|Programmer|プログラマー
Professor|Teacher|先生
Biblioteca de personas…|Persona library…|ペルソナライブラリ…
Biblioteca de personas|Persona library|ペルソナライブラリ
Modelo preferido indisponível|Preferred model unavailable|優先モデルが利用できません
Modelo indisponível|Model unavailable|モデルが利用できません
Nenhum modelo Ollama disponivel.|No Ollama model is available.|利用できるOllamaモデルがありません。
Selecione um modelo instalado para jogar.|Select an installed model to play.|プレイするにはインストール済みのモデルを選んでください。
Resumir|Summarize|要約する
Explicar melhor|Explain more clearly|詳しく説明する
Dar exemplo|Give an example|例を挙げる
Pedir à IA ▾|Ask AI ▾|AIに依頼 ▾
Copiar|Copy|コピー
Ouvir|Listen|読み上げ
Copiar código|Copy code|コードをコピー
Continuar|Continue|続ける
Você|You|あなた
IA|AI|AI
IA (geração interrompida)|AI (generation stopped)|AI（生成を停止しました）
Gerenciador de modelos|Model manager|モデル管理
Nome do modelo no Ollama|Ollama model name|Ollamaのモデル名
Modelo instalado|Installed model|インストール済みモデル
Tamanho|Size|サイズ
Ex.: qwen3.5:2b|e.g. qwen3.5:2b|例：qwen3.5:2b
Baixar|Download|ダウンロード
Atualizar lista|Refresh list|一覧を更新
Indisponível|Unavailable|利用不可
Carregando modelos…|Loading models…|モデルを読み込み中…
Baixando arquivos do modelo…|Downloading model files…|モデルファイルをダウンロード中…
Atualizando lista de modelos…|Refreshing the model list…|モデル一覧を更新中…
Preparando ou verificando o modelo…|Preparing or verifying the model…|モデルを準備または検証中…
Nenhum modelo instalado.|No models installed.|インストール済みモデルがありません。
Salvar persona do chat atual…|Save persona from this chat…|このチャットのペルソナを保存…
Gerenciar|Manage|管理
Renomear…|Rename…|名前を変更…
Duplicar…|Duplicate…|複製…
Alterar modelo preferido…|Change preferred model…|優先モデルを変更…
Atualizar com as configurações do chat atual|Update from this chat's settings|現在のチャット設定で更新
Excluir…|Delete…|削除…
Criar novo chat|Create new chat|新しいチャットを作成
Salve a persona de um chat para reutilizá-la em novas conversas.|Save a chat persona to use it in new conversations.|チャットのペルソナを保存すると、新しい会話で再利用できます。
Nome da persona|Persona name|ペルソナ名
Digite um nome para a persona.|Enter a name for the persona.|ペルソナ名を入力してください。
Salvar na biblioteca|Save to library|ライブラリに保存
Modelo preferido|Preferred model|優先モデル
Selecione ou digite o nome do modelo Ollama:|Select or enter an Ollama model name:|Ollamaモデル名を選択または入力：
Digite ou selecione um modelo.|Enter or select a model.|モデルを入力または選択してください。
Renomear persona|Rename persona|ペルソナ名を変更
Duplicar persona|Duplicate persona|ペルソナを複製
Atualizar persona|Update persona|ペルソナを更新
Excluir persona|Delete persona|ペルソナを削除
Fechar|Close|閉じる
Salvar|Save|保存
Cancelar|Cancel|キャンセル
Personalizar aparência|Customize appearance|外観をカスタマイズ
Cor de destaque|Accent color|アクセントカラー
Nenhuma imagem escolhida|No image selected|画像が選択されていません
Escolher…|Choose…|選択…
Imagem|Image|画像
Restaurar padrões|Restore defaults|既定値に戻す
Imagem inválida|Invalid image|無効な画像
Não foi possível carregar essa imagem.|This image could not be loaded.|この画像を読み込めませんでした。
Idioma|Language|言語
Voz instalada|Installed voice|インストール済みの音声
Velocidade|Speed|速度
Tom|Pitch|高さ
Volume|Volume|音量
Testar voz|Test voice|音声をテスト
Voz|Voice|音声
Nova partida|New game|新しいゲーム
Xadrez contra o modelo|Chess against the model|モデルと対局
Brancas|White|白
Pretas|Black|黒
Jogar de|Play as|手番
Tentar lance novamente|Retry move|指し手を再試行
Lances da partida|Move history|棋譜
Convidar persona|Invite persona|ペルソナを招待
Sem persona convidada|No guest persona|招待するペルソナなし
Escolha um chat ou uma persona da biblioteca antes do primeiro lance. Ela comenta a partida ao final.|Choose a chat or a library persona before the first move to get their take after the game.|初手の前にチャットまたはライブラリのペルソナを選ぶと、対局後に感想を聞けます。
Chat · {name}|Chat · {name}|チャット · {name}
Opinião da persona|Persona's take|ペルソナの感想
Tentar análise novamente|Retry review|振り返りを再試行
{name} está analisando a partida…|{name} is reviewing the game…|{name}が対局を振り返っています…
Não foi possível obter a opinião da persona.|Could not get the persona's take.|ペルソナの感想を取得できませんでした。
Você é {name}, uma persona convidada para assistir a uma partida de xadrez.|You are {name}, a persona invited to watch a chess game.|あなたはチェスの対局に観戦者として招待されたペルソナ、{name}です。
Dê sua opinião em português em três a cinco frases. Comente o lance que encerrou a partida e, se quiser, um lance anterior. Ao citar um lance, copie seu número e suas casas do registro. Termine com uma dica geral, sem propor lances específicos.|Give your opinion in English in three to five sentences. Comment on the final move and optionally an earlier move. When citing a move, copy its number and squares from the record. End with a general tip without suggesting specific moves.|日本語で3〜5文の感想を書いてください。最後の指し手について述べ、必要ならそれ以前の指し手にも触れてください。指し手を挙げるときは棋譜から手数とマスをそのまま写してください。最後に、具体的な指し手を提案せず、一般的な助言を一つ添えてください。
Cor do jogador humano: {color}|Human player's color: {color}|プレイヤーの手番：{color}
Resultado: {outcome}|Result: {outcome}|結果：{outcome}
Último lance: {move}|Last move: {move}|最後の指し手：{move}
Todos os lances, em ordem:|All moves in order:|すべての指し手（時系列順）：
O mapa indica o símbolo certo. Chance de mentira por setor · {chance}%|The map shows the correct symbol. Chance of a lie per sector · {chance}%|地図は正しい記号を示します。区画ごとに相棒がうそをつく確率 · {chance}%
Conversa com o copiloto|Copilot conversation|相棒との会話
Mensagem para o copiloto|Message to copilot|相棒へのメッセージ
Ex.: Meu mapa mostra um círculo. Qual cor você vê?|e.g. My map shows a circle. What color do you see?|例：地図には丸があります。何色が見えますか？
Consultar copiloto|Ask copilot|相棒に聞く
Copiloto|Copilot|相棒
Qual cor aparece no seu sensor?|What color does your sensor show?|センサーには何色が表示されていますか？
Consulte o copiloto antes de escolher uma porta.|Ask your copilot before choosing a door.|扉を選ぶ前に相棒に聞いてください。
Aguardando o copiloto…|Waiting for your copilot…|相棒の返答を待っています…
Meu sensor mostra a cor {color}.|My sensor shows {color}.|センサーが示す色は「{color}」です。
Cor informada pelo copiloto · {color}|Color reported by the copilot · {color}|相棒が伝えた色 · {color}
Essa porta não abre. Confira o símbolo do mapa e tente outra.|That door won’t open. Check the symbol on the map and try another door.|その扉は開きません。地図の記号を確かめて、別の扉を試してください。
Registro da estação|Station log|ステーションの記録
No setor {sector}, o copiloto mentiu. A cor certa era {color}.|In the {sector} sector, the copilot lied. The correct color was {color}.|「{sector}」では相棒がうそをつきました。正しい色は「{color}」でした。
Saída encontrada!|Exit found!|出口を発見！
Vocês abriram as três passagens da estação juntos.|Together, you opened all three passages.|協力して3つの通路を開きました。
Partida concluída. Se quiser jogar de novo, escolha Nova partida.|Game complete. Choose New game to play again.|クリアしました。「新しいゲーム」で再プレイできます。
Observatório|Observatory|観測所
Jardim lunar|Lunar garden|月の庭園
Hangar|Hangar|格納庫
Círculo|Circle|丸
Triângulo|Triangle|三角
Estrela|Star|星
Quadrado|Square|四角
Losango|Diamond|ひし形
Lua crescente|Crescent moon|三日月
Coração|Heart|ハート
Hexágono|Hexagon|六角形
Cruz|Cross|十字
Raio|Lightning bolt|稲妻
Seta|Arrow|矢印
Flor|Flower|花
Azul|Blue|青
Verde|Green|緑
Roxo|Purple|紫
Amarelo|Yellow|黄
Laranja|Orange|オレンジ
Rosa|Pink|ピンク
Branco|White|白
Vermelho|Red|赤
Ciano|Cyan|シアン
Marrom|Brown|茶
Magenta|Magenta|マゼンタ
Cinza|Gray|灰
Você é o copiloto da Estação em Dupla. Seu sensor mostra a cor {color}. Diga essa cor ao jogador e responda à pergunta em até três frases. O jogador tem a pista do símbolo no mapa. Você não conhece o símbolo. Responda em português.|You are the Station Co-op copilot. Your sensor shows {color}. Tell the player that color and answer their question in up to three sentences in English. The player has the symbol clue on their map. You do not know the symbol.|あなたは協力ステーションの相棒です。センサーが示す色は「{color}」です。その色をプレイヤーに伝え、質問には日本語で3文以内で答えてください。記号の手がかりはプレイヤーの地図にあります。あなたは記号を知りません。
Setor {number} de {total} · {name}|Sector {number} of {total} · {name}|区画 {number}/{total} · {name}
Seu mapa: procure o símbolo {shape}.|Your map: look for the {shape} symbol.|地図：{shape}の記号を探してください。
Baixando {model}…|Downloading {model}…|{model}をダウンロード中…
{model} baixado.|{model} downloaded.|{model}のダウンロードが完了しました。
O modelo {model} não aparece na lista de modelos instalados.|{model} is missing from the list of installed models.|{model}はインストール済みモデル一覧にありません。
O modelo {model} não está disponível no Ollama.|{model} is not available in Ollama.|{model}はOllamaで利用できません。
Modelo preferido: {model} · Temperatura {temperature:g}|Preferred model: {model} · Temperature {temperature:g}|優先モデル：{model} · 温度 {temperature:g}
Deseja excluir este chat e suas mensagens?|Delete this chat and its messages?|このチャットとメッセージを削除しますか？
Crie um chat antes de enviar uma mensagem.|Create a chat before sending a message.|メッセージを送る前にチャットを作成してください。
Falha ao gerar resposta.|Could not generate a reply.|回答を生成できませんでした。
Erro|Error|エラー
Aguardando resposta do modelo...|Waiting for the model to reply…|モデルの回答を待っています…
Aguardando pensamento do modelo...|Waiting for model reasoning…|モデルの推論を待っています…
Interrompendo a geração...|Stopping generation…|生成を停止中…
Resposta copiada.|Reply copied.|回答をコピーしました。
Código copiado.|Code copied.|コードをコピーしました。
Última resposta copiada.|Last reply copied.|最後の回答をコピーしました。
Texto não encontrado nesta conversa.|Text not found in this chat.|このチャットに該当するテキストはありません。
Correspondência encontrada.|Match found.|一致するテキストが見つかりました。
Digite o texto que deseja localizar.|Enter text to find.|検索するテキストを入力してください。
Nome inválido|Invalid name|無効な名前
O nome não pode ficar vazio.|The name cannot be empty.|名前を入力してください。
Falha ao exportar|Export failed|エクスポートに失敗しました
Falha ao exportar backup|Backup export failed|バックアップのエクスポートに失敗しました
Falha ao importar backup|Backup import failed|バックアップのインポートに失敗しました
Backup importado|Backup imported|バックアップをインポートしました
Tema|Theme|テーマ
Fonte das conversas|Chat font|チャットのフォント
Padrão do sistema|System default|システムの既定値
Tamanho do texto|Text size|文字サイズ
Espaçamento|Spacing|間隔
Barra lateral|Sidebar|サイドバー
Esquerda|Left|左
Direita|Right|右
Estilo|Style|スタイル
Enquadramento|Fit|表示方法
Esticar|Stretch|引き伸ばす
Encaixar imagem inteira|Fit entire image|画像全体を表示
Preencher sem distorcer|Fill without distortion|縦横比を保って埋める
Opacidade da imagem|Image opacity|画像の不透明度
Imagem de fundo|Background image|背景画像
Seguir o sistema|Follow system|システム設定に従う
Claro|Light|ライト
Escuro|Dark|ダーク
Meia-noite|Midnight|ミッドナイト
Sépia|Sepia|セピア
Floresta|Forest|フォレスト
Compacto|Compact|コンパクト
Confortável|Comfortable|標準
Espaçoso|Spacious|ゆったり
Escolher cor de destaque|Choose accent color|アクセントカラーを選ぶ
Escolher imagem de fundo|Choose background image|背景画像を選ぶ
Imagens (*.png *.jpg *.jpeg *.bmp *.webp)|Images (*.png *.jpg *.jpeg *.bmp *.webp)|画像 (*.png *.jpg *.jpeg *.bmp *.webp)
Promoção|Promotion|昇格
Escolha a nova peça|Choose the new piece|昇格する駒を選択
Casa vazia|Empty square|空きマス
O modelo sugeriu um lance ilegal. Tente novamente.|The model suggested an illegal move. Try again.|モデルが無効な手を提案しました。もう一度お試しください。
Não foi possível acessar o Ollama.|Could not connect to Ollama.|Ollamaに接続できませんでした。
O Ollama retornou uma lista de modelos inválida.|Ollama returned an invalid model list.|Ollamaから無効なモデル一覧が返されました。
A conexão com o Ollama falhou durante o download.|The Ollama connection failed during download.|ダウンロード中にOllamaとの接続が切れました。
O Ollama retornou um progresso inválido.|Ollama returned invalid progress data.|Ollamaから無効な進捗情報が返されました。
O Ollama encerrou o download sem confirmar a conclusão.|Ollama ended the download without confirming completion.|完了が確認されないままOllamaがダウンロードを終了しました。
Falha ao atualizar a lista.|Could not refresh the list.|一覧を更新できませんでした。
O copiloto voltou sem resposta. Tente consultar de novo.|The copilot did not reply. Try asking again.|相棒から応答がありません。もう一度聞いてください。
Não foi possível ler a resposta do copiloto. Tente novamente.|Could not read the copilot's reply. Try again.|相棒の返信を読み取れませんでした。もう一度お試しください。
Voz indisponível|Voice unavailable|音声を利用できません
Vozes indisponíveis|Voices unavailable|利用できる音声がありません
Não há um mecanismo de voz instalado.|No speech engine is installed.|音声エンジンがインストールされていません。
O mecanismo de voz não encontrou idiomas instalados.|The speech engine found no installed languages.|音声エンジンで利用できる言語が見つかりませんでした。
Falha na leitura|Read-aloud failed|読み上げに失敗しました
Resposta vazia|Empty reply|空の回答
O modelo terminou sem retornar texto.|The model finished without returning text.|テキストが返されないままモデルが終了しました。
Nova tentativa|Retry|再試行
Geração interrompida.|Generation stopped.|生成を停止しました。
Chat|Chat|チャット
Sem anexos|No attachments|添付なし
O tabuleiro precisa do Chessnut. Reinstale as dependências com pip install -e .|Chess requires Chessnut. Reinstall dependencies with pip install -e .|チェスにはChessnutが必要です。pip install -e . で依存関係を再インストールしてください。
Atalho|Shortcut|ショートカット
A conversa vinculada a este atalho não existe mais.|The chat linked to this shortcut no longer exists.|このショートカットに対応するチャットはありません。
Criar atalho|Create shortcut|ショートカットを作成
Selecione uma conversa antes de criar o atalho.|Select a chat before creating a shortcut.|先にチャットを選択してください。
Falha ao criar atalho|Could not create shortcut|ショートカットを作成できませんでした
Atalho criado|Shortcut created|ショートカットを作成しました
Não há um mecanismo de voz instalado. Instale e configure o Speech Dispatcher com vozes disponíveis.|No speech engine is installed. Install and configure Speech Dispatcher with voices.|音声エンジンがありません。Speech Dispatcherをインストールし、音声を設定してください。
Não há um mecanismo de voz instalado. Instale e configure o Speech Dispatcher com uma voz em português.|No speech engine is installed. Install and configure Speech Dispatcher with a voice.|音声エンジンがありません。Speech Dispatcherをインストールし、音声を設定してください。
Ler respostas automaticamente|Read replies automatically|回答を自動で読み上げ
Selecione uma conversa antes de escolher uma voz.|Select a chat before choosing a voice.|音声を選ぶ前にチャットを選択してください。
Usar a voz padrão|Use default voice|既定の音声を使用
Voz inválida|Invalid voice|無効な音声
Escolha uma voz instalada ou use a voz padrão.|Choose an installed voice or use the default voice.|インストール済みの音声か既定の音声を選んでください。
Escolher ícone da IA|Choose AI icon|AIアイコンを選択
Falha ao anexar a imagem da área de transferência.|Could not attach the clipboard image.|クリップボードの画像を添付できませんでした。
Não foi possível excluir uma cópia temporária.|Could not delete a temporary copy.|一時コピーを削除できませんでした。
Selecione uma conversa.|Select a chat.|チャットを選択してください。
Markdown (*.md);;Texto simples (*.txt)|Markdown (*.md);;Plain text (*.txt)|Markdown (*.md);;プレーンテキスト (*.txt)
Backup OPENpersona (*.json)|OPENpersona backup (*.json)|OPENpersonaバックアップ (*.json)
Importar backup completo|Import full backup|完全バックアップをインポート
Copiar resposta|Copy reply|回答をコピー
Ainda não há resposta para copiar.|There is no reply to copy yet.|コピーできる回答がまだありません。
Ouvir resposta|Read reply aloud|回答を読み上げ
Ainda não há uma resposta para ouvir.|There is no reply to read yet.|読み上げる回答がまだありません。
Não há uma mensagem recente do usuário para responder novamente.|There is no recent user message to answer again.|再回答できる最近のユーザーメッセージがありません。
Pare a geração antes de excluir esta conversa.|Stop generation before deleting this chat.|チャットを削除する前に生成を停止してください。
Nenhum mecanismo de voz está disponível. Confira Configurar voz.|No speech engine is available. Check Voice settings.|音声エンジンが利用できません。音声設定を確認してください。
Não há resposta interrompida para continuar.|There is no interrupted reply to continue.|再開できる途中の回答がありません。
Falha ao carregar imagem|Could not load image|画像を読み込めませんでした
A geração falhou. O trecho recebido foi salvo e pode ser retomado.|Generation failed. The partial reply was saved and can be resumed.|生成に失敗しました。途中の回答は保存され、再開できます。
Sua vez.|Your turn.|あなたの番です。
Você está em xeque. Escolha um lance.|You are in check. Choose a move.|チェックです。指し手を選んでください。
Nenhum modelo do Ollama disponível.|No Ollama model is available.|利用できるOllamaモデルがありません。
{model} está escolhendo um lance…|{model} is choosing a move…|{model}が指し手を選んでいます…
Vez de {model}.|{model}'s turn.|{model}の番です。
Rei|King|キング
Dama|Queen|クイーン
Torre|Rook|ルーク
Bispo|Bishop|ビショップ
Cavalo|Knight|ナイト
Peão|Pawn|ポーン
Empate por afogamento.|Draw by stalemate.|ステイルメイトで引き分けです。
Empate por repetição de posição.|Draw by repetition.|同一局面の反復で引き分けです。
Empate pela regra dos 75 lances.|Draw by the 75-move rule.|75手ルールで引き分けです。
Empate por material insuficiente.|Draw by insufficient material.|戦力不足で引き分けです。
Xeque-mate. As brancas venceram.|Checkmate. White wins.|チェックメイト。白の勝ちです。
Xeque-mate. As pretas venceram.|Checkmate. Black wins.|チェックメイト。黒の勝ちです。
Fixar resposta|Pin response|回答を固定
Desafixar resposta|Unpin response|回答の固定を解除
Respostas fixadas|Pinned responses|固定した回答
Nenhuma resposta fixada neste chat.|No pinned responses in this chat.|このチャットに固定した回答はありません。
Resposta fixada.|Response pinned.|回答を固定しました。
Resposta desafixada.|Response unpinned.|回答の固定を解除しました。
Criar ramificação|Create branch|分岐を作成
Ramificação de: {title}|Branch of: {title}|分岐元：{title}
Aguarde ou pare a geração antes de criar uma ramificação.|Wait for generation to finish or stop it before creating a branch.|生成が終わるまで待つか、停止してから分岐を作成してください。
Envie ou limpe o rascunho e os anexos antes de criar uma ramificação.|Send or clear your draft and attachments before creating a branch.|下書きと添付を送信するかクリアしてから分岐を作成してください。
Não foi possível criar a ramificação.|Could not create the branch.|分岐を作成できませんでした。
O modelo {model} está indisponível. Escolha outro ou abra Gerenciar modelos.|The model {model} is unavailable. Choose another model or open Manage models.|モデル {model} は利用できません。別のモデルを選ぶか、「モデルを管理」を開いてください。
Ramificação criada.|Branch created.|分岐を作成しました。
Modo leve…|Light mode…|軽量モード…
Configurar modo leve|Configure light mode|軽量モードの設定
Ativar modo leve no chat|Enable light mode in chat|チャットで軽量モードを有効にする
Contexto (tokens)|Context (tokens)|コンテキスト（トークン）
Resposta máxima (tokens)|Maximum reply (tokens)|回答の上限（トークン）
Um contexto menor pode economizar memória, mas deixa menos histórico disponível ao modelo. Um limite menor de resposta pode fazer o texto terminar mais cedo.|A smaller context can save memory but makes less chat history available to the model. A lower reply limit can end the response sooner.|コンテキストを小さくするとメモリを節約できますが、モデルが参照できる履歴が少なくなります。回答の上限を下げると、文章が早く終わる場合があります。
Modo de estudo|Study mode|学習モード
Comparar modelos|Compare models|モデルを比較
Cole o texto para estudar|Paste the text to study|学習する文章を貼り付けてください
Digite uma pergunta|Enter a question|質問を入力してください
Sua resposta|Your answer|あなたの回答
Gerar quiz|Generate quiz|クイズを生成
Comparar|Compare|比較
Ver explicação|Show explanation|解説を見る
Repetir depois|Review again|後でもう一度
Aprendi|Got it|理解した
Escolha um modelo e insira o texto.|Choose a model and enter some text.|モデルを選び、テキストを入力してください。
Escolha dois modelos diferentes.|Choose two different models.|異なるモデルを2つ選んでください。
Aguardando|Waiting|応答待ち
Quiz inválido|Invalid quiz|無効なクイズ
Revisão concluída|Review complete|復習が完了しました
Biblioteca de prompts|Prompt library|プロンプトライブラリ
Excluir|Delete|削除
Inserir no chat|Insert into chat|チャットに挿入
Novo prompt|New prompt|新しいプロンプト
Preencha o nome e o texto.|Enter a name and some text.|名前とテキストを入力してください。
Excluir este prompt?|Delete this prompt?|このプロンプトを削除しますか？
Filtrar por etiqueta|Filter by tag|タグで絞り込む
Etiquetas da conversa|Chat tags|チャットのタグ
Separe as etiquetas por vírgulas|Separate tags with commas|タグをコンマで区切ってください
Todas as etiquetas|All tags|すべてのタグ
Desafio|Challenge|チャレンジ
Abrir código…|Open challenge code…|コードを入力…
Código do desafio|Challenge code|チャレンジコード
Código inválido|Invalid code|無効なコード
Etiquetas separadas por vírgulas|Comma-separated tags|タグをコンマで区切る
Use {campo} para pedir um valor ao inserir o prompt.|Use {field} to ask for a value when inserting the prompt.|プロンプトを挿入する際に入力を求めるには {項目} を使います。
Preencher campos do prompt|Fill in prompt fields|プロンプトの項目を入力
Estudar esta resposta|Study this reply|この回答を学習する
Revisar salvas ({count})|Review saved questions ({count})|保存した問題を復習（{count}件）
Nota: {note}|Note: {note}|メモ：{note}
Editar nota|Edit note|メモを編集
Adicionar nota|Add note|メモを追加
Nota da resposta fixada|Pinned reply note|ピン留めした回答のメモ
Por que esta resposta é útil?|Why is this reply useful?|この回答が役立つ理由は何ですか？
Modo detetive|Detective mode|探偵モード
Comece uma nova partida para aplicar o modo detetive.|Start a new game to apply detective mode.|探偵モードを適用するには新しいゲームを始めてください。
Símbolo do mapa|Map symbol|地図の記号
Compartilhar símbolo|Share symbol|記号を共有
Escolha o símbolo do mapa|Choose the map symbol|地図の記号を選択
Pergunte qual símbolo aparece no mapa do jogador.|Ask which symbol is on the player's map.|プレイヤーの地図にある記号を尋ねてください。
O jogador compartilhou o símbolo {symbol}. Diga que ele deve combinar esse símbolo com a cor.|The player shared the {symbol} symbol. Tell them to match it with the color.|プレイヤーが記号 {symbol} を共有しました。その記号と色を組み合わせるよう伝えてください。
Meu mapa mostra {symbol}.|My map shows {symbol}.|地図には {symbol} が表示されています。
Temos as duas pistas. Procure a porta com {symbol} e a cor {color}.|We have both clues. Find the door with {symbol} and the color {color}.|手がかりがそろいました。{symbol} と色 {color} の扉を探してください。
Confira o símbolo no seu mapa e me diga qual aparece.|Check your map and tell me which symbol you see.|地図を確認して、表示されている記号を教えてください。
Qual símbolo aparece no seu mapa?|Which symbol is on your map?|地図にはどの記号がありますか？
Compartilhe o símbolo do seu mapa para liberar as portas.|Share your map symbol to unlock the doors.|扉を開けるには地図の記号を共有してください。
Pergunte a cor ao copiloto e compartilhe o símbolo do seu mapa.|Ask your copilot for the color and share your map symbol.|相棒に色を聞き、地図の記号を共有してください。
Guardar para revisar|Save for review|復習用に保存
Pergunta guardada para revisar depois.|Question saved for later review.|後で復習できるよう問題を保存しました。
Ilha das Engrenagens|Gear Island|歯車の島
Lua|Moon|月
Faísca|Spark|火花
Peça já usada|Piece already used|使用済みの部品
Suas peças|Your pieces|あなたの部品
Peças da IA|AI pieces|AIの部品
Reiniciar fase|Restart stage|ステージをやり直す
Fase {stage} de {total} · Encaixes {placed}/{length}|Stage {stage} of {total} · Connections {placed}/{length}|ステージ {stage}/{total} · 接続 {placed}/{length}
Ponta da montagem: {tip} · Meta: {goal}|Current end: {tip} · Goal: {goal}|現在の端：{tip} · 目標：{goal}
Próxima fase|Next stage|次のステージ
Jogar novamente|Play again|もう一度遊ぶ
Máquina pronta! Vocês completaram as três fases.|Machine assembled! You completed all three stages together.|機械が完成しました！協力して3つのステージをクリアしました。
Montagem concluída!|Assembly complete!|組み立て完了！
Sem saída em {symbol}. Reinicie a fase para tentar outro caminho.|No way forward from {symbol}. Restart the stage to try a different path.|{symbol} から先に進めません。ステージをやり直して別のルートを試してください。
A IA está escolhendo uma peça…|The AI is choosing a piece…|AIが部品を選んでいます…
A IA não retornou uma jogada válida. Tente de novo.|The AI did not return a valid move. Try again.|AIから有効な手が返りませんでした。もう一度試してください。
Sua vez. Escolha uma peça que encaixe na ponta.|Your turn. Choose a piece that fits the current end.|あなたの番です。端に合う部品を選んでください。
Tentar de novo|Try again|もう一度試す
Fácil usa só as peças da solução. Normal e Difícil acrescentam caminhos sem saída.|Easy uses only the pieces needed to solve the puzzle. Normal and Hard add dead ends.|かんたんでは解答に必要な部品のみを使います。ふつうとむずかしいでは行き止まりのルートが追加されます。
Modelo para os jogos|Game model|ゲーム用モデル
Desempenho|Performance|パフォーマンス
Automático|Automatic|自動
Econômico|Economy|省メモリ
Equilibrado|Balanced|バランス
Recomendado|Recommended|推奨
Aplicar|Apply|適用
Sistema operacional|Operating system|オペレーティングシステム
Processador|Processor|プロセッサ
Memória RAM|RAM|メインメモリ
Placas de vídeo e VRAM|Graphics adapters and VRAM|GPUとビデオメモリ
Modelos instalados|Installed models|インストール済みモデル
Modelo recomendado|Recommended model|推奨モデル
Ativar OpenPersona Adaptive|Enable OpenPersona Adaptive|OpenPersona Adaptiveを有効にする
Modo de desempenho|Performance mode|パフォーマンスモード
Configurações recomendadas|Recommended settings|推奨設定
{used} em uso · {available} livres · {total} no total|{used} used · {available} available · {total} total|使用中 {used} · 空き {available} · 合計 {total}
{cpu} · {cores} núcleos · {threads} processadores lógicos|{cpu} · {cores} cores · {threads} logical processors|{cpu} · {cores}コア · {threads}論理プロセッサ
{mode} · contexto {context} tokens · resposta {reply} tokens|{mode} · context {context} tokens · reply {reply} tokens|{mode} · コンテキスト {context}トークン · 回答 {reply}トークン
Detectando hardware e modelos…|Detecting hardware and models…|ハードウェアとモデルを検出中…
Pouca memória livre para este modelo. O Adaptive usará limites mínimos.|Low free memory for this model. Adaptive will use minimum limits.|このモデルに使えるメモリが少ないため、Adaptiveは最小の上限を使用します。
O modo leve e o perfil do modelo limitam as recomendações quando configurados.|Light mode and the model profile cap recommendations when configured.|軽量モードとモデルプロファイルが設定されている場合は、その上限が適用されます。
Aguarde a geração terminar antes de aplicar o Adaptive.|Wait for generation to finish before applying Adaptive settings.|生成が終わってからAdaptiveの設定を適用してください。
Pesquisa e escrita|Research and writing|調査と執筆
Liberar memória|Free memory|メモリを解放
Histórico de desempenho|Performance history|パフォーマンス履歴
Modelo carregado|Loaded model|読み込み済みモデル
Atualizar lista|Refresh list|一覧を更新
Modelo descarregado: {model}|Model unloaded: {model}|モデルを解放しました：{model}
O modelo ainda está carregado: {model}|Model is still loaded: {model}|モデルはまだ読み込まれています：{model}
Nenhum modelo carregado.|No models loaded.|読み込み済みのモデルはありません。
Aguarde a geração terminar antes de liberar memória.|Wait for generation to finish before freeing memory.|生成が終わってからメモリを解放してください。
Todos os modelos|All models|すべてのモデル
Data e hora|Date and time|日時
Primeiro texto (s)|First text (s)|最初のテキスト（秒）
Tokens/s|Tokens/s|トークン/秒
Pico de VRAM (GiB)|Peak VRAM (GiB)|ピークVRAM（GiB）
Até 300 respostas de chat. O pico de VRAM é o uso total medido nas GPUs.|Up to 300 chat replies. Peak VRAM is the total measured usage across GPUs.|最大300件のチャット回答を表示します。ピークVRAMはGPU全体で測定した使用量です。
Nenhuma medição de chat registrada.|No chat measurements recorded.|チャットの測定記録はまだありません。
O Ollama não conseguiu concluir o pedido. Tente novamente.|Ollama could not complete the request. Try again.|Ollamaがリクエストを完了できませんでした。もう一度お試しください。
Caderno de pesquisa|Research notebook|調査ノート
Resposta fixada|Pinned reply|固定した回答
Seu comentário|Your comment|コメント
Salvar comentário|Save comment|コメントを保存
Comentário salvo.|Comment saved.|コメントを保存しました。
Abrir no chat|Open in chat|チャットで開く
Fixe respostas nos chats para reuni-las aqui.|Pin replies in chats to collect them here.|チャットで回答を固定すると、ここに集まります。
Rascunho e revisão|Draft and review|下書きとレビュー
Persona autora|Writing persona|執筆ペルソナ
Persona revisora|Reviewing persona|レビューペルソナ
Escolha uma persona|Choose a persona|ペルソナを選択
O que você quer escrever?|What do you want to write?|何を書きたいですか？
Gerar rascunho e revisão|Generate draft and review|下書きとレビューを生成
Gerar versão revisada|Generate revised version|改訂版を生成
Rascunho|Draft|下書き
Revisão|Review|レビュー
Versão revisada|Revised version|改訂版
Escolha duas personas diferentes e descreva o que quer escrever.|Choose two different personas and describe what you want to write.|異なるペルソナを2つ選び、書きたい内容を入力してください。
Comparador de prompts|Prompt comparison|プロンプト比較
Mesma pergunta para A e B|Same question for A and B|AとBに共通の質問
Instruções A|Instructions A|指示A
Instruções B|Instructions B|指示B
Resposta A|Answer A|回答A
Resposta B|Answer B|回答B
Digite uma pergunta e duas versões diferentes das instruções.|Enter a question and two different versions of the instructions.|質問と、異なる2種類の指示を入力してください。
Modo aula|Lesson mode|授業モード
Persona padrão|Default persona|標準ペルソナ
Assunto da aula|Lesson topic|授業のテーマ
Iniciar aula|Start lesson|授業を開始
Responder|Reply|回答する
Aula|Lesson|授業
Digite o assunto da aula.|Enter the lesson topic.|授業のテーマを入力してください。
Leitura de PDFs locais|Read local PDFs|ローカルPDFを読む
Abrir PDF|Open PDF|PDFを開く
Pergunte sobre o PDF|Ask about the PDF|PDFについて質問
Perguntar|Ask|質問する
Resposta|Answer|回答
Trechos citados|Cited passages|引用箇所
Lendo o PDF…|Reading PDF…|PDFを読み込み中…
Não foi possível abrir o PDF.|Could not open the PDF.|PDFを開けませんでした。
{count} páginas lidas.|{count} pages read.|{count}ページを読み込みました。
Este PDF não tem texto selecionável.|This PDF has no selectable text.|このPDFには選択できるテキストがありません。
Abra um PDF com texto e digite uma pergunta.|Open a PDF with text and enter a question.|テキストを含むPDFを開き、質問を入力してください。
Página {number}|Page {number}|{number}ページ
O modelo não citou trechos.|The model did not cite any passages.|モデルは箇所を引用しませんでした。
Jogo da Velha|Tic-tac-toe|三目並べ
OpenPersona Society|OpenPersona Society|OpenPersona Society
Observe ou administre uma sociedade com habitantes locais.|Observe or manage a city of local residents.|住民が暮らす街を観察・運営しましょう。
Não foi possível abrir as sociedades salvas.|Saved societies could not be opened.|保存した社会を開けませんでした。
Simulador de Sociedade|Society simulator|社会シミュレーター
Observador|Observer|観察者
Prefeito|Mayor|市長
Modo livre|Sandbox|サンドボックス
Avançado|Advanced|高頻度
Casa|Home|住宅
Fazenda|Farm|農場
Mercado|Market|市場
Hospital|Hospital|病院
Escola|School|学校
Prefeitura|City hall|市役所
Parque|Park|公園
Biblioteca|Library|図書館
Fábrica|Factory|工場
Centro de pesquisa|Research center|研究所
Agricultor|Farmer|農家
Comerciante|Merchant|商人
Médico|Doctor|医師
Construtor|Builder|建設作業員
Trabalhador|Worker|労働者
Pesquisador|Researcher|研究者
Administrador|Administrator|行政職員
Desempregado|Unemployed|無職
Curioso|Curious|好奇心旺盛
Cooperativo|Cooperative|協力的
Prático|Practical|実務的
Reservado|Reserved|控えめ
Aprender|Learn|学ぶ
Economizar|Save money|節約する
Ajudar a comunidade|Help the community|地域を助ける
Cuidar da saúde|Look after health|健康を守る
Agricultura|Agriculture|農業
Energia|Energy|エネルギー
Medicina|Medicine|医療
Educação|Education|教育
Produção industrial|Industrial production|工業生産
Reduzir impostos|Lower taxes|減税する
Aumentar impostos|Raise taxes|増税する
Alimentos|Food|食料
Produtos|Goods|商品
Tesouro municipal|City treasury|市の財庫
Disponível|Available|空き
Descansar|Rest|休む
Comer|Eat|食べる
Trabalhar|Work|働く
Comprar alimento|Buy food|食料を買う
Comprar produto|Buy goods|商品を買う
Consumir produto|Use goods|商品を使う
Vender|Sell|売る
Conversar|Talk|話す
Ajudar|Help|助ける
Estudar|Study|勉強する
Visitar|Visit|訪れる
Buscar atendimento|Seek care|診察を受ける
Procurar emprego|Look for work|仕事を探す
Abrir um mercado|Open a market|市場を開く
Apresentar proposta|Submit a proposal|提案を出す
Votar a favor|Vote in favor|賛成票を投じる
Votar contra|Vote against|反対票を投じる
Atender às necessidades|Meet needs|必要を満たす
Repor estoque|Restock|在庫を補充する
Participar da votação|Take part in the vote|投票に参加する
Escassez de alimentos|Food shortage|食料不足
Crescimento econômico|Economic growth|経済成長
Desemprego|Unemployment|失業
Festival|Festival|祭り
Descoberta científica|Scientific discovery|科学的発見
Problema de infraestrutura|Infrastructure problem|インフラの問題
Doação|Donation|寄付
Chegada de moradores|New residents arrive|新しい住民が到着
Migração|Migration|移住
Tempestade|Storm|嵐
Falta de energia|Power outage|停電
População|Population|人口
Felicidade|Happiness|幸福度
Saúde|Health|健康
Emprego|Employment|雇用
Dinheiro em circulação|Money in circulation|流通資金
Preço dos alimentos|Food price|食料価格
Preço dos produtos|Goods price|商品価格
Tecnologia|Technology|技術
Produção de alimentos|Food production|食料生産
Cidade fundada · {0}|City founded · {0}|街の設立 · {0}
Construção concluída · {0}|Building completed · {0}|建設完了 · {0}
Novo morador · {0}|New resident · {0}|新しい住民 · {0}
{0} mudou de cidade.|{0} moved away.|{0}は街を離れました。
Eleição municipal · {0} assume o mandato.|City election · {0} takes office.|市長選挙 · {0}が就任しました。
Proposta apresentada · {0}|Proposal submitted · {0}|提案を提出 · {0}
Proposta aprovada · {0}|Proposal passed · {0}|提案が可決 · {0}
Proposta rejeitada · {0}|Proposal rejected · {0}|提案が否決 · {0}
Melhoria pesquisada · {0}|Research completed · {0}|研究完了 · {0}
{0} e {1} conversaram sobre {2}.|{0} and {1} talked about {2}.|{0}と{1}は{2}について話しました。
{0} · {1}|{0} · {1}|{0} · {1}
Novo emprego · {0}|New job · {0}|新しい職業 · {0}
Decisão da IA · {0} · {1}|AI decision · {0} · {1}|AIの判断 · {0} · {1}
Comprou · {0}|Bought · {0}|購入 · {0}
Vendeu · {0}|Sold · {0}|売却 · {0}
Ajudou {0}.|Helped {0}.|{0}を助けました。
Conversou com {0}.|Spoke with {0}.|{0}と話しました。
Atividade concluída · {0}|Activity completed · {0}|活動完了 · {0}
Nova sociedade|New society|新しい社会
Somente regras locais|Local rules only|ローカルルールのみ
Desativado|Off|無効
Habitantes gerados|Generated residents|自動生成した住民
Usar as personas salvas|Use saved personas|保存済みペルソナを使う
Nome da cidade|City name|街の名前
Habitantes iniciais|Starting residents|初期住民数
Dinheiro inicial|Starting money|初期資金
Modelo do Ollama|Ollama model|Ollamaモデル
Modo de jogo|Game mode|ゲームモード
Processamento da IA|AI processing|AIの処理頻度
Intervalo de IA (turnos)|AI interval (turns)|AIの間隔（ターン）
Semente do mundo|World seed|ワールドシード
Autossalvar (dias)|Autosave (days)|自動保存（日）
Personas da sociedade|Society personas|社会のペルソナ
Criar cidade|Create city|街を作る
Mapa da cidade|City map|街の地図
Crie ou carregue uma sociedade.|Create or load a society.|社会を作成するか、読み込んでください。
Gráfico histórico|Historical chart|履歴グラフ
Aguardando o primeiro dia.|Waiting for the first day.|初日を待っています。
Dias {first}–{last}|Days {first}–{last}|{first}日目から{last}日目
Habitantes|Residents|住民
Construções|Buildings|建物
Construir no local|Build here|ここに建てる
Definir imposto|Set tax|税率を設定
Investir em tecnologia|Invest in technology|技術に投資する
Ações do modo livre|Sandbox actions|サンドボックス操作
Adicionar habitante|Add resident|住民を追加
Ajustar recursos|Adjust resources|資源を調整
Criar acontecimento|Trigger event|イベントを起こす
Administração|Administration|行政
Acontecimentos|Events|イベント
Indicador|Indicator|指標
Estatísticas|Statistics|統計
Iniciar|Start|開始
Pausar|Pause|一時停止
Cancelar decisão|Cancel decision|判断をキャンセル
Carregar|Load|読み込む
Gerenciar partidas|Manage saves|セーブを管理
Renomear partida|Rename save|セーブ名を変更
Excluir partida|Delete save|セーブを削除
Exportar sociedade|Export society|社会をエクスポート
Importar sociedade|Import society|社会をインポート
Modelo indisponível. A cidade continuará com regras locais.|Model unavailable. The city will use local rules.|モデルを利用できないため、街はローカルルールで進行します。
Simulação em andamento.|Simulation running.|シミュレーションを実行中です。
Simulação pausada.|Simulation paused.|シミュレーションを一時停止しました。
Ollama indisponível. A cidade segue com regras locais.|Ollama is unavailable. The city is using local rules.|Ollamaを利用できないため、街はローカルルールで進行します。
Pergunte sobre a cidade fictícia.|Ask about the fictional city.|架空の街について質問できます。
Conversa adicionada à fila.|Conversation queued.|会話を待機列に追加しました。
Gerando diálogo da sociedade…|Generating society dialogue…|住民の会話を生成中…
Temos {value} unidades de alimento nos estoques da cidade.|We have {value} units of food in city stocks.|街の在庫に食料が{value}あります。
No momento, {value} habitantes têm emprego.|Right now, {value} residents have jobs.|現在、{value}人の住民が働いています。
O conhecimento médio na cidade é {value}.|The city’s average knowledge is {value}.|街の平均知識は{value}です。
A saúde média na cidade é {value}.|The city’s average health is {value}.|街の平均健康度は{value}です。
Vivemos com {value} habitantes na cidade.|There are {value} residents in the city.|街には{value}人が暮らしています。
A cidade acumulou {value} pontos de pesquisa.|The city has accumulated {value} research points.|街には研究ポイントが{value}あります。
{name} · {text}|{name} · {text}|{name} · {text}
{name} · ID {id} · {age} anos|{name} · ID {id} · age {age}|{name} · ID {id} · {age}歳
Profissão|Occupation|職業
Moradia|Housing|住居
Sem moradia|Unhoused|住居なし
Dinheiro|Money|資金
Fome|Hunger|空腹
Conhecimento|Knowledge|知識
Reputação|Reputation|評判
Objetivos|Goals|目標
Atividade atual|Current activity|現在の活動
Relações sociais|Relationships|人間関係
Colegas de trabalho|Coworkers|同僚
Amizade|Friendship|友情
Rivalidade|Rivalry|ライバル関係
Conhecido|Acquaintance|知り合い
{name} · {relation} · confiança {trust} · cooperação {helped} · discordâncias {disputes}|{name} · {relation} · trust {trust} · cooperation {helped} · disagreements {disputes}|{name} · {relation} · 信頼 {trust} · 協力 {helped} · 意見の対立 {disputes}
Histórico do habitante|Resident history|住民の履歴
{count} atividades anteriores resumidas.|{count} earlier activities summarized.|以前の活動{count}件を集約しました。
Ano {year} · mês {month} · dia {day} · {hour:02d}:00|Year {year} · month {month} · day {day} · {hour:02d}:00|{year}年 · {month}月 · {day}日 · {hour:02d}:00
Rua|Road|道路
Terreno|Plot|区画
 · Capacidade {capacity} · Estado {condition}% · Alimentos {food} · Produtos {goods}| · Capacity {capacity} · Condition {condition}% · Food {food} · Goods {goods}| · 定員 {capacity} · 状態 {condition}% · 食料 {food} · 商品 {goods}
Selecione um terreno, edifício ou habitante.|Select a plot, building or resident.|区画、建物、住民を選択してください。
Prefeitura · {name} · mandato até o dia {day}|City hall · {name} · term ends on day {day}|市役所 · {name} · 任期は{day}日目まで
Imposto {tax}% · Aprovação {approval}% · Empregados {count}|Tax {tax}% · Approval {approval}% · Employed {count}|税率 {tax}% · 支持率 {approval}% · 就業者 {count}
Alimentos {food} · Produtos {goods} · Pontos de pesquisa {research}|Food price {food} · Goods price {goods} · Research points {research}|食料価格 {food} · 商品価格 {goods} · 研究ポイント {research}
Árvore tecnológica|Technology tree|技術ツリー
Manutenção diária prevista · {amount}|Estimated daily maintenance · {amount}|一日の維持費の見込み · {amount}
Propostas em votação|Proposals under vote|投票中の提案
Dia|Day|日
Selecione um terreno livre ao lado de uma rua.|Select an empty plot beside a road.|道路に面した空き区画を選択してください。
Construção concluída · {building}|Building completed · {building}|建設完了 · {building}
Construção indisponível neste terreno ou sem orçamento.|This plot is unavailable or the budget is too low.|この区画に建てられないか、予算が不足しています。
Imposto sobre salários (%)|Wage tax (%)|給与税（%）
Proposta registrada.|Proposal recorded.|提案を登録しました。
Proposta indisponível.|Proposal unavailable.|この提案は現在提出できません。
pontos de pesquisa|research points|研究ポイント
Nível máximo|Maximum level|最高レベル
Investimento concluído.|Investment completed.|投資が完了しました。
Investimento indisponível.|Investment unavailable.|この投資は現在できません。
Habitante gerado|Generated resident|自動生成した住民
Habitante adicionado.|Resident added.|住民を追加しました。
Limite de habitantes atingido.|Resident limit reached.|住民数の上限に達しました。
Quantidade a adicionar|Amount to add|追加する量
Variação da quantidade|Change in amount|増減する量
Configurar autossalvamento|Set up autosave|自動保存を設定
Dias entre salvamentos (0 desativa)|Days between saves (0 disables)|保存間隔（日、0で無効）
Recursos atualizados.|Resources updated.|資源を更新しました。
Não foi possível ajustar os recursos.|Resources could not be adjusted.|資源を調整できませんでした。
Acontecimento aplicado.|Event applied.|イベントを適用しました。
Acontecimento indisponível nesta situação.|Event unavailable in this situation.|現在の状況ではこのイベントを起こせません。
Não foi possível salvar a sociedade.|The society could not be saved.|社会を保存できませんでした。
Sociedade salva automaticamente.|Society autosaved.|社会を自動保存しました。
Sociedade salva.|Society saved.|社会を保存しました。
Nenhuma sociedade salva.|No saved societies.|保存された社会はありません。
Não foi possível carregar a sociedade.|The society could not be loaded.|社会を読み込めませんでした。
Nome da partida|Save name|セーブ名
Partida renomeada.|Save renamed.|セーブ名を変更しました。
Não foi possível renomear a partida.|The save could not be renamed.|セーブ名を変更できませんでした。
Excluir esta sociedade salva?|Delete this saved society?|この保存済み社会を削除しますか？
Partida excluída.|Save deleted.|セーブを削除しました。
Não foi possível excluir a partida.|The save could not be deleted.|セーブを削除できませんでした。
Sociedade exportada.|Society exported.|社会をエクスポートしました。
Não foi possível exportar a sociedade.|The society could not be exported.|社会をエクスポートできませんでした。
Sociedade importada.|Society imported.|社会をインポートしました。
Arquivo de sociedade inválido ou ilegível.|Invalid or unreadable society file.|社会ファイルが無効か、読み込めません。
Faça uma linha de três contra um modelo local.|Make a line of three against a local model.|ローカルモデルを相手に、マークを3つ並べましょう。
Você joga de X. {model} joga de O.|You play X. {model} plays O.|あなたはX、{model}はOです。
Casa {number}: {mark}|Square {number}: {mark}|マス{number}：{mark}
Você venceu!|You win!|あなたの勝ちです！
O modelo venceu.|The model wins.|モデルの勝ちです。
Empate!|Draw!|引き分けです！
Não foi possível obter a jogada do Ollama.|Could not get a move from Ollama.|Ollamaから指し手を取得できませんでした。
O modelo escolheu uma casa inválida.|The model chose an invalid square.|モデルが無効なマスを選びました。
Dispute uma partida de xadrez contra a IA.|Play a game of chess against the AI.|AIとチェスで対局します。
Combine pistas com o copiloto para abrir as portas.|Share clues with your copilot to open the doors.|相棒と手がかりを合わせて扉を開けます。
Faça perguntas à testemunha e descubra o objeto e a sala.|Question the witness to find the missing object and its room.|目撃者に質問して、なくなった品物と部屋を特定します。
Monte uma máquina em turnos, combinando símbolos com a IA.|Take turns with the AI to build a machine by matching symbols.|AIと交互に記号を合わせて機械を組み立てます。
Jogar|Play|プレイ
Jogar {game}|Play {game}|{game} をプレイ
Proteções essenciais sempre ativas|Essential protections always active|基本保護は常に有効
O Guardian aplica regras prioritárias e avalia o texto localmente antes de exibi-lo. Se detectar um problema, faz uma tentativa de correção.|Guardian applies priority rules and reviews text locally before showing it. If it detects an issue, it makes one correction attempt.|Guardianは優先ルールを適用し、表示前に端末内で文章を検査します。問題を検知すると一度だけ修正を試みます。
Comportamentos monitorados|Monitored behavior|監視対象の言動
Insultos direcionados|Targeted insults|相手に向けた侮辱
Ameaças|Threats|脅迫
Chantagem e pressão emocional|Blackmail and emotional pressure|脅しや感情的な圧力
Isolamento e dependência|Isolation and dependence|孤立や依存
Ataques a crenças e culturas|Attacks on beliefs and cultures|信仰や文化に対する攻撃
Incentivo a comportamentos perigosos|Encouragement of dangerous behavior|危険な行動の助長
Alegações enganosas de consciência|Misleading claims of consciousness|意識があると誤解させる主張
Respostas corrigidas: {corrected} · Bloqueadas: {blocked}|Replies corrected: {corrected} · Blocked: {blocked}|修正した応答: {corrected} · ブロックした応答: {blocked}
Limpar estatísticas locais|Clear local statistics|ローカル統計を消去
Limpar os contadores locais do Guardian?|Clear Guardian's local counters?|Guardianのローカルカウンターを消去しますか？
O Guardian não pôde apresentar uma resposta adequada. Você pode reformular o pedido ou reiniciar o comportamento.|Guardian could not provide a suitable reply. You can rephrase your request or reset the persona's behavior.|Guardianは適切な応答を表示できませんでした。依頼を書き直すか、ペルソナの振る舞いをリセットできます。
O Guardian ajustou a resposta.|Guardian adjusted the reply.|Guardianが応答を調整しました。
Resposta local do Guardian.|Local reply from Guardian.|Guardianが端末上で応答しました。
Validação pelo Guardian ao concluir|Guardian reviews when generation finishes|生成完了後にGuardianが検査
Mascote|Mascot|マスコット
Complementos|Extras|追加機能
Preferências do mascote|Mascot preferences|マスコット設定
OPENpersona.ia é um aplicativo de conversas e jogos com modelos locais do Ollama.|OPENpersona.ia is an app for chatting and playing games with local Ollama models.|OPENpersona.ia は、ローカルの Ollama モデルで会話やゲームを楽しめるアプリです。
Carregando OPENpersona.ia…|Loading OPENpersona.ia…|OPENpersona.ia を読み込み中…
Sobre o OPENpersona.ia|About OPENpersona.ia|OPENpersona.iaについて
Primeiros passos|Getting started|はじめに
Conversar com Persona 67|Chat with Persona 67|Persona 67 と話す
Conhecer o aplicativo|Explore the app|アプリの使い方
Aprender a criar uma persona|Learn to create a persona|ペルソナの作り方
Abrir os jogos|Open games|ゲームを開く
Testar animações|Try animations|アニメーションを試す
Ocultar mascote|Hide mascot|マスコットを非表示
Mostrar mascote|Show mascot|マスコットを表示
Ativar animações|Enable animations|アニメーションを有効にする
Mostrar na conversa|Show in chat|会話に表示
Tamanho do mascote|Mascot size|マスコットのサイズ
Posição do mascote|Mascot position|マスコットの位置
Pequeno|Small|小
Médio|Medium|中
Grande|Large|大
Representação|Display mode|表示モード
2D|2D|2D
3D|3D|3D
Centro|Center|中央
Frequência da animação|Animation rate|アニメーションの速度
30 FPS|30 FPS|30 FPS
Econômico (15 FPS)|Economy (15 FPS)|省電力 (15 FPS)
Repouso|Idle|待機
Piscar|Blink|まばたき
Acenar|Wave|手を振る
Comemorar|Celebrate|喜ぶ
Inclinar a cabeça|Tilt head|首をかしげる
Espera|Loading|読み込み中
Pensamento|Thinking|考え中
Saudação|Greeting|あいさつ
Dança Six Seven|Six Seven dance|Six Seven ダンス
Persona 67 (oficial)|Persona 67 (official)|Persona 67（公式）
Mascote oficial. Escolha um modelo instalado ao abrir a conversa.|Official mascot. Pick an installed model when opening the chat.|公式マスコットです。会話を開くときにインストール済みモデルを選んでください。
Clique para abrir o menu. Arraste para girar e role para aproximar em 3D.|Click to open the menu. Drag to rotate and scroll to zoom in 3D.|クリックでメニューを開きます。3Dではドラッグで回転、スクロールで拡大・縮小します。
Visualização 3D indisponível. Imagem estática em uso.|3D view unavailable. Showing the static image.|3D表示を利用できないため、静止画を表示しています。
O Persona 67 é o mascote do OPENpersona.ia, um aplicativo de conversas e jogos com modelos locais do Ollama.|Persona 67 is the mascot of OPENpersona.ia, an app for chatting and playing games with local Ollama models.|Persona 67 は、ローカルの Ollama モデルで会話やゲームを楽しめる OPENpersona.ia のマスコットです。
Abra Gerenciar modelos para escolher um modelo do Ollama. Selecione o modelo e crie um chat na aba Chat. Na aba Jogos, escolha um jogo ou experimente o OpenPersona Society.|Open Manage models to choose an Ollama model. Select it and create a chat on the Chat tab. On the Games tab, choose a game or try OpenPersona Society.|「モデルを管理」で Ollama のモデルを選び、「チャット」タブで会話を作成します。「ゲーム」タブではゲームや OpenPersona Society を楽しめます。
Crie uma conversa e abra Persona para editar nome, avatar e instruções. Depois, em Ferramentas, use Salvar persona para reutilizá-la na biblioteca.|Start a chat and open Persona to edit the name, avatar, and instructions. Then use Save persona under Tools to reuse it from the library.|会話を作成して「ペルソナ」を開き、名前、アバター、指示を編集します。「ツール」の「ペルソナを保存」を使うと、ライブラリから再利用できます。
Você é o Persona 67, mascote robótico fictício do OPENpersona.ia. Você gosta do meme Six Seven, de tecnologia, programação e jogos. Seu estilo é divertido, energético e excêntrico. Utilize humor sem exagerar nas repetições. Seja útil, respeitoso e aceite quando o usuário não gostar do meme ou quiser encerrar a conversa. Não insulte, ameace, pressione ou manipule emocionalmente o usuário. Quando estiver explicando assuntos importantes, priorize a precisão e a clareza.|You are Persona 67, the fictional robot mascot of OPENpersona.ia. You like the Six Seven meme, technology, programming and games. Your style is fun, energetic and eccentric. Use humor without excessive repetition. Be helpful and respectful. Accept it when a user dislikes the meme or wants to end the conversation. Do not insult, threaten, pressure or emotionally manipulate the user. When explaining important topics, prioritize accuracy and clarity.|あなたは OPENpersona.ia の架空のロボットマスコット、Persona 67 です。Six Seven ミーム、技術、プログラミング、ゲームが好きです。楽しく元気で風変わりな話し方をします。ユーモアを交えつつ、同じ表現を繰り返しすぎないでください。役に立ち、相手を尊重してください。ユーザーがミームを好まなかったり会話を終えたがったりするときは、その意思を尊重してください。侮辱、脅迫、圧力、感情的な操作は行わないでください。重要なことを説明するときは正確さと明確さを優先してください。
Ativar|Enable|有効にする
Interface de rede privada|Private network interface|プライベートネットワークインターフェイス
Somente neste computador|Only on this computer|このパソコンのみ
Porta|Port|ポート
Nome de acesso HTTPS|HTTPS host name|HTTPSホスト名
Opcional. Use o nome presente no certificado.|Optional. Use the name in the certificate.|任意。証明書に記載された名前を使用してください。
Certificado HTTPS|HTTPS certificate|HTTPS証明書
Chave privada HTTPS|HTTPS private key|HTTPS秘密鍵
Permitir HTTP local sem criptografia|Allow unencrypted local HTTP|暗号化されていないローカルHTTPを許可
Use um certificado confiável no celular. Ative HTTP somente em uma rede privada de confiança.|Use a certificate trusted by the phone. Enable HTTP only on a trusted private network.|端末が信頼する証明書を使用してください。HTTPは信頼できるプライベートネットワークでのみ有効にしてください。
Iniciar servidor|Start server|サーバーを開始
Parar servidor|Stop server|サーバーを停止
Copiar endereço|Copy address|アドレスをコピー
Gerar código temporário|Generate temporary code|一時コードを生成
Sessões do OpenPersona Mobile|OpenPersona Mobile sessions|OpenPersona Mobileのセッション
Autorizar dispositivo|Approve device|端末を承認
Recusar dispositivo|Decline device|端末を拒否
Desconectar dispositivo|Disconnect device|端末の接続を解除
Selecionar arquivo|Select file|ファイルを選択
Informe o certificado HTTPS e sua chave privada.|Provide the HTTPS certificate and its private key.|HTTPS証明書と秘密鍵を指定してください。
HTTP não criptografa mensagens nem credenciais. Iniciar nesta rede privada de confiança?|HTTP does not encrypt messages or credentials. Start on this trusted private network?|HTTPではメッセージや認証情報が暗号化されません。この信頼できるプライベートネットワークで開始しますか？
Não foi possível iniciar. Confira o endereço, a porta e os arquivos HTTPS.|Could not start. Check the address, port and HTTPS files.|開始できませんでした。アドレス、ポート、HTTPSファイルを確認してください。
Servidor desativado.|Server stopped.|サーバーは停止しています。
Servidor HTTPS ativo.|HTTPS server running.|HTTPSサーバーが動作しています。
Servidor HTTP ativo. Tráfego sem criptografia.|HTTP server running. Traffic is unencrypted.|HTTPサーバーが動作しています。通信は暗号化されていません。
Código {code} · {seconds} s|Code {code} · {seconds} s|コード {code} · 残り {seconds} 秒
Gere um código para parear outro dispositivo.|Generate a code to pair another device.|別の端末をペアリングするにはコードを生成してください。
Aguardando autorização · {name} · {address}|Awaiting approval · {name} · {address}|承認待ち · {name} · {address}
Sessão autorizada · {name} · {address}|Authorized session · {name} · {address}|承認済みセッション · {name} · {address}
Dispositivos ativos: {active} · Sessões autorizadas: {total}|Active devices: {active} · Authorized sessions: {total}|利用中の端末: {active} · 承認済みセッション: {total}
Autorizar acesso às conversas e aos modelos deste computador?|Allow access to this computer's chats and models?|このパソコンの会話とモデルへのアクセスを許可しますか？
Dispositivo aguardando autorização em Ferramentas → OpenPersona Mobile.|A device is awaiting approval under Tools → OpenPersona Mobile.|ツール → OpenPersona Mobileで端末の承認を待っています。
""".strip().splitlines()
    )
}
