"use strict";

const $ = id => document.getElementById(id);
const languages = {pt:"Português", en:"English", ja:"日本語"};
const strings = {
pairTitle:["Parear dispositivo","Pair device","端末をペアリング"],pairIntro:["Gere um código no computador e autorize este dispositivo no OPENpersona.ia.","Generate a code on the computer and approve this device in OPENpersona.ia.","パソコンでコードを生成し、OPENpersona.iaでこの端末を承認してください。"],
http:["Conexão HTTP sem criptografia. Use somente em uma rede privada de confiança.","HTTP connection without encryption. Use only on a trusted private network.","暗号化されていないHTTP接続です。信頼できるプライベートネットワークでのみ使用してください。"],
device:["Nome do dispositivo","Device name","端末名"],code:["Código de pareamento","Pairing code","ペアリングコード"],pair:["Solicitar acesso","Request access","アクセスを申請"],
waiting:["Aguardando autorização no computador…","Waiting for desktop approval…","パソコンでの承認を待っています…"],back:["Voltar","Back","戻る"],language:["Idioma","Language","言語"],
chats:["Conversas","Chats","会話"],newChat:["Nova conversa","New chat","新しい会話"],search:["Buscar conversas","Search chats","会話を検索"],
empty:["Abra uma conversa","Open a chat","会話を開く"],mascotChat:["Conversar com Persona 67","Chat with Persona 67","Persona 67と話す"],
chatActions:["Ações","Actions","操作"],prompt:["Escreva uma mensagem","Write a message","メッセージを入力"],attach:["Anexar","Attach","添付"],stop:["Interromper","Stop","停止"],send:["Enviar","Send","送信"],
conversation:["Chat","Chat","チャット"],personas:["Personas","Personas","ペルソナ"],newPersona:["Criar persona","New persona","ペルソナを作成"],
games:["Jogos","Games","ゲーム"],model:["Modelo","Model","モデル"],newGame:["Novo xadrez","New chess game","新しいチェス対局"],retry:["Tentar lance novamente","Retry move","指し手を再試行"],
desktopGames:["Estação em Dupla, Museu das Coisas Perdidas e OpenPersona Society estão disponíveis no desktop.","Station Co-op, Museum of Lost Things and OpenPersona Society are available on desktop.","協力ステーション、失くし物の博物館、OpenPersona Societyはデスクトップで利用できます。"],
settings:["Configurações","Settings","設定"],theme:["Tema","Theme","テーマ"],system:["Sistema","System","システム"],light:["Claro","Light","ライト"],dark:["Escuro","Dark","ダーク"],showMascot:["Mostrar mascote","Show mascot","マスコットを表示"],motion:["Animar mascote","Animate mascot","マスコットをアニメーション表示"],
admin:["Downloads, exclusões de modelos e configurações do servidor são gerenciados no computador.","Downloads, model deletion and server settings are managed on the computer.","モデルのダウンロード・削除とサーバー設定はパソコンで管理します。"],
extras:["Complementos","Extras","追加機能"],
logout:["Sair","Log out","ログアウト"],cancel:["Cancelar","Cancel","キャンセル"],apply:["Aplicar","Apply","適用"],connected:["Conectado","Connected","接続済み"],unpaired:["Sem sessão","Not paired","未接続"],offline:["Reconectando…","Reconnecting…","再接続中…"],more:["Carregar anteriores","Load older","以前の項目を読み込む"],
title:["Título","Title","タイトル"],persona:["Persona","Persona","ペルソナ"],blank:["Em branco","Blank","空白"],official:["Persona 67 (oficial)","Persona 67 (official)","Persona 67（公式）"],rename:["Renomear","Rename","名前を変更"],deleteChat:["Excluir conversa","Delete chat","会話を削除"],
deleteConfirm:["Excluir esta conversa e suas mensagens?","Delete this chat and its messages?","この会話とメッセージを削除しますか？"],
reset:["Reiniciar comportamento","Reset persona behavior","振る舞いをリセット"],resetConfirm:["Reiniciar o contexto desta persona, preservando o histórico?","Reset this persona’s context and preserve the history?","履歴を残してペルソナのコンテキストをリセットしますか？"],
memory:["Apagar também a memória persistente","Also clear persistent memory","永続メモリも消去する"],resetMark:["Contexto da persona reiniciado.","Persona context reset.","ペルソナのコンテキストをリセットしました。"],
copy:["Copiar","Copy","コピー"],copied:["Copiado.","Copied.","コピーしました。"],edit:["Editar e reenviar","Edit and resend","編集して再送信"],branch:["O texto editado abre uma ramificação da conversa.","The edited text opens a chat branch.","編集した文面で会話を分岐します。"],
remove:["Excluir mensagem","Delete message","メッセージを削除"],removeConfirm:["Excluir esta mensagem? Backups anteriores são preservados.","Delete this message? Existing backups are preserved.","このメッセージを削除しますか？以前のバックアップは保持されます。"],
regenerate:["Regenerar","Regenerate","再生成"],pin:["Fixar","Pin","固定する"],unpin:["Desafixar","Unpin","固定を外す"],pinned:["Fixada","Pinned","固定済み"],
name:["Nome","Name","名前"],avatar:["Avatar","Avatar","アバター"],personality:["Personalidade","Personality","性格"],behavior:["Comportamento","Behavior","振る舞い"],style:["Estilo de resposta","Response style","応答スタイル"],editPersona:["Editar persona","Edit persona","ペルソナを編集"],startPersona:["Conversar","Chat","話す"],
you:["Você","You","あなた"],assistant:["IA","AI","AI"],file:["Anexo","Attachment","添付ファイル"],files:["arquivos","files","ファイル"],
queued:["Na fila","Queued","待機中"],running:["Gerando e validando a resposta…","Generating and checking the response…","応答を生成・検証中…"],blocked:["O Guardian reteve a resposta.","Guardian withheld the response.","Guardianが応答を保留しました。"],cancelled:["Geração interrompida.","Generation stopped.","生成を停止しました。"],failed:["Não foi possível concluir.","Could not complete the request.","処理を完了できませんでした。"],
rate:["Muitas tentativas. Aguarde e tente novamente.","Too many attempts. Wait and try again.","試行回数が多すぎます。しばらくしてから再試行してください。"],capacity:["Limite de sessões ou fila atingido.","Device or queue limit reached.","端末数または待機列の上限に達しました。"],invalid:["Confira os dados informados.","Check the information entered.","入力内容を確認してください。"],auth:["Sessão encerrada. Pareie novamente.","Session ended. Pair again.","セッションが終了しました。再度ペアリングしてください。"],expired:["Código recusado ou expirado. Gere outro no computador.","Code declined or expired. Generate another on the computer.","コードが拒否されたか期限切れです。パソコンで新しいコードを生成してください。"],
codeError:["Código inválido ou expirado.","Invalid or expired code.","コードが無効か期限切れです。"],modelError:["Escolha um modelo instalado no computador.","Choose a model installed on the computer.","パソコンにインストール済みのモデルを選んでください。"],
busy:["A conversa está ocupada. Aguarde a geração.","The chat is busy. Wait for generation to finish.","会話を処理中です。生成が終わるまでお待ちください。"],missing:["O item já não está disponível.","This item is no longer available.","この項目は利用できません。"],stale:["O histórico mudou. Atualize e tente novamente.","The history changed. Refresh and try again.","履歴が変更されました。更新して再試行してください。"],
format:["Arquivo inválido. Use PNG, JPEG, WebP ou texto UTF-8.","Invalid file. Use PNG, JPEG, WebP or UTF-8 text.","ファイルが無効です。PNG、JPEG、WebP、またはUTF-8テキストを使用してください。"],
too_large:["O limite de tamanho ou quantidade dos anexos foi atingido.","Attachment size or count limit reached.","添付ファイルのサイズまたは件数の上限に達しました。"],
uncertain:["Conexão interrompida. Confira o histórico antes de tentar novamente.","Connection interrupted. Check history before trying again.","接続が途切れました。再試行の前に履歴を確認してください。"],
yourTurn:["Sua vez. Você joga de brancas.","Your turn. You play White.","あなたの番です。白を操作します。"],modelTurn:["Modelo escolhendo um lance…","Model is choosing a move…","モデルが指し手を選んでいます…"],promotion:["Promoção","Promotion","昇格"],modelsInfo:["Modelos instalados","Installed models","インストール済みモデル"],
mateWhite:["Xeque-mate. Brancas venceram.","Checkmate. White wins.","チェックメイト。白の勝ちです。"],
mateBlack:["Xeque-mate. Pretas venceram.","Checkmate. Black wins.","チェックメイト。黒の勝ちです。"],draw:["Empate.","Draw.","引き分けです。"]
};

