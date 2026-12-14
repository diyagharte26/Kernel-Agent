"""Fetch official SUSE documentation pages and split them into section-sized chunks."""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urljoin

import httpx
import yaml
from bs4 import BeautifulSoup, NavigableString, Tag

from .store import KnowledgeBase

SOURCES_FILE = Path(__file__).with_name("sources.yaml")
USER_AGENT = "syspilot-engine-kb/0.1 (documentation indexer)"
MAX_CHUNK = 2800
_MARK = "\x00"
_SKIP_TITLES = re.compile(
    r"^(available documentation|improving the documentation|documentation conventions|support|"
    r"support statement.*|technology previews|gnu free documentation license|gnu licenses|legal notice|"
    r"trademarks|copyright notice|preface|changes in this version.*|feedback|about this guide)$", re.I)
_LEVEL = {"book": 0, "article": 0, "part": 0, "chapter": 1, "preface": 1, "appendix": 1, "glossary": 1,
          "sect1": 2, "sect2": 3, "sect3": 4, "sect4": 5, "sect5": 6}


def load_sources(path: Path = SOURCES_FILE) -> list[dict]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    base = raw.get("base", "").rstrip("/")
    return [{**s, "url": base + s["path"]} for s in raw["sources"]]


def _clean(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK:
        return [text]
    parts, cur = [], ""
    for para in text.split("\n\n"):
        while len(para) > MAX_CHUNK:  # a single huge block (long listing): hard-split on lines
            cut = para.rfind("\n", 0, MAX_CHUNK)
            cut = cut if cut > MAX_CHUNK // 2 else MAX_CHUNK
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(para[:cut])
            para = para[cut:].lstrip("\n")
        if cur and len(cur) + len(para) + 2 > MAX_CHUNK:
            parts.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        parts.append(cur)
    return parts


def _strip_chrome(root: Tag) -> None:
    for sel in ("script", "style", "nav", "header", "footer", "aside", ".toc", ".side-toc", ".icons",
                ".permalink", ".titlepage", ".breadcrumbs", ".page-versions", ".edit-this-page", "a.anchor"):
        for el in root.select(sel):
            el.decompose()


def _chunks_from_marked(root: Tag, url: str, title: str) -> list[dict]:
    """Split text at the section markers planted by the parsers, keeping a breadcrumb per chunk."""
    text = root.get_text()
    pieces = text.split(_MARK)
    chunks: list[dict] = []
    stack: list[tuple[int, str]] = []
    anchor = ""

    def emit(body: str) -> None:
        body = _clean(body)
        names = [name for _, name in stack]
        if len(body) < 80 or any(_SKIP_TITLES.match(n) for n in names):
            return
        section = " > ".join(names) or title
        parts = _split_long(body)
        for index, part in enumerate(parts):
            label = section if len(parts) == 1 else f"{section} (part {index + 1}/{len(parts)})"
            chunks.append({"section": label[:400], "url": f"{url}#{anchor}" if anchor else url, "body": part})

    emit(pieces[0])
    # After the first piece, markers come as triples: "level|anchor|title", then the section text.
    for index in range(1, len(pieces) - 1, 2):
        try:
            level, anchor_id, name = pieces[index].split("|", 2)
        except ValueError:
            continue
        while stack and stack[-1][0] >= int(level):
            stack.pop()
        stack.append((int(level), _clean(name)))
        anchor = anchor_id
        emit(pieces[index + 1])
    return chunks


def parse_docbook(html: str, url: str) -> tuple[str, list[dict]]:
    """SUSE single-page guides (DocBook/DAPS output): nested <section class="sect1" id data-id-title>."""
    soup = BeautifulSoup(html, "html.parser")
    title = _clean(soup.title.get_text()) if soup.title else url
    title = re.sub(r"\s*\|\s*SUSE.*$", "", title)
    root = soup.select_one("article.documentation") or soup.select_one("main") or soup.body or soup
    for section in root.find_all("section"):
        classes = section.get("class") or []
        level = next((_LEVEL[c] for c in classes if c in _LEVEL), None)
        name = section.get("data-id-title")
        if level is None or level == 0 or not name or not section.get("id"):
            continue
        section.insert(0, NavigableString(f"{_MARK}{level}|{section['id']}|{name}{_MARK}"))
    _strip_chrome(root)
    return title, _chunks_from_marked(root, url, title)


def parse_antora(html: str, url: str) -> tuple[str, list[dict]]:
    """SUSE Multi-Linux Manager pages (Antora output): <article class="doc"> with h2/h3 ids."""
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("article.doc") or soup.select_one("main") or soup.body or soup
    h1 = root.find("h1")
    page = _clean(h1.get_text()) if h1 else (_clean(soup.title.get_text()) if soup.title else url)
    title = f"SUSE Multi-Linux Manager: {page}"
    if h1:
        h1.decompose()
    _strip_chrome(root)
    for heading in root.find_all(["h2", "h3", "h4"]):
        if not heading.get("id"):
            continue
        name = re.sub(r"^\d+(\.\d+)*\.?\s*", "", _clean(heading.get_text()))
        level = int(heading.name[1])
        heading.replace_with(NavigableString(f"{_MARK}{level}|{heading['id']}|{name}{_MARK}"))
    chunks = _chunks_from_marked(root, url, title)
    for c in chunks:
        if c["section"] != title and not c["section"].startswith(page):
            c["section"] = f"{page} > {c['section']}"[:400]
    return title, chunks


def crawl_antora_guide(client: httpx.Client, url: str, match: str = "", max_pages: int = 250) -> tuple[str, list[dict]]:
    """Index a multi-page Antora guide: the start page plus every page of the same guide in its nav menu."""
    first = client.get(url)
    first.raise_for_status()
    prefix = url.rsplit("/", 1)[0] + "/"
    soup = BeautifulSoup(first.text, "html.parser")
    pages = [url]
    for a in soup.select("nav.nav-menu a[href]"):
        target = urljoin(url, a["href"].split("#")[0])
        if target.startswith(prefix) and target.endswith(".html") and target not in pages \
                and (not match or match in target):
            pages.append(target)
    guide_title, chunks = "", []
    for page in pages[:max_pages]:
        html = first.text if page == url else None
        if html is None:
            resp = client.get(page)
            if resp.status_code != 200:
                continue
            html = resp.text
            time.sleep(0.05)  # be polite to the documentation server
        title, page_chunks = parse_antora(html, page)
        guide_title = guide_title or title
        chunks += page_chunks
    return guide_title, chunks


def _fetch(client: httpx.Client, src: dict) -> tuple[str, list[dict]]:
    kind = src.get("kind", "docbook")
    if kind == "antora-guide":
        return crawl_antora_guide(client, src["url"], src.get("match", ""))
    resp = client.get(src["url"])
    resp.raise_for_status()
    return (parse_antora if kind == "antora" else parse_docbook)(resp.text, src["url"])


def ingest(kb: KnowledgeBase, only: list[str] | None = None, log=print) -> dict:
    """Download and index every configured source. Returns {'ok': n, 'failed': n, 'chunks': n}."""
    stats = {"ok": 0, "failed": 0, "chunks": 0}
    configured = load_sources()
    sources = [s for s in configured if not only or s["key"] in only]
    if not only:
        kb.prune({s["key"] for s in configured})
    with httpx.Client(timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        for src in sources:
            try:
                title, chunks = _fetch(client, src)
                if not chunks:
                    raise ValueError("no content sections found")
                kb.replace_source(src["key"], src["product"], src["url"], title, chunks)
                stats["ok"] += 1
                stats["chunks"] += len(chunks)
                log(f"  ok   {src['key']:<28} {len(chunks):>5} sections  {title[:60]}")
            except Exception as exc:  # noqa: BLE001 - one bad page must not stop the run
                kb.mark_failed(src["key"], src["product"], src["url"], str(exc))
                stats["failed"] += 1
                log(f"  FAIL {src['key']:<28} {exc}")
    return stats
