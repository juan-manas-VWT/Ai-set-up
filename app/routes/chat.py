# app/routes/chat.py

import json
import logging
import sys
from uuid import UUID
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.models import SessionRecord
from app.services import persistence, secure_gpt

log = logging.getLogger(__name__)
router = APIRouter()

# ---------------------------------------------------------------------------
# Dependency: make sure Token‑manager er tilgængelig
# ---------------------------------------------------------------------------
async def get_token_manager() -> Optional[secure_gpt.VeoliaTokenManager]:
    if secure_gpt.token_manager_instance is None:
        log.critical("Token‑manager er ikke initialiseret ‑ chat disabled")
        return None
    return secure_gpt.token_manager_instance


# ---------------------------------------------------------------------------
# WebSocket end‑point
# ---------------------------------------------------------------------------
@router.websocket("/ws/chat")
async def websocket_chat_endpoint(
    websocket: WebSocket,
    token_manager: Optional[secure_gpt.VeoliaTokenManager] = Depends(get_token_manager),
):
    """Primær chat‑websocket. Hver browser‑faneblad har sin egen forbindelse."""

    client_host, client_port = websocket.client
    log.debug("WS %s:%s ‑ entering handler", client_host, client_port)

    # Block if ingen token‑manager
    if token_manager is None:
        return

    # Acceptér forbindelsen én gang
    await websocket.accept()
    log.info("WS‑%s: accepted", client_port)

    # ------------------------------------------------------
    # Connection‑lokal tilstand
    # ------------------------------------------------------
    selected_session: Optional[SessionRecord] = None  # aktuelt valgt (hidden‑feltet)
    previous_session: Optional[SessionRecord] = None  # brugt til sammenligning
    chat_history: List[Dict[str, str]] = []          # max 10 items

    async def refresh_previous():
        """Kaldes når selected_session ændres – henter forrige i tidsrækken."""
        nonlocal previous_session
        try:
            sessions = await persistence.get_sessions(limit=2)
            if sessions and selected_session:
                # filtrér den valgte fra og tag den næste
                previous_session = next(
                    (s for s in sessions if s.id != selected_session.id), None
                )
            else:
                previous_session = sessions[1] if len(sessions) > 1 else None
        except Exception as exc:  # pragma: no‑cover
            log.error("WS‑%s: fejl ved refresh_previous: %s", client_port, exc)
            previous_session = None

    # ------------------------------------------------------
    # Main receive‑loop
    # ------------------------------------------------------
    try:
        while True:
            raw_data = await websocket.receive_text()
            log.debug("WS‑%s recv: %s", client_port, raw_data[:120])

            # ---------- Parse JSON ----------
            try:
                msg: Dict[str, Any] = json.loads(raw_data)
            except json.JSONDecodeError:
                # Fallback hvis front‑end skulle sende ren tekst
                msg = {"message": raw_data}

            user_text: str = str(msg.get("message", "")).strip()
            sel_id: str | None = msg.get("selected_session_id")
            if not user_text:
                continue  # ignorer tomme

            # ---------- Opdatér valgt session hvis nødvendigt ----------
            if sel_id and (selected_session is None or str(selected_session.id) != sel_id):
                try:
                    selected_session = await persistence.get_session_by_id(UUID(sel_id))
                    await refresh_previous()
                    log.debug("WS‑%s: selected session→%s", client_port, sel_id)
                except Exception as exc:
                    log.error("WS‑%s: kunne ikke hente session %s: %s", client_port, sel_id, exc)

            # ---------- Gem brugerbesked ----------
            chat_history.append({"role": "user", "content": user_text})
            if len(chat_history) > 10:
                chat_history = chat_history[-10:]

            # ---------- Kald LLM ----------
            assistant_text = await secure_gpt.generate_chat_response(
                user_query=user_text,
                selected_session_context=selected_session,
                previous_session_context=previous_session,
                recent_chat_messages=chat_history[:-1],
                token_manager=token_manager,
            )

            if not assistant_text:
                assistant_text = (
                    "Beklager – jeg kunne ikke generere et svar lige nu. Prøv igen om lidt."
                )

            chat_history.append({"role": "assistant", "content": assistant_text})

            # ---------- Send tilbage ----------
            await websocket.send_text(json.dumps({"message": assistant_text}))

    except WebSocketDisconnect:
        log.info("WS‑%s disconnected by client", client_port)
    except Exception as exc:  # pragma: no‑cover
        log.error("WS‑%s: uventet fejl: %s", client_port, exc, exc_info=True)
        try:
            await websocket.close(code=1011, reason="Internal server error")
        except RuntimeError:
            pass
    finally:
        log.debug("WS‑%s handler done", client_port)
