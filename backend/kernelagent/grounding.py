"""Hallucination check on answers: what an answer cites that nothing in the chat supports.

A model writes CVE numbers, links and addresses that look right and are not. These three are easy to check
mechanically: each one in an answer must appear in a tool result, a document read, a message of the person, or the
inventory. Anything else is shown to the person under the answer as something to check, and the model reads the
same notice in its next turn. Plain prose cannot be checked this way; the system prompt covers it (see prompts.py).
"""
from __future__ import annotations

import re
from collections.abc import Iterable

KIND = "grounding"            # the event kind of the notice; it is not evidence itself

_LINK = re.compile(r"https?://[^\s<>\"'`)\]]+")
_CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.I)
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_IPV4 = re.compile(rf"(?<!\d)(?<!\d\.){_OCTET}(?:\.{_OCTET}){{3}}(?!\d|\.\d)")   # not inside a longer dotted number
_GENERIC_IPS = {"0.0.0.0", "255.255.255.255", "255.255.255.0", "8.8.8.8", "1.1.1.1"}
MAX_ITEMS = 8


def _link_key(link: str) -> str:
    return link.split("#")[0].rstrip(".,;:/").lower()


def evidence_of(messages: Iterable[dict]) -> list[str]:
    """The texts an answer may rely on: tool results, the person's messages, and notices other than this check's
    own. The model's earlier answers are not evidence: an invented number repeated is still invented."""
    texts = []
    for m in messages:
        role = m.get("role")
        if role in ("tool", "user"):
            texts.append(str(m.get("content") or ""))
        elif role == "event" and (m.get("meta") or {}).get("kind") != KIND:
            texts.append(str(m.get("content") or ""))
        elif role == "assistant":
            texts.extend(str(c.get("arguments") or "") for c in m.get("tool_calls") or [])   # what it chose to run
    return texts


def ungrounded(answer: str, evidence: Iterable[str]) -> list[str]:
    """CVE numbers, links and IPv4 addresses in `answer` that appear in none of `evidence`."""
    text = "\n".join(evidence)
    links = {_link_key(link) for link in _LINK.findall(text)}
    cves = {c.upper() for c in _CVE.findall(text)}
    ips = set(_IPV4.findall(text))
    found = [link.rstrip(".,;:") for link in _LINK.findall(answer) if _link_key(link) not in links]
    found += [c.upper() for c in _CVE.findall(answer) if c.upper() not in cves]
    found += [ip for ip in _IPV4.findall(answer)
              if ip not in ips and ip not in _GENERIC_IPS and not ip.startswith("127.")]
    return list(dict.fromkeys(found))[:MAX_ITEMS]


def notice(items: list[str]) -> str:
    them = "it" if len(items) == 1 else "them"
    return ("Check before you rely on this answer: it mentions " + ", ".join(items) + ", which no tool result, "
            f"document or message in this chat contained. The model may have made {them} up. Ask it to verify "
            f"{them} with a tool, or confirm {them} yourself.")
