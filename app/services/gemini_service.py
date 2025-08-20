# # app/services/gemini_service.py
# import google.generativeai as genai
# import logging
# import time
# import base64
# import json
# import mimetypes # For detecting image type
# from pathlib import Path
# from typing import Optional, Dict, Any

# from app.core.config import settings
# # Reuse prompt loading and potentially retry logic
# from app.services.secure_gpt import load_prompt
# from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# log = logging.getLogger(__name__)

# # Reuse the prompt from VSGPT version
# SYSTEM_PROMPT_CLASSIFICATION = load_prompt("image_classification_system.md")

# # Helper function (can be moved to a shared utils module later)
# def encode_image(image_path: str) -> Optional[Dict[str, str]]:
#     """Encodes image to base64 and detects MIME type."""
#     try:
#         path = Path(image_path)
#         if not path.exists():
#             log.error(f"Image file not found at: {image_path}")
#             return None
#         mime_type, _ = mimetypes.guess_type(path)
#         if not mime_type or not mime_type.startswith("image"):
#             log.error(f"Could not determine valid image MIME type for: {image_path}")
#             return None

#         with open(path, "rb") as image_file:
#             encoded_data = base64.b64encode(image_file.read()).decode('utf-8')
#         return {"mime_type": mime_type, "data": encoded_data}
#     except Exception as e:
#         log.error(f"Error reading/encoding image {image_path}: {e}", exc_info=True)
#         return None

# # Define potential retryable exceptions for Gemini
# RETRYABLE_GEMINI_EXCEPTIONS = (
#      # Add specific exceptions from google.api_core.exceptions if needed, e.g., ServiceUnavailable
#      # For now, just using a placeholder
#      Exception # Broadly retry on any exception during API call for simplicity
# )

# @retry(
#     stop=stop_after_attempt(2),
#     wait=wait_exponential(multiplier=1, min=2, max=10),
#     # retry=retry_if_exception_type(RETRYABLE_GEMINI_EXCEPTIONS), # Refine exception types later
#     reraise=True # Reraise after retries fail
# )
# async def _call_gemini_api_with_retry(model: genai.GenerativeModel, prompt_parts: list) -> Any:
#      """Internal function to handle the Gemini API call with retries."""
#      # Note: generate_content_async handles retries internally to some extent,
#      # but this adds an outer layer if needed.
#      log.debug(f"Calling Gemini model {model.model_name}...")
#      response = await model.generate_content_async(prompt_parts)
#      log.debug("Gemini API call successful.")
#      return response


# async def analyze_image_gemini(image_path: str) -> Optional[Dict[str, Any]]:
#     """
#     Analyzes an image using the direct Google Gemini API.

#     Returns:
#         A dictionary with 'classification', 'rationale', 'latency_ms', 'raw_response'
#         on success, None on failure.
#     """
#     start_time = time.monotonic()
#     log.info(f"Starting Gemini image analysis (model: {settings.GEMINI_MODEL_NAME}) for: {image_path}")

#     if not settings.GOOGLE_API_KEY:
#         log.error("GOOGLE_API_KEY is not configured for Gemini analysis.")
#         return None

#     try:
#         # Configure API Key
#         genai.configure(api_key=settings.GOOGLE_API_KEY)

#         # Initialize Model
#         model = genai.GenerativeModel(
#             settings.GEMINI_MODEL_NAME,
#             generation_config={"response_mime_type": "application/json"} # Add this
#         )

#         # Prepare Image Part
#         image_data = encode_image(image_path)
#         if not image_data:
#             return None # Error logged in encode_image

#         # Prepare Prompt Parts (Text + Image)
#         prompt_parts = [
#             SYSTEM_PROMPT_CLASSIFICATION, # Your detailed system prompt text
#             image_data                  # The encoded image dictionary
#         ]

#         # Call API using the internal retry wrapper
#         response = await _call_gemini_api_with_retry(model, prompt_parts)

#         # --- Process Gemini Response ---
#         latency = int((time.monotonic() - start_time) * 1000)
#         raw_response_text = response.text # Get the primary text output

#         # Check for safety blocks / lack of response
#         if not raw_response_text:
#             log.warning(f"Gemini response was empty or blocked. Feedback: {response.prompt_feedback}")
#             # You might want to extract the reason from prompt_feedback
#             return { # Return structure indicating failure
#                 "classification": "Fejl",
#                 "rationale": f"Intet svar modtaget fra Gemini (muligvis blokeret). Feedback: {response.prompt_feedback}",
#                 "latency_ms": latency,
#                 "raw_response": json.dumps({"text": None, "prompt_feedback": str(response.prompt_feedback)})
#             }

#         # Attempt to parse the expected JSON from the response text
#         parsed_result = None
#         try:
#             # Clean potential markdown fences (Gemini might still add them)
#             cleaned_answer = raw_response_text.strip().removeprefix("```json").removesuffix("```").strip()
#             parsed_result = json.loads(cleaned_answer)

