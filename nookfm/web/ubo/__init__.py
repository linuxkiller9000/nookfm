"""Glue for the uBlock Origin pieces we reuse (GPLv3, see LICENSE in this folder).

`scriptlets.json` and `resources.json` are generated from uBlock Origin's own source by
scripts/build_ubo_scriptlets.mjs. The scriptlet functions inside are uBlock Origin's code,
Copyright (C) Raymond Hill and contributors, GPL-3.0-or-later. The code in this file only
assembles them into a page script; it is part of NookFM.
"""

from __future__ import annotations

import base64
import json
import re
from functools import lru_cache
from pathlib import Path

_HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def _scriptlets() -> tuple[dict, dict]:
    try:
        data = json.loads((_HERE / "scriptlets.json").read_text(encoding="utf-8"))["scriptlets"]
    except (OSError, ValueError, KeyError):
        return {}, {}
    alias = {}
    for name, d in data.items():
        alias[name] = name
        alias[name[:-3] if name.endswith(".js") else name] = name
        for a in d.get("aliases", []):
            alias[a] = name
            alias[a[:-3] if a.endswith(".js") else a] = name
    return data, alias


@lru_cache(maxsize=1)
def _resources() -> tuple[dict, dict]:
    try:
        data = json.loads((_HERE / "resources.json").read_text(encoding="utf-8"))["resources"]
    except (OSError, ValueError, KeyError):
        return {}, {}
    alias = {}
    for name, d in data.items():
        alias[name] = name
        for a in d.get("aliases", []):
            alias[a] = name
    return data, alias


def available() -> bool:
    return bool(_scriptlets()[0])


def scriptlet_names() -> list[str]:
    return sorted(_scriptlets()[0])


_DECL = re.compile(r"^\s*(?:async\s+)?(?:function\*?|class)\s+([A-Za-z_$][\w$]*)")


def _closure(name: str, data: dict, seen: dict) -> None:
    if name in seen or name not in data:
        return
    seen[name] = None  # placeholder keeps dependency order stable and stops cycles
    for dep in data[name].get("deps", []):
        _closure(dep, data, seen)
    seen.pop(name)
    seen[name] = data[name]["code"]


def scriptlet_js(calls: list[list[str]], world: str = "MAIN") -> str:
    """One script that runs every scriptlet call ([name, arg, ...]) of the given world ("MAIN" or "ISOLATED"), each in try/catch."""
    data, alias = _scriptlets()
    codes: dict = {}
    runs = []
    for call in calls:
        if not call:
            continue
        name = alias.get(call[0]) or alias.get(call[0] + ".js")
        if not name:
            # a few +js() names are plain resources (noeval, nobab2, ...): their text is itself the script
            r = resource(call[0]) if world == "MAIN" else None
            if r and r[0] == "application/javascript":
                runs.append("try{" + r[1].decode("utf-8", "replace") + "\n}catch(e){}")
            continue
        if data[name].get("world", "MAIN") != world:
            continue
        _closure(name, data, codes)
        m = _DECL.match(data[name]["code"])
        if not m:
            continue
        runs.append(f"try{{{m.group(1)}(...{json.dumps(call[1:])});}}catch(e){{}}")
    if not runs:
        return ""
    body = "\n".join(codes.values())
    if not codes:
        return "(function(){\n" + "\n".join(runs) + "\n})();"
    return "(function(){\n'use strict';\nconst scriptletGlobals={};\n" + body + "\n" + "\n".join(runs) + "\n})();"


def resource(name: str):
    """(mime, bytes) for a redirect resource name or alias, or None."""
    data, alias = _resources()
    key = alias.get(name) or alias.get(name + ".js")
    if not key:
        return None
    d = data[key]
    return d["mime"], base64.b64decode(d["b64"])


def resource_data_url(name: str) -> str:
    r = resource(name)
    if r is None:
        return ""
    mime, raw = r
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


