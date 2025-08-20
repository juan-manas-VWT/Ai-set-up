import logging
import time
from pathlib import Path
from typing import Optional

from app.core.config import settings
from app.models import SessionRecord
from app.services import persistence, secure_gpt, gemini_service, camera_service

log = logging.getLogger(__name__)

async def capture_analyze_save(source: str = "manual") -> Optional[SessionRecord]:
    """Capture an image, analyze it using the configured provider, save the
    session to the database and return the record."""
    try:
        image_path = camera_service.capture_and_save_sludge_image()
    except Exception as e:
        log.error(f"Image capture failed: {e}", exc_info=True)
        return None

    relative_path = f"{settings.LIVE_CAPTURE_STORAGE_PATH.name}/{Path(image_path).name}".replace('\\', '/')
    provider = settings.ANALYSIS_PROVIDER.upper()
    analysis_result = None
    model_used = None
    start = time.monotonic()
    try:
        if provider == "GEMINI":
            model_used = settings.GEMINI_MODEL_NAME
            analysis_result = await gemini_service.analyze_image_gemini(image_path=str(image_path))
        elif provider == "VEOLIA":
            model_used = settings.CLASSIFIER_MODEL
            analysis_result = await secure_gpt.analyze_image(
                image_path=str(image_path),
                token_manager=secure_gpt.token_manager_instance,
            )
        else:
            raise RuntimeError(f"Invalid provider {provider}")
    except Exception as e:
        log.error(f"Analysis service call failed: {e}", exc_info=True)
        analysis_result = {
            "classification": "Error",
            "rationale": str(e),
            "latency_ms": int((time.monotonic() - start) * 1000),
            "raw_response": None,
        }

    if analysis_result is None:
        analysis_result = {
            "classification": "Error",
            "rationale": "Service returned no result",
            "latency_ms": int((time.monotonic() - start) * 1000),
            "raw_response": None,
        }

    record = SessionRecord(
        image_path=relative_path,
        analysis_model=model_used,
        analysis_response_raw=analysis_result.get("raw_response"),
        classification=analysis_result.get("classification"),
        rationale=analysis_result.get("rationale"),
        analysis_latency_ms=analysis_result.get("latency_ms"),
        source=source,
    )
    try:
        await persistence.save_session(record)
    except Exception as e:
        log.error(f"Failed to save session: {e}", exc_info=True)
    return record
