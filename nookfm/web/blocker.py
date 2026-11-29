"""Qt side of the ad blocker: request interceptor, page hiding script, list updates."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineScript, QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

from nookfm.web import adblock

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
            if owner.engine.should_block(url, first, _TYPE_NAMES.get(rtype, "other")):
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
        texts = []
        for f in self.list_files():
            try:
                texts.append(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
        self.engine = adblock.build_engine(*texts)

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
        self._install_script()

    def _install_script(self) -> None:
        profile = self._profile
        if profile is None:
            return
        scripts = profile.scripts()
        for old in scripts.find(SCRIPT_NAME):
            scripts.remove(old)
        css = self.engine.hiding_css() if self.enabled else ""
        if not css:
            return
        allow = json.dumps(sorted(self._allow))
        js = (
            "(function(){try{var a=" + allow + ";var h=location.hostname;"
            "for(var i=0;i<a.length;i++){if(h===a[i]||h.endsWith('.'+a[i]))return;}"
            "var s=document.createElement('style');s.textContent=" + json.dumps(css) + ";"
            "(document.head||document.documentElement).appendChild(s);}catch(e){}})();"
        )
        script = QWebEngineScript()
        script.setName(SCRIPT_NAME)
        script.setSourceCode(js)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        script.setRunsOnSubFrames(True)
        scripts.insert(script)


def get_adblocker(core) -> AdBlocker:
    """One blocker per application, created on first use."""
    blocker = getattr(core, "_adblocker", None)
    if blocker is None:
        blocker = AdBlocker(core.paths.data_dir, core.config)
        core._adblocker = blocker
    return blocker
