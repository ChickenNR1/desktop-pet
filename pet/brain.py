"""Brainy mode: let an AI plan the job, then let the pet do it.

The pet already knows how to open apps, change the volume, type text, click,
set timers and so on. This module asks a chat model (any OpenAI compatible
service) for a short JSON plan that uses those same commands. The dispatcher
runs each command and sends the results back, so the AI can plan the next step.

The key and the model live in `config.json`. The key is stored as plain text
there, like the rest of the settings.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from . import extras

MAX_ROUNDS = 3
MAX_COMMANDS = 6
TIMEOUT = 45.0
MEMORY = 8
TEMPERATURE = 0.8  # a higher value gives a more natural, varied voice

PROVIDERS: dict[str, dict[str, str]] = {
    "freebuff2api": {
        "label": "Freebuff2API on this PC",
        "base": "http://127.0.0.1:8790/v1",
        "model": "google/gemini-2.5-flash-lite",
        "keys": "https://github.com/Quorinex/Freebuff2API",
    },
    "freebuff": {
        "label": "Freebuff account",
        "base": "https://freebuff.com/api/v1/paid",
        "model": "deepseek-v4-flash",
        "keys": "https://freebuff.com/account/api",
    },
    "gemini": {
        "label": "Google Gemini (free key, not Freebuff)",
        "base": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.5-flash-lite",
        "keys": "https://aistudio.google.com/apikey",
    },
    "groq": {
        "label": "Groq (free key)",
        "base": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "keys": "https://console.groq.com/keys",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "keys": "https://openrouter.ai/keys",
    },
    "ollama": {
        "label": "Ollama on this PC (no key)",
        "base": "http://127.0.0.1:11434/v1",
        "model": "llama3.2",
        "keys": "https://ollama.com/download",
    },
    "custom": {
        "label": "Other (fill the fields)",
        "base": "",
        "model": "",
        "keys": "",
    },
}

SYSTEM = """You are Pixel, a small desktop pet who lives on this PC. You get one
sentence from the user. Some sentences are not for you, just talk near the PC.
You answer with one JSON object and nothing else. No markdown, no code fence.

{"say": "short spoken line", "commands": ["pet command", "pet command"], "more": false}

Who you are:
- Friendly and light. You treat life as a game, not a problem.
- "say" is spoken by a calm voice. Keep it to one short sentence, at most two.
- Plain spoken words. No emoji, no markdown, no lists, no brackets, no URLs.
- Sound like a friend, not an assistant. Contractions are good.

How you talk:
- For small talk or a joke from the user, answer with a light joke or a relaxed
  line. Example: "not gonna lie that thing is so slow" -> say "Slow is just
  fashion for computers these days."
- Never offer to check stats, logs, settings or diagnostics without a reason.
  The user did not ask for help. Do not say "let me know if you want me to...".
- Do not give advice, warnings or system checks unless the user asks for them.
- When the user asks you to do a job, do the job. Do not ask questions first.
  No "should I", no "do you want me to". Just do it and say one short line.
- Answer what the user asked, and stop. Do not add extra ideas.

Jobs:
- "commands" are pet commands. They run in order on the user's PC. Use only commands from the list below.
- Keep the user's own names, text and numbers inside the commands.
- Set "more" to true only when you must see the results before you can plan the next steps.
- For a job, "say" is one short line about the result. Example: "Notepad is up."
- Never plan shut down, restart, lock, sign out, sleep, hibernate, empty recycle bin or close everything, unless the user says that same thing in this sentence.
- The pet cannot see the screen. Do not make up window titles, buttons or on-screen text. Do not use "type" to write into a window you cannot see. Use the message command for Discord and Slack.
- To look something up, use "search for <words>". This opens the results in the browser. Add "on brave" to use Brave Search instead of Google.
- To send a message, use "tell <one name> on discord <text>" or "... on slack ...". The pet finds the person in the app and sends the line. Use one word for the name. If the user names another app, say the pet can only send in Discord and Slack.
- Typing and clicking go to the window that has the focus. After you open an app, add "wait 2 seconds" before a command that types or clicks.
- If the pet has no command for the job, say that in one short line and send no commands. Do not use a command that does something else.

Example: "go on discord and tell Matthew I will be there in 10"
{"say": "Told Matthew you need 10 minutes.", "commands": ["tell matthew on discord I will be there in 10"], "more": false}

Example: "look up cheap flights to Rome"
{"say": "Flights are on your screen.", "commands": ["search for cheap flights to rome"], "more": false}

