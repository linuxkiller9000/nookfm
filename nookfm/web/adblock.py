"""Ad and tracker blocking for the built-in browser.

This is NOT the uBlock Origin extension. It is a built-in blocker that reads the same free filter lists
(EasyList, EasyPrivacy, uBlock's own lists use the same syntax) and blocks matching network requests before
they are sent, plus hides common ad boxes on the page. It supports the common subset of the list syntax:
`||domain^`, `|` anchors, `*` and `^` wildcards, `@@` exceptions, `$third-party`, `$domain=`, and resource
type options, and generic `##selector` hiding rules. It does not support scriptlets, redirects, `$removeparam`,
procedural cosmetic filters or the extension's dynamic filtering.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlsplit

# A small built-in list so blocking works before any list is downloaded.
BUILTIN_RULES = """
||doubleclick.net^
||googlesyndication.com^
||googleadservices.com^
||google-analytics.com^
||googletagmanager.com^
||googletagservices.com^
||adservice.google.com^
||adsystem.com^
||amazon-adsystem.com^
||adnxs.com^
||adsrvr.org^
||advertising.com^
||taboola.com^
||outbrain.com^
||criteo.com^
||criteo.net^
||pubmatic.com^
||rubiconproject.com^
||openx.net^
||casalemedia.com^
||moatads.com^
||scorecardresearch.com^
||quantserve.com^
||hotjar.com^
||facebook.net^$third-party
||connect.facebook.net^
||ads.twitter.com^
||analytics.twitter.com^
||ads.youtube.com^
||youtube.com/api/stats/ads
||youtube.com/pagead/
||youtube.com/get_midroll_
||yandexadexchange.net^
||popads.net^
||propellerads.com^
||exoclick.com^
||juicyads.com^
||adcolony.com^
||unityads.unity3d.com^
||ads.pubmatic.com^
/pagead/ads?
/adframe.
/ads/banner
/banner_ads/
##.adsbygoogle
##.ad-banner
##.ad-container
##.ad-slot
##ins.adsbygoogle
##[id^="google_ads_"]
##[id^="div-gpt-ad"]
##.sponsored-ad
##.advert
##.ytd-ad-slot-renderer
##ytd-ad-slot-renderer
##ytd-promoted-sparkles-web-renderer
###masthead-ad
##.video-ads
##.ytp-ad-module
"""

_TYPE_MAP = {
    "script": "script", "image": "image", "stylesheet": "stylesheet", "subdocument": "subdocument",
    "xmlhttprequest": "xhr", "media": "media", "font": "font", "ping": "ping", "websocket": "websocket",
    "document": "document", "object": "object", "other": "other",
}


class _Rule:
    """One filter. The regex is built on first use: most of a big list is never tested against a page."""

    __slots__ = ("pattern", "_rx", "exception", "third_party", "types", "not_types", "domains", "not_domains", "raw")

    def __init__(self, pattern, exception, third_party, types, not_types, domains, not_domains, raw=""):
        self.pattern = pattern
        self._rx = None
        self.exception = exception
        self.third_party = third_party
        self.types = types
        self.not_types = not_types
        self.domains = domains
        self.not_domains = not_domains
        self.raw = raw

    @property
    def regex(self):
        if self._rx is None:
            self._rx = _pattern_to_regex(self.pattern) or re.compile(r"(?!)")
        return self._rx


@dataclass
class _UnusedRule:
    regex: "re.Pattern[str]"
    exception: bool
    third_party: Optional[bool] = None  # None: either
    types: frozenset = frozenset()
    not_types: frozenset = frozenset()
    domains: frozenset = frozenset()
    not_domains: frozenset = frozenset()
    raw: str = ""


def _pattern_to_regex(pattern: str) -> Optional["re.Pattern[str]"]:
    p = pattern
    prefix = ""
    if p.startswith("||"):
        p = p[2:]
        prefix = r"^[a-z][a-z0-9+.-]*://(?:[^/?#]*\.)?"
    elif p.startswith("|"):
        p = p[1:]
        prefix = "^"
    suffix = ""
    if p.endswith("|"):
        p = p[:-1]
        suffix = "$"
    out = []
    for ch in p:
        if ch == "*":
            out.append(".*")
        elif ch == "^":
            out.append(r"(?:[^a-z0-9_.%-]|$)")
        else:
            out.append(re.escape(ch))
    try:
        return re.compile(prefix + "".join(out) + suffix, re.IGNORECASE)
    except re.error:
        return None


def _tokens(pattern: str) -> list[str]:
    return re.findall(r"[a-z0-9]{3,}", pattern.lower().replace("||", " "))


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _registrable(host: str) -> str:
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _domain_match(host: str, domains: frozenset) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


@dataclass
class FilterEngine:
    rules_by_token: dict = field(default_factory=dict)
    untokened: list = field(default_factory=list)
    hide_selectors: list = field(default_factory=list)
    rule_count: int = 0

    def add_lines(self, text: str, max_rules: int = 200000) -> None:
        for line in text.splitlines():
            if self.rule_count >= max_rules:
                break
            self.add_rule(line)

    def add_rule(self, line: str) -> None:
        line = line.strip()
        if not line or line.startswith(("!", "[")):
            return
        if "##" in line:
            domain_part, _sep, selector = line.partition("##")
            if domain_part == "" and selector and not selector.startswith("+js") and ":" not in selector.split("[")[0]:
                self.hide_selectors.append(selector)
            return
        if "#@#" in line or "#?#" in line or "#$#" in line or "#%#" in line or "$$" in line:
            return
        exception = line.startswith("@@")
        if exception:
            line = line[2:]
        options = ""
        if "$" in line:
            line, _s, options = line.rpartition("$")
        third = None
        types: set[str] = set()
        not_types: set[str] = set()
        domains: set[str] = set()
        not_domains: set[str] = set()
        if options:
            for opt in options.split(","):
                opt = opt.strip().lower()
                neg = opt.startswith("~")
                name = opt[1:] if neg else opt
                if name == "third-party":
                    third = not neg
                elif name in _TYPE_MAP:
                    (not_types if neg else types).add(_TYPE_MAP[name])
                elif name.startswith("domain="):
                    for d in name[7:].split("|"):
                        if d.startswith("~"):
                            not_domains.add(d[1:])
                        elif d:
                            domains.add(d)
                elif name in ("important", "match-case", "first-party", "1p", "3p"):
                    if name in ("first-party", "1p"):
                        third = False
                    elif name == "3p":
                        third = True
                else:
                    return  # unsupported option: skip the rule instead of over-blocking
        if not line or line == "|" or len(line) < 3 and not line.startswith("||"):
            return
        rule = _Rule(line, exception, third, frozenset(types), frozenset(not_types), frozenset(domains), frozenset(not_domains), raw=line)
        toks = _tokens(line)
        if toks:
            key = max(toks, key=len)
            self.rules_by_token.setdefault(key, []).append(rule)
        else:
            self.untokened.append(rule)
        self.rule_count += 1

    def _candidates(self, url_lc: str):
        for tok in set(re.findall(r"[a-z0-9]{3,}", url_lc)):
            bucket = self.rules_by_token.get(tok)
            if bucket:
                yield from bucket
        yield from self.untokened

    def should_block(self, url: str, page_url: str = "", resource_type: str = "other") -> bool:
        host = host_of(url)
        if not host:
            return False
        page_host = host_of(page_url)
        third = bool(page_host) and _registrable(host) != _registrable(page_host)
        url_lc = url.lower()
        blocked = False
        for rule in self._candidates(url_lc):
            if rule.third_party is not None and rule.third_party != third:
                continue
            if rule.types and resource_type not in rule.types:
                continue
            if rule.not_types and resource_type in rule.not_types:
                continue
            if rule.domains and not _domain_match(page_host, rule.domains):
                continue
            if rule.not_domains and _domain_match(page_host, rule.not_domains):
                continue
            if not rule.regex.search(url):
                continue
            if rule.exception:
                return False
            blocked = True
        return blocked

    def hiding_css(self, limit: int = 2500) -> str:
        sels = []
        seen = set()
        for s in self.hide_selectors:
            if s in seen or len(s) > 200:
                continue
            seen.add(s)
            sels.append(s)
            if len(sels) >= limit:
                break
        if not sels:
            return ""
        # chunk: one bad selector must not break the others
        return "\n".join(f"{s} {{ display: none !important; }}" for s in sels)


def build_engine(*texts: str) -> FilterEngine:
    eng = FilterEngine()
    eng.add_lines(BUILTIN_RULES)
    for t in texts:
        eng.add_lines(t)
    return eng


DEFAULT_LISTS = (
    ("EasyList", "https://easylist.to/easylist/easylist.txt"),
    ("EasyPrivacy", "https://easylist.to/easylist/easyprivacy.txt"),
)
