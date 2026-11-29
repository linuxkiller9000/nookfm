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

    __slots__ = ("pattern", "_rx", "exception", "third_party", "types", "not_types", "domains", "not_domains", "raw", "redirect", "important", "deny_allow")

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
        self.redirect = ""
        self.important = False
        self.deny_allow = frozenset()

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



_EXT_RE = re.compile(r"^([^#]*?)(#@?[#?$%]@?#?|#@?\?#)(.*)$")
_EXT_SEPS = {"##", "#@#", "#?#", "#@?#", "#$#", "#@$#", "#%#", "#@%#"}


def _looks_like_network(line: str, m) -> bool:
    if m.group(2) not in _EXT_SEPS:
        return True
    dom = m.group(1)
    return any(c in dom for c in "/*|^$ \"")


def parse_scriptlet_args(text: str) -> list[str]:
    """Split the argument list of +js(name, a, b): commas split, quotes group, backslash-comma is a literal comma."""
    out, cur, quote, i = [], [], "", 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and text[i + 1] in ",\\" + "\"'`":
            cur.append(text[i + 1] if text[i + 1] == "," else ch + text[i + 1])
            i += 2
            continue
        if quote:
            if ch == quote:
                quote = ""
            else:
                cur.append(ch)
        elif ch in "\"'`" and not "".join(cur).strip():
            quote = ch
            cur = []
        elif ch == ",":
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    last = "".join(cur).strip()
    if last or out:
        out.append(last)
    return out


_PROC_OPS = (":has-text(", ":matches-css(", ":matches-css-before(", ":matches-css-after(", ":matches-media(", ":matches-path(",
             ":matches-attr(", ":min-text-length(", ":upward(", ":remove(", ":xpath(", ":others(", ":watch-attr(",
             ":-abp-has(", ":-abp-contains(", ":contains(", ":nth-ancestor(", ":not(:has-text(")
_SUPPORTED_OPS = {":has-text", ":-abp-contains", ":contains", ":upward", ":remove", ":matches-css", ":matches-css-before",
                  ":matches-css-after", ":nth-ancestor", ":min-text-length"}


def _compile_procedural(selector: str):
    """None for a plain CSS selector, False for procedural syntax we do not run, else a JSON-able list of steps."""
    if not any(op in selector for op in _PROC_OPS):
        return None
    steps = []
    pos = 0
    pat = re.compile(r":(has-text|-abp-contains|contains|upward|remove|matches-css-before|matches-css-after|matches-css|nth-ancestor|min-text-length)\(")
    unsupported = re.compile(r":(matches-media|matches-path|matches-attr|xpath|others|watch-attr|-abp-has|not\(:has-text)\(")
    if unsupported.search(selector):
        return False
    while True:
        m = pat.search(selector, pos)
        if not m:
            tail = selector[pos:].strip()
            if tail:
                steps.append(["css", tail] if steps else ["css", tail])
            break
        head = selector[pos : m.start()]
        if head.strip() or not steps:
            steps.append(["css", head] if head.strip() else ["css", "*"])
        depth, j = 1, m.end()
        while j < len(selector) and depth:
            if selector[j] == "(":
                depth += 1
            elif selector[j] == ")":
                depth -= 1
            j += 1
        if depth:
            return False
        steps.append([m.group(1), selector[m.end() : j - 1]])
        pos = j
    if not steps or steps[0][0] != "css":
        return False
    return steps


def _host_keys(host: str) -> list[str]:
    """The hostname and each parent domain, plus entity forms (example.* for example.co.uk)."""
    labels = host.split(".")
    keys = [".".join(labels[i:]) for i in range(len(labels))]
    ents = []
    for i in range(len(labels) - 1):
        for cut in (1, 2):
            if len(labels) - i - cut >= 1:
                ents.append(".".join(labels[i : len(labels) - cut]) + ".*")
    return keys + ents


