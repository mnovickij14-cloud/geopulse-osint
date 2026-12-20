"""Only configured public sources; no user-supplied URLs or full-article crawling."""
import asyncio
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import httpx
from bs4 import BeautifulSoup

SOURCES = [
    {"name": "Укрінформ", "url": "https://www.ukrinform.ua/rss/block-lastnews", "kind": "rss"},
    {"name": "Суспільне", "url": "https://suspilne.media/rss/all.rss", "kind": "rss"},
    {"name": "Повітряні сили ЗСУ", "url": "https://t.me/s/kpszsu", "kind": "telegram"},
]
MAX_BYTES = 2_000_000


def safe_url(url: str | None) -> str | None:
    if not url or len(url) > 2000:
        return None
    parsed = urlparse(url)
    return url if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username else None


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)).strip()[:6000]


def date_utc(value: str | None) -> str | None:
    if not value:
        return None
    try:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            return None
        parsed = parsed.astimezone(timezone.utc)
        if parsed > datetime.now(timezone.utc) + timedelta(minutes=5):
            return None
        return parsed.isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return None


def parse_rss(content: str, name: str, limit: int = 15) -> list[dict]:
    if "<!DOCTYPE" in content.upper() or "<!ENTITY" in content.upper():
        raise ValueError("XML declarations are not permitted")
    root = ET.fromstring(content)
    result = []
    for item in root.findall(".//item")[:limit]:
        title, body = clean(item.findtext("title", "")), clean(item.findtext("description", ""))
        text = title + (". " + body if body and body != title else "")
        link = safe_url(item.findtext("link"))
        if text.strip() and link:
            result.append({"source_name": name, "raw_text": text, "title": title, "source_url": link,
                           "published_at": date_utc(item.findtext("pubDate"))})
    return result


def parse_telegram(content: str, name: str) -> list[dict]:
    soup = BeautifulSoup(content, "html.parser")
    result = []
    for post in soup.select(".tgme_widget_message")[-15:]:
        body = post.select_one(".tgme_widget_message_text")
        link = post.select_one(".tgme_widget_message_date")
        timestamp = post.select_one("time[datetime]")
        url = safe_url(link.get("href")) if link else None
        if body and url and urlparse(url).hostname == "t.me":
            result.append({"source_name": name, "raw_text": body.get_text(" ", strip=True)[:6000],
                           "source_url": url, "published_at": date_utc(timestamp.get("datetime")) if timestamp else None})
    return list(reversed(result))


async def fetch_source(client: httpx.AsyncClient, source: dict):
    try:
        async with client.stream("GET", source["url"]) as response:
            response.raise_for_status()
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    raise ValueError("Source response exceeds 2 MB")
        text = content.decode("utf-8", errors="replace")
        posts = (parse_rss(text, source["name"], source.get("limit", 15)) if source["kind"] == "rss"
                 else parse_telegram(text, source["name"]))
        return posts, {**source, "status": "ok" if posts else "empty", "count": len(posts)}
    except (httpx.HTTPError, ValueError, ET.ParseError):
        return [], {**source, "status": "error", "count": 0, "error": "Джерело недоступне або змінило формат"}


async def collect():
    async with httpx.AsyncClient(timeout=15, follow_redirects=False,
                                 headers={"User-Agent": "GeoPulseOSINT/0.1 public-news-reader"}) as client:
        results = await asyncio.gather(*(fetch_source(client, source) for source in SOURCES))
    # Round-robin prevents a prolific RSS source from consuming the entire scan.
    queues = [list(posts) for posts, _ in results]
    posts = []
    while any(queues):
        for queue in queues:
            if queue:
                posts.append(queue.pop(0))
    return posts, [status for _, status in results]
