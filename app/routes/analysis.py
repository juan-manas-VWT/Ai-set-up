# app/routes/analysis.py
import logging
import time
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
import uuid

from app.core.config import settings, PROJECT_ROOT
from app.models import SessionRecord
# Import all necessary services
from app.services import persistence
from app.services import analysis_workflow

# Setup Jinja2 templates
template_dir = Path(__file__).parent.parent / "ui" / "templates"
templates = Jinja2Templates(directory=template_dir)

router = APIRouter()
log = logging.getLogger(__name__)

@router.post("/analyze/live", response_class=HTMLResponse)
async def trigger_live_analysis(request: Request):
    """
    Endpoint triggered by HTMX button to capture a live image, analyze it,
    and return the result fragment.
    """
    log.info("Received live analysis request.")
    context_for_template = {"request": request}

    record = await analysis_workflow.capture_analyze_save(source="manual")
    if record is None:
        context_for_template["error"] = "Failed to capture or analyze image"
        return templates.TemplateResponse("partials/_analysis_result.html", context_for_template)
    context_for_template.update({
        "classification": record.classification,
        "rationale": record.rationale,
        "latency_ms": record.analysis_latency_ms,
        "image_path": record.image_path,
        "session_id": str(record.id),
    })
    response = templates.TemplateResponse("partials/_analysis_result.html", context_for_template)
    response.headers["HX-Trigger"] = "analysisComplete"
    return response


