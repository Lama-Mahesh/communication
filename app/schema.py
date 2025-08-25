from pydantic import BaseModel, Field
from datetime import datetime

class MessageOut(BaseModel):
    job_id: str = Field(..., description="Mongo ObjectId (hex string)")
    sender_id: str
    role: str
    text: str
    sent_at: datetime
