"""Websites the pet can open by name."""

from __future__ import annotations

import re
from urllib.parse import quote_plus

SITES: dict[str, str] = {
    # Google
    "google": "https://www.google.com/",
    "youtube": "https://www.youtube.com/",
    "youtube music": "https://music.youtube.com/",
    "gmail": "https://mail.google.com/",
    "email": "https://mail.google.com/",
    "mail": "https://mail.google.com/",
    "google drive": "https://drive.google.com/",
    "google docs": "https://docs.google.com/",
    "google maps": "https://www.google.com/maps",
    "google translate": "https://translate.google.com/",
    "google news": "https://news.google.com/",
    "google calendar": "https://calendar.google.com/",
    "google photos": "https://photos.google.com/",
    "docs": "https://docs.google.com/",
    "drive": "https://drive.google.com/",
    "maps": "https://www.google.com/maps",
    "translate": "https://translate.google.com/",
    "news": "https://news.google.com/",
    "calendar": "https://calendar.google.com/",
    "weather": "https://www.google.com/search?q=weather",
    # AI
    "chatgpt": "https://chatgpt.com/",
    "claude": "https://claude.ai/",
    "gemini": "https://gemini.google.com/",
    "kimi": "https://www.kimi.com/",
    "perplexity": "https://www.perplexity.ai/",
    "deepseek": "https://chat.deepseek.com/",
    "grok": "https://grok.com/",
    "huggingface": "https://huggingface.co/",
    # Developer
    "github": "https://github.com/",
    "gitlab": "https://gitlab.com/",
    "stack overflow": "https://stackoverflow.com/",
    "npm": "https://www.npmjs.com/",
    "pypi": "https://pypi.org/",
    "vercel": "https://vercel.com/",
    "netlify": "https://www.netlify.com/",
    "cloudflare": "https://dash.cloudflare.com/",
    # Social
    "reddit": "https://www.reddit.com/",
    "twitter": "https://x.com/",
    "x": "https://x.com/",
    "instagram": "https://www.instagram.com/",
    "facebook": "https://www.facebook.com/",
    "tiktok": "https://www.tiktok.com/",
    "twitch": "https://www.twitch.tv/",
    "discord web": "https://discord.com/app",
    "whatsapp web": "https://web.whatsapp.com/",
    "whatsapp": "https://web.whatsapp.com/",
    "telegram web": "https://web.telegram.org/",
    "telegram": "https://web.telegram.org/",
    "discord": "https://discord.com/app",
    "linkedin": "https://www.linkedin.com/",
    "pinterest": "https://www.pinterest.com/",
    # Media
    "netflix": "https://www.netflix.com/",
    "prime video": "https://www.primevideo.com/",
    "disney plus": "https://www.disneyplus.com/",
    "crunchyroll": "https://www.crunchyroll.com/",
    "spotify web": "https://open.spotify.com/",
    "spotify": "https://open.spotify.com/",
    "soundcloud": "https://soundcloud.com/",
    "hbo max": "https://www.max.com/",
    # Shopping
    "amazon": "https://www.amazon.de/",
    "ebay": "https://www.ebay.de/",
    "paypal": "https://www.paypal.com/",
    "idealo": "https://www.idealo.de/",
    "aliexpress": "https://www.aliexpress.com/",
    # Gaming
    "steam store": "https://store.steampowered.com/",
    "steam": "https://store.steampowered.com/",
    "epic games store": "https://store.epicgames.com/",
    "roblox": "https://www.roblox.com/",
    "itch": "https://itch.io/",
    "game jolt": "https://gamejolt.com/",
    "nexus mods": "https://www.nexusmods.com/",
    "curseforge": "https://www.curseforge.com/",
    "modrinth": "https://modrinth.com/",
    "thunderstore": "https://thunderstore.io/",
    "battle net": "https://www.blizzard.com/",
    "gog": "https://www.gog.com/",
    "ea": "https://www.ea.com/",
    "ubisoft": "https://store.ubi.com/",
    # Other
    "wikipedia": "https://en.wikipedia.org/",
    "speedtest": "https://www.speedtest.net/",
    "wetter": "https://www.wetter.com/",
}

TITLES: dict[str, str] = {
    "youtube": "YouTube",
    "youtube music": "YouTube Music",
    "gmail": "Gmail",
    "email": "Gmail",
    "mail": "Gmail",
    "google": "Google",
    "google drive": "Google Drive",
    "google docs": "Google Docs",
    "google maps": "Google Maps",
    "google translate": "Google Translate",
    "google news": "Google News",
    "google calendar": "Google Calendar",
    "google photos": "Google Photos",
    "docs": "Google Docs",
    "drive": "Google Drive",
    "maps": "Google Maps",
    "translate": "Google Translate",
    "news": "Google News",
    "calendar": "Google Calendar",
    "chatgpt": "ChatGPT",
    "github": "GitHub",
    "gitlab": "GitLab",
    "stack overflow": "Stack Overflow",
    "x": "X",
    "discord web": "Discord",
    "whatsapp web": "WhatsApp",
    "whatsapp": "WhatsApp",
    "telegram web": "Telegram",
    "telegram": "Telegram",
    "discord": "Discord",
    "prime video": "Prime Video",
    "disney plus": "Disney Plus",
    "spotify web": "Spotify",
    "spotify": "Spotify",
    "hbo max": "HBO Max",
    "steam store": "Steam Store",
    "steam": "Steam Store",
    "epic games store": "Epic Games Store",
    "nexus mods": "Nexus Mods",
    "curseforge": "CurseForge",
    "thunderstore": "Thunderstore",
    "battle net": "Battle.net",
    "gog": "GOG",
    "wikipedia": "Wikipedia",
}

SEARCHES: dict[str, str] = {
    "google": "https://www.google.com/search?q={}",
    "brave": "https://search.brave.com/search?q={}",
    "youtube": "https://www.youtube.com/results?search_query={}",
    "github": "https://github.com/search?q={}",
    "amazon": "https://www.amazon.de/s?k={}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "reddit": "https://www.reddit.com/search/?q={}",
    "spotify": "https://open.spotify.com/search/{}",
    "steam": "https://store.steampowered.com/search/?term={}",
}

_DOMAIN = re.compile(r"^[a-z0-9][a-z0-9-]*(\.[a-z0-9-]+)+$")
_SPOKEN_DOMAIN = re.compile(r"^([a-z0-9-]+) (com|de|org|net|io|gg|tv|co uk)$")


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _as_domain(key: str) -> str:
    """Turn 'youtube com' or 'youtube dot com' into 'youtube.com'."""
    key = key.replace(" dot ", " ")
    match = _SPOKEN_DOMAIN.match(key)
    if match:
        return match.group(1) + "." + match.group(2).replace(" ", "")
    return key


def url(name: str) -> str:
    """Return the web address for a name, or "" if it is not a site."""
    key = _key(name)
    if key in SITES:
        return SITES[key]
    domain = _as_domain(key)
    if _DOMAIN.match(domain):
        return "https://" + domain
    return ""


def display(name: str) -> str:
    """A nice name for the speech bubble."""
    key = _key(name)
    if key in TITLES:
        return TITLES[key]
    domain = _as_domain(key)
    if _DOMAIN.match(domain):
        return domain
    return key.title()


def search_url(provider: str, query: str) -> str:
    """Build a search address for the chosen site."""
    key = _key(provider)
    template = SEARCHES.get(key, SEARCHES["google"])
    return template.format(quote_plus(query))
