# app/models.py
from pydantic import BaseModel, Field, UUID4
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any # Add necessary types
import uuid # Import uuid module

class SessionRecord(BaseModel):
    # Use Field(default_factory=uuid.uuid4) for auto-generated UUIDs
    id: UUID4 = Field(default_factory=uuid.uuid4)
    created_at: datetime = Field(default_factory=datetime.now)
    image_path: Optional[str] = None # Store path as string
    analysis_model: Optional[str] = None
    analysis_response_raw: Optional[str] = None # Store raw response as string (JSON or text)
    classification: Optional[str] = None
    rationale: Optional[str] = None
    analysis_latency_ms: Optional[int] = None
    # Store chat history as a JSON string in DB, parse/dump in code
    chat_history_json: Optional[str] = None
    source: str = Field(default="manual")

    # Optional: Add a helper to get/set chat history as list easily
    @property
    def chat_history(self) -> List[Dict[str, Any]]:
        import json # Local import
        if self.chat_history_json:
            try:
                return json.loads(self.chat_history_json)
            except json.JSONDecodeError:
                return [] # Return empty list if JSON is invalid
        return []

    @chat_history.setter
    def chat_history(self, value: List[Dict[str, Any]]):
        import json # Local import
        self.chat_history_json = json.dumps(value)

# --- Add other models later as needed ---
# Example: Model for chat message structure
# class ChatMessage(BaseModel):
#     role: Literal["user", "assistant"]
#     content: str
''' *(Note: Storing `image_path` and `analysis_response_raw` as simple strings is often easier for DB compatibility. Chat history is stored as a JSON string.)*'''