function preference(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback; } catch (_) { return fallback; }
}
function savePreference(key,value) {
  try { localStorage.setItem(key,value); } catch (_) { /* cookies still work */ }
}
let lang = preference("op-language", (navigator.language || "pt").slice(0,2));
if (!(lang in languages)) lang = "en";
let csrf = "", selected = 0, tab = "chats", state = null, revision = 0, latestKey = "";
let older = [], olderPossible = false, query = "", chatOffset = 0, generation = 0, pendingPair = 0;
let chessFrom = "", sendId = "", refreshing = 0, toastId = 0;
let startup = true;
const t = key => strings[key]?.[Object.keys(languages).indexOf(lang)] ?? key;

function label(key) {
  return {code:"codeError",model:"modelError",csrf:"auth",origin:"auth",offline:"uncertain"}[key] || key;
}
function say(key) {
  $("toast").textContent = t(label(key));
  $("toast").hidden = false;
  clearTimeout(toastId);
  toastId = setTimeout(() => { $("toast").hidden = true; }, 4500);
}
function element(tag, content="", classes="") {
  const e = document.createElement(tag);
  e.textContent = content;
  if (classes) e.className = classes;
  return e;
}
function button(key, click) {
  const e = element("button",t(key));
  e.type = "button";
  e.addEventListener("click",click);
  return e;
}
function setOptions(select, items, value) {
  select.replaceChildren(...items.map(([id,text]) => new Option(text,id)));
  if (items.some(([id]) => String(id) === String(value))) select.value = String(value);
}
function localize() {
  document.documentElement.lang = lang;
  for (const e of document.querySelectorAll("[data-t]")) e.textContent = t(e.dataset.t);
  for (const e of document.querySelectorAll("[data-placeholder]")) e.placeholder = t(e.dataset.placeholder);
  for (const e of document.querySelectorAll("[data-label]")) e.setAttribute("aria-label",t(e.dataset.label));
  for (const e of document.querySelectorAll(".language")) setOptions(e,Object.entries(languages),lang);
  setOptions($("theme"),["system","light","dark"].map(key => [key,t(key)]),preference("op-theme","system"));
  if (state) render();
}
const media = matchMedia("(prefers-color-scheme: dark)");
function theme() {
  const design = preference("op-theme","system");
  document.documentElement.dataset.theme = design === "system" ? (media.matches ? "dark" : "light") : design;
}
media.addEventListener?.("change",theme);
theme();
localize();

