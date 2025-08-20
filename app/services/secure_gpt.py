# app/services/secure_gpt.py

import time
import json
import base64
import logging
import os
import httpx
import importlib.resources # Use for loading package data files
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from typing import Dict, Any, Optional, List, Tuple # Added Tuple

from app.core.config import settings
from app.models import SessionRecord # Import SessionRecord for context type hinting

log = logging.getLogger(__name__)

# --- Prompt Loading ---
def load_prompt(filename: str) -> str:
    """Loads prompt text from the app/prompts directory."""
    try:
        # Use importlib.resources to reliably find files within the package
        prompt_content = importlib.resources.files('app.prompts').joinpath(filename).read_text(encoding='utf-8')
        log.info(f"Successfully loaded prompt: {filename}")
        return prompt_content
    except FileNotFoundError:
        log.error(f"Prompt file not found: app/prompts/{filename}")
        return f"[[ERROR: Prompt file '{filename}' not found]]"
    except Exception as e:
        log.error(f"Error loading prompt file {filename}: {e}", exc_info=True)
        return f"[[ERROR: Could not load prompt '{filename}']]"

# Load prompts when the module is imported
SYSTEM_PROMPT_CLASSIFICATION = load_prompt("image_classification_system.md")
FORMATTER_PROMPT_TEMPLATE = load_prompt("formatter_template.md")
CHAT_SYNTHESIZER_SYSTEM_TEMPLATE = load_prompt("chat_synthesizer_system.md")


