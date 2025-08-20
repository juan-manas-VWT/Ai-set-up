# app/services/persistence.py
import aiosqlite
import logging
from uuid import UUID
from typing import List, Optional, Dict, Any
import sys

from app.core.config import settings # Use settings for DB URL
from app.models import SessionRecord # Import our data model

log = logging.getLogger(__name__)

async def init_db():
    """Initializes the database and creates the sessions table if it doesn't exist."""

    db_path = settings.DATABASE_URL.split("///")[-1] # Get path part
    log.debug(f"[persistence.init_db] Connecting to DB at {db_path}")
    try:
        # Connect using the URL from settings
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db: # Get path part
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    image_path TEXT,
                    analysis_model TEXT,
                    analysis_response_raw TEXT,
                    classification TEXT,
                    rationale TEXT,
                    analysis_latency_ms INTEGER,
                    chat_history_json TEXT,
                    source TEXT DEFAULT 'manual'
                )
            """)
            async with db.execute("PRAGMA table_info(sessions)") as cursor:
                cols = await cursor.fetchall()
                names = [c[1] for c in cols]
                if 'source' not in names:
                    await db.execute("ALTER TABLE sessions ADD COLUMN source TEXT DEFAULT 'manual'")
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_sessions_created_at ON sessions (created_at DESC);
            """)
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """
            )
            await db.commit()
            log.info(f"Database initialized successfully at {settings.DATABASE_URL}")
    except aiosqlite.Error as e:
        log.error(f"Database initialization failed: {e}", exc_info=True)
        raise # Re-raise after logging for startup failure

async def save_session(session: SessionRecord) -> SessionRecord:
    """Saves or updates a SessionRecord in the database."""
    db_path = settings.DATABASE_URL.split("///")[-1]
    log.debug(f"[persistence.save_session] Connecting to DB at {db_path}")
    sql = """
        INSERT OR REPLACE INTO sessions (
            id, created_at, image_path, analysis_model, analysis_response_raw,
            classification, rationale, analysis_latency_ms, chat_history_json,
            source
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    params = (
        str(session.id),
        session.created_at.isoformat(),
        session.image_path,
        session.analysis_model,
        session.analysis_response_raw,
        session.classification,
        session.rationale,
        session.analysis_latency_ms,
        session.chat_history_json, # Already a JSON string via Pydantic model
        session.source
    )
    try:
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db:
            await db.execute(sql, params)
            await db.commit()
            log.info(f"Saved/Updated session {session.id} to database.")
            return session # Return the saved object
    except aiosqlite.Error as e:
        log.error(f"Failed to save session {session.id}: {e}", exc_info=True)
        raise # Re-raise after logging

async def get_session_by_id(session_id: UUID) -> Optional[SessionRecord]:
    """Retrieves a specific session by its ID."""
    db_path = settings.DATABASE_URL.split("///")[-1]
    log.debug(f"[persistence.get_session_by_id] Connecting to DB at {db_path}")
    sql = "SELECT * FROM sessions WHERE id = ?"
    try:
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(sql, (str(session_id),)) as cursor:
                row = await cursor.fetchone()
                if row:
                    # Convert row to dict and parse with Pydantic model
                    session_data = dict(row)
                    return SessionRecord(**session_data)
                else:
                    log.warning(f"Session {session_id} not found.")
                    return None
    except aiosqlite.Error as e:
        log.error(f"Failed to retrieve session {session_id}: {e}", exc_info=True)
        return None # Return None on error

async def get_sessions(limit: int = 50, offset: int = 0) -> List[SessionRecord]:
    """Retrieves recent sessions from the database."""
    db_path = settings.DATABASE_URL.split("///")[-1]
    log.debug(f"[persistence.get_sessions] Connecting to DB at {db_path}")
    sql = """
        SELECT * FROM sessions
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
    """
    sessions = []
    try:
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(sql, (limit, offset)) as cursor:
                rows = await cursor.fetchall()
                for row in rows:
                    try:
                        session_data = dict(row)
                        sessions.append(SessionRecord(**session_data))
                    except Exception as parse_err: # Catch potential Pydantic validation errors
                        log.error(f"Failed to parse session record {row['id']} from DB: {parse_err}")
                return sessions
    except aiosqlite.Error as e:
        log.error(f"Failed to retrieve sessions: {e}", exc_info=True)
        return []  # Return empty list on error


async def get_sessions_since(timestamp: str) -> List[SessionRecord]:
    """Retrieve sessions created after the given ISO timestamp."""
    sql = "SELECT * FROM sessions WHERE created_at >= ? ORDER BY created_at DESC"
    sessions: List[SessionRecord] = []
    try:
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(sql, (timestamp,)) as cursor:
                rows = await cursor.fetchall()
                for row in rows:
                    sessions.append(SessionRecord(**dict(row)))
        return sessions
    except aiosqlite.Error as e:
        log.error(f"Failed to retrieve sessions since {timestamp}: {e}", exc_info=True)
        return []


async def get_setting(key: str) -> Optional[str]:
    """Retrieve a configuration value from the settings table."""
    sql = "SELECT value FROM settings WHERE key = ?"
    try:
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db:
            async with db.execute(sql, (key,)) as cursor:
                row = await cursor.fetchone()
                return row[0] if row else None
    except aiosqlite.Error as e:
        log.error(f"Failed to get setting {key}: {e}", exc_info=True)
        return None


async def set_setting(key: str, value: str) -> None:
    """Insert or update a configuration value in the settings table."""
    sql = (
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
    )
    try:
        async with aiosqlite.connect(settings.DATABASE_URL.split("///")[-1]) as db:
            await db.execute(sql, (key, value))
            await db.commit()
    except aiosqlite.Error as e:
        log.error(f"Failed to set setting {key}: {e}", exc_info=True)


async def get_scheduler_interval_setting() -> Optional[int]:
    val = await get_setting("scheduler_interval_minutes")
    try:
        return int(val) if val is not None else None
    except ValueError:
        log.error(f"Invalid stored scheduler interval value: {val}")
        return None


async def set_scheduler_interval_setting(minutes: int) -> None:
    await set_setting("scheduler_interval_minutes", str(minutes))