function uid() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2,"0")).join("");
}
async function api(path, body, signal) {
  const options = {cache:"no-store",credentials:"same-origin",signal};
  if (body !== undefined) {
    options.method = "POST";
    options.headers = csrf ? {"X-OP-CSRF":csrf} : {};
    if (body instanceof FormData) options.body = body;
    else {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
  }
  const response = await fetch("/api/"+path,options);
  const data = await response.json();
  if (!response.ok) {
    const e = new Error(data.error || "failed");
    e.status = response.status;
    throw e;
  }
  return data;
}
function fail(error) {
  if (error.status === 401) signedOut("auth");
  else say(error instanceof TypeError ? "uncertain" : error.message);
}
function signedOut(reason) {
  generation++;
  pendingPair++;
  csrf = "";
  selected = 0;
  state = null;
  older = [];
  latestKey = "";
  chatOffset = 0;
  query = "";
  $("search").value = "";
  $("prompt").value = "";
  $("upload").value = "";
  $("messages").replaceChildren();
  if ($("dialog").open) $("dialog").close();
  $("workspace").hidden = $("nav").hidden = true;
  $("pairing").hidden = $("pairForm").hidden = false;
  $("pairBack").hidden = true;
  $("pairStatus").textContent = reason ? t(reason) : "";
  $("connection").textContent = t("unpaired");
}
async function connect() {
  try {
    const session = await api("session");
    csrf = session.csrf;
    revision = session.revision;
    $("pairing").hidden = true;
    $("nav").hidden = $("workspace").hidden = false;
    const run = ++generation;
    if (startup) {
      startup = false;
      navigate("chats");
    }
    poll(run);
  } catch (error) {
    if (error.status === 401) signedOut();
    else {
      $("connection").textContent = t("offline");
      setTimeout(connect,2200);
    }
  }
}
const sleep = ms => new Promise(resolve => setTimeout(resolve,ms));
$("httpNotice").hidden = location.protocol !== "http:";
$("pairForm").addEventListener("submit",async event => {
  event.preventDefault();
  const values = new FormData(event.currentTarget);
  const action = ++pendingPair;
  try {
    await api("pair",{code:String(values.get("code")),name:String(values.get("device") || navigator.platform || "")});
    event.target.reset();
    $("pairForm").hidden = true;
    $("pairBack").hidden = false;
    $("pairStatus").textContent = t("waiting");
    while (action === pendingPair) {
      await sleep(1100);
      if (action !== pendingPair) return;
      const result = await api("claim",{});
      if (result.state === "ready") { await connect(); return; }
      if (result.state !== "waiting") { signedOut(result.state); return; }
    }
  } catch (error) {
    $("pairStatus").textContent = t(label(error instanceof TypeError ? "uncertain" : error.message));
    $("pairBack").hidden = $("pairForm").hidden = false;
  }
});
$("pairBack").addEventListener("click",() => signedOut());
async function poll(run) {
  let needsRefresh = true;
  while (generation === run && csrf) {
    try {
      if (document.hidden) { await sleep(1700); continue; }
      if (needsRefresh) await refresh();
      $("connection").textContent = t("connected");
      const result = await api("updates?since="+revision);
      if (generation !== run) return;
      needsRefresh = result.revision !== revision;
    } catch (error) {
      if (error.status === 401) { signedOut("auth"); return; }
      needsRefresh = true;
      $("connection").textContent = t("offline");
      await sleep(2400);
    }
  }
}
async function refresh() {
  const call = ++refreshing;
  const chat = selected;
  const url = new URLSearchParams({chat:String(chat),q:query,offset:String(chatOffset)});
  const data = await api("state?"+url);
  if (call !== refreshing || chat !== selected || !csrf) return;
  revision = data.revision;
  if (chat && !data.chat) {
    selected = 0;
    older = [];
  } else if (data.chat && state?.chat?.id === chat && data.chat.history_revision !== state.chat.history_revision) {
    older = [];
  }
  state = data;
  render();
}
function navigate(page) {
  tab = page;
  for (const id of ["sidebar","conversation","personas","games","settings"]) $(id).hidden = true;
  const wide = matchMedia("(min-width: 661px)").matches;
  if (page === "chats" || page === "conversation") {
    $("sidebar").hidden = !wide && page !== "chats";
    $("conversation").hidden = !wide && page !== "conversation";
  } else $(page).hidden = false;
  for (const item of document.querySelectorAll("[data-nav]")) {
    if (item.dataset.nav === page) item.setAttribute("aria-current","page");
    else item.removeAttribute("aria-current");
  }
  if (state) render();
}
for (const item of document.querySelectorAll("[data-nav]")) item.addEventListener("click",() => navigate(item.dataset.nav));
window.addEventListener("resize",() => navigate(tab));

function selectChat(id) {
  if (selected !== id) {
    older = [];
    latestKey = "";
    selected = id;
    $("prompt").value = "";
    $("upload").value = "";
    sendId = "";
    attachments();
  }
  navigate("conversation");
  refresh().catch(fail);
}
$("search").addEventListener("input",() => {
  query = $("search").value;
  chatOffset = 0;
  clearTimeout($("search").debounce);
  $("search").debounce = setTimeout(() => refresh().catch(fail),240);
});
$("moreChats").addEventListener("click",() => {
  chatOffset = state?.chat_more ? chatOffset + 100 : 0;
  refresh().catch(fail);
});

function formField(name, key, type="text", value="", items=[]) {
  const container = element("label");
  const control = document.createElement(type === "select" ? "select" : type === "textarea" ? "textarea" : "input");
  if (!["select","textarea"].includes(type)) control.type = type;
  control.name = name;
  if (type === "select") setOptions(control,items,value);
  else if (type === "checkbox") control.checked = Boolean(value);
  else if (type !== "file") control.value = value || "";
  if (type === "file") control.accept = "image/png,image/jpeg,image/webp";
  container.append(element("span",t(key)),control);
  return container;
}
function dialog(key, fields, handler) {
  $("dialogTitle").textContent = t(key);
  $("fields").replaceChildren(...fields);
  $("dialogStatus").textContent = "";
  $("apply").disabled = false;
  $("dialogForm").onsubmit = async event => {
    if (event.submitter?.value !== "apply") return;
    event.preventDefault();
    $("apply").disabled = true;
    try {
      await handler(new FormData(event.target));
      $("dialog").close();
    } catch (error) {
      if (error.status === 401) return signedOut("auth");
      $("dialogStatus").textContent = t(label(error instanceof TypeError ? "uncertain" : error.message));
      $("apply").disabled = false;
    }
  };
  if (!$("dialog").open) $("dialog").showModal();
}
async function action(name, values, files=[], refreshAfter=true) {
  if (!values.request) values.request = uid();
  let body = values;
  if (files.length) {
    body = new FormData();
    body.append("data",JSON.stringify(values));
    for (const file of files) body.append("files",file);
  }
  const result = await api("action/"+name,body);
  if (refreshAfter) refresh().catch(fail);
  return result;
}
const models = () => (state?.models || []).map(model => [model,model]);
const mascotEnabled = () => preference("op-mascot","no") === "yes";
function newConversation(persona="") {
  const options = [["",t("blank")]];
  if (mascotEnabled()) options.push(["official",t("official")]);
  options.push(...(state?.personas || []).map(p => [p.id,p.name]));
  const chosenModel = state?.personas.find(p => String(p.id) === String(persona))?.model;
  const personaField = formField("persona","persona","select",persona,options);
  const modelField = formField("model","model","select",chosenModel,models());
  personaField.querySelector("select").addEventListener("change",event => {
    const chosen = state?.personas.find(p => String(p.id) === event.target.value)?.model;
    if (models().some(([value]) => value === chosen)) modelField.querySelector("select").value = chosen;
  });
  dialog("newChat",[formField("title","title"),personaField,modelField],async form => {
    const data = await action("create",Object.fromEntries(form),[],false);
    selectChat(data.chat);
  });
}
$("newChat").addEventListener("click",() => newConversation());
$("mascotChat").addEventListener("click",() => newConversation("official"));

$("chatMenu").addEventListener("click",() => {
  const chat = state?.chat;
  if (!chat) return;
  const options = [
    button("rename",() => dialog("rename",[formField("title","title","text",chat.title)],form =>
      action("rename",{chat:chat.id,title:form.get("title")}))),
    button("model",() => dialog("model",[formField("model","model","select",chat.model,models())],form =>
      action("model",{chat:chat.id,model:form.get("model")}))),
    button("reset",() => dialog("reset",[element("p",t("resetConfirm")),formField("memory","memory","checkbox")],form =>
      action("reset",{chat:chat.id,clear_memory:form.has("memory")}))),
    button("deleteChat",() => dialog("deleteChat",[element("p",t("deleteConfirm"))],() => action("delete",{chat:chat.id})))
  ];
  dialog("chatActions",options,async () => {});
});

function attachments() { $("fileCount").textContent = $("upload").files.length ? $("upload").files.length+" "+t("files") : ""; }
$("prompt").addEventListener("input",() => { sendId = ""; });
$("upload").addEventListener("change",() => { sendId = ""; attachments(); });
$("composer").addEventListener("submit",async event => {
  event.preventDefault();
  const files = Array.from($("upload").files);
  const text = $("prompt").value;
  const chat = selected;
  if (!chat || !(text.trim() || files.length)) return;
  if (files.length > 4) return say("too_large");
  const submit = event.submitter;
  if (submit) submit.disabled = true;
  try {
    sendId ||= uid();
    await action("send",{chat,text,request:sendId},files);
    if (selected === chat) {
      $("prompt").value = "";
      $("upload").value = "";
      sendId = "";
      attachments();
    }
  } catch (error) { fail(error); }
  finally { if (submit) submit.disabled = false; }
});
$("stop").addEventListener("click",() => action("stop",{chat:selected}).catch(fail));

// Markdown is rendered with text nodes and allowlisted elements only. No raw HTML or remote resources.
function inline(text, parent) {
  const pieces = text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*)/g);
  for (const part of pieces) {
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) parent.append(element("code",part.slice(1,-1)));
    else if (part.startsWith("**") && part.endsWith("**") && part.length > 4) parent.append(element("b",part.slice(2,-2)));
    else if (part.startsWith("*") && part.endsWith("*") && part.length > 2) parent.append(element("em",part.slice(1,-1)));
    else if (part) parent.append(document.createTextNode(part));
  }
}
function markdown(text, parent) {
  const lines = text.split(/\r?\n/);
  let code = null, paragraph = null, list = null;
  for (const line of lines) {
    if (/^\s*```/.test(line)) {
      if (code === null) code = [];
      else {
        const pre = element("pre");
        pre.append(element("code",code.join("\n")));
        parent.append(pre);
        code = null;
      }
      paragraph = list = null;
    } else if (code !== null) code.push(line);
    else if (!line.trim()) paragraph = list = null;
    else if (/^#{1,6} /.test(line)) {
      const heading = element("h2");
      inline(line.replace(/^#+ /,""),heading);
      parent.append(heading);
      paragraph = list = null;
    } else if (/^\s*[-*] /.test(line)) {
      if (!list) { list = element("ul"); parent.append(list); }
      const item = element("li");
      inline(line.replace(/^\s*[-*] /,""),item);
      list.append(item);
      paragraph = null;
    } else {
      if (!paragraph) { paragraph = element("p"); parent.append(paragraph); }
      else paragraph.append(document.createTextNode("\n"));
      inline(line,paragraph);
      list = null;
    }
  }
  if (code !== null) {
    const pre = element("pre");
    pre.append(element("code",code.join("\n")));
    parent.append(pre);
  }
}
async function copy(text) {
  if (navigator.clipboard?.writeText) {
    try { await navigator.clipboard.writeText(text); say("copied"); return; } catch (_) { /* use selection */ }
  }
  const control = document.createElement("textarea");
  control.value = text;
  control.readOnly = true;
  $("dialogTitle").textContent = t("copy");
  $("fields").replaceChildren(control);
  $("dialogStatus").textContent = "";
  $("dialogForm").onsubmit = null;
  $("apply").disabled = false;
  if (!$("dialog").open) $("dialog").showModal();
  control.focus();
  control.select();
}
function renderMessage(msg, isLast) {
  const chat = selected;
  const card = element("article","", "message "+msg.role);
  if (msg.context_reset) { card.textContent = t("resetMark"); return card; }
  card.append(element("strong",t(msg.role === "user" ? "you" : "assistant")+(msg.pinned ? " · "+t("pinned") : "")));
  markdown(msg.content,card);
  for (let i=0;i<msg.images;i++) {
    const img = document.createElement("img");
    img.src = "/api/asset/message/"+msg.id+"/"+i;
    img.alt = t("file");
    img.loading = "lazy";
    img.addEventListener("error",() => { img.hidden = true; });
    card.append(img);
  }
  const actions = element("nav");
  actions.append(button("copy",() => copy(msg.content)));
  if (msg.role === "assistant") {
    if (!msg.interrupted) actions.append(button(msg.pinned ? "unpin" : "pin",() =>
      action("pin",{chat,message:msg.id,pinned:!msg.pinned}).catch(fail)));
    if (isLast) actions.append(button("regenerate",() => action("regenerate",{chat,message:msg.id}).catch(fail)));
  } else actions.append(button("edit",() => dialog("edit",[element("p",t("branch")),
    formField("text","prompt","textarea",msg.content)], async form => {
    const result = await action("edit",{chat,message:msg.id,text:form.get("text")},[],false);
    selectChat(result.chat);
  })));
  actions.append(button("remove",() => dialog("remove",[element("p",t("removeConfirm"))],() =>
    action("remove",{chat,message:msg.id}))));
  card.append(actions);
  return card;
}
async function olderMessages() {
  try {
    const chat = selected;
    const first = (older[0] || state?.messages?.[0])?.id;
    if (!first) return;
    const previous = await api("state?chat="+chat+"&before="+first);
    if (chat !== selected || !previous.messages) return;
    older = [...previous.messages,...older];
    olderPossible = previous.more;
    latestKey = "";
    renderMessages(true);
  } catch (error) { fail(error); }
}
function renderMessages(keep=false) {
  if (!state?.chat) return;
  const messages = $("messages");
  const all = [...older,...state.messages];
  const unique = [...new Map(all.map(m => [m.id,m])).values()];
  const key = JSON.stringify([selected,lang,unique]);
  if (key === latestKey) return;
  latestKey = key;
  const scrollDelta = messages.scrollHeight - messages.scrollTop;
  messages.replaceChildren();
  if (older.length ? olderPossible : state.more) messages.append(button("more",olderMessages));
  for (const [index,msg] of unique.entries()) messages.append(renderMessage(msg,index === unique.length-1));
  messages.scrollTop = keep ? messages.scrollHeight-scrollDelta : messages.scrollHeight;
}
function editPersona(p={}) {
  dialog(p.id ? "editPersona" : "newPersona",[
    formField("name","name","text",p.name),
    formField("model","model","select",p.model,models()),
    formField("personality","personality","textarea",p.personality),
    formField("behavior","behavior","textarea",p.behavior),
    formField("style","style","textarea",p.style),
    formField("avatar","avatar","file")
  ],form => {
    const values = Object.fromEntries(form);
    const file = values.avatar;
    delete values.avatar;
    return action("persona",{...values,id:p.id || 0},file?.size ? [file] : []);
  });
}
$("newPersona").addEventListener("click",() => editPersona());

const symbols = {P:"♙",N:"♘",B:"♗",R:"♖",Q:"♕",K:"♔",p:"♟",n:"♞",b:"♝",r:"♜",q:"♛",k:"♚"};
$("newGame").addEventListener("click",() => action("chess_new",{model:$("chessModel").value}).catch(fail));
$("retryChess").addEventListener("click",() => action("chess_retry",{}).catch(fail));
function squareClick(square, legal, piece) {
  const moves = legal.filter(move => move.startsWith(chessFrom+square) && chessFrom);
  if (moves.length > 1) {
    dialog("promotion",[formField("move","promotion","select",moves[0],moves.map(m => [m,symbols[m.at(-1).toUpperCase()]]))],form =>
      action("chess_move",{move:form.get("move")}));
    return;
  }
  if (moves.length) {
    chessFrom = "";
    action("chess_move",{move:moves[0]}).catch(fail);
  } else chessFrom = legal.some(move => move.startsWith(square)) && piece ? square : "";
  renderChess();
}
function renderChess() {
  const game = state.game;
  const modelSelect = $("chessModel");
  const available = models();
  if (JSON.stringify(available.map(([id]) => id)) !== JSON.stringify(Array.from(modelSelect.options, o => o.value)))
    setOptions(modelSelect,available,game?.model || modelSelect.value);
  $("board").hidden = !game;
  $("retryChess").hidden = !game?.retry;
  $("newGame").disabled = !available.length || Boolean(game?.waiting);
  if (!game) return;
  const result = game.result.startsWith("Xeque-mate") ?
    (game.result.includes("pretas") ? "mateBlack" : "mateWhite") : "draw";
  $("chessStatus").textContent = t(game.result ? result : game.waiting ? "modelTurn" : game.retry ? "failed" : "yourTurn");
  const cells = game.fen.split(" ")[0].replaceAll("/","").replace(/[1-8]/g,n => " ".repeat(Number(n)));
  $("board").replaceChildren(...Array.from(cells,(piece,i) => {
    const x = i%8, y = Math.floor(i/8);
    const square = "abcdefgh"[x]+(8-y);
    const b = element("button",symbols[piece] || "",(x+y)%2 ? "dark" : "");
    b.setAttribute("aria-label",square+" "+(symbols[piece] || ""));
    if (square === chessFrom) b.classList.add("selected");
    if (chessFrom && game.legal.some(m => m.startsWith(chessFrom+square))) b.classList.add("target");
    b.addEventListener("click",() => squareClick(square,game.legal,piece.trim()));
    return b;
  }));
}

function render() {
  $("chats").replaceChildren(...state.chats.map(chat => {
    const entry = element("li");
    const link = element("button",chat.title);
    if (chat.id === selected) link.setAttribute("aria-current","page");
    link.addEventListener("click",() => selectChat(chat.id));
    entry.append(link);
    return entry;
  }));
  $("moreChats").hidden = !state.chat_more && !chatOffset;
  $("moreChats").textContent = t(state.chat_more ? "more" : "back");
  $("empty").hidden = Boolean(state.chat);
  $("chatPane").hidden = !state.chat;
  $("showMascot").checked = mascotEnabled();
  $("motion").checked = preference("op-motion",state.animated ? "yes" : "no") === "yes";
  $("mascot").hidden = !$("showMascot").checked;
  if (mascotEnabled() && !$("mascot").hasAttribute("src")) $("mascot").src = "/web/persona67.png";
  $("mascot").classList.toggle("motion",$("motion").checked);
  $("mascotChat").hidden = $("mascot").hidden;
  if (state.chat) {
    $("chatTitle").textContent = state.chat.title;
    const status = state.active === selected ? "running" : state.chat.status;
    const details = status && status !== "ready" ? " · "+t(status) : "";
    const rate = state.chat.rate != null ? " · "+state.chat.rate+" tok/s" : "";
    $("generation").textContent = state.chat.model + rate + details;
    $("stop").hidden = !state.chat.can_stop;
    renderMessages();
  }
  const personas = mascotEnabled() ? [{id:"official",name:t("official")},...state.personas] : state.personas;
  $("personaList").replaceChildren(...personas.map(p => {
    const line = element("li","","persona-row");
    if (p.avatar) {
      const avatar = document.createElement("img");
      avatar.src = "/api/asset/persona/"+p.id+"/0";
      avatar.width = avatar.height = 30;
      avatar.loading = "lazy";
      avatar.alt = "";
      avatar.addEventListener("error",() => { avatar.hidden = true; });
      line.append(avatar);
    }
    line.append(element("strong",p.name),button("startPersona",() => newConversation(p.id)));
    if (p.id !== "official") line.append(button("editPersona",() => editPersona(p)));
    return line;
  }));
  $("modelsInfo").textContent = t("modelsInfo")+" · "+state.models.join(", ");
  renderChess();
}
for (const e of document.querySelectorAll(".language")) e.addEventListener("change",() => {
  lang = e.value;
  savePreference("op-language",lang);
  localize();
});
$("theme").addEventListener("change",() => { savePreference("op-theme",$("theme").value); theme(); });
$("showMascot").addEventListener("change",() => { savePreference("op-mascot",$("showMascot").checked ? "yes" : "no"); render(); });
$("motion").addEventListener("change",() => { savePreference("op-motion",$("motion").checked ? "yes" : "no"); render(); });
$("logout").addEventListener("click",async () => {
  try { await api("logout",{}); signedOut(); } catch (error) { fail(error); }
});
if (window.isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(()=>{});
connect();
