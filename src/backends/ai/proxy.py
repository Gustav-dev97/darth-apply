"""
Proxy de requisições OpenAI → llama-cpp.
As rotas são montadas no FastAPI principal (porta 8008),
para o CrewAI falar direto com o backend.
"""

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

router = APIRouter(tags=["ai-proxy"])

LLAMA_CPP_URL = "http://127.0.0.1:8001/v1"


@router.post("/v1/chat/completions")
async def proxy_chat_completions(request: Request):
    try:
        body = await request.json()
    except Exception as e:
        return JSONResponse(
            status_code=400,
            content={"error": f"JSON inválido: {e}"},
        )

    messages = body.get("messages", [])
    system_content = ""
    new_messages = []
    for msg in messages:
        if msg.get("role") == "system":
            system_content += msg.get("content", "") + "\n"
        else:
            if system_content and msg.get("role") == "user" and not new_messages:
                msg["content"] = system_content + msg["content"]
                system_content = ""
            new_messages.append(msg)

    if system_content:
        new_messages.insert(0, {"role": "user", "content": system_content})

    body["messages"] = new_messages

    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(
                f"{LLAMA_CPP_URL}/chat/completions",
                json=body,
                headers={"Content-Type": "application/json"},
            )
            if resp.status_code >= 400:
                return JSONResponse(
                    status_code=resp.status_code,
                    content={
                        "error": "llama-cpp retornou erro",
                        "llama_cpp_body": resp.text[:2000],
                    },
                )
            return Response(
                content=resp.content,
                status_code=resp.status_code,
                headers={"Content-Type": "application/json"},
            )
    except httpx.ConnectError as e:
        return JSONResponse(
            status_code=503,
            content={
                "error": "llama-cpp server não acessível em 127.0.0.1:8001",
                "detail": str(e),
            },
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Erro no proxy: {type(e).__name__}", "detail": str(e)},
        )


@router.get("/v1/models")
async def proxy_models():
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(f"{LLAMA_CPP_URL}/models")
            return Response(
                content=resp.content,
                status_code=resp.status_code,
                headers={"Content-Type": "application/json"},
            )
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={"error": "llama-cpp server não acessível", "detail": str(e)},
        )