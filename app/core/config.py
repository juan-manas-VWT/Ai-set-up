# app/core/config.py
import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, EmailStr # Use Field for defaults/validation
from pathlib import Path
from typing import Literal, Optional
import logging
from pathlib import Path as PyPath # Use alias to avoid conflict

# Define the project root directory dynamically
# This assumes config.py is in app/core/
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()

class Settings(BaseSettings):
    # Load .env file implicitly. Case-insensitive keys in .env work.
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / '.env', extra='ignore')

    # --- Fine-Tuned Model Endpoint Configuration ---
    USE_FINETUNED_GEMINI: bool = Field(default=True, validation_alias='USE_FINETUNED_GEMINI')
    VERTEX_AI_PROJECT_ID: Optional[str] = Field(default=None, validation_alias='VERTEX_AI_PROJECT_ID')
    VERTEX_AI_REGION: Optional[str] = Field(default="europe-north1", validation_alias='VERTEX_AI_REGION')
    VERTEX_AI_ENDPOINT_ID: Optional[str] = Field(default=None, validation_alias='VERTEX_AI_ENDPOINT_ID')
    
    # --- THIS IS THE IMPORTANT LINE ---
    # It defines the path to the key, defaulting to the project root.
    GOOGLE_SERVICE_ACCOUNT_KEY_PATH: Optional[Path] = Field(
        default=PROJECT_ROOT / "saa-vertex-key.json",
        validation_alias='GOOGLE_SERVICE_ACCOUNT_KEY_PATH'
    )

    # Veolia Credentials & Settings
    VEOLIA_CLIENT_ID: str = Field(..., validation_alias='VEOLIA_CLIENT_ID')
    VEOLIA_CLIENT_SECRET: str = Field(..., validation_alias='VEOLIA_CLIENT_SECRET')
    USER_EMAIL: EmailStr = Field(..., validation_alias='USER_EMAIL') # Validate email format

    ANALYSIS_PROVIDER: Literal["VEOLIA", "GEMINI"] = Field( # Use Literal for validation
        default="VEOLIA",
        validation_alias='ANALYSIS_PROVIDER'
    )
    GOOGLE_API_KEY: Optional[str] = Field(default=None, validation_alias='GOOGLE_API_KEY')
    GEMINI_MODEL_NAME: str = Field(
        default="gemini-2.5-pro-preview-03-25", # Use the correct latest model identifier
        validation_alias='GEMINI_MODEL_NAME'
    )

    # API URLs with defaults
    VEOLIA_TOKEN_URL: str = Field(
        default="https://api.veolia.com/security/v2/oauth/token",
        validation_alias='VEOLIA_TOKEN_URL'
    )
    VEOLIA_SYNC_ANSWER_URL: str = Field(
        default="https://api.veolia.com/llm/veoliasecuregpt/v1/answer",
        validation_alias='VEOLIA_SYNC_ANSWER_URL'
    )

    # Database URL
    DATABASE_URL: str = Field(
    default=f"sqlite+aiosqlite:///{PROJECT_ROOT / 'data' / 'sludge_data_p2.db'}", 
    validation_alias='DATABASE_URL'
)

    # Model Names
    CLASSIFIER_MODEL: str = Field(default="gpt-4o", validation_alias='CLASSIFIER_MODEL')
    SYNTHESIZER_MODEL: str = Field(default="anthropic.claude-v3.5", validation_alias='SYNTHESIZER_MODEL')
    FORMATTER_MODEL: str | None = Field(default="gpt-4o", validation_alias='FORMATTER_MODEL') # Optional

    # Derived setting for formatter, defaults to classifier if not set
    @property
    def EFFECTIVE_FORMATTER_MODEL(self) -> str:
        return self.FORMATTER_MODEL or self.CLASSIFIER_MODEL
    

    LIVE_CAPTURE_STORAGE_PATH: PyPath = Field( # Use PyPath here
        default=PROJECT_ROOT / "live_captures",
        validation_alias='LIVE_CAPTURE_STORAGE_PATH'
    )
    SIMULATION_IMAGE_POOL: PyPath | None = Field(
        default=PROJECT_ROOT / "simulation_image_pool",
        validation_alias='SIMULATION_IMAGE_POOL'
    )
    CAMERA_IP: Optional[str] = Field(default=None, validation_alias='CAMERA_IP')
    CAMERA_USER: Optional[str] = Field(default=None, validation_alias='CAMERA_USER')
    CAMERA_PASSWORD: Optional[str] = Field(default=None, validation_alias='CAMERA_PASSWORD')
    CAMERA_RETRIES: int = Field(default=3, validation_alias='CAMERA_RETRIES')
    SCHEDULER_INTERVAL_MINUTES: int = Field(default=60, validation_alias='SCHEDULER_INTERVAL_MINUTES')

    # # Simple check for missing critical credentials
    def check_credentials(self):
        if not self.VEOLIA_CLIENT_ID or not self.VEOLIA_CLIENT_SECRET or not self.USER_EMAIL:
            logging.warning("One or more Veolia credentials (ID, SECRET, EMAIL) are missing in config/env.")
            return False
        return True

    def check_provider_config(self):
        provider = self.ANALYSIS_PROVIDER.upper()
        if provider == "GEMINI" and not self.GOOGLE_API_KEY:
            logging.error("ANALYSIS_PROVIDER is 'GEMINI' but GOOGLE_API_KEY is missing.")
            return False
        if provider == "VEOLIA" and (not self.VEOLIA_CLIENT_ID or not self.VEOLIA_CLIENT_SECRET or not self.USER_EMAIL):
            # This check might already be in check_credentials
            logging.error("ANALYSIS_PROVIDER is 'VEOLIA' but Veolia credentials missing.")
            return False
        if provider not in ["VEOLIA", "GEMINI"]:
            logging.error(f"Invalid ANALYSIS_PROVIDER: {self.ANALYSIS_PROVIDER}. Must be 'VEOLIA' or 'GEMINI'.")
            return False
        logging.info(f"Analysis Provider configured: {provider}")
        return True
    
    def check_camera_config(self):
        if not (self.CAMERA_IP and self.CAMERA_USER and self.CAMERA_PASSWORD):
            logging.warning("Reolink camera configuration (IP, USER, PASSWORD) is incomplete. Live capture may fail.")
            return False
        return True

# Create a single instance of settings to be imported elsewhere
settings = Settings()

# Perform credential check on import
settings.check_credentials()

#call the new check
settings.check_provider_config()

settings.check_camera_config()


# Log loaded settings (be careful not to log secrets in production)
# logging.info(f"Configuration loaded: {settings.model_dump(exclude={'VEOLIA_CLIENT_SECRET'})}") # Exclude secret
logging.info("Configuration loaded.") # Simpler log