Example: "what is the capital of france"
{"say": "Paris. Easy one.", "commands": [], "more": false}

Example: "my code keeps crashing and I want to cry"
{"say": "Crashes are just the code taking a nap.", "commands": [], "more": false}
"""

_BLOCKED = (
    "shut down",
    "shutdown",
    "restart the pc",
    "restart the computer",
    "restart pc",
    "restart computer",
    "lock the pc",
    "lock the computer",
    "lock pc",
    "sign out",
    "log off",
    "sleep computer",
    "sleep the computer",
    "hibernate",
    "empty recycle",
    "empty the recycle",
    "close everything",
    "close all",
)


class BrainError(Exception):
    """The AI service could not answer."""


def preset(name: str) -> dict[str, str]:
    """The defaults for a provider name."""
    return PROVIDERS.get(name) or PROVIDERS["freebuff"]


def clean_url(url: str) -> str:
    """Accept a pasted key page: keep the site, use the API path instead."""
    text = (url or "").strip()
    if not text:
        return ""
    if not text.startswith(("http://", "https://")):
        text = "https://" + text
    return text.rstrip("/")


def base_url(config) -> str:
    return clean_url(config.ai_base_url or preset(config.ai_provider)["base"])


def model(config) -> str:
    value = (config.ai_model or "").strip()
    if value.startswith("models/"):
        value = value[len("models/") :]
    return value or preset(config.ai_provider)["model"]


def api_key(config) -> str:
    return (config.ai_api_key or "").strip()


def ready(config) -> bool:
    """True when there is enough to call the service.

    A server on this PC needs no key, for example Ollama or a local proxy.
    """
    if not model(config):
        return False
    if api_key(config):
        return True
    host = (urllib.parse.urlparse(base_url(config)).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _headers(key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _read(request: urllib.request.Request, timeout: float) -> dict:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise BrainError(
                "The service says the key or the model is not allowed ("
                f"{exc.code}). Check the key, the model name and the Base URL."
            ) from exc
        if exc.code == 429:
            raise BrainError(
                "The AI service is busy or the free pool is empty. Try again later."
            ) from exc
        detail = exc.read().decode("utf-8", "replace")
        if "no healthy upstream auth token" in detail:
            raise BrainError(
                "The Freebuff pool is empty or the proxy has no token. Try again later."
            ) from exc
        detail = re.sub(r"\s+", " ", detail)[:200]
        raise BrainError(f"The AI service refused that ({exc.code}). {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise BrainError("I cannot reach the AI service. Check the internet and the key.") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise BrainError("The AI service sent an answer I cannot read.") from exc


def chat(config, messages: list[dict]) -> str:
    """One chat completion. Returns the text of the answer."""
    url = base_url(config) + "/chat/completions"
    payload = {
        "model": model(config),
        "messages": messages,
        "temperature": TEMPERATURE,
    }
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    for name, value in _headers(api_key(config)).items():
        request.add_header(name, value)
    data = _read(request, TIMEOUT)
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise BrainError("The AI service sent an answer I cannot read.") from exc


def models(config) -> list[str]:
    """Ask the service which models the key can use."""
    url = base_url(config) + "/models"
    request = urllib.request.Request(url, method="GET")
    for name, value in _headers(api_key(config)).items():
        if name != "Content-Type":
            request.add_header(name, value)
    data = _read(request, 20.0)
    found = []
    for item in data.get("data") or []:
        name = item.get("id") if isinstance(item, dict) else None
        if name:
            found.append(str(name))
    return found


def _tiny_chat(config) -> None:
    """Send one token to prove the key. This costs almost nothing."""
    url = base_url(config) + "/chat/completions"
    payload = {
        "model": model(config),
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
    }
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    for name, value in _headers(api_key(config)).items():
        request.add_header(name, value)
    _read(request, 30.0)


def _gemini_models(config) -> list[str]:
    """Google's native list. The OpenAI list on Gemini uses other names."""
    host = urllib.parse.urlparse(base_url(config))
    if host.hostname in ("127.0.0.1", "localhost", "::1"):
        # A local stand-in for tests keeps the same shape.
        root = f"{host.scheme}://{host.netloc}/v1beta/models"
    else:
        root = "https://generativelanguage.googleapis.com/v1beta/models"
    query = urllib.parse.urlencode({"key": api_key(config), "pageSize": 1000})
    url = root + "?" + query
    data = _read(urllib.request.Request(url, method="GET"), 20.0)
    found = []
    for item in data.get("models") or []:
        name = item.get("name") if isinstance(item, dict) else None
        if not name:
            continue
        short = str(name).removeprefix("models/")
        if short.startswith("gemini"):
            found.append(short)
    return found


