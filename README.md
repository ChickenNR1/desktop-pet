# Desktop Pet

A small pixel pet that lives on your Windows desktop. Say
"Hey pet, can you open Notepad?" or "Hey pixel, open Notepad" and it opens
the app.

This folder holds the code. The art goes in `assets/pet/` (see its README for
the file names and sizes).

## Meet the pets

Pick your pet in Settings, Sprite. Each one has a place it calls home.

We are introducing Chatty, at home on a mossy log in a green forest.

![Chatty, on a mossy log in a green forest](assets/pet/scenes/web/chatty.jpg)

We are introducing Deepfin, at home in a coral reef under water.

![Deepfin, in a coral reef under water](assets/pet/scenes/web/deepfin.jpg)

We are introducing Moony, at home in a meadow under a full moon.

![Moony, in a meadow under a full moon](assets/pet/scenes/web/moony.jpg)

We are introducing Vibey, at home on a basalt ledge by a lava river.

![Vibey, on a basalt ledge by a lava river](assets/pet/scenes/web/vibey.jpg)

We are introducing Snowy, at home on a ridge in snowy mountains.

![Snowy, on a ridge in snowy mountains](assets/pet/scenes/web/snowy.jpg)

## Run

```bash
python run_pet.py
```

No extra packages are needed for the pet itself. The voice part in `voice/`
has its own setup (run `python -m voice.setup_models` once if its models are
missing).

If the console says `Voice: off (No module named ...)`, that Python has no
voice packages. The line under it shows the exact `pip install` command.
You can also start the pet with `py -3.15 run_pet.py`, which uses a Python
that has the packages on this PC.

To run without a console window, use `pythonw run_pet.py`.

If the PNG sheets are not in `assets/pet/` yet, the pet draws a simple
placeholder so the code still runs. Drop the real sheets in and restart.

Options:

| Flag | Effect |
| --- | --- |
| `--no-voice` | Do not open the microphone |
| `--no-server` | Do not start the local text bridge |
| `--smoke-test` | Show the window briefly and self-check |
| `--list-commands` | Print every command and exit |

## Throw the pet

Hold the left mouse button on the pet and move. When you let go, the pet keeps
your speed: it flies, falls, bounces off the screen edges and the floor, and
then settles. A plain drop falls straight down. A click without moving makes it
say hi.

The physics lives in `pet/physics.py`. The numbers for gravity, the bounce and
the throw are at the top of that file.

## Size

Hold **Ctrl** and turn the **mouse wheel** over the pet to make it bigger or
smaller. The pet keeps its feet in place. The size is saved in `config.json`
(`scale`), so the pet starts at that size next time. The right click menu also
has **Bigger**, **Smaller** and **Normal size**.

## Sprite and settings

Right click the pet and choose **Settings...**. The window lists the built-in
drawn pet (Original) and every folder under `assets/pet/` that holds sheets,
and shows a preview next to the list.

- **Use now** changes the pet at once.
- **Set as standard** also writes the name to `config.json`, so the pet starts
  with that sprite next time. The list shows the standard one with `*`.
- Original is the pet that is drawn in code. It needs no PNG files.

A pet folder needs `idle-sheet.png`, `walk-sheet.png` and `sleep-sheet.png`.
A missing `drag-sheet.png` reuses its idle art.

## Settings

Right click the pet and choose **Settings...**. The window has four tabs:

- **Sprite**: pick the art, see a preview, use it now or set it as standard.
- **Behavior**: the microphone, chat mode, wandering, always on top, the
  follow-up listen, the speech log, and the sleep time.
- **Brainy**: connect an AI service with an API key.
- **Update**: the version of this copy, the update address, and a check now.

The same values are in `config.json`:

| Key | Default | Meaning |
| --- | --- | --- |
| `pet_name` | `"pet, pixel"` | The names in the wake phrase (comma list) |
| `port` | `8765` | Port for the voice bridge |
| `require_wake_word` | `true` | If false, "open X" works without the name |
| `follow_up_seconds` | `10` | Time to accept "open X" after "Hey pet" |
| `answer_follow_up` | `true` | Listen once more after the pet answers |
| `answer_follow_up_seconds` | `2` | How long to wait for that follow-up to start |
| `learning_log` | `true` | Save speech notes for each voice profile |
| `sleep_after_seconds` | `90` | Idle time before the pet sleeps |
| `wander` | `true` | Let the pet walk around by itself |
| `always_on_top` | `true` | Keep the pet above other windows |
| `sprite` | `""` | Sprite to draw: a folder name in `assets/pet/`; empty means the built-in pet |
| `scale` | `1.0` | Pet size. 1.0 is normal, 0.5 is half, 2.0 is double. Range 0.4 to 2.5 |
| `chat_mode` | `false` | Answer plain talk, not only commands |
| `brainy_mode` | `false` | Let an AI plan the jobs and run them |
| `ai_provider` | `"freebuff"` | `freebuff2api`, `freebuff`, `gemini`, `groq`, `openrouter`, `ollama` or `custom` |
| `ai_base_url` | `""` | Service URL. Empty uses the provider default |
| `ai_model` | `""` | Model name. Empty uses the provider default |
| `ai_api_key` | `""` | Your API key, saved as plain text |
| `update_check` | `true` | Look for a newer version when the pet starts |
| `update_url` | `""` | Address of the update file (`update.json`) |
| `update_skipped` | `""` | The version you answered **Later** to |

`pet_name` must match `wake_word` in `voice/config.json`. Both accept a comma
list, so "hey pet" and "hey pixel" both work. The voice code checks the wake
word first, then sends the rest of the sentence here.

## Launcher

`launcher_app.py` is the first window a person sees. It has one big Install
button:

- it copies `DesktopPet.exe` to `%LOCALAPPDATA%\Programs\DesktopPet`,
- it writes the settings and downloads the voice files, one file at a time,
  with a progress bar,
- it makes `Desktop Pet.lnk` on the desktop and in the Start menu, with the
  pet's face as the icon,
- it can add the pet to the Startup folder when the box is ticked.

After the install the same window is a small control panel: Start, Open
folder, Check for updates, Remove. Remove asks first, then deletes the
shortcuts, the program, the voice files and the settings.

The launcher never starts the pet by itself. People find that suspicious.

Paths follow `PET_INSTALL_DIR`, `PET_HOME` and `USERPROFILE`, so a test can
use a temp folder. `python tools/shots_launcher.py` draws the window in three
states and saves the pictures in `screenshots/`.

## Suggestion box

Settings has a **Suggest** tab. A person writes a note and presses **Send**. The
note goes to the site (`/api/suggest`) and the site keeps it in a small
database (D1).

The **Inbox** under the note is for the owner only. It reads the notes with the
owner key in `config.json` (`suggest_key`). The owner key is not in the public
download: the first start of a new copy clears it, and `tools/package.py`
stops if the key is in a file. The site keeps the key as the secret
`SUGGEST_KEY`.

A person can also write a note on the site: `/suggest`.

## Microphone

Open **Settings**, then **Behavior**. The **Microphone** list shows every
device that can record, and **System default** at the top. Pick one and press
**Use this microphone**. The pet opens it at once; a restart is not needed.
If the device does not open, the pet goes back to the old one and says so.
The choice is saved in `voice/config.json` as `microphone` (part of the name)
and `input_device_index`.

The list comes from the sound system. Plug in a headset, reopen the settings
window, and the headset is in the list.

## Follow-up and speech notes

After the pet answers, it listens one more time without the wake word. You can
add a sentence such as "and open YouTube". It waits two seconds for the start
of that sentence. If it hears nothing clear, it stops and waits for the wake
word again. At most three follow-ups run in one exchange. You can change the
wait in **Settings**, **Behavior**, or with `answer_follow_up_seconds`.

When `learning_log` is on, the pet writes one line for each sentence it hears.
The line goes to the saved voice profile, for example
`voice/profiles/luis.learning.jsonl`. It holds the heard words, the language,
how sure it was that the voice is yours, and how the pet answered. It also
marks the sentence as clear, rough, or not understood. Look at the notes with:

```
python -m voice.learn
python -m voice.learn --profile Luis --last
```

The notes are local, and you can turn them off in **Settings**, **Behavior**.
They help you find the words that the speech to text often misses.

## Brainy mode

Brainy mode gives the pet an AI brain. When the pet cannot do a sentence with
its own commands, it sends the sentence to an AI service. The AI answers the
question, or sends back a short list of pet commands. The pet runs them in
order and sends the results back, so the AI can plan the next step.

1. Right click the pet and choose **Settings...**.
2. Open the **Brainy** tab.
3. Pick a service and press **Get a key**. Paste the key in the API key field.
4. Press **Test**. The status line shows the models your key can use.
5. Tick **Let an AI plan and do what I ask** and press **Save brainy**.

The pet saves the key as plain text in `config.json`. Use a key made for this
and keep the file to yourself.

A free Gemini key from Google AI Studio is separate from Freebuff. It has its
own free limit and does not use Freebuff hours. In the **Brainy** tab pick
**Google Gemini**, press **Get a key**, paste the key and press **Test**.
The default model is `gemini-3.5-flash-lite`, a small and fast model.

Services: Freebuff account (key from freebuff.com/account/api), Freebuff2API
on this PC (no key), Google Gemini (free key), Groq (free key), OpenRouter,
Ollama on this PC (no key), and any other OpenAI compatible service with a
base URL.

The Freebuff key is a Developer API key. Freebuff bills it to your account.
It is not the free chat plan of the Freebuff app.

### Freebuff2API on this PC

Freebuff2API turns a Freebuff CLI login into an OpenAI compatible server on
this PC. The pet uses it without a key.

1. Start `tools\start_freebuff2api.cmd` and keep the window open.
2. In **Settings**, then **Brainy**, pick **Freebuff2API on this PC**.
3. Press **Test**. It lists the model of the proxy.
4. Tick the box and press **Save brainy**.

The server is in `%LOCALAPPDATA%\Freebuff2API\` and listens on port 8790.
It uses the Freebuff CLI token of this PC. It is not an official Freebuff
API. The free pool has a daily limit. When the pool is empty, the pet says
the service is busy. Start the server again after the limit resets.

A server on this PC needs no key. Pick **Other**, set the base URL and the
model name. This works with Ollama, LM Studio or any local OpenAI compatible
proxy that you run yourself.

Say "brainy mode on" or "brainy mode off" to switch it by voice.

Brainy mode can plan any command from the list below, in order. For example:
"open Discord, wait two seconds, type I will be there in 10 minutes, press
enter". The pet cannot see the screen: it types into the window that has the
focus and clicks where the mouse is. Check the result on your screen. Plans
that shut down, lock, sign out, sleep, hibernate or close everything are
refused unless you say those words in the same sentence.

## Updates

The pet checks for a newer version a few seconds after it starts, and again
every six hours. When a newer one is found, a small window shows the two
versions, for example `V1.4 -> V1.5`. The button **What changed** opens the
list of changes. **Download** opens the link, and **Later** closes the window
and keeps that same version quiet.

The check reads one small file on a web page. Its shape is in
`update.example.json`:

```json
{"version": "1.5", "download": "https://.../desktop-pet-1.5.zip",
 "page": "https://github.com/you/desktop-pet", "notes": ["One change."]}
```

Put the address of that file in **Settings**, **Update**, **Update address**.
Without an address the pet does not check anything.

The public download is a small site: `https://desktop-pet-download-3iz4pk.freebuff.site/`.
The app zip is too large for the site, so it lives in a GitHub release:
`https://github.com/ChickenNR1/desktop-pet/releases`. The code is in that
repo too. The site page links to both release files.
The site folder is `web/`. Its update file is `web/public/update.js`, and the
pet reads it at
`https://desktop-pet-download-3iz4pk.freebuff.site/update.js`. A site serves a
`.json` file as a download, so the file ends in `.js` and holds
`window.PET_UPDATE = {...};`. The pet reads the JSON inside it.

