"""MCP stdio server exposing the ONLY tools the daily agent gets: search + fetch.

Run by `claude -p` via --mcp-config. Env: TAVILY_API_KEY, NA_DB, NA_RUN_ID, NA_TASK.
"""
import ipaddress
import os
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura
from mcp.server.mcpserver import MCPServer

from agent import db

MAX_BYTES = 2_000_000
MAX_CHARS = 8_000
TIMEOUT = 15
BLOCKED_HOSTS = ("linkedin.com",)  # public-sources-only rule: LinkedIn is link-only, never fetched
UA = "network-agent/0.1 (personal research tool)"

# name@uni.de, name [at] uni [dot] de, name(at)uni.de, mailto: links
_AT = r"\s*(?:@|\[at\]|\(at\)|\{at\}|\s+at\s+)\s*"
_DOT = r"\s*(?:\.|\[dot\]|\(dot\)|\{dot\})\s*"
EMAIL_RE = re.compile(rf"([A-Za-z0-9._%+-]+){_AT}([A-Za-z0-9-]+(?:{_DOT}[A-Za-z0-9-]+)+)", re.I)


def emails_on_page(text: str) -> set[str]:
    """All (de-obfuscated, lowercased) emails in raw page text/HTML."""
    out = set()
    for user, domain in EMAIL_RE.findall(text):
        domain = re.sub(_DOT, ".", domain, flags=re.I).lower()
        if "." in domain and not domain.endswith((".png", ".jpg", ".svg", ".gif", ".webp")):
            out.add(f"{user.lower()}@{domain}")
    return out


def check_url(url: str) -> str | None:
    """Return an error string if url is not a safe public http(s) URL."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return "only http(s) URLs are allowed"
    host = u.hostname.lower()
    if any(host == b or host.endswith("." + b) for b in BLOCKED_HOSTS):
        return f"{host} is blocked (public-sources-only rule); keep the URL as a reference link"
    try:
        infos = socket.getaddrinfo(host, u.port or 443)
    except socket.gaierror:
        return "could not resolve host"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return "private/internal addresses are not allowed"
    return None


def fetch_page(url: str) -> tuple[str, str]:
    """(final_url, raw_html). Follows up to 5 redirects, re-checking each hop."""
    with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}) as c:
        for _ in range(6):
            if err := check_url(url):
                raise ValueError(err)
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                ctype = r.headers.get("content-type", "")
                if "html" not in ctype and "text" not in ctype:
                    raise ValueError(f"unsupported content type: {ctype or 'unknown'}")
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                return url, body.decode(r.encoding or "utf-8", errors="replace")
        raise ValueError("too many redirects")


server = MCPServer("net", instructions="Web search and public page fetch for researching people.")


def _log(msg: str, level: str = "info", seen: list[str] = ()) -> None:
    con = db.connect()
    db.event(con, os.environ.get("NA_RUN_ID"), os.environ.get("NA_TASK", "tool"), msg, level)
    db.mark_seen(con, os.environ.get("NA_RUN_ID"), list(seen))
    con.close()


@server.tool()
def search(query: str, count: int = 8) -> str:
    """Web search (Tavily). Returns title, URL and snippet per result. Daily quota is limited: make each query specific."""
    con = db.connect()
    ok = db.take_search(con)
    con.close()
    if not ok:
        _log(f"search refused, daily cap reached: {query}", "warn")
        return "ERROR: daily search quota reached. Stop searching; finish with what you have."
    # search_depth=basic costs 1 credit; "advanced" costs 2 and would halve the real quota.
    r = httpx.post("https://api.tavily.com/search",
                   json={"query": query, "max_results": max(1, min(count, 20)), "search_depth": "basic"},
                   headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"},
                   timeout=TIMEOUT)
    if r.status_code != 200:
        _log(f"search failed {r.status_code}: {query}", "warn")
        return f"ERROR: search failed (HTTP {r.status_code})"
    results = r.json().get("results", [])
    _log(f"search: {query} -> {len(results)} results", seen=[x["url"] for x in results if x.get("url")])
    return "\n\n".join(f"{x.get('title')}\n{x.get('url')}\n{re.sub('<[^>]+>', '', x.get('content', ''))[:400]}"
                       for x in results) or "No results."


@server.tool()
def fetch(url: str) -> str:
    """Fetch a public web page and return its main text plus every email address published on it. LinkedIn is blocked."""
    try:
        final, html = fetch_page(url)
    except Exception as e:  # report to the model, never crash the server
        _log(f"fetch failed: {url} ({e})", "warn")
        return f"ERROR: {e}"
    text = trafilatura.extract(html, include_tables=True, include_links=False) or ""
    emails = sorted(emails_on_page(html))
    _log(f"fetch: {final}", seen=[url, final])
    return (f"URL: {final}\nEMAILS ON PAGE: {', '.join(emails) or 'none'}\n\n{text[:MAX_CHARS]}"
            + ("\n[truncated]" if len(text) > MAX_CHARS else ""))


if __name__ == "__main__":
    server.run("stdio")