@dataclass
class FilterEngine:
    rules_by_token: dict = field(default_factory=dict)
    untokened: list = field(default_factory=list)
    hide_selectors: list = field(default_factory=list)
    redirect_rules: list = field(default_factory=list)
    host_cosmetic: dict = field(default_factory=dict)  # hostname or entity -> [(selector, is_exception)]
    host_style: dict = field(default_factory=dict)  # hostname -> [(selector, css, is_exception)]
    host_procedural: dict = field(default_factory=dict)  # hostname -> [(compiled json, raw selector, is_exception)]
    scriptlets: dict = field(default_factory=dict)  # hostname ("" for any) -> [(args tuple, is_exception)]
    rule_count: int = 0
    ext_count: int = 0

    def add_lines(self, text: str, max_rules: int = 400000, trusted: bool = False) -> None:
        for line in text.splitlines():
            if self.rule_count >= max_rules:
                break
            self.add_rule(line, trusted)

    def add_rule(self, line: str, trusted: bool = False) -> None:
        line = line.strip()
        if not line or line.startswith(("!", "[")):
            return
        m = _EXT_RE.match(line)
        if m and not _looks_like_network(line, m):
            self._add_ext(m.group(1), m.group(2), m.group(3), trusted)
            return
        if "$$" in line:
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
        important = False
        redirect = ""
        redirect_rule = False
        deny_allow = frozenset()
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
                elif name in ("important", "match-case", "first-party", "1p", "3p", "all", "doc", "ghide", "document"):
                    if name in ("first-party", "1p"):
                        third = False
                    elif name == "3p":
                        third = True
                    elif name == "important":
                        important = True
                elif name.startswith("denyallow="):
                    deny_allow = frozenset(d for d in name[10:].split("|") if d and not d.startswith("~"))
                elif name.startswith(("redirect=", "redirect-rule=")):
                    redirect_rule = name.startswith("redirect-rule=")
                    redirect = name.split("=", 1)[1]
                else:
                    return  # unsupported option (removeparam, csp, header, ...): skip the rule instead of over-blocking
        if not line or line == "|" or len(line) < 3 and not line.startswith("||"):
            return
        rule = _Rule(line, exception, third, frozenset(types), frozenset(not_types), frozenset(domains), frozenset(not_domains), raw=line)
        rule.important = important
        rule.deny_allow = deny_allow
        if redirect:
            rule.redirect = redirect
            if redirect_rule:
                rule.important = False
                self.redirect_rules.append(rule)
                self.rule_count += 1
                return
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

    def decide(self, url: str, page_url: str = "", resource_type: str = "other"):
        """Returns ("allow" | "block" | "redirect", redirect resource name)."""
        host = host_of(url)
        if not host:
            return "allow", ""
        page_host = host_of(page_url)
        third = bool(page_host) and _registrable(host) != _registrable(page_host)
        url_lc = url.lower()

        def applies(rule) -> bool:
            if rule.third_party is not None and rule.third_party != third:
                return False
            if rule.types and resource_type not in rule.types:
                return False
            if rule.not_types and resource_type in rule.not_types:
                return False
            if rule.domains and not _domain_match(page_host, rule.domains):
                return False
            if rule.not_domains and _domain_match(page_host, rule.not_domains):
                return False
            if rule.deny_allow and _domain_match(host, rule.deny_allow):
                return False
            return bool(rule.regex.search(url))

        blocker = None
        excepted = False
        for rule in self._candidates(url_lc):
            if not applies(rule):
                continue
            if rule.exception:
                excepted = True
            elif rule.important:
                blocker = rule
                excepted = False
                break
            elif blocker is None or (rule.redirect and not blocker.redirect):
                blocker = rule
        if blocker is None or excepted:
            return "allow", ""
        if blocker.redirect:
            return "redirect", blocker.redirect
        for rule in self.redirect_rules:
            if applies(rule):
                return "redirect", rule.redirect
        return "block", ""

    def should_block(self, url: str, page_url: str = "", resource_type: str = "other") -> bool:
        return self.decide(url, page_url, resource_type)[0] != "allow"

    # ---- extended filters: element hiding per site, scriptlets, procedural cosmetics ------------------
    def _add_ext(self, domains: str, sep: str, body: str, trusted: bool) -> None:
        exception = sep.startswith("#@")
        kind = sep.replace("@", "")
        hosts = [h.strip().lower() for h in domains.split(",") if h.strip()]
        neg = [h[1:] for h in hosts if h.startswith("~")]
        pos = [h for h in hosts if not h.startswith("~")]
        body = body.strip()
        if not body or kind in ("#$#", "#%#"):
            return
        if body.startswith("+js("):
            if not body.endswith(")"):
                return
            args = parse_scriptlet_args(body[4:-1])
            if not args:
                if exception:
                    for h in pos or [""]:
                        self.scriptlets.setdefault(h, []).append(((), True, tuple(neg)))
                return
            name = args[0]
            if name.startswith("trusted-") and not trusted:
                return
            for h in pos or [""]:
                if h == "" and not exception:
                    continue  # a scriptlet for every site is not allowed
                self.scriptlets.setdefault(h, []).append((tuple(args), exception, tuple(neg)))
                self.ext_count += 1
            return
        if body.startswith("^") or kind not in ("##", "#?#"):
            return  # HTML filtering is not supported
        style = ""
        if ":style(" in body and body.endswith(")"):
            i = body.rindex(":style(")
            style = body[i + 7 : -1]
            body = body[:i]
        if not body:
            return
        proc = _compile_procedural(body)
        if proc is False:
            return
        if not pos:
            if not exception and not neg and not style and proc is None:
                self.hide_selectors.append(body)
                self.ext_count += 1
                return
            pos = [""]
        for h in pos:
            if style:
                self.host_style.setdefault(h, []).append((body, style, exception))
            elif proc is not None:
                self.host_procedural.setdefault(h, []).append((proc, body, exception, tuple(neg)))
            else:
                self.host_cosmetic.setdefault(h, []).append((body, exception, tuple(neg)))
            self.ext_count += 1

    def page_rules(self, page_url: str):
        """Everything that applies to one page: scriptlets, CSS to inject, procedural cosmetic rules."""
        host = host_of(page_url)
        keys = _host_keys(host) if host else []
        scripts, script_ex, global_ex = [], set(), False
        for k in keys + [""]:
            for args, exc, sneg in self.scriptlets.get(k, ()):
                if sneg and any(host == n or host.endswith("." + n) for n in sneg):
                    continue
                if exc:
                    if not args:
                        global_ex = True
                    else:
                        script_ex.add(args)
                else:
                    scripts.append(args)
        if global_ex:
            scripts = []
        seen = set()
        out_scripts = []
        for a in scripts:
            if a in script_ex or a in seen:
                continue
            seen.add(a)
            out_scripts.append(list(a))
        hide, unhide = [], set()
        styled = []
        procedural = []
        for k in keys:
            for sel, exc, neg in self.host_cosmetic.get(k, ()):
                if neg and any(host == n or host.endswith("." + n) for n in neg):
                    continue
                (unhide.add(sel) if exc else hide.append(sel))
            for sel, css, exc in self.host_style.get(k, ()):
                if not exc:
                    styled.append((sel, css))
            for proc, raw, exc, neg in self.host_procedural.get(k, ()):
                if neg and any(host == n or host.endswith("." + n) for n in neg):
                    continue
                if exc:
                    unhide.add(raw)
                else:
                    procedural.append((proc, raw))
        generic = [x for x in self.hide_selectors if x not in unhide]
        css_lines = []
        seen_sel = set()
        for sel in generic[:6000] + hide:
            if sel in unhide or sel in seen_sel or len(sel) > 400:
                continue
            seen_sel.add(sel)
            css_lines.append(f"{sel} {{ display: none !important; }}")
        for sel, css in styled:
            css_lines.append(f"{sel} {{ {css} }}")
        procs = [p for p, raw in procedural if raw not in unhide]
        return {"scriptlets": out_scripts, "css": css_lines, "procedural": procs}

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


def build_engine(*texts: str, trusted_texts: tuple = ()) -> FilterEngine:
    eng = FilterEngine()
    eng.add_lines(BUILTIN_RULES)
    for t in texts:
        eng.add_lines(t)
    for t in trusted_texts:
        eng.add_lines(t, trusted=True)
    return eng


_UA = "https://ublockorigin.github.io/uAssets/filters/"
DEFAULT_LISTS = (
    ("EasyList", "https://easylist.to/easylist/easylist.txt"),
    ("EasyPrivacy", "https://easylist.to/easylist/easyprivacy.txt"),
    ("uBO-filters", _UA + "filters.min.txt"),
    ("uBO-badware", _UA + "badware.min.txt"),
    ("uBO-privacy", _UA + "privacy.min.txt"),
    ("uBO-quick-fixes", _UA + "quick-fixes.min.txt"),
    ("uBO-unbreak", _UA + "unbreak.min.txt"),
)