# --- Veolia Token Manage ---
class VeoliaTokenManager:
    # ... (Keep the entire VeoliaTokenManager class code from the previous version) ...
    """Manages fetching and caching of Veolia API access tokens."""
    def __init__(self, client_id: str, client_secret: str, token_url: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token_url = token_url
        self._token: Optional[str] = None
        self._expiry: float = 0
        log.info(f"TokenManager initialized for URL: {self.token_url}")

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(httpx.RequestError),
        reraise=True
    )
    async def _fetch_new_token(self) -> None:
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        data = { "grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.client_secret, }
        try:
            async with httpx.AsyncClient() as client:
                log.info(f"Requesting new token from {self.token_url}")
                response = await client.post(self.token_url, headers=headers, data=data, timeout=20.0)
                response.raise_for_status()
                token_data = response.json()
                self._token = token_data.get("access_token")
                expires_in = int(token_data.get("expires_in", 3600))
                self._expiry = time.time() + expires_in
                if not self._token:
                    log.error("Access token not found in response from token endpoint.")
                    raise ValueError("Access token not found in Veolia API response.")
                log.info(f"Obtained new Veolia access token (expires in {expires_in}s).")
        except httpx.HTTPStatusError as e: log.error(f"HTTP error obtaining Veolia access token: {e.response.status_code} - {e.response.text}"); self._token = None; self._expiry = 0; raise
        except httpx.RequestError as e: log.error(f"Network error obtaining Veolia access token: {e}"); self._token = None; self._expiry = 0; raise
        except (KeyError, ValueError, json.JSONDecodeError) as e: log.error(f"Error parsing token response: {e}"); self._token = None; self._expiry = 0; raise ValueError(f"Could not parse token response: {e}") from e
        except Exception as e: log.exception(f"Unexpected exception obtaining Veolia access token: {e}"); self._token = None; self._expiry = 0; raise

    async def get_token(self) -> Optional[str]:
        current_time = time.time()
        if self._token and (current_time < self._expiry - 60): log.debug("Using cached Veolia token."); return self._token
        log.info("Cached token expired or not present. Fetching new token...")
        try: await self._fetch_new_token(); return self._token
        except Exception: return None
# --- End VeoliaTokenManager ---


# --- Image Encoding Helper (Keep as before) ---
def encode_image_to_base64(image_path: str) -> Optional[str]:
    # ... (Keep the image encoding function code from the previous version) ...
    try:
        img_path_str = str(image_path)
        if not os.path.exists(img_path_str): log.error(f"Image file not found at: {img_path_str}"); return None
        with open(img_path_str, "rb") as image_file: return base64.b64encode(image_file.read()).decode('utf-8')
    except Exception as e: log.error(f"Error reading or encoding image {image_path}: {e}", exc_info=True); return None
# --- End Image Encoding Helper ---


# --- Core API Call Function (Keep as before) ---
@retry(
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
    reraise=True
)
async def call_veolia_api(payload: Dict[str, Any], token_manager: VeoliaTokenManager, api_url: str) -> Optional[Dict[str, Any]]:
    """
    Internal helper to make asynchronous calls to the Veolia /answer endpoint.
    Returns the parsed JSON response dictionary or None on failure after retries.
    Handles token acquisition.
    """
    access_token = await token_manager.get_token()
    if not access_token:
        log.error("Failed to get access token for API call.")
        return None

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    try:
        timeout = httpx.Timeout(180.0, connect=20.0) # 180s total, 20s connect
        async with httpx.AsyncClient(timeout=timeout) as client:
            log.info(f"Calling Veolia API endpoint: {api_url}")
            # vvv ADD DEBUG LOGGING FOR FINAL HEADERS AND PAYLOAD vvv
            log.debug(f"--- Veolia API Call ---")
            log.debug(f"URL: {api_url}")
            log.debug(f"Headers: {headers}") # Careful logging tokens in real prod
            # Log payload, potentially truncating very long fields like image data if needed
            log.debug(f"Payload:\n{json.dumps(payload, indent=2)}")
            log.debug(f"--- End Veolia API Call ---")
            # ^^^ END DEBUG LOGGING ^^^

            response = await client.post(api_url, headers=headers, json=payload)
            response.raise_for_status()

            response_json = response.json()
            log.info("Successfully received API response.")
            log.debug(f"Raw JSON response: {response_json}")
            return response_json

    except httpx.HTTPStatusError as http_err:
        # Log the primary HTTP error status code
        log.error(f"Veolia API call failed (HTTP Error): {http_err.response.status_code}")
        # Attempt to log the response body safely
        error_body = "Could not read error response body." # Default message
        # Check if response object exists and has a text attribute
        if http_err.response and hasattr(http_err.response, 'text'):
             try:
                  # Limit logged body size to prevent excessive logs
                  body_text = http_err.response.text
                  limit = 500
                  error_body = body_text[:limit] + ("..." if len(body_text) > limit else "")
             except Exception as body_read_err:
                  # Log if reading the body itself fails
                  error_body = f"Error reading response body: {body_read_err}"
        log.error(f"Response Body: {error_body}")
        return None # Indicate failure - do not retry HTTP application errors

    except httpx.TimeoutException as timeout_err:
        log.warning(f"Veolia API call timed out: {timeout_err}")
        raise # Re-raise timeout to trigger tenacity retry

    except httpx.RequestError as req_err:
        log.warning(f"Veolia API call failed (Network Error): {req_err}")
        raise # Re-raise network error to trigger tenacity retry

    except json.JSONDecodeError as json_err:
        log.error(f"Could not decode JSON response from Veolia API: {json_err}")
        # Attempt to log the raw text that failed to parse
        raw_text = "N/A"
        if 'response' in locals() and hasattr(response, 'text'):
             try:
                  raw_text = response.text[:500] + ("..." if len(response.text) > 500 else "")
             except Exception:
                  raw_text = "Could not read raw response text."
        log.debug(f"Response text that failed JSON decode: {raw_text}")
        return None # Indicate failure - cannot parse

    except Exception as e:
        # Catch any other unexpected errors during the process
        log.exception(f"Unexpected exception during Veolia API call: {e}")
        return None # Indicate failure
# --- End Core API Call Function ---


# --- Service Function for Image Analysis (Revised) ---
async def analyze_image(
    image_path: str,
    token_manager: VeoliaTokenManager,
) -> Optional[Dict[str, Any]]:
    """
    Analyzes an image using Veolia Secure GPT, with formatter fallback.
    Uses prompts loaded from files.

    Returns:
        A dictionary with 'classification', 'rationale', 'latency_ms', 'raw_response' on success, None on failure.
    """
    start_time = time.monotonic()
    log.info(f"Starting image analysis for: {image_path}")
    image_b64 = encode_image_to_base64(image_path)
    if not image_b64:
        return None

    api_url = settings.VEOLIA_SYNC_ANSWER_URL
    user_email = settings.USER_EMAIL

    # --- Initial Classification Call ---
    log.info(f"Using classifier model: {settings.CLASSIFIER_MODEL}")
    initial_payload = {
        "useremail": user_email,
        "model": settings.CLASSIFIER_MODEL,
        "temperature": 0.3, "top_p": 1.0,
        "history": [{
            "role": "user",
            "content": [
                {"type": "text", "text": SYSTEM_PROMPT_CLASSIFICATION}, # Use loaded prompt
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}
            ]
        }]
    }

    # log.debug(f"Constructed initial_payload for analyze_image:\n{json.dumps(initial_payload, indent=2)}")

    response_json = await call_veolia_api(initial_payload, token_manager, api_url)

    if not response_json:
        log.error("Initial classification API call failed or timed out.")
        return None

    # --- Attempt to Parse Initial Response ---
    parsed_result = None
    answer_content = response_json.get("answer")
    needs_formatting = False
    raw_answer_content_for_formatting = None

    if isinstance(answer_content, str):
        raw_answer_content_for_formatting = answer_content
        try:
            cleaned_answer = answer_content.strip().removeprefix("```json").removesuffix("```").strip()
            parsed_result = json.loads(cleaned_answer)
            if isinstance(parsed_result, dict) and \
               "overall_classification" in parsed_result and \
               "analysis" in parsed_result:
                log.info("Successfully parsed JSON from initial 'answer' field.")
                latency = int((time.monotonic() - start_time) * 1000)
                return {
                    "classification": parsed_result.get("overall_classification"),
                    "rationale": parsed_result.get("analysis"),
                    "latency_ms": latency,
                    "raw_response": json.dumps(response_json)
                }
            else: log.warning(f"Parsed content from 'answer' invalid structure/keys: {parsed_result}"); needs_formatting = True
        except json.JSONDecodeError: log.warning("Initial 'answer' content not valid JSON. Will attempt formatting."); needs_formatting = True
        except Exception as e: log.error(f"Unexpected error parsing initial response: {e}", exc_info=True); needs_formatting = True

    elif isinstance(answer_content, dict) and "overall_classification" in answer_content and "analysis" in answer_content:
         log.info("Initial 'answer' field was already a valid classification dictionary.")
         latency = int((time.monotonic() - start_time) * 1000)
         return {
             "classification": answer_content.get("overall_classification"),
             "rationale": answer_content.get("analysis"),
             "latency_ms": latency,
             "raw_response": json.dumps(response_json)
         }
    else: log.error(f"Initial response missing 'answer' or unexpected type/structure: {type(answer_content)}"); return None

    # --- Formatter LLM Call ---
    if needs_formatting and raw_answer_content_for_formatting and raw_answer_content_for_formatting.strip():
        log.warning("Attempting to fix format using formatter LLM...")
        # Use the loaded template
        formatter_prompt = FORMATTER_PROMPT_TEMPLATE.format(
            original_text=raw_answer_content_for_formatting
        )

        formatter_payload = {
            "useremail": user_email,
            "model": settings.EFFECTIVE_FORMATTER_MODEL,
            "temperature": 0.1, "top_p": 1.0,
            "history": [{"role": "user", "content": formatter_prompt}]
        }
        formatter_response_json = await call_veolia_api(formatter_payload, token_manager, api_url)

        if not formatter_response_json: log.error("Formatter API call failed."); return None

        # Parse Formatter Response
        formatted_answer_content = formatter_response_json.get("answer")
        if isinstance(formatted_answer_content, str):
            try:
                cleaned_formatted = formatted_answer_content.strip().removeprefix("```json").removesuffix("```").strip()
                parsed_result = json.loads(cleaned_formatted)
                if isinstance(parsed_result, dict) and \
                   "overall_classification" in parsed_result and \
                   "analysis" in parsed_result:
                    log.info("Successfully parsed JSON from FORMATTER 'answer' field.")
                    latency = int((time.monotonic() - start_time) * 1000)
                    return {
                        "classification": parsed_result.get("overall_classification"),
                        "rationale": parsed_result.get("analysis"),
                        "latency_ms": latency,
                        "raw_response": json.dumps(formatter_response_json)
                    }
                else: log.error(f"Formatter output parsed but invalid structure/keys: {parsed_result}"); return None
            except json.JSONDecodeError: log.error("Formatter 'answer' content was ALSO not valid JSON."); log.debug(f"Invalid JSON from formatter was: {formatted_answer_content}"); return None
        else: log.error(f"Formatter response missing 'answer' or unexpected type: {type(formatted_answer_content)}"); return None

    log.error("Failed to get valid JSON classification after primary attempt and formatter fallback.")
    return None
