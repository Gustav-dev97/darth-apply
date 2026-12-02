"""
Servidor local compatível com OpenAI para o Gemma 3 Vision.
Roda na porta 8003 e aceita imagens via data URI base64.

Precisa rodar em um processo separado do backend principal (via subprocess),
porque o llama-cpp-python não é thread-safe para múltiplos modelos no
mesmo processo.
"""

import base64
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

try:
    from llama_cpp import Llama
    from llama_cpp.llama_multimodal import Gemma3ChatHandler
except ImportError as e:
    print(f"[vision] Erro ao importar llama_cpp: {e}", flush=True)
    sys.exit(1)

MODEL_PATH = Path.home() / "AppData" / "Roaming" / "DarthApply" / "models" / "gemma-3-4b-it-Q4_K_M.gguf"
MMPROJ_PATH = Path.home() / "AppData" / "Roaming" / "DarthApply" / "models" / "mmproj-model-f16.gguf"

print(f"[vision] Carregando modelo: {MODEL_PATH}", flush=True)
if not MODEL_PATH.exists():
    print(f"[vision] ERRO: modelo não encontrado.", flush=True)
    sys.exit(1)
if not MMPROJ_PATH.exists():
    print(f"[vision] ERRO: mmproj não encontrado.", flush=True)
    sys.exit(1)

chat_handler = Gemma3ChatHandler(mmproj_path=str(MMPROJ_PATH), verbose=True)
llm = Llama(
    model_path=str(MODEL_PATH),
    chat_handler=chat_handler,
    n_ctx=8192,
    n_gpu_layers=-1,
    verbose=True,
)
print("[vision] Modelo carregado.", flush=True)

app = FastAPI()


@app.get("/v1/models")
def list_models():
    return {
        "object": "list",
        "data": [{"id": "gemma-3-4b", "object": "model", "owned_by": "me"}],
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    try:
        body = await request.json()
    except Exception as e:
        raise HTTPException(400, f"JSON inválido: {e}")

    messages = body.get("messages", [])
    temperature = body.get("temperature", 0.1)
    max_tokens = body.get("max_tokens", 800)

    try:
        response = llm.create_chat_completion(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return JSONResponse(content=response)
    except Exception as e:
        print(f"[vision] Erro na inferência: {e}", flush=True)
        raise HTTPException(500, f"Erro na inferência: {e}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8003, log_level="warning")