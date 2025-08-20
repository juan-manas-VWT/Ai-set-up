# app/routes/ui.py
import logging
from fastapi import APIRouter, Request
from fastapi import Form
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from app.services import persistence, scheduler_service
import uuid
from datetime import timezone

# Setup templates
template_dir = Path(__file__).parent.parent / "ui" / "templates"
templates = Jinja2Templates(directory=template_dir)

router = APIRouter()
log = logging.getLogger(__name__)


@router.get("/", response_class=HTMLResponse)  # Make live view the default
async def get_live_analysis_ui(request: Request):
    """Serves the UI focused on live camera capture as the default view."""
    log.info("Serving live capture analysis UI page (index_live.html) as default.")
    return templates.TemplateResponse(
        "index_live.html",  # This template should only have the "Analyze Live Image" button
        {"request": request}
    )

@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, range: str = "24h"):
    """Serves the analysis dashboard view with statistics."""
    log.info("Serving dashboard UI page (dashboard.html).")
    from datetime import datetime, timedelta

    allowed_ranges = {
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "30d": timedelta(days=30),
    }
    display_map = {"24h": "24 Hours", "7d": "7 Days", "30d": "30 Days"}

    # Fallback to 24h if an unsupported range is provided
    selected_range = range if range in allowed_ranges else "24h"
    range_display = display_map.get(selected_range, "24 Hours")

    now = datetime.utcnow()
    since_timestamp = (now - allowed_ranges[selected_range]).isoformat()

    sessions_range = await persistence.get_sessions_since(since_timestamp)
    timeline_sessions = await persistence.get_sessions(limit=50)

    from collections import Counter
    classification_counts = Counter()
    for s in sessions_range:
        if not s.classification:
            continue
        cls = s.classification.lower()
        if "thin" in cls:
            key = "Thin/Very Thin"
        elif "critical" in cls:
            key = "Critical"
        elif "suboptimal" in cls:
            key = "Suboptimal"
        elif "optimal" in cls:
            key = "Optimal"
        else:
            key = s.classification
        classification_counts[key] += 1

    total_range = len(sessions_range)
    suboptimal_range = len([s for s in sessions_range if s.classification and 'suboptimal' in s.classification.lower()])
    critical_range = len([s for s in sessions_range if s.classification and ('critical' in s.classification.lower() or 'thin' in s.classification.lower())])
    optimal_pct = 0
    # if sessions_range:
    #     optimal_cnt = len([s for s in sessions_range if s.classification and 'optimal' in s.classification.lower()])
    #     optimal_pct = int(optimal_cnt / len(sessions_range) * 100)
    if sessions_range:
        non_optimal_count = len([s for s in sessions_range 
                            if s.classification and 
                            ('suboptimal' in s.classification.lower() or 
                                'critical' in s.classification.lower() or
                                'thin' in s.classification.lower())])
        optimal_pct = 100 - int((non_optimal_count / len(sessions_range)) * 100)

    chart_labels = list(classification_counts.keys())
    chart_counts = [classification_counts[l] for l in chart_labels]

    classification_order = ["Thin/Very Thin", "Suboptimal", "Optimal"]
    def label_for_session(session):
        if not session.classification:
            return None
        cls = session.classification.lower()
        if "thin" in cls:
            return "Thin/Very Thin"
        elif "suboptimal" in cls:
            return "Suboptimal"
        elif "optimal" in cls:
            return "Optimal"
        elif "critical" in cls:
            return "Critical"
        return session.classification

    trend_points = []
    for s in sorted(sessions_range, key=lambda x: x.created_at):
        label = label_for_session(s)
        if label is None or label == "Critical":
            continue
        if label not in classification_order:
            log.debug(f"Skipping unrecognized classification '{label}' in trend")
            continue
        y = classification_order.index(label)


        ts = s.created_at.replace(microsecond=0)
        ts_str = ts.isoformat()
        trend_points.append({"x": ts_str, "y": y, "label": label})



    
    # Sort sessions by date (newest first)
    sessions_range_sorted = sorted(sessions_range, key=lambda x: x.created_at, reverse=True)

    # Check if the most recent analysis is critical (New)
    is_latest_critical = False
    if sessions_range_sorted:
        latest_classification = sessions_range_sorted[0].classification.lower() if sessions_range_sorted[0].classification else ""
        is_latest_critical = "thin" in latest_classification or "critical" in latest_classification

    

    scheduler_interval = await persistence.get_scheduler_interval_setting()
    context = {
        "request": request,
        "timeline_sessions": timeline_sessions,
        "selected_range": selected_range,
        "range_display": range_display,
        "is_latest_critical": is_latest_critical, #new
        "kpi": {
            "optimal_pct": optimal_pct,
            "suboptimal_count": suboptimal_range,
            "total_count": total_range,
            "critical_count": critical_range,
        },
        "chart_labels": chart_labels,
        "chart_counts": chart_counts,
        "trend_points": trend_points,
        "classification_order": classification_order,
        "scheduler_interval": scheduler_interval or 60,
    }
    return templates.TemplateResponse("dashboard.html", context)


@router.get("/ui/session-history", response_class=HTMLResponse)
async def get_session_history_partial(request: Request):
    log.info("Fetching and serving session history partial.")
    history_items = []
    error_msg = None
    try:
        history_items = await persistence.get_sessions(limit=50)
        log.info(f"Retrieved {len(history_items)} history items from DB.")
    except Exception as e:
        log.error(f"Failed to retrieve session history from DB: {e}", exc_info=True)
        error_msg = "Error retrieving history."
    return templates.TemplateResponse(
        "partials/_session_history.html",
        {
            "request": request,
            "history_items": history_items,
            "error": error_msg
        }
    )

@router.get("/ui/session/{session_id}", response_class=HTMLResponse)
async def get_single_session(request: Request, session_id: str):
    log.info(f"Fetching single session details for ID: {session_id}")
    record = None
    try:
        session_uuid = uuid.UUID(session_id)
        record = await persistence.get_session_by_id(session_uuid)
    except ValueError:
        log.warning(f"Invalid session ID format: {session_id}")
        return templates.TemplateResponse(
            "partials/_analysis_result.html",
            {"request": request, "error": "Invalid session ID format."}
        )
    except Exception as e:
        log.error(f"Error fetching session {session_id}: {e}", exc_info=True)
        return templates.TemplateResponse(
            "partials/_analysis_result.html",
            {"request": request, "error": "Error retrieving session details."}
        )

    if not record:
        log.warning(f"Session not found for ID: {session_id}")
        return templates.TemplateResponse(
            "partials/_analysis_result.html",
            {"request": request, "error": "Session not found."}
        )
    log.info(f"Successfully retrieved session {session_id}. Image path: {record.image_path}")
    return templates.TemplateResponse(
        "partials/_analysis_result.html",
        {
            "request": request,
            "classification": record.classification,
            "rationale":     record.rationale,
            "latency_ms":    record.analysis_latency_ms,
            "image_path":    record.image_path,
            "session_id":    str(record.id)
        }
    )


@router.post("/api/scheduler/interval", response_class=HTMLResponse, name="set_scheduler_interval")
async def set_scheduler_interval(request: Request):
    """Update the automated analysis scheduler interval."""
    form = await request.form()
    interval = int(form.get("interval", 60))
    await persistence.set_scheduler_interval_setting(interval)
    scheduler_service.update_scheduler_interval(interval)
    return templates.TemplateResponse(
        "partials/_current_interval.html",
        {"request": request, "interval": interval}
    )
