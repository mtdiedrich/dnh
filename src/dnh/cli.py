"""Single-command launcher: starts the LLM inference server and the web UI.

Env vars:
  DNH_LLM_BASE_URL     OpenAI-compatible endpoint URL  (skip auto-start if set)
  DNH_LLM_MODEL        Model name/alias for API calls   (default: local or llama3)
  DNH_LLM_MODEL_PATH   Path to .gguf file               (fallback when --model absent)
  DNH_LLM_SERVER_EXE   Override llama-server binary path
  DNH_LLM_CTX_SIZE     Override context size            (default: 8192)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib import request as url_request

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Prefer the venv's own python.exe so the subprocess gets a clean sys.path
# (sys.executable inside a uv tool is the standalone uv Python, not the venv
# Python, which causes conda's site-packages to leak in via user-site).
_VENV_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_VENV_PYTHON = (
    _VENV_ROOT / "Scripts" / "python.exe"   # Windows
    if (_VENV_ROOT / "Scripts" / "python.exe").exists()
    else _VENV_ROOT / "bin" / "python"       # Unix
)


def _find_llm_server_exe() -> str | None:
    """Locate llama-server: env override → PATH → WinGet packages."""
    from_env = os.getenv("DNH_LLM_SERVER_EXE", "").strip()
    if from_env:
        return from_env
    found = shutil.which("llama-server")
    if found:
        return found
    local_app_data = os.getenv("LOCALAPPDATA", "")
    if local_app_data:
        winget_dir = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if winget_dir.is_dir():
            matches = list(winget_dir.rglob("llama-server.exe"))
            if matches:
                return str(matches[0])
    return None


def _find_model(model_arg: str) -> str | None:
    """Resolve model path: CLI arg → env var → first .gguf in models/."""
    if model_arg:
        return model_arg
    from_env = os.getenv("DNH_LLM_MODEL_PATH", "").strip()
    if from_env:
        return from_env
    models_dir = _PROJECT_ROOT / "models"
    if models_dir.is_dir():
        gguf_files = sorted(models_dir.glob("*.gguf"))
        if gguf_files:
            return str(gguf_files[0])
    return None


def _wait_for_server(base_url: str, timeout_s: float = 120.0, poll_s: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            with url_request.urlopen(f"{base_url}/health", timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_s)


def _start_llm_server(
    model_path: str,
    base_url: str,
    ctx_size: int,
    startup_timeout_s: float = 120.0,
) -> "subprocess.Popen[bytes] | None":
    """Start llama-server if not already running. Returns Popen or None (already up)."""
    try:
        with url_request.urlopen(f"{base_url}/health", timeout=2) as resp:
            if resp.status == 200:
                return None
    except Exception:
        pass

    exe = _find_llm_server_exe()
    if exe is None:
        raise RuntimeError(
            "llama-server not found. Install llama.cpp or set DNH_LLM_SERVER_EXE."
        )

    from urllib.parse import urlparse
    parsed = urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = str(parsed.port or 8080)

    proc = subprocess.Popen(
        [exe, "--host", host, "--port", port,
         "--model", model_path, "--alias", "local",
         "--ctx-size", str(ctx_size)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    if not _wait_for_server(base_url, timeout_s=startup_timeout_s):
        proc.terminate()
        proc.wait(timeout=5)
        raise RuntimeError(f"llama-server did not become ready within {startup_timeout_s}s.")

    return proc


def _start_web_server_proc(host: str, port: int) -> "subprocess.Popen[bytes]":
    """Launch uvicorn using the venv's python.exe for a clean, conda-free sys.path."""
    python = str(_VENV_PYTHON) if _VENV_PYTHON.exists() else sys.executable
    clean_env = dict(os.environ)
    clean_env.pop("PYTHONPATH", None)
    return subprocess.Popen(
        [python, "-m", "uvicorn", "dnh.app.main:app",
         "--host", host, "--port", str(port), "--log-level", "warning"],
        env=clean_env,
    )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="dnh — LLM-Piloted RPG Engine")
    parser.add_argument("--port", type=int, default=8000,
                        help="Web UI port (default: 8000)")
    parser.add_argument("--llm-url", default="", metavar="URL",
                        help="OpenAI-compatible endpoint URL (skips auto-start)")
    parser.add_argument("--llm-model", default="", metavar="NAME",
                        help="Model name/alias sent in API requests")
    parser.add_argument("--model", default="", metavar="PATH",
                        help="Path to .gguf model file")
    parser.add_argument("--ctx-size", type=int,
                        default=int(os.getenv("DNH_LLM_CTX_SIZE", "8192")),
                        metavar="N",
                        help="llama-server context size (default: 8192)")
    parser.add_argument("--no-browser", action="store_true",
                        help="Do not open a browser tab automatically")
    args = parser.parse_args()

    llm_proc: "subprocess.Popen[bytes] | None" = None

    # ── Resolve LLM endpoint ──────────────────────────────────────────────
    llm_url = args.llm_url or os.getenv("DNH_LLM_BASE_URL", "").strip()

    if llm_url:
        llm_model = args.llm_model or os.getenv("DNH_LLM_MODEL", "llama3")
        print(f"Using LLM endpoint: {llm_url}  model={llm_model}")
    else:
        model_path = _find_model(args.model)
        if model_path:
            llm_url = "http://127.0.0.1:8080"
            llm_model = args.llm_model or os.getenv("DNH_LLM_MODEL", "local")
            print(f"Starting LLM server with {Path(model_path).name} …")
            try:
                llm_proc = _start_llm_server(model_path, llm_url, args.ctx_size)
                if llm_proc is None:
                    print("LLM server was already running.")
                else:
                    print(f"LLM server ready at {llm_url}  (ctx={args.ctx_size})")
            except RuntimeError as exc:
                print(f"Warning: {exc}")
                print("Proceeding without a verified LLM server — turns may fail.")
        else:
            llm_url = "http://127.0.0.1:11434"
            llm_model = args.llm_model or os.getenv("DNH_LLM_MODEL", "llama3")
            print(f"No model found — assuming Ollama at {llm_url}  model={llm_model}")
            print("Tip: place a .gguf in models/ and ensure llama-server is on PATH,")
            print("     or set DNH_LLM_BASE_URL / DNH_LLM_MODEL.")

    os.environ["DNH_LLM_BASE_URL"] = llm_url
    os.environ["DNH_LLM_MODEL"] = llm_model

    # ── Start web server as subprocess (avoids PYTHONPATH contamination) ──
    web_proc = _start_web_server_proc("0.0.0.0", args.port)
    time.sleep(1.5)  # give uvicorn time to bind

    web_url = f"http://localhost:{args.port}"
    print(f"\ndnh is running at {web_url}")
    if not args.no_browser:
        webbrowser.open(web_url)
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down…")
    finally:
        web_proc.terminate()
        try:
            web_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            web_proc.kill()
        if llm_proc is not None:
            llm_proc.terminate()
            try:
                llm_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                llm_proc.kill()


if __name__ == "__main__":
    main()
