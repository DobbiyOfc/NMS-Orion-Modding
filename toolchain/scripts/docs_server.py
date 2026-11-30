"""OrionCore Local Docs Server + 1-Click Engine API Auto-Updater (`toolchain/scripts/docs_server.py`).

Serves `docs/site/index.html` on `http://127.0.0.1:8765` and exposes:
  - `POST /api/update-engine` -> runs Autopilot, Live Globals Scanner, RTTI Batch Discover,
    XRef Mapper, 14 Space POI Families Mapper, and rebuilds `docs/site/index.html`.
  - `GET /api/update-status`  -> returns live JSON progress & log stream for the site modal.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SITE_DIR = ROOT / "docs" / "WebDocApi"

_STATE_LOCK = threading.Lock()
_UPDATE_STATE: dict[str, Any] = {
    "state": "idle",  # idle | running | done | error
    "current_step": "",
    "started_at": 0.0,
    "elapsed_sec": 0.0,
    "error": "",
    "steps": [],
    "logs": [],
}


def _pick_python_exe() -> str:
    """Prefer a Python interpreter that has pefile/iced_x86 installed."""
    candidates = [
        Path(sys.executable),
        ROOT.parent / "NMS Modding Python" / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv" / "Scripts" / "python.exe",
    ]
    for cand in candidates:
        if not cand.exists():
            continue
        try:
            r = subprocess.run(
                [str(cand), "-c", "import pefile, iced_x86"],
                capture_output=True,
                timeout=5,
            )
            if r.returncode == 0:
                return str(cand)
        except Exception:
            continue
    return sys.executable


def _append_log(line: str) -> None:
    with _STATE_LOCK:
        _UPDATE_STATE["logs"].append(line)
        if len(_UPDATE_STATE["logs"]) > 200:
            _UPDATE_STATE["logs"] = _UPDATE_STATE["logs"][-200:]


def _run_update_pipeline() -> None:
    py = _pick_python_exe()
    pipeline: list[tuple[str, list[str]]] = [
        ("1/7 Autopilot (Offsets & Signatures)", [py, "-m", "toolchain.reflect.autopilot"]),
        (
            "2/7 MBIN Schemas & Enums (2,900+ Structs)",
            [
                py,
                "-c",
                "from toolchain.mbin.schema_extractor import SchemaRegistry; "
                "r = SchemaRegistry.load_or_extract(force=True); "
                "print(f'[MBINSchemas] Extracted {len(r.classes)} structs')",
            ],
        ),
        (
            "3/7 Live Globals (34 Singletons)",
            [
                py,
                "-c",
                "from toolchain.reflect.scanners.globals_scanner import GlobalsScanner; "
                "sc = GlobalsScanner(); res = sc.scan(); sc.save_cache(res); "
                "print(f'[Globals] Mapped {len(res)} singletons')",
            ],
        ),
        ("4/7 RTTI & VTables (batch_discover)", [py, "-m", "toolchain.reflect.scanners.batch_discover"]),
        ("5/7 XRef Functions (xref_mapper)", [py, "-m", "toolchain.reflect.scanners.xref_mapper"]),
        ("6/7 Space POIs (14 POI Families)", [py, "-m", "toolchain.reflect.scanners.space_poi_mapper"]),
        ("7/7 Rebuild Engine API Site", [py, str(ROOT / "toolchain" / "scripts" / "build_docs_site.py")]),
    ]

    with _STATE_LOCK:
        _UPDATE_STATE["state"] = "running"
        _UPDATE_STATE["started_at"] = time.monotonic()
        _UPDATE_STATE["elapsed_sec"] = 0.0
        _UPDATE_STATE["error"] = ""
        _UPDATE_STATE["logs"] = [f"[Updater] Using Python: {py}"]
        _UPDATE_STATE["steps"] = [{"label": lbl, "status": "pending"} for lbl, _ in pipeline]

    try:
        for idx, (label, cmd) in enumerate(pipeline):
            with _STATE_LOCK:
                _UPDATE_STATE["current_step"] = label
                _UPDATE_STATE["steps"][idx]["status"] = "running"
            _append_log(f"\n>>> {label}")

            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                txt = line.rstrip()
                if txt:
                    _append_log(txt)
                with _STATE_LOCK:
                    _UPDATE_STATE["elapsed_sec"] = round(time.monotonic() - _UPDATE_STATE["started_at"], 1)
            rc = proc.wait()

            with _STATE_LOCK:
                _UPDATE_STATE["elapsed_sec"] = round(time.monotonic() - _UPDATE_STATE["started_at"], 1)
                if rc == 0:
                    _UPDATE_STATE["steps"][idx]["status"] = "done"
                else:
                    # Non-fatal for optional scanners if NMS.exe is not present; fatal only for final rebuild
                    _UPDATE_STATE["steps"][idx]["status"] = "error"
                    _append_log(f"[WARN] Step '{label}' exited with code {rc}")
                    if idx == len(pipeline) - 1:
                        _UPDATE_STATE["state"] = "error"
                        _UPDATE_STATE["error"] = f"Rebuild failed (exit {rc})"
                        return

        with _STATE_LOCK:
            _UPDATE_STATE["state"] = "done"
            _UPDATE_STATE["current_step"] = "Completed"
            _UPDATE_STATE["elapsed_sec"] = round(time.monotonic() - _UPDATE_STATE["started_at"], 1)
    except Exception as exc:
        with _STATE_LOCK:
            _UPDATE_STATE["state"] = "error"
            _UPDATE_STATE["error"] = str(exc)
            _UPDATE_STATE["elapsed_sec"] = round(time.monotonic() - _UPDATE_STATE["started_at"], 1)
        _append_log(f"[ERROR] {exc}")


class OrionDocsHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(SITE_DIR), **kwargs)

    def _send_json(self, code: int, obj: dict[str, Any]) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/api/update-status":
            with _STATE_LOCK:
                snap = dict(_UPDATE_STATE)
                if snap["state"] == "running":
                    snap["elapsed_sec"] = round(time.monotonic() - snap["started_at"], 1)
            self._send_json(200, snap)
            return
        if self.path in ("/", "/index.html"):
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        if self.path == "/api/update-engine":
            with _STATE_LOCK:
                if _UPDATE_STATE["state"] == "running":
                    self._send_json(200, {"ok": True, "running": True, "message": "Update already in progress"})
                    return
            t = threading.Thread(target=_run_update_pipeline, daemon=True)
            t.start()
            self._send_json(200, {"ok": True, "running": True, "message": "Engine API update started"})
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def log_message(self, format: str, *args: Any) -> None:
        return


def serve_docs(port: int = 8765, open_browser: bool = True) -> int:
    from toolchain.scripts.build_docs_site import build_docs_site

    if not (SITE_DIR / "index.html").exists():
        build_docs_site()

    url = f"http://127.0.0.1:{port}/"
    server = ThreadingHTTPServer(("127.0.0.1", port), OrionDocsHandler)
    print(f"[OrionDocs] Serving Engine API Reference at {url}")
    print("[OrionDocs] Click 'Atualizar Engine API' in the top bar to refresh XRefs, RTTI, Globals & 14 POI Families.")
    print("[OrionDocs] Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="OrionCore Docs Site Server + 1-Click Engine API Updater")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true")
    args = p.parse_args()
    return serve_docs(port=args.port, open_browser=not args.no_open)


if __name__ == "__main__":
    raise SystemExit(main())