#             if isinstance(parsed_result, dict) and \
#                "overall_classification" in parsed_result and \
#                "analysis" in parsed_result:
#                 log.info("Successfully parsed JSON from Gemini response.")
#                 return {
#                     "classification": parsed_result.get("overall_classification"),
#                     "rationale": parsed_result.get("analysis"),
#                     "latency_ms": latency,
#                     "raw_response": json.dumps({"text": raw_response_text}) # Store raw text
#                 }
#             else:
#                 log.warning(f"Parsed Gemini JSON has invalid structure/keys: {parsed_result}")
#                 # Fallback: Return raw text if JSON structure is wrong but text exists
#                 return {
#                     "classification": "Parse Fejl",
#                     "rationale": f"Kunne ikke parse JSON struktur korrekt. Rå tekst: {raw_response_text}",
#                     "latency_ms": latency,
#                     "raw_response": json.dumps({"text": raw_response_text})
#                 }

#         except json.JSONDecodeError:
#             log.warning(f"Gemini response was not valid JSON: {raw_response_text[:250]}...")
#              # Fallback: Return raw text if JSON parsing fails
#             return {
#                 "classification": "Format Fejl",
#                 "rationale": f"Svar fra Gemini var ikke gyldig JSON. Rå tekst: {raw_response_text}",
#                 "latency_ms": latency,
#                 "raw_response": json.dumps({"text": raw_response_text})
#             }

#     except Exception as e:
#         log.error(f"Error during Gemini API call or processing: {e}", exc_info=True)
#         # Consider if specific exceptions from google.api_core etc. should be handled differently
#         return None # Indicate general failure



# app/services/gemini_service.py
# FINAL Production Version with routing between base and fine-tuned models.

# app/services/gemini_service.py
# FINAL Production Version with routing between base and fine-tuned models.

import os
import logging
import time
import base64
import json
import mimetypes
from pathlib import Path
from typing import Optional, Dict, Any

from app.core.config import settings
from app.services.secure_gpt import load_prompt # For the base model
from tenacity import retry, stop_after_attempt, wait_exponential

try:
    import vertexai
    from vertexai.preview.generative_models import GenerativeModel, Part, Content
    import google.generativeai as genai
    from google.oauth2 import service_account
except ImportError:
    # This will prevent the app from starting if libraries are not installed
    raise RuntimeError("Required libraries not installed. Run 'pip install google-cloud-aiplatform google-genai google-auth'.")

log = logging.getLogger(__name__)

# --- Global state for Vertex AI credentials ---
_vertex_credentials = None
_is_vertex_initialized = False

def initialize_vertex_credentials():
    """
    Initializes the Vertex AI client using a service account key.
    This function is called once at application startup from main.py.
    """
    global _vertex_credentials, _is_vertex_initialized
    if _is_vertex_initialized:
        return

    key_path = settings.GOOGLE_SERVICE_ACCOUNT_KEY_PATH
    if key_path and key_path.exists():
        try:
            _vertex_credentials = service_account.Credentials.from_service_account_file(key_path)
            vertexai.init(
                project=settings.VERTEX_AI_PROJECT_ID,
                location=settings.VERTEX_AI_REGION,
                credentials=_vertex_credentials
            )
            _is_vertex_initialized = True
            log.info(f"Successfully initialized Vertex AI and loaded credentials from: {key_path.name}")
        except Exception as e:
            log.error(f"Failed to initialize Vertex AI with service account key: {e}", exc_info=True)
            _is_vertex_initialized = False
    else:
        log.warning("Service account key not found or configured. Fine-tuned model calls will fail.")
        _is_vertex_initialized = False

# --- Helper function for image encoding ---
def encode_image(image_path: str) -> Optional[Dict[str, str]]:
    """Encodes image to base64 and detects MIME type."""
    try:
        path = Path(image_path)
        if not path.exists():
            log.error(f"Image file not found at: {image_path}")
            return None
        mime_type, _ = mimetypes.guess_type(path)
        if not mime_type or not mime_type.startswith("image"):
            log.error(f"Could not determine valid image MIME type for: {image_path}")
            return None
        with open(path, "rb") as image_file:
            encoded_data = base64.b64encode(image_file.read()).decode('utf-8')
        return {"mime_type": mime_type, "data": encoded_data}
    except Exception as e:
        log.error(f"Error reading/encoding image {image_path}: {e}", exc_info=True)
        return None

# --- NEW: Logic for the Fine-Tuned Model ---

FINETUNE_PROMPT_TEXT = """You are a specialist in wastewater treatment processes, tasked with analyzing sludge dewatering performance.

Based on the provided image, classify the sludge quality and provide a direct, expert analysis in Danish. Respond ONLY with a valid JSON object containing 'overall_classification' and 'analysis' fields."""


