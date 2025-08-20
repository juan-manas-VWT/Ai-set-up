# app/services/camera_service.py
import logging
import datetime
import time
from pathlib import Path
from typing import Optional
import requests
import threading

from app.core.config import settings

# Make sure Pillow is installed: pip install Pillow
try:
    from PIL import Image, ImageStat
    import io
    _pillow_installed = True
except ImportError:
    _pillow_installed = False

log = logging.getLogger(__name__)

# --- Global State for Camera Session ---
_token_lock = threading.Lock()
_session_token: Optional[str] = None
_token_expiry: Optional[float] = None

# --- Constants ---
TOKEN_LIFETIME_SECONDS = 1700  # Reolink tokens last ~30 min. Refresh early.
SPOTLIGHT_DELAY_SECONDS = 0.5  # Wait for light to stabilize after turning on.
DARKNESS_THRESHOLD = 60        # Luminance value (0-255). Below this, turn on light.

# --- Internal Camera Control Functions ---

def _get_token() -> Optional[str]:
    """
    Gets a valid session token, logging in if necessary. Thread-safe.
    Returns the token string or None if login fails.
    """
    global _session_token, _token_expiry
    
    with _token_lock:
        if _session_token and _token_expiry and time.monotonic() < _token_expiry:
            log.info("Reusing existing valid session token.")
            return _session_token

        log.info("No valid token or token expired. Logging into camera...")
        if not all([settings.CAMERA_IP, settings.CAMERA_USER, settings.CAMERA_PASSWORD]):
            log.error("Camera IP, User, or Password not configured. Cannot log in.")
            return None

        login_url = f"http://{settings.CAMERA_IP}/cgi-bin/api.cgi?cmd=Login"
        login_body = [{"cmd": "Login", "action": 0, "param": { "User": { "userName": settings.CAMERA_USER, "password": settings.CAMERA_PASSWORD }}}]
        
        try:
            response = requests.post(login_url, json=login_body, timeout=5)
            response.raise_for_status()
            data = response.json()
            if data and data[0].get("code") == 0:
                token = data[0].get("value", {}).get("Token", {}).get("name")
                if token:
                    log.info("Login successful, new token acquired.")
                    _session_token = token
                    _token_expiry = time.monotonic() + TOKEN_LIFETIME_SECONDS
                    return _session_token
            log.error(f"Login failed. Camera response: {data}")
            return None
        except Exception as e:
            log.error(f"Exception during camera login: {e}", exc_info=True)
            return None


def _set_spotlight(token: str, state: bool) -> bool:
    """Internal helper to enable or disable the spotlight using a token."""
    log.info(f"Setting spotlight state to {'ON' if state else 'OFF'}.")
    url = f"http://{settings.CAMERA_IP}/cgi-bin/api.cgi?cmd=SetWhiteLed&token={token}"
    body = [{"cmd": "SetWhiteLed", "action": 0, "param": {"WhiteLed": {"channel": 0, "mode": 1, "state": 1 if state else 0, "bright": 100}}}]
    try:
        response = requests.post(url, json=body, timeout=4)
        response.raise_for_status()
        res = response.json()[0]
        if res.get("code") == 0:
            log.info(f"Spotlight successfully set to {'ON' if state else 'OFF'}.")
            return True
        log.error(f"SetWhiteLed command failed. Camera error: {res.get('error')}")
        return False
    except Exception as e:
        log.error(f"Error during _set_spotlight call: {e}")
        return False


def _is_image_dark(image_bytes: bytes) -> bool:
    """Checks if an image is dark based on average luminance."""
    if not _pillow_installed:
        log.warning("Pillow library not installed, cannot check image brightness. Assuming it's not dark.")
        return False
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("L")
        luminance = ImageStat.Stat(img).mean[0]
        log.info(f"Probed image luminance: {luminance:.2f} (Threshold is < {DARKNESS_THRESHOLD})")
        return luminance < DARKNESS_THRESHOLD
    except Exception as e:
        log.error(f"Could not analyze image brightness: {e}")
        return False


# def capture_and_save_sludge_image() -> Path:
#     """
#     FOR TESTING: Simulates capturing an image by selecting a random image
#     from a hardcoded simulation image pool, copying it to the live_captures
#     directory, and renaming it.
#     In production, this will be replaced with actual Reolink camera capture logic.
#     """
#     storage_path: Path = settings.LIVE_CAPTURE_STORAGE_PATH
#     storage_path.mkdir(parents=True, exist_ok=True) # Ensure storage path exists

#     timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
#     simulated_filename = f"simulated_capture_{timestamp}.jpg" # Assume jpg for consistency
#     absolute_save_path: Path = storage_path / simulated_filename

#     # --- SIMULATION LOGIC using configurable image pool ---
#     simulation_image_pool_path = settings.SIMULATION_IMAGE_POOL

