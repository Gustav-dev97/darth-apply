import os
import signal
import sys
import asyncio
import subprocess
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict
from fastapi import FastAPI, Body
from fastapi.middleware.cors import CORSMiddleware
from uvicorn import Config, Server

from inference import infer_text_api

from db.paths import get_db_path
from db.session import Base, engine
from db import models  # noqa: F401

from api import profile_router, resume_router
from ai.proxy import router as ai_proxy_router

PORT_API = 8008
PORT_LLAMA = 8001
PORT_VISION = 8003

server_instance = None
_llama_process: subprocess.Popen | None = None
_vision_process: subprocess.Popen | None = None


def _start_llama_server() -> subprocess.Popen | None:
    """Inicia o llama-cpp server do Gemma 2 (texto) na porta 8001."""
    model_path = (
        Path.home()
        / "AppData"
        / "Roaming"
        / "DarthApply"
        / "models"
        / "gemma-2-9b-it-Q6_K.gguf"
    )
    if not model_path.exists():
        print(f"[sidecar] Modelo de texto não encontrado.", flush=True)
        return None

    print(f"[sidecar] Iniciando Gemma 2 server em 127.0.0.1:{PORT_LLAMA}...", flush=True)
    try:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "llama_cpp.server",
                "--model",
                str(model_path),
                "--host",
                "127.0.0.1",
                "--port",
                str(PORT_LLAMA),
                "--n_ctx",
                "4096",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return proc
    except Exception as e:
        print(f"[sidecar] Falha ao iniciar Gemma 2: {e}", flush=True)
        return None


def _start_vision_server() -> subprocess.Popen | None:
    """
    Inicia o servidor de visão (Gemma 3) na porta 8003.
    Usa o script vision_server.py (não o -m llama_cpp.server),
    porque a CLI do llama_cpp.server não suporta --mmproj.
    """
    model_path = (
        Path.home()
        / "AppData"
        / "Roaming"
        / "DarthApply"
        / "models"
        / "gemma-3-4b-it-Q4_K_M.gguf"
    )
    mmproj_path = (
        Path.home()
        / "AppData"
        / "Roaming"
        / "DarthApply"
        / "models"
        / "mmproj-model-f16.gguf"
    )
    if not model_path.exists() or not mmproj_path.exists():
        print(f"[sidecar] Modelo de visão ou mmproj não encontrado. IA de visão desabilitada.", flush=True)
        return None

    vision_script = Path(__file__).parent / "ai" / "vision_server.py"
    if not vision_script.exists():
        print(f"[sidecar] vision_server.py não encontrado em {vision_script}.", flush=True)
        return None

    print(f"[sidecar] Iniciando Gemma 3 Vision server em 127.0.0.1:{PORT_VISION}...", flush=True)
    try:
        proc = subprocess.Popen(
            [sys.executable, str(vision_script)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return proc
    except Exception as e:
        print(f"[sidecar] Falha ao iniciar servidor de visão: {e}", flush=True)
        return None


def _stop_process(proc: subprocess.Popen | None, name: str) -> None:
    if proc is None:
        return
    print(f"[sidecar] Encerrando {name}...", flush=True)
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _llama_process, _vision_process

    print(f"[sidecar] Database: {get_db_path()}", flush=True)
    Base.metadata.create_all(bind=engine)
    print("[sidecar] Database ready.", flush=True)

    _llama_process = _start_llama_server()
    _vision_process = _start_vision_server()

    try:
        yield
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("[sidecar] Shutting down gracefully...", flush=True)
    finally:
        _stop_process(_llama_process, "Gemma 2 server")
        _stop_process(_vision_process, "Gemma 3 Vision server")


app = FastAPI(
    title="API server",
    version="0.1.0",
    lifespan=lifespan,
)

origins = ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profile_router)
app.include_router(resume_router)
app.include_router(ai_proxy_router)


@app.get("/v1/connect")
def connect_to_api_server():
    host = f"http://localhost:{PORT_API}"
    return {
        "message": f"Connected to api server on port {PORT_API}.",
        "data": {"port": PORT_API, "pid": os.getpid(), "host": host},
    }


@app.get("/v1/db-status")
def db_status():
    from sqlalchemy import inspect
    inspector = inspect(engine)
    return {"db_path": str(get_db_path()), "tables": inspector.get_table_names()}


class T_Query(TypedDict):
    prompt: str


@app.post("/v1/completions")
def llm_completion(payload: T_Query = Body(...)):
    return infer_text_api.completions(payload)


def kill_process():
    os.kill(os.getpid(), signal.SIGINT)


def start_api_server(**kwargs):
    global server_instance
    port = kwargs.get("port", PORT_API)
    try:
        if server_instance is None:
            config = Config(app, host="127.0.0.1", port=port, log_level="info")
            server_instance = Server(config)
            asyncio.run(server_instance.serve())
    except Exception as e:
        print(f"[sidecar] Error starting API server: {e}", flush=True)


def stdin_loop():
    while True:
        user_input = sys.stdin.readline().strip()
        if user_input == "sidecar shutdown":
            kill_process()


def start_input_thread():
    try:
        t = threading.Thread(target=stdin_loop)
        t.daemon = True
        t.start()
    except Exception:
        pass


if __name__ == "__main__":
    start_input_thread()
    start_api_server()