async def analyze_image_with_tuned_model(image_path: str) -> Optional[Dict[str, Any]]:
    """Analyzes an image using the FINE-TUNED model deployed on a Vertex AI Endpoint."""
    start_time = time.monotonic()
    
    if not _is_vertex_initialized:
        log.error("Vertex AI not initialized. Cannot call fine-tuned model.")
        return {"classification": "Configuration Error", "rationale": "Vertex AI credentials not loaded."}

    log.info(f"Analyzing with fine-tuned model endpoint: {settings.VERTEX_AI_ENDPOINT_ID}")
    
    try:
        full_endpoint_path = f"projects/{settings.VERTEX_AI_PROJECT_ID}/locations/{settings.VERTEX_AI_REGION}/endpoints/{settings.VERTEX_AI_ENDPOINT_ID}"
        # Initialize the model with the system-level instructions
        model = GenerativeModel(full_endpoint_path, system_instruction=FINETUNE_PROMPT_TEXT)

        image_data = encode_image(image_path)
        if not image_data: raise ValueError(f"Failed to encode image at path: {image_path}")

        # --- THIS IS THE CRITICAL FIX ---
        # 1. Create the image part
        image_part = Part.from_data(data=base64.b64decode(image_data["data"]), mime_type=image_data["mime_type"])
        
        # 2. Create an explicit text part for this specific request
        user_prompt_part = Part.from_text("Analyze this image based on your training.")
        
        # 3. Combine them in the contents list
        contents = [Content(role="user", parts=[user_prompt_part, image_part])]
        # --- END OF FIX ---

        response = await model.generate_content_async(
            contents,
            generation_config={"response_mime_type": "application/json"}
        )

        latency = int((time.monotonic() - start_time) * 1000)
        
        if not response.text:
            log.warning(f"Fine-tuned model response was empty or blocked. Feedback: {response.prompt_feedback}")
            return {"classification": "Fejl", "rationale": f"Intet svar modtaget. Feedback: {response.prompt_feedback}", "latency_ms": latency}

        parsed_result = json.loads(response.text)
        log.info(f"Successfully received response from fine-tuned model in {latency}ms.")
        
        return {
            "classification": parsed_result.get("overall_classification"),
            "rationale": parsed_result.get("analysis"),
            "latency_ms": latency,
            "raw_response": response.text
        }
    except Exception as e:
        log.error(f"Error during fine-tuned model API call: {e}", exc_info=True)
        return {"classification": "API Error", "rationale": f"Fejl ved kald til finjusteret model: {type(e).__name__}", "latency_ms": int((time.monotonic() - start_time) * 1000)}
# --- RETAINED: Logic for the Public Base Model ---

async def analyze_image_with_base_model(image_path: str) -> Optional[Dict[str, Any]]:
    """Analyzes an image using the public, base Google Gemini API."""
    start_time = time.monotonic()
    log.info(f"Starting BASE Gemini analysis (model: {settings.GEMINI_MODEL_NAME}) for: {image_path}")

    if not settings.GOOGLE_API_KEY:
        log.error("GOOGLE_API_KEY is not configured for base Gemini analysis.")
        return None

    system_prompt = load_prompt("image_classification_system.md")
    
    try:
        genai.configure(api_key=settings.GOOGLE_API_KEY)
        model = genai.GenerativeModel(
            settings.GEMINI_MODEL_NAME,
            generation_config={"response_mime_type": "application/json"}
        )

        image_data = encode_image(image_path)
        if not image_data: return None

        prompt_parts = [system_prompt, image_data]
        response = await model.generate_content_async(prompt_parts)
        
        latency = int((time.monotonic() - start_time) * 1000)
        raw_response_text = response.text

        if not raw_response_text:
            log.warning(f"Base Gemini response was empty or blocked. Feedback: {response.prompt_feedback}")
            return {"classification": "Fejl", "rationale": "Intet svar modtaget.", "latency_ms": latency}

        cleaned_answer = raw_response_text.strip().removeprefix("```json").removesuffix("```").strip()
        parsed_result = json.loads(cleaned_answer)

        return {
            "classification": parsed_result.get("overall_classification"),
            "rationale": parsed_result.get("analysis"),
            "latency_ms": latency,
            "raw_response": raw_response_text
        }
    except Exception as e:
        log.error(f"Error during BASE Gemini API call: {e}", exc_info=True)
        return {"classification": "API Error", "rationale": f"Failed to call base model: {e}", "latency_ms": int((time.monotonic() - start_time) * 1000)}


# --- THE MAIN ROUTER FUNCTION ---

async def analyze_image_gemini(image_path: str) -> Optional[Dict[str, Any]]:
    """
    Acts as a router. Calls either the fine-tuned model or the base Gemini model
    based on the USE_FINETUNED_GEMINI setting.
    """
    if settings.USE_FINETUNED_GEMINI:
        log.info("Routing to FINE-TUNED Gemini model via Vertex AI Endpoint.")
        return await analyze_image_with_tuned_model(image_path)
    else:
        log.info("Routing to BASE Gemini model via public API.")
        return await analyze_image_with_base_model(image_path)