_COSMETIC_JS = r"""
(function(){
 try{
  var css=%CSS%, procs=%PROCS%;
  function addStyle(){
   if(!css) return true;
   var root=document.head||document.documentElement; if(!root) return false;
   var s=document.createElement('style'); s.textContent=css; root.appendChild(s); css=''; return true;
  }
  function textOf(n){return n.textContent||'';}
  function toRe(a){var m=/^\/(.*)\/([a-z]*)$/.exec(a); if(m){try{return new RegExp(m[1],m[2]);}catch(e){}} return null;}
  function run(steps){
   var nodes=[document]; var out=[], first=true, hide=true;
   for(var i=0;i<steps.length;i++){
    var op=steps[i][0], arg=steps[i][1], next=[];
    if(op==='css'){
     for(var k=0;k<nodes.length;k++){
      try{
       if(first){ next.push.apply(next, document.querySelectorAll(arg)); }
       else { var q=/^\s*[>+~]/.test(arg)? ':scope '+arg : ':scope '+arg; next.push.apply(next, nodes[k].querySelectorAll(q)); }
      }catch(e){}
     }
     first=false;
    } else if(op==='has-text'||op==='-abp-contains'||op==='contains'){
     var re=toRe(arg);
     next=nodes.filter(function(n){var t=textOf(n); return re? re.test(t) : t.indexOf(arg)!==-1;});
    } else if(op==='min-text-length'){
     var L=parseInt(arg,10)||0; next=nodes.filter(function(n){return textOf(n).length>=L;});
    } else if(op==='upward'||op==='nth-ancestor'){
     var n0=parseInt(arg,10);
     nodes.forEach(function(n){
      var c=n;
      if(!isNaN(n0)){ for(var j=0;j<n0&&c;j++) c=c.parentElement; }
      else { try{ c=n.parentElement? n.parentElement.closest(arg):null; }catch(e){c=null;} }
      if(c) next.push(c);
     });
    } else if(op==='matches-css'||op==='matches-css-before'||op==='matches-css-after'){
     var pe=op==='matches-css-before'?'::before':op==='matches-css-after'?'::after':null;
     var ix=arg.indexOf(':'); var prop=arg.slice(0,ix).trim(), want=arg.slice(ix+1).trim(); var wre=toRe(want);
     next=nodes.filter(function(n){
      try{var v=getComputedStyle(n,pe).getPropertyValue(prop); return wre? wre.test(v): v===want;}catch(e){return false;}
     });
    } else if(op==='remove'){ hide=false; next=nodes; }
    nodes=next;
   }
   if(first) return;
   nodes.forEach(function(n){
    if(!n||n===document||n.__nookDone) return; n.__nookDone=true;
    if(hide) n.style.setProperty('display','none','important'); else n.remove();
   });
  }
  var pending=false;
  function runAll(){pending=false; for(var i=0;i<procs.length;i++){try{run(procs[i]);}catch(e){}}}
  function schedule(){ if(pending||!procs.length) return; pending=true; setTimeout(runAll,150); }
  if(!addStyle()){
   var mo0=new MutationObserver(function(){ if(addStyle()) mo0.disconnect(); });
   mo0.observe(document,{childList:true,subtree:true});
  }
  if(procs.length){
   document.addEventListener('DOMContentLoaded',schedule);
   var mo=new MutationObserver(schedule);
   var start=function(){ mo.observe(document.documentElement||document,{childList:true,subtree:true}); schedule(); };
   if(document.documentElement) start(); else document.addEventListener('DOMContentLoaded',start);
  }
 }catch(e){}
})();
"""


def cosmetic_js(css_lines: list[str], procedural: list) -> str:
    if not css_lines and not procedural:
        return ""
    return _COSMETIC_JS.replace("%CSS%", json.dumps("\n".join(css_lines))).replace("%PROCS%", json.dumps(procedural))


# ---- serving the redirect resources -----------------------------------------------------------
# Chromium refuses a redirect from a web request to a data: URL, so the neutered resources are served from a tiny
# loopback-only HTTP server (127.0.0.1, GET only, only the bundled resources, nothing else).
import http.server
import threading
from urllib.parse import unquote

_server = None
_server_lock = threading.Lock()


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # silence
        return

    def do_GET(self) -> None:  # noqa: N802
        name = unquote(self.path.split("?", 1)[0].lstrip("/"))
        r = resource(name)
        if r is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        mime, raw = r
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        self.wfile.write(raw)

    do_HEAD = do_GET  # noqa: N815


def resource_url(name: str) -> str:
    """http://127.0.0.1:<port>/<resource> for a redirect resource, starting the server on first use. '' if unknown."""
    global _server
    data, alias = _resources()
    key = alias.get(name) or alias.get(name + ".js")
    if not key:
        return ""
    with _server_lock:
        if _server is None:
            try:
                _server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
            except OSError:
                return ""
            threading.Thread(target=_server.serve_forever, daemon=True, name="nookfm-ubo-resources").start()
        return f"http://127.0.0.1:{_server.server_port}/{key}"
