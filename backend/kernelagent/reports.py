"""Reports the agent writes (a root cause analysis, a review): stored as Markdown, served as Markdown or PDF.

Only the Markdown is stored; the PDF is rendered from it when somebody downloads it. The text comes from a model that
has read command output and log lines, so it is treated as data: raw HTML in it is not interpreted and images are
not loaded (a PDF renderer that fetched an image address would let a log line make the engine call any server).
"""
from __future__ import annotations

import re
import time
import unicodedata
from functools import lru_cache
from pathlib import Path

from fpdf import FPDF
from fpdf.errors import FPDFException
from fpdf.fonts import FontFace
from markdown_it import MarkdownIt

MAX_CHARS = 200_000
_FONT_ROOTS = ("/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts", "/System/Library/Fonts")
# Font families with the glyphs a report needs, as (regular, bold, italic, bold italic) and the same for mono. A
# style that a system lacks falls back to the one before it.
_SANS = (("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
         ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
         ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSans-Italic.ttf", "NotoSans-BoldItalic.ttf"))
_MONO = (("DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf", "DejaVuSansMono-Oblique.ttf", "DejaVuSansMono-BoldOblique.ttf"),
         ("LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf", "LiberationMono-Italic.ttf", "LiberationMono-BoldItalic.ttf"),
         ("NotoSansMono-Regular.ttf", "NotoSansMono-Bold.ttf", "NotoSansMono-Regular.ttf", "NotoSansMono-Bold.ttf"))
_ASCII = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                        "…": "...", "→": "->", "←": "<-", "•": "*", " ": " ", "≥": ">=",
                        "≤": "<=", "✓": "ok", "✔": "ok", "✗": "x", "●": "*", "│": "|"})
_INK, _MUTED, _RULE, _SHADE = (24, 28, 38), (105, 112, 128), (214, 218, 226), (243, 245, 248)


class ReportError(ValueError):
    """The report cannot be saved or rendered as it is; the message says why."""


def slug(title: str) -> str:
    """A file name for a title: lowercase words joined by dashes."""
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower())
    return "-".join(words)[:80].strip("-") or "report"


def clean(markdown: str) -> str:
    text = markdown.replace("\r\n", "\n").replace("\x00", "").strip()
    if len(text) < 40:
        raise ReportError("A report needs its full text in Markdown: headings, the findings and the evidence.")
    if len(text) > MAX_CHARS:
        raise ReportError(f"The report is too long ({len(text)} characters, the limit is {MAX_CHARS}). Quote the lines "
                          "that are evidence, not whole outputs.")
    return text + "\n"


