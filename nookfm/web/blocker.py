"""Qt side of the ad blocker: request interceptor, page hiding script, list updates."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

from nookfm.web import adblock, ubo

_RT = QWebEngineUrlRequestInfo.ResourceType
_TYPE_NAMES = {
    _RT.ResourceTypeMainFrame: "document", _RT.ResourceTypeSubFrame: "subdocument", _RT.ResourceTypeStylesheet: "stylesheet",
    _RT.ResourceTypeScript: "script", _RT.ResourceTypeImage: "image", _RT.ResourceTypeFontResource: "font",
    _RT.ResourceTypeMedia: "media", _RT.ResourceTypeObject: "object", _RT.ResourceTypeXhr: "xhr",
    _RT.ResourceTypePing: "ping", _RT.ResourceTypeWebSocket: "websocket",
}
SCRIPT_NAME = "nookfm-adblock-hide"


class _Interceptor(QWebEngineUrlRequestInterceptor):
    def __init__(self, owner: "AdBlocker") -> None:
        super().__init__(owner)
        self._owner = owner

    def interceptRequest(self, info) -> None:  # noqa: N802 - Qt override, runs on a Chromium thread
        owner = self._owner
        if not owner.enabled:
            return
        try:
            rtype = info.resourceType()
            if rtype == _RT.ResourceTypeMainFrame:
                return  # never block the page the user asked for
            first = info.firstPartyUrl().toString()
            if owner.is_allowed(adblock.host_of(first)):
                return
            url = info.requestUrl().toString()
            action, res = owner.engine.decide(url, first, _TYPE_NAMES.get(rtype, "other"))
            if action == "redirect":
                target = ubo.resource_url(res) if owner.use_ubo else ""
                if target:
                    info.redirect(QUrl(target))
                    owner.blocked += 1
                    return
                action = "block"
            if action == "block":
                info.block(True)
                owner.blocked += 1
        except Exception:
            return


class AdBlocker(QObject):
    updated = Signal(str)  # status text after a list update

    def __init__(self, data_dir: Path, config) -> None:
        super().__init__()
        self._dir = Path(data_dir) / "adblock"
        self._config = config
        self.enabled = bool(config.get("browser.adblock", True))
        self.use_ubo = bool(config.get("browser.adblock_ubo", True)) and ubo.available()
        self._allow: set[str] = {str(h).lower() for h in (config.get("browser.adblock_allow", []) or [])}
        self.blocked = 0
        self.engine = adblock.build_engine()
        self._interceptor = _Interceptor(self)
        self._profile: Optional[QWebEngineProfile] = None
        self._script: Optional[QWebEngineScript] = None
        self.reload_lists()

    # ---- settings ------------------------------------------------------
    def is_allowed(self, host: str) -> bool:
        return bool(host) and any(host == h or host.endswith("." + h) for h in self._allow)

    def set_enabled(self, value: bool) -> None:
        self.enabled = bool(value)
        self._install_script()

    def toggle_site(self, host: str) -> bool:
        """Switch blocking off or on for one site. Returns True when blocking is now ON for it."""
        host = (host or "").lower()
        if not host:
            return True
        if host in self._allow:
            self._allow.discard(host)
        else:
            self._allow.add(host)
        self._config.set("browser.adblock_allow", sorted(self._allow))
        self._install_script()
        return host not in self._allow

    # ---- lists -----------------------------------------------------------
    def list_files(self) -> list[Path]:
        return sorted(self._dir.glob("*.txt")) if self._dir.is_dir() else []

    def reload_lists(self) -> None:
        plain, trusted = [], []
        for f in self.list_files():
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            # scriptlets named trusted-* may only come from the uBlock Origin lists, as in uBlock Origin itself
            (trusted if f.stem.startswith("uBO-") else plain).append(text)
        self.engine = adblock.build_engine(*plain, trusted_texts=tuple(trusted))

    def status_text(self) -> str:
        files = self.list_files()
        if not files:
            return f"Built-in list only ({self.engine.rule_count} rules). Press Update lists to download EasyList and EasyPrivacy."
        newest = max(f.stat().st_mtime for f in files)
        return f"{self.engine.rule_count} rules from {len(files)} downloaded lists, updated {time.strftime('%Y-%m-%d', time.localtime(newest))}."

    def update_lists(self, sources=adblock.DEFAULT_LISTS) -> None:
        """Download the filter lists in the background. Emits `updated` with a plain status sentence."""

        def work() -> None:
            self._dir.mkdir(parents=True, exist_ok=True)
            ok = 0
            problem = ""
            for name, url in sources:
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "NookFM adblock list update"})
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        data = resp.read(20_000_000)
                    if b"[Adblock" not in data[:200] and b"! " not in data[:2000]:
                        raise ValueError("not a filter list")
                    tmp = self._dir / f"{name}.txt.part"
                    tmp.write_bytes(data)
                    tmp.replace(self._dir / f"{name}.txt")
                    ok += 1
                except Exception as exc:  # network errors are reported, never raised
                    problem = f"{name}: {exc}"
            self.reload_lists()
            self._install_script()
            if ok == len(sources):
                self.updated.emit("Updated. " + self.status_text())
            else:
                self.updated.emit(f"Update incomplete ({problem}). " + self.status_text())

        threading.Thread(target=work, daemon=True, name="nookfm-adblock-update").start()

    # ---- profile ---------------------------------------------------------
    def attach(self, profile: Optional[QWebEngineProfile] = None) -> None:
        self._profile = profile or QWebEngineProfile.defaultProfile()
        self._profile.setUrlRequestInterceptor(self._interceptor)

    def make_page(self, parent=None, profile: Optional[QWebEngineProfile] = None) -> QWebEnginePage:
        """A web page that gets the site's hiding rules and scriptlets before each navigation."""
        return _AdPage(self, profile or self._profile or QWebEngineProfile.defaultProfile(), parent)

    def prepare(self, page: QWebEnginePage, url: str) -> None:
        scripts = page.scripts()
        for name in (SCRIPT_NAME, SCRIPT_NAME + "-js", SCRIPT_NAME + "-iso"):
            for old in scripts.find(name):
                scripts.remove(old)
        host = adblock.host_of(url)
        if not self.enabled or not host or self.is_allowed(host) or not url.startswith(("http://", "https://")):
            return
        rules = self.engine.page_rules(url)
        if self.use_ubo and rules["scriptlets"]:
            code = ubo.scriptlet_js(rules["scriptlets"], "MAIN")
            if code:
                self._insert(scripts, SCRIPT_NAME + "-js", code, QWebEngineScript.ScriptWorldId.MainWorld)
            code = ubo.scriptlet_js(rules["scriptlets"], "ISOLATED")
            if code:
                self._insert(scripts, SCRIPT_NAME + "-iso", code, QWebEngineScript.ScriptWorldId.ApplicationWorld)
        code = ubo.cosmetic_js(rules["css"], rules["procedural"] if self.use_ubo else [])
        if code:
            self._insert(scripts, SCRIPT_NAME, code, QWebEngineScript.ScriptWorldId.ApplicationWorld)

    @staticmethod
    def _insert(scripts, name: str, code: str, world) -> None:
        script = QWebEngineScript()
        script.setName(name)
        script.setSourceCode(code)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(world)
        script.setRunsOnSubFrames(False)
        scripts.insert(script)

    def _install_script(self) -> None:  # kept for callers; per-page scripts are built on navigation now
        return


class _AdPage(QWebEnginePage):
    def __init__(self, blocker: AdBlocker, profile, parent=None) -> None:
        super().__init__(profile, parent)
        self._blocker = blocker

    def acceptNavigationRequest(self, url, nav_type, is_main_frame) -> bool:  # noqa: N802
        if is_main_frame:
            try:
                self._blocker.prepare(self, url.toString())
            except Exception:
                pass
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


def get_adblocker(core) -> AdBlocker:
    """One blocker per application, created on first use."""
    blocker = getattr(core, "_adblocker", None)
    if blocker is None:
        blocker = AdBlocker(core.paths.data_dir, core.config)
        core._adblocker = blocker
    return blocker