#     source_image_to_copy: Optional[Path] = None 

#     if simulation_image_pool_path.is_dir():
#         try:
#             image_files = [
#                 f for f in simulation_image_pool_path.iterdir()
#                 if f.is_file() and f.suffix.lower() in ['.jpg', '.jpeg', '.png']
#             ]
#             if image_files:
#                 source_image_to_copy = random.choice(image_files)
#                 log.info(f"TESTING: Selected random image for simulation: {source_image_to_copy}")
#             else:
#                 log.warning(f"TESTING: Simulation image pool folder '{simulation_image_pool_path}' is empty or contains no supported image files.")
#         except Exception as e:
#             log.error(f"TESTING ERROR: Could not list or select images from simulation pool '{simulation_image_pool_path}': {e}", exc_info=True)
#             # Fallback will be triggered if source_image_to_copy remains None
#     else:
#         log.warning(f"TESTING: Simulation image pool folder not found at '{simulation_image_pool_path}'.")


#     # # Fallback to a single predefined test image if random selection failed or folder not found
#     # if not source_image_to_copy:
#     #     log.warning("TESTING: Falling back to a single predefined test image for simulation.")
#     #     source_image_to_copy = PROJECT_ROOT / "test_images" / "optimal_sludge.jpg" # Default fallback

#     if not source_image_to_copy or not source_image_to_copy.exists():
#         log.error(f"TESTING ERROR: Source image for simulation ultimately not found (tried random pool and fallback: {source_image_to_copy})")
#         # Create a dummy file as a last resort
#         with open(absolute_save_path, 'w') as f:
#             f.write("dummy simulated image data because all sources missing")
#         log.warning(f"Created dummy file as all source image options were missing/failed: {absolute_save_path}")
#         return absolute_save_path

#     try:
#         if source_image_to_copy.suffix.lower() != ".jpg":
#             log.warning(f"TESTING: Source image {source_image_to_copy.name} is not a JPG. It will be copied and named as .jpg.")
        
#         shutil.copy(source_image_to_copy, absolute_save_path)
#         log.info(f"TESTING: Successfully 'simulated' capture by copying {source_image_to_copy} to {absolute_save_path}")
#         return absolute_save_path
#     except Exception as e:
#         log.error(f"TESTING ERROR: Failed to copy image for simulation: {e}", exc_info=True)
#         raise RuntimeError(f"Simulated capture by copying failed: {e}") from e
#     # --- END SIMULATION LOGIC ---




# --- Public Entry Point ---

def capture_and_save_sludge_image() -> Path:
    """
    Captures an image from the configured Reolink camera, managing lighting automatically.
    
    Workflow:
    1. Gets a session token (logs in if needed).
    2. Takes a quick "probe" snapshot.
    3. If the probe image is dark, it turns on the camera's spotlight.
    4. Takes the final, well-lit snapshot.
    5. Turns the spotlight off to restore the original state.
    """
    ip = settings.CAMERA_IP
    retries = settings.CAMERA_RETRIES
    storage_path = settings.LIVE_CAPTURE_STORAGE_PATH

    if not ip:
        raise RuntimeError("Camera IP is not configured in settings.")
    
    storage_path.mkdir(parents=True, exist_ok=True)

    # Step 1: Get a valid session token. This is now mandatory.
    token = _get_token()
    if not token:
        raise RuntimeError("Failed to get camera session token. Cannot capture image.")

    # Step 2: Probe for darkness.
    need_light = False
    try:
        # Use the token for the probe snapshot.
        probe_url = f"http://{ip}/cgi-bin/api.cgi?cmd=Snap&channel=0&token={token}"
        probe_resp = requests.get(probe_url, timeout=5)
        
        if probe_resp.status_code == 200 and 'image' in probe_resp.headers.get('Content-Type', '').lower():
            need_light = _is_image_dark(probe_resp.content)
        else:
            log.warning(f"Probe snapshot failed. Status: {probe_resp.status_code}. Response: {probe_resp.text[:100]}")
    except Exception as e:
        log.warning(f"Could not probe brightness, defaulting to no spotlight. Error: {e}")

    # Step 3: Enable spotlight if needed.
    if need_light:
        log.info("Scene is dark – enabling spotlight.")
        if _set_spotlight(token, state=True):
            time.sleep(SPOTLIGHT_DELAY_SECONDS)
        else:
            log.warning("Failed to enable spotlight, will capture without it.")
            need_light = False

    # Step 4: Capture the main image and ensure cleanup.
    try:
        # The snapshot URL must also use the token. Using user/password here might fail or use a different session.
        snapshot_url = f"http://{ip}/cgi-bin/api.cgi?cmd=Snap&channel=0&token={token}"
        
        for attempt in range(retries):
            log.info(f"Reolink capture attempt {attempt + 1}/{retries}...")
            try:
                response = requests.get(snapshot_url, timeout=10)
                
                # Check for a valid image response before saving
                if response.status_code == 200 and 'image' in response.headers.get('Content-Type', '').lower():
                    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
                    filename = f"capture_{timestamp}.jpg"
                    absolute_save_path = storage_path / filename
                    
                    with open(absolute_save_path, "wb") as f:
                        f.write(response.content) # Use .content directly
                    
                    log.info(f"Reolink snapshot successfully saved to: {absolute_save_path}")
                    return absolute_save_path
                else:
                    log.warning(f"Capture attempt {attempt + 1} did not return a valid image. Status: {response.status_code}. Response: {response.text[:200]}")
            
            except requests.RequestException as e:
                log.warning(f"Reolink capture attempt {attempt + 1} encountered a network exception: {e}")
            
            if attempt < retries - 1:
                time.sleep(1)

    finally:
        # Step 5: ALWAYS ensure the spotlight is turned off if we turned it on.
        if need_light:
            log.info("Disabling spotlight after capture attempt.")
            _set_spotlight(token, state=False)

    # This part is only reached if all capture retries fail
    raise RuntimeError(f"Failed to capture image from Reolink camera after {retries} attempts.")