To publish a new version:

1. Write the new number and notes in `version.json`.
2. Run `python tools/package.py` for the source zip.
3. Run `python tools/build_app.py` for the app zip.
4. Make a GitHub release `v<version>` and upload both zips.
5. Run `python web/scripts/make_update_json.py` and deploy `web/` again.

To release a version:

1. Write the new number and the notes in `version.json`.
2. Run `python tools/package.py`.
3. Upload the zip from `dist/` and a small `update.json` with the same number,
   the notes and the download link.

This copy is `1.4`. The check compares the numbers, so `1.10` is newer than
`1.9`.

## The app for people without Python

```bash
python tools/build_app.py
```

This makes `app_out/DesktopPet-<version>-Windows.zip` (about 126 MB). It holds
two single-file programs and the start guide. No Python is needed on the new
PC. PyInstaller must be installed.

- `DesktopPet.exe` starts the pet without a console.
- `Launcher.exe` installs the pet: it copies the program to
  `%LOCALAPPDATA%\Programs\DesktopPet`, downloads the voice files once (1.4 GB,
  in parts, and it can continue after a break), and makes a desktop and Start
  menu shortcut. It does not start the pet by itself: the window tells the
  person to open it from the desktop.

The build copies no `config.json`, so no API key ships. A new user gets
their own files in `%USERPROFILE%\DesktopPet`. `PET_HOME` points at another
folder, which the tests use.

The app has no console, so it logs to `<PET_HOME>\logs\pet.log`. Settings,
Voice shows the state of the voice files and where `config.json` lives.

## Make a public download

```bash
python tools/package.py
python tools/package.py --check
```

The first command writes `dist/desktop-pet-<version>.zip`. The second one only
looks for personal data and writes nothing. The zip holds the code, the art,
the docs and the example settings. It leaves out:

- `config.json`, because the real one holds your API key and your address.
- `voice/config.json`, because it can name your microphone.
- `logs/`, `data/`, `voice/profiles/` and the saved voices.
- `voice/models/` (about 1.7 GB). Each user runs
  `python -m voice.setup_models` once.
- `assets/pet/concepts/`, the design sheet, and the pictures on your desktop.

Before it packs anything, the script reads every text file and stops if it
finds an API key, a Windows user path or an email address. On a fresh copy the
pet writes its own `config.json` on the first start, with an empty key.

## Commands

Say "Hey pixel" and then one or more commands. Join them with "and":

- "open Brave and open YouTube" opens Brave, then a YouTube tab in Brave.
- "open Notepad and Calculator" opens both.
- "open YouTube and Gmail" opens both pages in the default browser.
- "open YouTube in Firefox" uses Firefox.
- "open Brave and search for cats" searches in Brave.
- "open Downloads", "open Settings", "open Task Manager".
- "open Elden Ring" starts a Steam game.
- "open YouTube", "open Gmail", "open GitHub", ... open websites.
- "close Steam", "close Notepad", "close it".
- "close everything", "close all apps", "close all browsers".
- "close everything except Brave and Spotify" keeps those open.
- "fullscreen Brave", "maximize Notepad", "minimize Spotify", "restore Brave".
- "fullscreen YouTube" opens YouTube if needed, then makes it fullscreen.
- "maximize YouTube", "focus GitHub", "close YouTube" (closes the tab).
- "unfullscreen Brave", "hide Spotify", "minimize everything".
- "snap left", "snap right", "next tab", "new window", "private window", "scroll down".
- "mute", "volume up", "next song", "play pause".
- "screenshot", "lock", "show desktop", "task view".
- "save", "copy", "paste", "new tab", "close tab", "zoom in".
- "what time is it", "battery", "disk space", "ip address".
- "shut down", "restart", "cancel shutdown", "sleep computer", "hibernate".

### Timers and notes

- "set a timer for 5 minutes", "set a 10 minute timer", "remind me to stretch in 10 minutes".
- "list timers", "cancel the timer". The pet speaks when a timer ends.
- "take a note buy milk", "read my notes", "clear my notes".
  Notes are in `data/notes.json`.

