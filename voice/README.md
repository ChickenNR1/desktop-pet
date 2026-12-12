# Pet voice: speech, wake word, who is talking

The pet's mouth and ears. All local, on the CPU. No API key.

| Part | Model | What it does |
| --- | --- | --- |
| English speech | Kokoro 82M (54 voices) | Natural voice. Short pauses and small speed changes so lines do not sound flat. |
| German speech | Supertonic 3 (10 voices) | Kokoro has no German. Supertonic does, at 44.1 kHz. |
| Wake word | Zipformer KWS, 3.3M | Hears "hey pet", then listens for one command. Works with any phrase. |
| Speaker ID | NVIDIA TitaNet small | Tells you apart from other people, after a 30 second setup. |
| Speech to text | Parakeet TDT 0.6B, int8 | Turns the command into words. 25 European languages, fast on the CPU. Whisper stays as the fallback. |

## Setup, once

```bash
python -m pip install -r voice/requirements.txt
python -m voice.setup_models
python -m voice.test_voice      # offline check, no mic needed
```

Models land in `voice/models/` (~1.5 GB). They are git ignored.

## Use it in the pet

```python
from voice import Voice

def on_command(result):
    # result = {"text": "...", "speaker": "owner", "score": 0.71, ...}
    print(result["speaker"], "said", result["text"])
    if result["speaker"] == "owner":
        pet.say("Okay, on it!", "happy")
    else:
        pet.say_line("guest")

pet = Voice(on_command=on_command)
pet.start()                     # loads models in the background
pet.greet()                     # "Hey, you're back!"
pet.say("It's cold in here.", "neutral")
pet.say_line("idle")            # random line from voice/lines.py

pet.is_speaking()               # for the mouth animation
pet.is_listening                # True while it records a command
pet.stop()                      # stop talking now
pet.shutdown()
```

Everything is safe to call from the main loop. Speech runs in its own
thread, so the pet never freezes.

The mic pauses by itself while the pet talks, so it does not hear itself.

## German

Kokoro speaks English only. German uses Supertonic 3. By default the pet
picks the language from what you say:

```json
"language": "auto",
"voice": "af_heart",
```

`auto` reads the language of your command from the words it heard and
answers in that language. Both voices stay in memory, so the switch is
instant. The lines come from `voice/lines.py` or `voice/lines_de.py`.

Parakeet hears the words in any of its 25 languages. The language is then
guessed from common words (the, open / der, bitte, öffne) and umlauts.

`voice` is the English Kokoro name. For German it is a number from `0` to
`9`; write it as `"voice": "0"` if you want to pin a German voice.

Pin one language instead:

```json
"language": "de",
```

```bash
python -m voice.test_voice --lang auto   # check the automatic switch
python -m voice.test_voice --lang de     # check German only
```

The command words in the pet app ("open notepad") and its bubble texts are
still English. A German command is understood and spoken back in German, but
the app itself does not know German app names yet.

The wake word stays English on purpose: the wake word model is English. A
German phrase with umlauts cannot be built, and "hey pet" works well when a
German speaker says it.

Language detection needs a full sentence. One or two words, or a foreign
word inside a German sentence, can be read as another language. When that
happens the pet keeps the language it already has. English and German are
the only languages it speaks.

## Wake word

Say the wake word, hear a two note chime, then talk. The pet records until
you stop for 0.6 s, or 6 s at most, then identifies the speaker and the words.

The word is in `voice/config.json`:

```json
"wake_word": "hey pixel, hey pixie, hey pixal, hey pixels, hey pixol, hey pickle, hey pexel, hey pixl, hey pet"
```

The model needs the exact sounds. People say the same wake word in many
ways, so the list holds spellings that sound close to "hey pixel". Each
line gives the model another way in. A measured example: one spelling heard
10 of 18 test phrases, the full list heard 15 of 18, and neither reacted to
8 other sentences.

Any words work, also several: `"hey pet, okay pet"`. Use words that sound
clear. Very short words ("hi") cause false triggers.

The wake word is cut from the command before the app sees it. "Hey Pixel,
open Notepad" reaches the app as "open Notepad".

## Your voice

Close the pet first, then:

```bash
python -m voice.enroll --name Luis
```

It records 4 clips and one test clip. If the test says "unknown", lower
`speaker_threshold` in `config.json` to `0.5` and try again. Scores are
printed, so you can see the gap between your voice and other voices.

Saved voices live in `voice/profiles/`. Delete a file to forget a person.

## Settings in `voice/config.json`

| Key | Default | Meaning |
| --- | --- | --- |
| `language` | `auto` | `auto`, `en` or `de`. Auto follows the language you speak |
| `asr_engine` | `auto` | `auto`, `parakeet` or `whisper`. Auto uses Parakeet when it is installed |
| `wake_word` | `hey pet` | One or more wake phrases, comma separated |
| `voice` | `af_heart` | Kokoro name (`af_bella`, `bm_george`, ...) or `0`-`9` for German |
| `speed` | `1.0` | 0.9 is slower and softer, 1.1 is quicker |
| `microphone` | `null` | Part of the mic name, e.g. `fifine`. `null` uses the system default |
| `input_device_index` | `null` | Exact mic number, if you know it |
| `speaker_threshold` | `0.6` | Higher is stricter. 0.5 is more forgiving. See the scores from enroll |
| `listen_seconds` | `6.0` | Longest command |
| `silence_seconds` | `0.6` | Quiet time that ends a command |
| `chime` | `true` | Play the two note tone after the wake word |
| `allow_guests` | `true` | If false, only the owner's commands reach the app |

## Lines

`voice/lines.py` holds the English lines and `voice/lines_de.py` the German
ones, by mood: `hello`, `idle`, `happy`, `sleepy`, `drag`, `wake`, `owner`,
`guest`, `unknown`, `confused`, `bye`. Edit them freely. Keep them short;
long lines sound less human.

## If it does not hear you

Windows computers often have many fake mics: DroidCam, Steam, Voicemod,
Voice.ai, stereo mix. The system default is often one of them, and it is
silent. The ears print a warning when the mic stays silent.

```bash
python -m voice.enroll --list      # mic numbers and names
python -m voice.test_voice --mic   # level and rate of the chosen mic
```

Then put part of the real mic name in `voice/config.json`:

```json
"microphone": "fifine"
```

The first matching device is used. A headset mic is fine. A laptop mic that
picks up the speakers will trigger on the pet's own voice less often than on
yours, but it can happen.

## Limits

- The voice is good, not a studio actor. For the most lifelike result, use a
  cloud voice service. That needs a key and an internet connection.
- Speaker ID needs 2 to 4 seconds of speech. One word is not enough.
- A cheap or far mic lowers both wake word and speaker accuracy.
- Kokoro has 54 voices. `voice/test_voice.py` prints a few of them.