# --- End analyze_image ---


# --- Helper Function to Format Context for Chat ---
def format_chat_context(
    user_query: str,
    selected_session: Optional[SessionRecord],
    previous_session: Optional[SessionRecord],
    recent_chat_messages: List[Dict[str, str]] # List of {"role": "...", "content": "..."}
) -> str:
    """Builds the context string to be included in the synthesizer prompt."""

    def get_analysis_summary(session: Optional[SessionRecord], label: str) -> Tuple[str, str, str]:
        """Helper to get details safely from a session record."""
        if session:
            img_ref = os.path.basename(session.image_path) if session.image_path else f"Session {session.id.hex[:8]}"
            classification = session.classification or "Analysis Pending/Failed"
            details = session.rationale or "N/A"
            return img_ref, classification, details
        else:
            return f"N/A ({label})", "N/A", "N/A"

    sel_img_ref, sel_class, sel_details = get_analysis_summary(selected_session, "Selected")
    prev_img_ref, prev_class, prev_details = get_analysis_summary(previous_session, "Previous")

    # Format recent chat history snippet
    history_snippet_lines = []
    for msg in recent_chat_messages:
        role_dk = "Bruger" if msg.get("role") == "user" else "Assistent"
        content = msg.get("content", "")
        # Basic truncation if messages are very long (optional)
        # content = content[:200] + "..." if len(content) > 200 else content
        history_snippet_lines.append(f"- {role_dk}: {content}")
    chat_history_snippet = "\n".join(history_snippet_lines) if history_snippet_lines else "Ingen nylig historik."


    # Use the loaded template and fill placeholders
    prompt_context = CHAT_SYNTHESIZER_SYSTEM_TEMPLATE.format(
        selected_image_ref=sel_img_ref,
        selected_classification=sel_class,
        selected_analysis_details=sel_details,
        previous_image_ref=prev_img_ref,
        previous_classification=prev_class,
        previous_analysis_details=prev_details,
        chat_history_snippet=chat_history_snippet,
        user_query=user_query
    )
    return prompt_context

