# OPENpersona.ia

[Português](README.md) · [English](README.en.md) · [日本語](README.ja.md)

A desktop app for creating personas and chatting with AI models running locally through [Ollama](https://ollama.com/).

## Requirements

- Linux, 64-bit Windows 10 22H2, or Windows 11 with [Ollama](https://ollama.com/download) installed and running
- Python 3.10 or later

## Windows

1. Install [64-bit Python 3.12](https://www.python.org/downloads/) with the `py` launcher and [Ollama for Windows](https://ollama.com/download/windows).
2. Open the `openpersona-ia` folder and run `iniciar-windows.cmd`. On first run it installs dependencies in `.venv`.
3. Use **Manage models** or run `ollama pull qwen3.5:2b` in a terminal. The app uses `http://127.0.0.1:11434`.

Run `build-windows.cmd` on Windows to build `dist\OPENpersona.ia\OPENpersona.ia.exe`. Keep the whole folder when copying the executable. Python and Qt are bundled. Install Ollama and its models separately.

Speech uses voices installed in Windows. Add voice packs in **Settings → Time & language**. Use a full backup to move chats and attachments between Linux and Windows.

## Installation · Linux

### Graphical installer

Download and extract the repository ZIP from GitHub. Open the `openpersona-ia` folder, install Python 3.10+ with `venv` and either Zenity or KDialog, then run:

```bash
python3 instalar-linux.py
```

The installer creates an isolated environment for your account and adds **OPENpersona.ia** to the app menu. Install and start Ollama separately. To reinstall from newer sources, run the installer from the newly extracted folder. It replaces the shortcut after a successful installation and keeps previous installations under `openpersona-ia/instalacoes` in `$XDG_DATA_HOME` (usually `~/.local/share`).

Open **Tools → Updates** to check GitHub for stable releases tagged `openpersona-vX.Y.Z`, such as `openpersona-v0.2.0`. **View changes on main** opens the commit history.

### Terminal installation

```bash
git clone https://github.com/Francis403-67/coisas-que-eu-programei.git
cd coisas-que-eu-programei/openpersona-ia
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
```

Download a chat model with Ollama:

```bash
ollama pull qwen3.5:2b
```

To analyze images, use a model with vision support:

```bash
ollama pull qwen3-vl:4b
```

## Run the app · Linux

```bash
./openpersona-ia
```

You can also run the installed command `openpersona-ia`. On the welcome screen, select **Manage models** to download a model, or **Create chat** if one is already installed.

## Interface language

Open **Tools → Interface language**, choose Portuguese, English, or Japanese, and reopen the app. Existing chat content stays in its original language.

## Features

- Built-in personas and a library for saving, duplicating, and reusing persona settings in new chats. You can set a preferred model for each persona.
- Local SQLite history, favorites, and search across or within chats.
- Markdown replies with actions to copy, listen, and copy code. Regenerating a reply keeps the previous version until the new one completes successfully.
- Image attachments with thumbnails and individual removal. Choose files, paste an image, or drag files into the message field. Chats can be exported as Markdown or plain text.
- Read replies aloud using installed voices. Set a voice per persona or enable automatic reading.
- **Ask AI** offers shortcuts to summarize, explain more clearly, or give an example. **Create branch** opens another chat with the history up to the selected reply.
- Use **Ask AI** to pin or unpin a completed response. Select it under **Chat → Pinned responses** to return to it, even after restarting the app.
- Simple mode keeps the chat list, model selector, and conversation area in view.
- Use **Chat → Hide chat** to hide a chat and **Hidden chats** to restore it. Use **Edit and resend** on a question to start a branch with the edited version.
- **Manage models** lists local models and shows size and progress during downloads. The prompt library, persona memory, tags, and projects help organize your work.

### Generation

Use **Stop generation** to interrupt a reply. If generation is interrupted or the connection drops, the text received so far stays in the history. Use **Continue** next to the latest reply or **Continue reply**, which is also available in simple mode. **Recover stalled replies** retries once in direct mode when reasoning repeats, reaches its limit, or ends without a reply. **Direct reply** asks Ollama to use direct mode from the start when the model supports it.

### Context and message deletion

Under **Chat → Reset persona behavior**, confirm to stop the current generation and start a fresh context with the persona's instructions. The reset marker is saved with the chat. Earlier messages remain visible and stay out of later generations. For a linked library persona, you can also clear the persistent memory shared by linked chats.

Use **Delete message** next to a question or reply to remove that item, delete from that point onward, or clear the chat while keeping its persona. The confirmation explains that previously exported backups retain earlier data. OP removes managed attachments once they have no remaining references. Stop the current generation before deleting messages.

### Light mode

Open **Tools → Light mode** to enable and customize the context and reply limits in tokens. A smaller context can save memory but gives the model access to less chat history. A lower reply limit can make replies end sooner.

### OpenPersona Adaptive

Open **Tools → OpenPersona Adaptive** to see CPU, RAM, GPUs, VRAM and installed models. Availability depends on the operating system and driver. Detection runs in the background when you open the dialog and on demand when Adaptive is enabled.

Enable Adaptive to choose **Economy**, **Balanced**, **Performance** or **Automatic**. Automatic estimates whether the model fits in available memory and adjusts context and reply limits. Leave the limits on **Recommended** or enter custom values. OP respects the model's known context capacity, Light mode and the model profile. Estimates vary by driver, model and context. OP suggests an installed model and you choose which one to use.

The preference applies to new chat and text-tool generations, is included in full backups and starts disabled. **Restore defaults** resets the dialog. Click **Apply** to save.

### Performance and research

Under **Tools → Performance**, **Free memory** unloads an idle model from Ollama. **Performance history** records time to first text, tokens per second, and peak VRAM when the driver reports it. On Linux, the **GPU monitor** also shows VRAM usage, GPU activity, and the context and token information Ollama reports.

Under **Tools → Research and writing**:

- **Draft and review** uses two personas to write and review a draft.
- **Lesson mode** alternates explanations, questions, and feedback on your answers.
- **Research notebook** collects pinned replies, supports notes, and links back to the chat.
- **Prompt comparison** applies different instructions to the same task.
- **Read local PDFs** answers using excerpts from a PDF with selectable text and cites the pages it used.

### Appearance

Open **Tools → Appearance** to choose from Follow system, Light, Dark, Midnight, Sepia, and Forest. You can adjust the accent color, font, text size, spacing, and sidebar position. Background images have adjustable opacity and three fit options.

Changes appear as you make them. Select **Save**, **Cancel**, or **Restore defaults**.

### Persona 67

The mascot starts hidden. To enable it, open **Tools → Appearance → Extras → Mascot preferences**, select **Show mascot**, and confirm. In Mobile, open **Settings → Extras**.

**Persona 67**, nicknamed **Six Seven Kid**, appears on the home screen, in Getting started, in Games, on the loading screen and in **Tools → About OPENpersona.ia**. Click the mascot for shortcuts. To chat, choose **Persona 67 (official)** in the persona library or **Chat with Persona 67** in the mascot menu and select a local model. The conversation uses OpenPersona Guardian.

In **Mascot preferences**, set visibility, size, position and 2D or 3D display and choose whether the mascot appears in chat. In 3D, drag to rotate and scroll to zoom. You can try each animation, disable animations, or use the 15 FPS economy mode. The viewer uses OpenGL and falls back to a static image of the original model when 3D is unavailable. Animation pauses when the mascot is hidden or the window is minimized.

### OpenPersona Mobile

1. On the computer, open **Tools → OpenPersona Mobile**. Choose a private network address and port. For HTTPS, supply a certificate trusted by the phone and its PEM private key. The certificate must cover the IP address or hostname used to connect.
2. Select **Start server**, open the QR address on the phone and enter the temporary code. On the computer, select the request and choose **Approve device**. Use **Disconnect device** to revoke a session or **Stop server** to end access.
3. For a test on a trusted private network, you can allow **unencrypted local HTTP** and confirm the warning. The server starts disabled, and HTTP is never enabled automatically. With a private VPN such as Tailscale, use the interface address and keep pairing enabled.

The browser works with the visible chats in the desktop database. Editing a message creates a branch. Generation is shared, and the text is delivered after Guardian validation. Attach up to four PNG, JPEG or WebP images or UTF-8 TXT or Markdown files. Historical images and avatars are available when stored in the OP attachment directory. Personas created on the phone appear in the desktop library and backups. Sessions expire after up to eight hours and are revoked when the server stops.

Chess against Ollama is available on the web. Station Co-op, Museum of Lost Things, OpenPersona Society and model administration remain on desktop. Compatible browsers may offer PWA installation in secure contexts. The web app needs a connection to the computer to open chats and generate replies.

If Mobile opens on the PC but fails on the phone, check that both devices are on the same private network and that the browser uses the protocol and port shown in the panel. If the default port fails, stop the server, try another free port such as `8080`, and use the new QR code.

## Backups

**Export full backup** includes chats, attachments, the persona library, and voice and appearance preferences, including the background image. **Import backup** adds chats and personas and applies the preferences from the backup. Older backups can still restore chats and attachments.

## Games

Choose a **Difficulty** and select **New game** to apply it. In Chess, Easy gives the AI up to three randomly selected legal moves. Normal gives it every legal move, and Hard considers the player's next reply when shortlisting moves.

Open **Games → Chess** to play against a local Ollama model. Choose the model, then use **Play as** and **New game** to play as Black. Click a piece and then a highlighted square to move.

The board validates moves, including castling, promotion, and en passant. The model receives the current position and legal moves. If it returns an invalid move, select **Retry move**. The game stays available while the app is open.

In **Games → Station Co-op**, match the symbol on your map with the color reported by your AI copilot to open three passages and find the exit. Each sector has 4 doors on Easy, 9 on Normal, or 16 on Hard, with 2, 3, or 4 distinct shapes and colors respectively. The copilot’s chance of reporting the wrong color in each sector is 0% on Easy, 25% on Normal, and 50% on Hard. The game reveals the lie when you open the correct door.

In **Games → Museum of Lost Things**, choose one of three cases and ask the local AI witness up to seven questions on Easy, five on Normal, or three on Hard. Use the clues to identify the object and room in one guess.

In Chess, use **Invite persona** to choose a saved persona or chat. The persona can review the whole match once it ends. In **Tic-tac-toe**, play three in a row against a local model. In **Gear Island**, take turns with the AI to build a machine by matching the symbols on its pieces.

### OpenPersona Society

In **Games**, open **OpenPersona Society** and choose **New society**. Set the seed, start with 5, 10, 15 or 20 residents, set the budget, and optionally include saved personas. Click the map or resident list to inspect people and buildings.

- **Observer** follows an autonomous city. **Mayor** builds on empty roadside plots, sets taxes and proposes investments. **Sandbox** can also adjust resources, add residents and trigger events.
- Python handles movement, needs, production, trade, elections and events. A single local model selects actions in JSON. **Economy**, **Balanced** and **Advanced** set a minimum interval between requests. Pausing cancels pending requests, and the city uses local rules if Ollama is unavailable.
- For conversations, the model chooses fictional city topics and the game builds short lines from current facts. The simulation keeps up to 40 residents, 160 events and 180 days of statistics.
- **Save** and **Load** use a local society database. **Manage saves** controls autosave, renaming, deletion, and JSON import or export.

## Tests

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

## Local data and privacy

Chats, preferences, and attachments are stored in `~/.local/share/chat-local/` on Linux and `%LOCALAPPDATA%\OPENpersona.ia` on Windows. Qt stores the interface language in the user settings. Messages go to the local Ollama service. The app does not use a remote API.

## Personalization

Use the advanced persona editor to set personality, behavior, and response style. Choose a GIF and enable **Animate avatar** to show it during the chat. The persona icon also appears beside each assistant response. Import or export JSON themes under **Tools → Appearance**. Use **Organize shortcuts** on the welcome screen to show, hide, or reorder shortcuts.

Local prompt extensions go in the `extensions` folder under the app data directory. For example, save `{"version":1,"name":"Review text","prompt":"Help me review this text."}` as a JSON file, then reopen the app.

## Responsible use

OPENpersona.ia is a customizable local AI tool for general uses such as conversation, study, and programming assistance. It is not intended to encourage illegal or harmful activity. Users are responsible for how they use the app and for following applicable laws.

### OpenPersona Guardian

Open **Tools → OpenPersona Guardian** to view active protections, local counts of corrected and blocked replies, and monitored behavior. You can clear the counters or use **Reset persona behavior** to start a fresh persona context.

Guardian adds priority rules to requests and checks text on the device before display, speech, or saving. When it detects a problem, it requests one new reply. If that attempt fails, the app shows a neutral notice. Protection also applies to game dialogue and Society's structured decisions. The counters store totals without retaining withheld text.

If a message consists solely of hostility directed at the persona, the chat can use a local de-escalating reply without consulting the model. The checks use language patterns and context. They can miss indirect abuse, slang, mixed languages, or unfamiliar phrasing, and may misread satire, fiction, or quotations. Responses appear after validation, which increases the time until text is visible. Existing chat histories are preserved.
