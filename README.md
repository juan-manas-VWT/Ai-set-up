
# Sludge Analysis Assistant (SAA) - Phase 2: Live Monitoring & Dashboard

The Sludge Analysis Assistant (SAA) is an AI-powered web application designed to help wastewater plant operators monitor and optimize sludge dewatering processes using camera input. This Phase 2 version introduces automated periodic analysis, a comprehensive dashboard for trend visualization, and enhanced user controls for scheduling.

<!-- Optional: Add a key screenshot here if you have one that summarizes the app well -->
<!-- ![SAA Dashboard Preview](docs/images/dashboard_overview.png) -->

## Table of Contents

1.  [Key Features](#key-features)
2.  [Technology Stack](#technology-stack)
3.  [Project Structure](#project-structure)
4.  [Prerequisites](#prerequisites)
5.  [Setup and Installation](#setup-and-installation)
6.  [Running the Application](#running-the-application)
7.  [Usage Guide](#usage-guide)
8.  [Project Configuration (.env)](#project-configuration-env)
9.  [Future Work (Phase 3 Vision)](#future-work-phase-3-vision)
10. [Contributing](#contributing)
11. [License](#license)

## Key Features

*   **Live Visual Analysis:** Operators can trigger an analysis of the current sludge condition via a (simulated) camera feed, receiving an AI-driven classification (e.g., Optimal, Suboptimal, Thin/Very Thin) and a textual rationale.
*   **Automated Periodic Analysis:** The system automatically captures and analyzes images at user-configurable intervals, logging results for trend analysis.
*   **Interactive AI Chat Assistant:** Provides contextual help and answers questions about analysis results or the dewatering process.
*   **Analysis Dashboard:**
    *   **KPI Cards:** Displays key performance indicators such as "Optimal %," "Suboptimal Count," "Total Analyses," and "Critical Issues" for selected time ranges (Last 24h, 7d, 30d).
    *   **Classification Trend Chart:** Visualizes the trend of sludge classifications over time.
    *   **Analysis Distribution Chart:** Shows the distribution of different classifications as a bar chart.
    *   **Activity Timeline:** A scrollable list of recent analyses with thumbnails, classifications, and rationale snippets.
    *   **Image Modal:** Allows viewing of full-size images and details from the timeline.
    *   **Scheduler Control:** Users can view and adjust the interval for automated analyses directly from the dashboard.
*   **Session History:** All analyses (manual and scheduled) are logged to an SQLite database for traceability and review.
*   **Configurable VLM Provider:** Can be configured to use either Google Gemini or Veolia Secure-GPT for VLM-powered insights.

## Technology Stack

*   **Backend:**
    *   Python 3.11+
    *   FastAPI (Asynchronous Web Framework)
    *   Uvicorn (ASGI Server)
    *   APScheduler (For background task scheduling)
*   **Frontend:**
    *   Jinja2 (Server-side Templating)
    *   HTMX (For dynamic HTML updates without full page reloads)
    *   Tailwind CSS (Utility-first CSS framework, via CDN in `base.html` or local build for production)
    *   Chart.js (For dashboard visualizations, served locally or via CDN)
    *   Vanilla JavaScript (for client-side enhancements and Chart.js integration)
*   **Database:** SQLite (via `aiosqlite`)
*   **VLM Interaction:**
    *   `httpx` + `tenacity` (For robust API calls)
    *   Google Generative AI SDK (`google-generativeai`)
*   **Data Validation & Configuration:**
    *   Pydantic (For data validation and settings management)
    *   Python `dotenv` (For environment variable loading)
*   **Development Tools:**
    *   Git & GitHub
    *   Python Virtual Environments (`venv`)

## Project Structure

A simplified overview of the important directories:

```
Phase2_CV/
├── app/
│   ├── core/               # Configuration (config.py), global settings
│   ├── models/             # Pydantic data models (models.py)
│   ├── routes/             # FastAPI routers (API endpoints and UI page routes)
│   │   ├── ui.py
│   │   ├── analysis_api.py
│   │   ├── chat_ws.py
│   │   └── (scheduler_api.py or similar for scheduler settings - TBD)
│   ├── services/           # Business logic, external interactions
│   │   ├── persistence.py
│   │   ├── secure_gpt.py   # Veolia client
│   │   ├── gemini_service.py # Gemini client
│   │   ├── camera_service.py # Image capture (simulated and realtime Reolink)
│   │   ├── analysis_workflow.py # Orchestrates capture, analysis, save
│   │   └── scheduler_service.py # Manages APScheduler
│   ├── ui_templates/       # Jinja2 HTML templates
│   │   ├── base.html
│   │   ├── index_live.html
│   │   ├── dashboard.html
│   │   └── partials/       # HTML fragments for HTMX
│   ├── ui_static/          # Static assets (CSS, JS - if not using CDN for all)
│   │   └── js/             # For local Chart.js, date-fns adapter etc.
│   └── prompts/            # Text files for VLM system/user prompts
├── data/                   # For SQLite database file
├── simulation_image_pool/  # Recommended default dir for simulated capture images (gitignored)
├── .venv/                  # Python virtual environment (gitignored)
├── .env                    # Local environment variables (secrets - gitignored)
├── .env.example            # Example environment file
├── .gitignore
└── requirements.txt        # Python dependencies
```

## Prerequisites

*   Python 3.11 or higher
*   Git
*   Access to a VLM provider (Google Gemini API Key and/or Veolia Secure GPT credentials)

## Setup and Installation

1.  **Clone the Repository:**
    ```bash
    git clone <your-repository-url>
    cd Phase2_CV
    ```

2.  **Create and Activate a Python Virtual Environment:**
    *   On Windows:
        ```bash
        python -m venv .venv
        .\.venv\Scripts\activate
        ```
        
    *   On macOS/Linux:
        ```bash
        python3 -m venv .venv
        source .venv/bin/activate
        ```

3.  **Install Dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

4.  **Configure Environment Variables:**
    *   Copy the example environment file:
        ```bash
        cp .env.example .env
        ```
    *   Edit the `.env` file with your actual credentials and desired settings. Refer to the comments in `.env.example` or the [Project Configuration](#project-configuration-env) section below for details on required variables like `ANALYSIS_PROVIDER`, API keys, and `SIMULATION_IMAGE_POOL`.

5.  **Setup Simulation Image Pool:**
    *   If you are relying on the default `SIMULATION_IMAGE_POOL` path (`./simulation_image_pool/`), create this directory in the project root.
    *   Place several different `.jpg`, `.jpeg`, or `.png` sludge images into this directory. These will be randomly selected by the `camera_service.py` for simulated captures.
    *   Alternatively, set the `SIMULATION_IMAGE_POOL` variable in your `.env` file to the absolute path of an existing directory containing your simulation images.

6.  **Database Initialization:**
    *   The SQLite database (`data/sludge_data_p2.db`) and its tables will be created automatically when the application starts for the first time.

## Running the Application

1.  Ensure your virtual environment is activated.
2.  Navigate to the project root directory (`Phase2_CV`).
3.  Start the Uvicorn server:
    ```bash
    uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
    ```
    *   `--host 0.0.0.0`: Makes the application accessible on your local network. Use `127.0.0.1` for local access only.
    *   `--port 8001`: Change if this port is in use.
    *   `--reload`: Enables auto-reloading for development. Remove for production-like deployment.

4.  Open your web browser and navigate to `http://<your-pc-ip-address>:8001` (or `http://127.0.0.1:8001` if using local host).

## Usage Guide

*   **Live Analysis Page (`/`):**
    *   The main view for manual interaction.
    *   Click "Analyze Live Image" to trigger a new analysis using a (simulated) image.
    *   View results and interact with the AI Chat Assistant.
    *   Browse recent session history.
*   **Dashboard Page (`/dashboard`):**
    *   Provides an overview of analyses.
    *   Use the "Last 24h", "Last 7d", "Last 30d" buttons to filter the time range for KPI cards and charts.
    *   View the "Classification Trend" line chart and "Analysis Counts" bar chart.
    *   Scroll through the "Recent Activity" timeline. Click on an item to view the image and details in a modal. Use overlay arrows or keyboard arrow keys to navigate images in the modal. Click the 'X' or outside the modal content to close.
    *   Adjust the "Automated Analysis Interval" using the dropdown and click "Apply." The new interval will be saved and used by the scheduler.


## Project Configuration (.env)

The following environment variables can be set in the `.env` file to configure the application:

*   `ANALYSIS_PROVIDER`: Set to `"GEMINI"` or `"VEOLIA"`. Determines which VLM service is used for image analysis. Note: This only affects the image analysis functionality.
*   `VEOLIA_CLIENT_ID`: Required for Veolia Secure GPT authentication (used for both chat and analysis if `ANALYSIS_PROVIDER="VEOLIA"`).
*   `VEOLIA_CLIENT_SECRET`: Required for Veolia Secure GPT authentication (used for both chat and analysis if `ANALYSIS_PROVIDER="VEOLIA"`).
*   `USER_EMAIL`: Your email registered with Veolia (required for Veolia API authentication).
*   `GOOGLE_API_KEY`: Required only if `ANALYSIS_PROVIDER="GEMINI"` for image analysis.
*   `GEMINI_MODEL_NAME`: Optional. Defaults to a recent Gemini model (see `app/core/config.py`).
*   `CLASSIFIER_MODEL`: Optional. Model name used for Veolia image classification. Defaults in `config.py`.
*   `SYNTHESIZER_MODEL`: Optional. Model name used for Veolia chat. Defaults in `config.py`.
*   `FORMATTER_MODEL`: Optional. Model name used for Veolia formatter fallback. Defaults in `config.py`.
*   `SIMULATION_IMAGE_POOL`: Path to the directory containing images for simulated captures. If not set, defaults to `./simulation_image_pool/` relative to the project root.
*   `SCHEDULER_INTERVAL_MINUTES`: Interval (in minutes) for automated analysis. Defaults to `60`.
*   `DATABASE_URL`: Optional. Defaults to `sqlite+aiosqlite:///./data/sludge_data_p2.db`.
*   `CAMERA_IP`, `CAMERA_USER`, `CAMERA_PASSWORD`: For future live Reolink camera integration.

**Note:** The chat functionality always uses the Veolia Secure GPT API, so Veolia credentials (`VEOLIA_CLIENT_ID`, `VEOLIA_CLIENT_SECRET`, and `USER_EMAIL`) are always required regardless of the `ANALYSIS_PROVIDER` setting.

*(Ensure the `.env` file is added to your `.gitignore` to prevent committing secrets.)*

## Future Work (Phase 3 Vision)

*   **Advanced Chat Agent:** Dynamic reasoning over multiple past analyses, potential integration with orchestration frameworks (e.g., LangGraph) for multi-step tool use.
*   **SCADA/PLC Integration:** Potential for closed-loop control or direct setpoint recommendations (with rigorous safety considerations).
*   **Edge Deployment:** Exploring deployment of compact VLMs on edge devices.
*   **Platform Generalization:** Refactoring core components into a toolkit for other camera-based industrial AI problems.


## Contributing

(To be defined - for now, this is primarily a Kruger internal project. If contributions are opened up, guidelines for code style, PRs, and testing will be added here.)