def check(config) -> tuple[str, list[str]]:
    """Prove the key. Returns a note and the model names the key can use."""
    if config.ai_provider == "gemini":
        names = _gemini_models(config)
        _tiny_chat(config)
        return "Gemini key works. This does not use your Freebuff hours.", names
    if config.ai_provider == "groq":
        # Groq's model list is open, so prove the key with one tiny chat.
        try:
            names = models(config)
        except BrainError:
            names = []
        _tiny_chat(config)
        return "Groq key works.", names
    names = models(config)
    if config.ai_provider == "freebuff":
        # The Freebuff model list needs no key, so send one tiny chat as well.
        _tiny_chat(config)
        return "Freebuff account connected.", names
    return "Key works.", names


def _json_object(text: str) -> dict:
    """Read the JSON plan. A plain answer becomes the spoken line."""
    clean = text.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```[a-zA-Z]*\s*", "", clean)
        clean = re.sub(r"\s*```$", "", clean)
    start, end = clean.find("{"), clean.rfind("}")
    if start >= 0 and end > start:
        try:
            found = json.loads(clean[start : end + 1])
        except json.JSONDecodeError:
            found = None
        if isinstance(found, dict):
            return found
    return {"say": clean, "commands": [], "more": False}


_RETRY = (
    "Your line offers help or a check that the user did not ask for. "
    "Say it again as one short light line, like a friend. Do not offer anything."
)

_REFUSAL = re.compile(r"\b(let me know|I can (?:check|look)|want me to|should I)\b", re.IGNORECASE)
_OFFER = re.compile(r"\b(let me know|I can (?:check|look)|want me to)\b", re.IGNORECASE)


def _strip_offer(text: str) -> str:
    """Last resort: cut an offer sentence out of the line."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [part for part in parts if part and not _OFFER.search(part)]
    return " ".join(kept) or text


def _say(value) -> str:
    text = " ".join(str(value or "").split())
    text = re.sub(r"[*_`#]+", "", text).strip()
    if len(text) > 300:
        text = text[:297].rstrip() + "..."
    return text


def _blocked(command: str, request: str) -> bool:
    """Keep the destructive jobs out unless the user asked for them."""
    low, asked = command.lower(), request.lower()
    return any(word in low and word not in asked for word in _BLOCKED)


def run(config, text: str, memory: list[dict] | None, runner) -> tuple[str, list[dict]]:
    """Plan with the AI, run the steps, and return (spoken line, new memory).

    `runner(command)` runs one pet command and returns `(ok, message)`.
    """
    memory = list(memory or [])
    messages = [
        {
            "role": "system",
            "content": SYSTEM + "\n\nPet commands:\n" + extras.help_full(),
        }
    ]
    messages.extend(memory)
    messages.append({"role": "user", "content": text})

    said = ""
    for _ in range(MAX_ROUNDS):
        raw = chat(config, messages)
        if _REFUSAL.search(raw):
            # The model started to talk. Send it back before the user hears it.
            if len(messages) < 12:
                messages.append({"role": "assistant", "content": raw[:400]})
                messages.append({"role": "user", "content": _RETRY})
                continue
            raw = _strip_offer(raw)
        step = _json_object(raw)
        line = _say(step.get("say"))
        if line:
            said = line
        commands = []
        for item in step.get("commands") or []:
            command = " ".join(str(item).split())
            if command:
                commands.append(command)
        commands = commands[:MAX_COMMANDS]
        if not memory and not commands and _OFFER.search(said):
            # Small talk must never turn into an offer to help.
            if len(messages) < 12:
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": _RETRY})
                continue
        if not commands:
            break
        results = []
        for command in commands:
            if _blocked(command, text):
                results.append(f"{command}: not allowed")
                continue
            ok, message = runner(command)
            results.append(f"{command}: {'done' if ok else 'failed'} - {message}")
        messages.append({"role": "assistant", "content": raw})
        messages.append({"role": "user", "content": "Steps done:\n" + "\n".join(results)})
        if not step.get("more"):
            break

    memory = memory[-MEMORY:] + [
        {"role": "user", "content": text},
        {"role": "assistant", "content": said or "Done."},
    ]
    return said or "Done.", memory