#old
# def capture_and_save_sludge_image() -> Path:

#     """
#     Captures an image from the configured Reolink IP camera, saves it
#     to the configured live capture directory with a unique timestamped filename,
#     and returns the absolute Path object of the saved image.

#     Uses credentials and settings from app.core.config.settings.

#     Raises:
#         RuntimeError: If configuration is missing or capture/saving fails after retries.
#     """
#     # Get config from global settings
#     ip = settings.CAMERA_IP
#     # user = settings.CAMERA_USER
#     user = "admin"
#     password = settings.CAMERA_PASSWORD
#     retries = settings.CAMERA_RETRIES
#     storage_path: Path = settings.LIVE_CAPTURE_STORAGE_PATH # Use Path object

#     if not (ip and user and password):
#         msg = "Reolink camera configuration (IP, USER, PASSWORD) is incomplete in settings."
#         log.error(msg)
#         raise RuntimeError(msg) # Fail clearly if config is missing

#     # Ensure storage directory exists (using pathlib)
#     try:
#         storage_path.mkdir(parents=True, exist_ok=True)
#     except OSError as e:
#         log.error(f"Could not create storage directory {storage_path}: {e}", exc_info=True)
#         raise RuntimeError(f"Failed to create storage directory: {e}") from e

#     # Generate a random string for the Reolink URL parameter
#     random_str = ''.join(random.choices(string.ascii_lowercase + string.digits, k=6))

#     # Construct Snapshot URL using f-string
#     snapshot_url = (
#         f"http://{ip}/cgi-bin/api.cgi?cmd=Snap&channel=0"
#         f"&rs={random_str}&user={user}&password={password}"
#     )
#     log.info(f"Attempting to fetch Reolink snapshot from: {ip}") # Don't log full URL with pwd

#     # Generate filename using datetime and pathlib
#     timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3] # Includes milliseconds
#     filename = f"capture_{timestamp}.jpg" # Consistent prefix
#     absolute_save_path: Path = storage_path / filename

#     for attempt in range(retries):
#         log.info(f"Reolink capture attempt {attempt + 1}/{retries}...")
#         try:
#             # Make the request
#             response = requests.get(snapshot_url, stream=True, timeout=10) # 10 second timeout

#             # Check response status
#             if response.status_code == 200:
#                 # Save the image using pathlib
#                 with open(absolute_save_path, "wb") as f:
#                     for chunk in response.iter_content(chunk_size=8192):
#                         f.write(chunk)
#                 log.info(f"Reolink snapshot successfully saved to: {absolute_save_path}")
#                 return absolute_save_path # Return the Path object on success
#             else:
#                 # Log unexpected status code
#                 log.warning(f"Reolink capture attempt {attempt + 1} failed: HTTP status code {response.status_code}")
#                 # Optionally log response text if needed
#                 # log.debug(f"Reolink error response text: {response.text}")

#         except requests.exceptions.RequestException as e:
#             # Handle specific requests exceptions
#             log.warning(f"Reolink capture attempt {attempt + 1} encountered requests exception: {e}")
#         except Exception as e:
#             # Catch any other unexpected errors
#             log.warning(f"Reolink capture attempt {attempt + 1} encountered unexpected exception: {e}", exc_info=True)

#         # Wait before retrying
#         if attempt < retries - 1:
#             time.sleep(1)

#     # If loop completes without returning, all retries failed
#     error_msg = f"Failed to capture image from Reolink camera at {ip} after {retries} attempts."
#     log.error(error_msg)
#     raise RuntimeError(error_msg) # Raise exception