@lru_cache(maxsize=1)
def _fonts() -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Paths of a sans and a mono family on this machine, or None when there is none (then the PDF uses the fonts
    built into every PDF reader, which only have Western European characters)."""
    found: dict[str, str] = {}
    wanted = {name for family in (*_SANS, *_MONO) for name in family}
    for root in _FONT_ROOTS:
        base = Path(root)
        if base.is_dir():
            for file in base.rglob("*.ttf"):
                if file.name in wanted:
                    found.setdefault(file.name, str(file))

    def family(choices) -> tuple[str, ...] | None:
        for names in choices:
            if names[0] in found:
                regular, bold = found[names[0]], found.get(names[1], found[names[0]])
                return regular, bold, found.get(names[2], regular), found.get(names[3], bold)
        return None
    sans, mono = family(_SANS), family(_MONO)
    return (sans, mono) if sans and mono else None


class _Page(FPDF):
    def __init__(self, title: str, footer_text: str, families: tuple[str, str]):
        super().__init__(format="A4")
        self.report_title, self.footer_text, (self.sans, self.mono) = title, footer_text, families

    def footer(self) -> None:
        self.set_y(-14)
        self.set_draw_color(*_RULE)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.set_y(-11)
        self.set_font(self.sans, size=8)
        self.set_text_color(*_MUTED)
        self.cell(0, 5, self.footer_text, align="L")
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()} of {{nb}}", align="R")


def _table(match: re.Match) -> str:
    """A table as fpdf2 draws it well: cells hold text only (it has no rule for code or bold inside a cell), text is
    set left, and each column is as wide as its content asks for, within limits, instead of all being equal."""
    rows = [[re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<t[dh](?:\s[^>]*)?>(.*?)</t[dh]>", row, flags=re.S)]
            for row in re.findall(r"<tr>(.*?)</tr>", match[0], flags=re.S)]
    rows = [row for row in rows if row]
    if not rows:
        return ""
    columns = max(len(row) for row in rows)
    weight = [min(48, max(7, *(len(row[i]) for row in rows if i < len(row)))) for i in range(columns)]
    share = [round(100 * w / sum(weight), 1) for w in weight]
    out = ['<table cellpadding="1.5">']
    for at, row in enumerate(rows):
        tag = "th" if at == 0 and "<th" in match[0] else "td"
        cells = ""
        for i in range(columns):
            width = f' width="{share[i]}%"' if at == 0 else ""
            text = row[i] if i < len(row) else ""
            cells += f'<{tag} align="left"{width}>{text}</{tag}>'
        out.append(f"<tr>{cells}</tr>")
    return "".join(out) + "</table>"


def _html(markdown: str) -> str:
    md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table").disable("image")
    html = md.render(markdown)
    # A link to a heading of the report itself has no target in the PDF, and fpdf2 refuses the whole document.
    html = re.sub(r'<a href="#[^"]*"[^>]*>(.*?)</a>', r"\1", html, flags=re.S)
    html = re.sub(r"<li>\s*<p>(.*?)</p>", r"<li>\1", html, flags=re.S)       # fpdf2 has no paragraph inside a list item
    html = re.sub(r"<table>.*?</table>", _table, html, flags=re.S)
    return re.sub(r"<(p|ul|ol)>", r'<\1 line-height="1.4">', html)


def to_pdf(title: str, markdown: str, created_at: float | None = None, author: str = "") -> bytes:
    """The report as a PDF: A4, the title on top, page numbers below."""
    fonts = _fonts()
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(created_at or time.time()))
    footer = f"KernelAgent report · {when}"
    plain = fonts is None

    def text(value: str) -> str:
        if not plain:
            return value
        return value.translate(_ASCII).encode("latin-1", "replace").decode("latin-1")

    pdf = _Page(text(title), text(footer), ("Helvetica", "Courier") if plain else ("ReportSans", "ReportMono"))
    if fonts:
        for name, paths in zip(("ReportSans", "ReportMono"), fonts):
            for style, path in zip(("", "B", "I", "BI"), paths):
                pdf.add_font(name, style, path)
    pdf.set_title(text(title))
    pdf.set_author(text(author or "KernelAgent"))
    pdf.set_creator("KernelAgent")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_page()
    pdf.set_text_color(*_INK)
    body = markdown
    if not re.match(r"\s*# ", body):                     # the report's own first heading is its title; add one if missing
        body = f"# {title}\n\n{body}"
    styles = {
        "h1": FontFace(family=pdf.sans, emphasis="B", size_pt=19, color=_INK),
        "h2": FontFace(family=pdf.sans, emphasis="B", size_pt=14, color=_INK),
        "h3": FontFace(family=pdf.sans, emphasis="B", size_pt=11.5, color=_INK),
        "h4": FontFace(family=pdf.sans, emphasis="B", size_pt=10.5, color=_INK),
        "code": FontFace(family=pdf.mono, size_pt=8.5, color=_INK),
        "pre": FontFace(family=pdf.mono, size_pt=8, color=_INK, fill_color=_SHADE),
        "a": FontFace(color=(10, 88, 202)),
        "blockquote": FontFace(color=_MUTED),
    }
    pdf.set_font(pdf.sans, size=10)
    try:
        pdf.write_html(text(_html(body)), tag_styles=styles, table_line_separators=True, font_family=pdf.sans,
                       li_prefix_color=_MUTED)
    except (FPDFException, NotImplementedError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise ReportError(f"This report cannot be drawn as a PDF ({exc}). Its Markdown is available.") from exc
    return bytes(pdf.output())