# --- Service Function for Chat Response (Revised) ---
async def generate_chat_response(
    user_query: str,
    selected_session_context: Optional[SessionRecord], # Pass the full selected session record
    previous_session_context: Optional[SessionRecord], # Pass the previous session record
    recent_chat_messages: List[Dict[str, str]], # Pass recent message list
    token_manager: VeoliaTokenManager,
) -> Optional[str]:
    """
    Generates a chat response using Veolia Secure GPT, incorporating context.
    Uses prompts loaded from files.

    Returns:
        The assistant's response string, or None on failure.
    """
    log.info(f"Starting chat synthesis using model: {settings.SYNTHESIZER_MODEL}")
    api_url = settings.VEOLIA_SYNC_ANSWER_URL
    user_email = settings.USER_EMAIL

    # --- Build the FULL prompt using the helper ---
    # Note: The CHAT_SYNTHESIZER_SYSTEM_TEMPLATE contains the instructions AND placeholders
    full_prompt = format_chat_context(
        user_query=user_query,
        selected_session=selected_session_context,
        previous_session=previous_session_context,
        recent_chat_messages=recent_chat_messages
    )
    # --- End Prompt Building ---

    # The API expects a history. We send the *entire constructed prompt*
    # as the content of the last user message.
    # An alternative API design might allow sending system prompt + user query separately,
    # check Veolia API docs if available. This assumes a single input field.
    payload = {
        "useremail": user_email,
        "model": settings.SYNTHESIZER_MODEL,
        "temperature": 0.7, # Example setting
        "top_p": 1.0,
        # Send the fully constructed prompt as the single user message
        "history": [{"role": "user", "content": full_prompt}]
    }

    response_json = await call_veolia_api(payload, token_manager, api_url)

    if response_json and isinstance(response_json, dict):
        answer_content = response_json.get("answer")
        assistant_text = None

        if isinstance(answer_content, str): assistant_text = answer_content
        elif isinstance(answer_content, dict): assistant_text = answer_content.get("text", answer_content.get("content"))
        elif "content" in response_json and isinstance(response_json["content"], str): assistant_text = response_json["content"]

        if isinstance(assistant_text, str):
            log.info("Successfully extracted assistant response text.")
            return assistant_text.strip()

    log.error(f"Could not find assistant text string in response structure: {response_json}")
    return None
# --- End generate_chat_response ---


# --- Global Token Manager Instance (Revised Error Handling) ---
token_manager_instance: Optional[VeoliaTokenManager] = None
try:
    if settings.check_credentials():
         token_manager_instance = VeoliaTokenManager(
             client_id=settings.VEOLIA_CLIENT_ID,
             client_secret=settings.VEOLIA_CLIENT_SECRET,
             token_url=settings.VEOLIA_TOKEN_URL
         )
         log.info("Global Token Manager initialized.")
    else:
         # Logged warning in check_credentials
         log.error("Global Token Manager not initialized due to missing credentials.")
except Exception as e:
     log.exception(f"Unexpected error initializing Global Token Manager: {e}")
# Code using token_manager_instance should check if it's None before use
# --- End Global Token Manager ---