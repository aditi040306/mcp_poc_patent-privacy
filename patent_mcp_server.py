#!/usr/bin/env python3
"""
Patent Definition MCP Server (Stable v2)
---------------------------------------
Fetches Google Patents → extracts first independent claim →
identifies key terms → provides pre-priority-date definitions via Wikipedia.
"""

import re, asyncio, aiohttp, nltk
from bs4 import BeautifulSoup
from typing import Optional
from mcp.server.fastmcp import FastMCP

# Initialize MCP (no version arg)
mcp = FastMCP("patent_privacy_mcp")

# ============ NLTK setup ============
nltk.download("punkt", quiet=True)
nltk.download("averaged_perceptron_tagger", quiet=True)
nltk.download("stopwords", quiet=True)
from nltk.corpus import stopwords
STOPWORDS = set(stopwords.words("english"))

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html;q=0.9,*/*;q=0.8"
}

# ============ Utility helpers ============
async def _aget(url: str):
    async with aiohttp.ClientSession() as s:
        async with s.get(url, headers=DEFAULT_HEADERS) as r:
            return await r.text(), r

def _to_patents_url(patent_or_url: str) -> str:
    return patent_or_url if patent_or_url.startswith("http") else f"https://patents.google.com/patent/{patent_or_url}/en"

# ============ Priority date extractor (robust) ============
def _extract_priority_date(soup: BeautifulSoup) -> Optional[str]:
    tag = soup.find(attrs={"itemprop": "priorityDate"})
    if tag:
        for attr in ("content", "datetime", "data-date"):
            if tag.has_attr(attr):
                m = re.search(r"\d{4}-\d{2}-\d{2}", tag.get(attr, ""))
                if m: return m.group(0)
        m = re.search(r"\d{4}-\d{2}-\d{2}", tag.get_text(" ", strip=True))
        if m: return m.group(0)

    for node in soup.find_all(["tr","div","li","span","dt","dd","td"]):
        txt = node.get_text(" ", strip=True)
        if "Priority" in txt:
            m = re.search(r"\d{4}-\d{2}-\d{2}", txt)
            if m: return m.group(0)

    txt = soup.get_text(" ", strip=True)
    m = re.search(r"Priority.{0,120}?(\d{4}-\d{2}-\d{2})", txt, re.I)
    return m.group(1) if m else None

# ============ Wikipedia helpers ============
async def safe_get_json(url: str):
    for _ in range(3):
        async with aiohttp.ClientSession() as s:
            async with s.get(url, headers=DEFAULT_HEADERS) as r:
                if r.status == 200 and "json" in r.headers.get("Content-Type", ""):
                    return await r.json()
                await asyncio.sleep(1)
    raise Exception(f"Failed JSON fetch: {url}")

async def wiki_search(term: str):
    url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={term}&format=json&srlimit=5"
    data = await safe_get_json(url)
    hits = data.get("query", {}).get("search", [])
    return hits[0]["title"] if hits else None

async def wiki_revision_before(title: str, timestamp: str):
    url = ("https://en.wikipedia.org/w/api.php?action=query&prop=revisions"
           f"&titles={title}&rvprop=ids|timestamp|content&rvlimit=1"
           f"&rvstart={timestamp}&rvdir=older&format=json")
    data = await safe_get_json(url)
    pages = data.get("query", {}).get("pages", {})
    for _, p in pages.items():
        revs = p.get("revisions", [])
        if revs:
            rev = revs[0]
            content = rev.get("*") or rev.get("slots", {}).get("main", {}).get("*", "")
            rev["*"] = content
            return rev
    return None

def wiki_extract_lead_text(content):
    paras = [p.strip() for p in content.split("\n") if p.strip()]
    for p in paras:
        if not p.startswith("=="):
            return re.sub(r"\s+", " ", p)
    return None

# ============ Core tools ============
ACTIVE = {"patent_url": None, "priority_date": None, "cutoff_year": None, "soup": None}

@mcp.tool()
async def set_active_patent(patent_or_url: str, priority_override: Optional[str] = None) -> dict:
    url = _to_patents_url(patent_or_url)
    html, _ = await _aget(url)
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else None
    prio = priority_override or _extract_priority_date(soup)
    if not prio:
        return {"ok": False, "error": "Priority date not found; pass priority_override='YYYY-MM-DD'", "url": url, "title": title}
    ACTIVE.update({
        "patent_url": url,
        "priority_date": prio,
        "cutoff_year": int(prio.split("-")[0]),
        "soup": soup
    })
    return {"ok": True, "title": title, "priority_date": prio, "url": url}

@mcp.tool()
async def define_term(term: str) -> dict:
    if not ACTIVE.get("patent_url"):
        return {"ok": False, "error": "No active patent. Call set_active_patent first."}
    prio = ACTIVE["priority_date"]
    try:
        title = await wiki_search(term)
        if not title:
            return {"ok": True, "term": term, "status": "no_match"}
        rev = await wiki_revision_before(title, prio + "T00:00:00Z")
        if not rev:
            return {"ok": True, "term": term, "status": f"no_revision_before_{prio}"}
        txt = rev.get("*") or rev.get("slots", {}).get("main", {}).get("*", "")
        lead = wiki_extract_lead_text(txt)
        return {
            "ok": True,
            "term": term,
            "definition": lead or "(no lead text)",
            "source": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
            "revision_timestamp": rev.get("timestamp"),
            "cutoff": prio
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@mcp.tool()
async def define_terms(terms: list[str]) -> dict:
    res = []
    for t in terms:
        res.append(await define_term(t))
    return {"ok": True, "results": res}

if __name__ == "__main__":
    mcp.run()
