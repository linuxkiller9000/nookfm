"""s-search engine: fd + ripgrep integration with cancellation, saved searches, and fallbacks."""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from nookfm.core.config import ConfigManager
from nookfm.core.paths import AppPaths
from nookfm.search.filters import SearchMode, SearchQuery
from nookfm.search.providers import SearchHit, SearchProvider
from nookfm.tasks.manager import TaskContext

logger = logging.getLogger(__name__)

SearchResult = SearchHit


@dataclass
class SearchReport:
    hits: list[SearchHit]
    backend_used: str
    truncated: bool
    warnings: list[str]
    elapsed_ms: float


class SSearchEngine:
    """Asynchronous-friendly search engine using fd and rg with graceful fallbacks."""

    def __init__(self, paths: AppPaths, config: ConfigManager) -> None:
        self._paths = paths
        self._config = config
        self._extra_providers: list[SearchProvider] = []

    def register_provider(self, provider: SearchProvider) -> None:
        self._extra_providers.append(provider)

    def fd_binary(self) -> Optional[str]:
        custom = str(self._config.get("search.fd_path", "") or "").strip()
        if custom and shutil.which(custom):
            return shutil.which(custom)
        return shutil.which("fd") or shutil.which("fdfind")

    def rg_binary(self) -> Optional[str]:
        custom = str(self._config.get("search.rg_path", "") or "").strip()
        if custom and shutil.which(custom):
            return shutil.which(custom)
        return shutil.which("rg")

    def capabilities(self) -> dict[str, Optional[str]]:
        return {
            "fd": self.fd_binary(),
            "rg": self.rg_binary(),
        }

    def execute(
        self,
        query: SearchQuery,
        ctx: Optional[TaskContext] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> SearchReport:
        t0 = time.monotonic()
        warnings: list[str] = []
        hits: list[SearchHit] = []
        backends: list[str] = []
        truncated = False

        def is_cancelled() -> bool:
            if ctx is not None and ctx.is_cancelled:
                return True
            if cancel_check is not None and cancel_check():
                return True
            return False

        if query.use_regex and query.text.strip():
            try:
                re.compile(query.text.strip())
            except re.error:
                # Searching for nothing is worse than searching for the text as typed.
                query = dataclasses.replace(query, use_regex=False)
                warnings.append("That is not a valid regular expression, so it was searched for as plain text.")

        if not query.root_dir.is_dir():
            return SearchReport(
                hits=[],
                backend_used="none",
                truncated=False,
                warnings=[f"Search root does not exist: {query.root_dir}"],
                elapsed_ms=0.0,
            )

        from nookfm.core.rust_bridge import load_rust_core

        rs = load_rust_core()

        if query.mode in (SearchMode.FILENAME, SearchMode.BOTH):
            fd_exe = self.fd_binary()
            if fd_exe:
                backends.append("fd")
                fn_hits, fn_trunc = self._run_fd(fd_exe, query, ctx, is_cancelled)
                hits.extend(fn_hits)
                truncated = truncated or fn_trunc
            elif rs is not None:
                backends.append("rust-walk")
                raw_hits, fn_trunc = rs.native_filename_search(
                    str(query.root_dir),
                    query.text,
                    use_regex=query.use_regex,
                    exact_match=query.exact_match,
                    case_sensitive=query.case_sensitive,
                    include_hidden=query.include_hidden,
                    extensions=list(query.extensions),
                    exclusions=list(query.exclusions),
                    min_size_bytes=query.min_size_bytes,
                    max_size_bytes=query.max_size_bytes,
                    modified_within_days=query.modified_within_days,
                    max_results=query.max_results,
                )
                hits.extend(
                    SearchHit(
                        path=Path(h.path),
                        match_type=h.match_type,
                        line_number=int(h.line_number),
                        snippet=h.snippet,
                        size=int(h.size),
                        modified=float(h.modified),
                        is_dir=bool(h.is_dir),
                    )
                    for h in raw_hits
                )
                truncated = truncated or bool(fn_trunc)
            else:
                backends.append("python-walk")
                warnings.append("fd is not installed; using bounded Python directory fallback (Arch: pacman -S fd).")
                fn_hits, fn_trunc = self._run_python_filename_search(query, is_cancelled)
                hits.extend(fn_hits)
                truncated = truncated or fn_trunc

        if query.mode in (SearchMode.CONTENT, SearchMode.BOTH) and query.text.strip():
            rg_exe = self.rg_binary()
            if rg_exe:
                backends.append("rg")
                rg_hits, rg_trunc = self._run_rg(rg_exe, query, ctx, is_cancelled)
                hits.extend(rg_hits)
                truncated = truncated or rg_trunc
            elif rs is not None:
                backends.append("rust-grep")
                raw_hits, rg_trunc = rs.native_content_search(
                    str(query.root_dir),
                    query.text,
                    use_regex=query.use_regex,
                    exact_match=query.exact_match,
                    case_sensitive=query.case_sensitive,
                    include_hidden=query.include_hidden,
                    extensions=list(query.extensions),
                    exclusions=list(query.exclusions),
                    min_size_bytes=query.min_size_bytes,
                    max_size_bytes=query.max_size_bytes,
                    modified_within_days=query.modified_within_days,
                    max_results=query.max_results,
                )
                hits.extend(
                    SearchHit(
                        path=Path(h.path),
                        match_type=h.match_type,
                        line_number=int(h.line_number),
                        snippet=h.snippet,
                        size=int(h.size),
                        modified=float(h.modified),
                        is_dir=bool(h.is_dir),
                    )
                    for h in raw_hits
                )
                truncated = truncated or bool(rg_trunc)
            else:
                backends.append("python-grep")
                warnings.append("ripgrep (rg) is not installed; using bounded Python text fallback (Arch: pacman -S ripgrep).")
                rg_hits, rg_trunc = self._run_python_content_search(query, is_cancelled)
                hits.extend(rg_hits)
                truncated = truncated or rg_trunc

        for prov in self._extra_providers:
            if is_cancelled():
                break
            try:
                hits.extend(prov.search(query, is_cancelled))
            except Exception:
                logger.exception("Plugin search provider '%s' failed", getattr(prov, "provider_id", "?"))

        if query.text.strip() and self._config.get("search.save_history", True):
            self.record_history(query.text.strip())

        return SearchReport(
            hits=hits[: query.max_results],
            backend_used="+".join(backends) or "none",
            truncated=truncated or len(hits) > query.max_results,
            warnings=warnings,
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
        )

    def _matches_stat_filters(self, path: Path, query: SearchQuery) -> tuple[bool, int, float, bool]:
        try:
            st = path.lstat()
        except OSError:
            return False, 0, 0.0, False
        is_dir = path.is_dir()
        if not is_dir:
            if query.min_size_bytes is not None and st.st_size < query.min_size_bytes:
                return False, 0, 0.0, False
            if query.max_size_bytes is not None and st.st_size > query.max_size_bytes:
                return False, 0, 0.0, False
        if query.modified_within_days is not None:
            cutoff = time.time() - (query.modified_within_days * 86400)
            if st.st_mtime < cutoff:
                return False, 0, 0.0, False
        return True, (0 if is_dir else st.st_size), st.st_mtime, is_dir

    def _run_fd(
        self,
        fd_exe: str,
        query: SearchQuery,
        ctx: Optional[TaskContext],
        is_cancelled: Callable[[], bool],
    ) -> tuple[list[SearchHit], bool]:
        args = [fd_exe, "--color", "never"]
        if query.include_hidden:
            args.append("--hidden")
        if query.case_sensitive:
            args.append("--case-sensitive")
        else:
            args.append("--ignore-case")
        if not query.use_regex:
            args.append("--fixed-strings")
        for ext in query.extensions:
            clean = ext.strip().lstrip(".")
            if clean:
                args.extend(["--extension", clean])
        for excl in query.exclusions:
            if excl.strip():
                args.extend(["--exclude", excl.strip()])
        if query.modified_within_days is not None:
            args.extend(["--changed-within", f"{query.modified_within_days}d"])

        pattern = query.text.strip()
        if query.exact_match and pattern:
            args.remove("--fixed-strings") if "--fixed-strings" in args else None
            pattern = f"^{re.escape(pattern)}$"
        # "--" so a name that starts with a dash is a pattern, not an option.
        args.extend(["--", pattern or ".", str(query.root_dir)])

        hits: list[SearchHit] = []
        truncated = False
        # stderr is discarded: fd and rg print one line per unreadable folder, and an unread pipe
        # fills up and freezes the search.
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
        if ctx:
            ctx.register_process(proc)
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                if is_cancelled():
                    proc.terminate()
                    break
                raw = line.rstrip("\r\n")
                if not raw:
                    continue
                p = Path(raw)
                ok, sz, mtime, is_dir = self._matches_stat_filters(p, query)
                if not ok:
                    continue
                hits.append(SearchHit(path=p, match_type="filename", size=sz, modified=mtime, is_dir=is_dir))
                if len(hits) >= query.max_results:
                    truncated = True
                    proc.terminate()
                    break
        finally:
            if ctx:
                ctx.unregister_process(proc)
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        return hits, truncated

    def _run_rg(
        self,
        rg_exe: str,
        query: SearchQuery,
        ctx: Optional[TaskContext],
        is_cancelled: Callable[[], bool],
    ) -> tuple[list[SearchHit], bool]:
        args = [rg_exe, "--json", "--no-heading", "--max-filesize", "8M"]
        if query.include_hidden:
            args.append("--hidden")
        if query.case_sensitive:
            args.append("--case-sensitive")
        else:
            args.append("--ignore-case")
        if not query.use_regex:
            args.append("--fixed-strings")
        if query.exact_match:
            args.append("--word-regexp")
        for ext in query.extensions:
            clean = ext.strip().lstrip(".")
            if clean:
                args.extend(["--glob", f"*.{clean}"])
        for excl in query.exclusions:
            if excl.strip():
                args.extend(["--glob", f"!{excl.strip()}"])
        args.extend(["--", query.text, str(query.root_dir)])

        hits: list[SearchHit] = []
        truncated = False
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
        if ctx:
            ctx.register_process(proc)
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                if is_cancelled():
                    proc.terminate()
                    break
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") != "match":
                    continue
                data = ev["data"]
                p = Path(data["path"]["text"])
                ok, sz, mtime, is_dir = self._matches_stat_filters(p, query)
                if not ok:
                    continue
                line_num = int(data.get("line_number") or 0)
                snippet = (data.get("lines", {}).get("text") or "").strip()[:180]
                hits.append(
                    SearchHit(
                        path=p,
                        match_type="content",
                        line_number=line_num,
                        snippet=snippet,
                        size=sz,
                        modified=mtime,
                        is_dir=is_dir,
                    )
                )
                if len(hits) >= query.max_results:
                    truncated = True
                    proc.terminate()
                    break
        finally:
            if ctx:
                ctx.unregister_process(proc)
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        return hits, truncated

    def _compile_matcher(self, query: SearchQuery) -> Optional[re.Pattern[str]]:
        text = query.text.strip()
        if not text:
            return None
        flags = 0 if query.case_sensitive else re.IGNORECASE
        if query.exact_match:
            return re.compile(f"^{re.escape(text)}$", flags)
        if query.use_regex:
            try:
                return re.compile(text, flags)
            except re.error:
                return re.compile(re.escape(text), flags)
        return re.compile(re.escape(text), flags)

    def _run_python_filename_search(
        self,
        query: SearchQuery,
        is_cancelled: Callable[[], bool],
    ) -> tuple[list[SearchHit], bool]:
        pattern = self._compile_matcher(query)
        exts = {f".{e.strip().lstrip('.').lower()}" for e in query.extensions if e.strip()}
        exclusions = set(query.exclusions)
        hits: list[SearchHit] = []
        truncated = False

        for root, dirs, files in os.walk(query.root_dir, followlinks=False):
            if is_cancelled():
                break
            dirs[:] = [
                d
                for d in dirs
                if d not in exclusions and (query.include_hidden or not d.startswith("."))
            ]
            for name in dirs + files:
                if is_cancelled():
                    break
                if not query.include_hidden and name.startswith("."):
                    continue
                if name in exclusions:
                    continue
                p = Path(root) / name
                if exts and (p.is_dir() or p.suffix.lower() not in exts):
                    continue
                if pattern is not None and not pattern.search(name):
                    continue
                ok, sz, mtime, is_dir = self._matches_stat_filters(p, query)
                if not ok:
                    continue
                hits.append(SearchHit(path=p, match_type="filename", size=sz, modified=mtime, is_dir=is_dir))
                if len(hits) >= query.max_results:
                    truncated = True
                    return hits, truncated
        return hits, truncated

    def _run_python_content_search(
        self,
        query: SearchQuery,
        is_cancelled: Callable[[], bool],
    ) -> tuple[list[SearchHit], bool]:
        pattern = self._compile_matcher(query)
        if pattern is None:
            return [], False
        exts = {f".{e.strip().lstrip('.').lower()}" for e in query.extensions if e.strip()}
        exclusions = set(query.exclusions)
        hits: list[SearchHit] = []
        truncated = False
        max_file_bytes = 2 * 1024 * 1024  # 2 MiB guard in fallback mode

        for root, dirs, files in os.walk(query.root_dir, followlinks=False):
            if is_cancelled():
                break
            dirs[:] = [
                d
                for d in dirs
                if d not in exclusions and (query.include_hidden or not d.startswith("."))
            ]
            for name in files:
                if is_cancelled():
                    break
                if not query.include_hidden and name.startswith("."):
                    continue
                p = Path(root) / name
                if exts and p.suffix.lower() not in exts:
                    continue
                ok, sz, mtime, is_dir = self._matches_stat_filters(p, query)
                if not ok or sz > max_file_bytes:
                    continue
                try:
                    with p.open("rb") as fh:
                        sample = fh.read(512)
                        if b"\x00" in sample:
                            continue
                    with p.open("r", encoding="utf-8", errors="replace") as fh:
                        for line_no, line in enumerate(fh, 1):
                            if is_cancelled():
                                break
                            if pattern.search(line):
                                hits.append(
                                    SearchHit(
                                        path=p,
                                        match_type="content",
                                        line_number=line_no,
                                        snippet=line.strip()[:180],
                                        size=sz,
                                        modified=mtime,
                                        is_dir=is_dir,
                                    )
                                )
                                if len(hits) >= query.max_results:
                                    truncated = True
                                    return hits, truncated
                                break
                except OSError:
                    continue
        return hits, truncated

    def record_history(self, term: str) -> None:
        hist = list(self._config.get("search.history", []) or [])
        if term in hist:
            hist.remove(term)
        hist.insert(0, term)
        self._config.set("search.history", hist[:30])

    def get_history(self) -> list[str]:
        return list(self._config.get("search.history", []) or [])

    def list_saved_searches(self) -> list[dict]:
        if not self._paths.saved_searches_file.is_file():
            return []
        try:
            data = json.loads(self._paths.saved_searches_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_search(self, name: str, query: SearchQuery) -> None:
        saved = [s for s in self.list_saved_searches() if s.get("name") != name]
        payload = asdict(query)
        payload["root_dir"] = str(query.root_dir)
        payload["mode"] = query.mode.value
        payload["name"] = name
        saved.insert(0, payload)
        self._paths.saved_searches_file.write_text(json.dumps(saved[:40], indent=2) + "\n", encoding="utf-8")

    def delete_saved_search(self, name: str) -> None:
        saved = [s for s in self.list_saved_searches() if s.get("name") != name]
        self._paths.saved_searches_file.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
