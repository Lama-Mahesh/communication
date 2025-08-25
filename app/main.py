import os
from fastapi import FastAPI, Depends, HTTPException, Body, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .auth import current_user, user_from_query_token, UserCtx
from .schema import MessageOut
from .chat import manager, ensure_chat_indexes, assert_can_chat, persist_message, get_history, to_oid

API_PREFIX = "/api/v1"
WS_PREFIX  = "/ws/v1"
ROOT_PATH  = os.getenv("ROOT_PATH", "")
CORS_ORIG  = os.getenv("CORS_ALLOW_ORIGINS", "*").split(",")

api = FastAPI(title="Communication Service", version="1.0.0", root_path=ROOT_PATH)

api.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIG,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api.mount("/static", StaticFiles(directory="static"), name="static")

@api.on_event("startup")
async def startup():
    await ensure_chat_indexes()

@api.get("/healthz")
async def healthz():
    return {"status": "ok"}

# -------- REST --------
@api.get(f"{API_PREFIX}/jobs/{{job_id}}/chat/history", response_model=dict, tags=["chat"])
async def chat_history(job_id: str, user: UserCtx = Depends(current_user), limit: int = Query(50, ge=1, le=200)):
    job_oid = to_oid(job_id)
    await assert_can_chat(user.user_id, job_oid)
    return {"job_id": job_id, "messages": await get_history(job_oid, limit)}

@api.post(f"{API_PREFIX}/jobs/{{job_id}}/chat/send", response_model=dict, tags=["chat"])
async def chat_send(job_id: str, user: UserCtx = Depends(current_user), body: dict = Body(...)):
    job_oid = to_oid(job_id)
    await assert_can_chat(user.user_id, job_oid)
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "text required")
    msg = await persist_message(job_oid, user.user_id, user.role, text)
    msg["type"] = "message"
    await manager.broadcast(job_id, msg)
    return {"ok": True, "message": msg}

# -------- WebSocket --------
@api.websocket(f"{WS_PREFIX}/jobs/{{job_id}}")
async def ws_job_chat(websocket: WebSocket, job_id: str):
    """
    Connect:
      ws://localhost:8100/ws/v1/jobs/<jobId>?token=<JWT>
    Where:
      - jobId is a 24-hex Mongo ObjectId
      - token is a REAL JWT (RS256), with 'sub' = user ObjectId, 'role' claim
    """
    token = websocket.query_params.get("token")
    try:
        user = user_from_query_token(token)
        job_oid = to_oid(job_id)
        await assert_can_chat(user.user_id, job_oid)
        await manager.connect(job_id, websocket)
        await websocket.send_json({"type": "join", "job_id": job_id, "sender_id": str(user.user_id)})
        while True:
            payload = await websocket.receive_json()
            text = (payload.get("text") or "").strip()
            if not text:
                await websocket.send_json({"type":"error","message":"text required"})
                continue
            msg = await persist_message(job_oid, user.user_id, user.role, text)
            msg["type"] = "message"
            await manager.broadcast(job_id, msg)
    except WebSocketDisconnect:
        manager.disconnect(job_id, websocket)
    except Exception as e:
        try:
            await websocket.send_json({"type":"error","message": str(e)})
        finally:
            await websocket.close()