### Sound and light

- "volume to 40", "what is the volume", "volume up by 10".
- "brightness 70", "brighter", "dimmer", "what is the brightness".
- "dark mode on", "light mode".

### Clipboard and files

- "what is on my clipboard", "copy hello world to clipboard", "clear the clipboard".
- "empty recycle bin", "create folder projects".

### PC information

- "cpu usage", "memory usage", "uptime", "wifi name", "system info".

### Routines

- "work mode", "gaming mode", "movie mode", "bed mode", "study mode", "chill mode".

### Mouse, keyboard and layout

- "type hello world", "click", "double click", "move mouse to center".
- "tile windows", "move window to other screen", "record screen".

### Fun and maths

- "roll a dice", "flip a coin", "random number between 1 and 100".
- "tell me a joke", "compliment me", "rock paper scissors".
- "calculate 5 times 3", "what is 20 percent of 50".

### Chat and help

- "let's chat" turns chat mode on; "stop chatting" turns it off.
  In chat mode the pet answers simple talk such as "how are you".
- "help" lists the command groups; "help timers" shows examples for one group.
- "be quiet" stops the voice.

Run `python -m pet --list-commands` to print the full list.

An installed app wins over a website with the same name (Discord, Spotify,
Steam). The site list is in `pet/sites.py`; add your own there.

### Names heard wrong

The microphone sometimes writes another word: "close steam" arrives as
"close seem" or "close seam". When the pet cannot find a name, it looks at
what has a window, what is running, what is installed, the Steam games, the
sites and the built-in names. It scores each one against the heard word, by
letters and by the frame of the word ("seem" and "steam" share s-t-m).

- It uses the closest name only when it is clearly ahead of the others.
- A short word must match better than a long one.
- A name that is open on screen wins over an app that is only installed.
- The answer says what it heard: "I heard seem. Would close Steam."
- A real name is never replaced by a guess, because the guess runs only when
the normal lookup found nothing.

The code is in `pet/guesses.py`. The cutoffs are at the top of that file.

## How the voice part connects

`pet/__main__.py` makes one `voice.Voice(on_command=..., on_wake=...)` and
starts it. The command callback gets `{"text": "...", ...}` after the wake
word, and the text goes to the dispatcher. No wake word is needed at that
point, because the voice code already heard it.

If the voice import or setup fails, the pet still runs. A message says why.

## Text bridge

Other agents can send the final transcript over HTTP:

```
POST http://127.0.0.1:8765/command
Content-Type: application/json

{"text": "Hey pixel, can you open notepad?"}
```

Answer:

```json
{"handled": true, "ok": true, "message": "Opening Notepad.", "app": "Notepad"}
```

- `handled` is false when the sentence is not for the pet.
- `ok` is false when the pet understood but could not open the app.
- `"force": true` skips the wake word.
- A plain text body also works. It is used as the transcript.
- `GET /health` answers `{"ok": true, "pet": "pet"}`.

The pet shows the `message` in a speech bubble.

## Test without speaking

```bash
python -m pet --text "hey pet can you open notepad" --dry-run
python -m pet --smoke-test
```

## How an app name is found

1. Built-in names: notepad, calculator, paint, explorer, cmd, powershell,
   terminal, task manager, settings, store, camera, photos, clock, folders,
   and Windows panels (device manager, services, ...).
2. Start Menu, desktop and taskbar shortcuts: exact name first, then partial.
3. Known install paths: Brave, Chrome, Firefox, Edge, Steam, VS Code.
4. Steam games from the Steam library.
5. Websites from `pet/sites.py` (YouTube, Gmail, GitHub, Netflix, ...).
6. Nothing found: the pet answers "I cannot find X."

Phrases like "open the calculator app" or "open up spotify" also work.

If a name sounds close to an app that is open or installed, the pet uses
that app. For example "close seem" closes Steam.

<sub>Made with Buffy, a human didn't verify it yet</sub>
