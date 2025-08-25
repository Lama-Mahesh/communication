from datetime import datetime, timezone
from typing import Dict, Set
from fastapi import HTTPException
from starlette.websockets import WebSocket, WebSocketDisconnect
from bson import ObjectId
from .db import db
import os

messages = db["messages"]
jobs     = db[os.getenv("JOBS_COLLECTION", "jobs")]

def now(): return datetime.now(timezone.utc)

class RoomManager:
    def __init__(self):
        self.rooms: Dict[str, Set[WebSocket]] = {}

    def room(self, job_id: str) -> Set[WebSocket]:
        return self.rooms.setdefault(job_id, set())

    async def connect(self, job_id: str, ws: WebSocket):
        await ws.accept()
        self.room(job_id).add(ws)

    def disconnect(self, job_id: str, ws: WebSocket):
        self.room(job_id).discard(ws)

    async def broadcast(self, job_id: str, payload: dict):
        dead = []
        for ws in list(self.room(job_id)):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(job_id, ws)

manager = RoomManager()

async def ensure_chat_indexes():
    await messages.create_index([("job_id", 1), ("sent_at", 1)])
    await jobs.create_index("_id")  # already exists, harmless

def to_oid(s: str) -> ObjectId:
    try:
        return ObjectId(s)
    except Exception:
        raise HTTPException(400, "Invalid ObjectId")

async def assert_can_chat(user_id: ObjectId, job_oid: ObjectId) -> dict:
    job = await jobs.find_one({"_id": job_oid})
    if not job:
        raise HTTPException(404, "Job not found")
    is_customer  = job.get("customerId") == user_id
    is_tradesman = job.get("tradesmenId") == user_id
    if not (is_customer or is_tradesman):
        raise HTTPException(403, "Not allowed to chat on this job")
    return job

async def persist_message(job_oid: ObjectId, sender_id: ObjectId, role: str, text: str) -> dict:
    doc = {
        "job_id": job_oid,
        "sender_id": sender_id,
        "role": role,
        "text": text,
        "sent_at": now()
    }
    await messages.insert_one(doc)
    return {
        "job_id": str(job_oid),
        "sender_id": str(sender_id),
        "role": role,
        "text": text,
        "sent_at": doc["sent_at"]
    }

async def get_history(job_oid: ObjectId, limit: int = 50) -> list[dict]:
    cur = messages.find({"job_id": job_oid}).sort("sent_at", 1).limit(limit)
    out = []
    async for m in cur:
        out.append({
            "job_id": str(m["job_id"]),
            "sender_id": str(m["sender_id"]),
            "role": m["role"],
            "text": m["text"],
            "sent_at": m["sent_at"]
        })
    return out
