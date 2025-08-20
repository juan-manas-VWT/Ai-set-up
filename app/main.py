# app/main.py
import logging
import sys
import os
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s:%(lineno)d - %(message)s',
    stream=sys.stderr
)

from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from app.core.config import settings, PROJECT_ROOT # Import PROJECT_ROOT
from app.services import persistence
from app.routes import ui, analysis, chat

from app.services import persistence, scheduler_service, gemini_service

# --- Setup Logging ---
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
# logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(name)s - %(levelname)s:%(lineno)d - %(message)s')
log = logging.getLogger(__name__)

# --- Define Project Root ---
# Useful for mounting static files relative to project root
PROJECT_ROOT = Path(__file__).parent.parent.resolve()

# --- Lifespan Manager ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Application starting up...")
    log.info(f"Database URL: {settings.DATABASE_URL}")
    db_path_str = settings.DATABASE_URL.split("///")[-1]
    db_dir = Path(db_path_str).parent
    try:
        db_dir.mkdir(parents=True, exist_ok=True)
        log.info(f"Ensured database directory exists: {db_dir}")
    except OSError as e:
        log.error(f"Could not create database directory {db_dir}: {e}", exc_info=True)


    # Initialize credentials for Vertex AI if needed
    if settings.USE_FINETUNED_GEMINI:
        gemini_service.initialize_vertex_credentials()

    # Ensure live capture directory exists
    live_capture_dir = settings.LIVE_CAPTURE_STORAGE_PATH
    try:
        live_capture_dir.mkdir(parents=True, exist_ok=True)
        log.info(f"Ensured live capture directory exists: {live_capture_dir}")
    except OSError as e:
        log.error(f"Could not create live capture directory {live_capture_dir}: {e}", exc_info=True)





    try:
        await persistence.init_db()
        log.info("Database initialization complete.")
    except Exception as db_err:
        log.error(f"FATAL: Database could not be initialized: {db_err}", exc_info=True)

    interval = settings.SCHEDULER_INTERVAL_MINUTES
    try:
        stored = await persistence.get_scheduler_interval_setting()
        if stored:
            interval = stored
    except Exception as e:
        log.error(f"Could not load stored scheduler interval: {e}")
    scheduler_service.start_scheduler(interval)

    log.info("Finished startup tasks.")
    yield
    scheduler_service.shutdown_scheduler()
    log.info("Application shutting down...")

# --- Create FastAPI App Instance ---
app = FastAPI(
    title="Sludge Analysis Assistant", # Updated title slightly
    description="Web interface for analyzing sludge images using predefined examples or live capture.",
    version="0.2.0", # Bump version
    lifespan=lifespan
)

# --- Mount Static Files ---
# Serve files from app/ui/static at the /static URL path
# static_dir = Path(__file__).parent / "ui" / "static"
# app.mount("/static", StaticFiles(directory=static_dir), name="static")
# log.info(f"Mounted static directory: {static_dir}")

# Serve files from app/ui/static at the /static URL path
static_dir = Path(__file__).parent / "ui" / "static"
if static_dir.is_dir(): # Check if dir exists before mounting
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    log.info(f"Mounted static directory: {static_dir}")
else:
    log.warning(f"Static directory not found, skipping mount: {static_dir}")


# Mount test images directory (served at /test_images) <<< RENAME MOUNT POINT >>>
test_images_dir = PROJECT_ROOT / "test_images"
if test_images_dir.is_dir():
    app.mount("/test_images", StaticFiles(directory=test_images_dir), name="test_images")
    log.info(f"Mounted test images directory at /test_images")
else:
    log.warning(f"Test images directory not found, skipping mount: {test_images_dir}")




# app.mount("/images", StaticFiles(directory=PROJECT_ROOT), name="images")
# log.info(f"Mounted project root at /images to serve test images")


# Mount live capture directory (served at /live_captures) <<< ADD THIS BLOCK >>>
live_capture_dir_mount = settings.LIVE_CAPTURE_STORAGE_PATH
if live_capture_dir_mount.is_dir():
    app.mount("/live_captures", StaticFiles(directory=live_capture_dir_mount), name="live_captures")
    log.info(f"Mounted live capture directory at /live_captures")
else:
     log.warning(f"Live capture directory not found, skipping mount: {live_capture_dir_mount}")




# --- Include Routers ---
# app.include_router(ui.router) # Include routes defined in ui.py
# app.include_router(analysis.router, prefix="/api") # <<< INCLUDE analysis router with /api prefix
# app.include_router(chat.router)
# log.info("Included UI, Analysis, and Chat routers.")

app.include_router(ui.router)
app.include_router(analysis.router, prefix="/api")
app.include_router(chat.router)
log.info("Included UI, Analysis, and Chat routers.")


# --- Basic Root Endpoint (moved to ui.py, can remove from here or keep as fallback) ---
# @app.get("/")
# async def read_root():
#     log.info("Root endpoint '/' accessed.")
#     return {"message": "Welcome to the Sludge Analysis Assistant!"}

# --- Simple Health Check Endpoint ---
@app.get("/ping")
async def ping():
    """Simple health check."""
    return {"ping": "pong"}


# --- Add Uvicorn run block for direct execution (development) ---
# if __name__ == "__main__":
#     import uvicorn
#     log.info("Starting Uvicorn server directly for development...")
#     uvicorn.run(
#         "app.main:app",
#         host="127.0.0.1",
#         port=8000,
#         reload=True,
#         log_level="info"
#     )
if __name__ == "__main__":
    import uvicorn
    log.info("Starting Uvicorn server directly for development...")
    # Default to 127.0.0.1 for dev, use 0.0.0.0 for LAN access in production/service
    host_ip = os.getenv("HOST_IP", "127.0.0.1")
    port_num = int(os.getenv("PORT", "8000"))
    uvicorn.run(
        "app.main:app",
        host=host_ip,
        port=port_num,
        reload=True, # Reload enabled for dev
        log_level="info"
    )