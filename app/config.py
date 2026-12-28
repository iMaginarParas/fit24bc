from pydantic_settings import BaseSettings
from typing import Optional
import os

class Settings(BaseSettings):
    APP_NAME: str = "IRON 1 - Professional Ironing & Fabric Care"
    VERSION: str = "1.0.0"
    API_PREFIX: str = "/api/v1"
    
    # Supabase Configuration
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "https://your-project-id.supabase.co")
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "your-anon-key")
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = os.getenv("SUPABASE_SERVICE_ROLE_KEY", None)

    # Server settings
    HOST: str = "0.0.0.0"
    PORT: int = int(os.getenv("PORT", "8000"))
    DEBUG: bool = os.getenv("DEBUG", "False").lower() in ("true", "1")

    # SMSIndiaHub Configuration (cloud.smsindiahub.in)
    SMSINDIAHUB_USER: str = os.getenv("SMSINDIAHUB_USER", "Runone")
    SMSINDIAHUB_PASSWORD: str = os.getenv("SMSINDIAHUB_PASSWORD", "Runone@123")
    SMSINDIAHUB_API_KEY: str = os.getenv("SMSINDIAHUB_API_KEY", "iGqmWSXw3USqSf9IBIK9Vw")
    SMSINDIAHUB_SENDER_ID: str = os.getenv("SMSINDIAHUB_SENDER_ID", "BGADEC")
    SMSINDIAHUB_ROUTE: str = os.getenv("SMSINDIAHUB_ROUTE", "2")  # 2 = Transactional / DND
    SMSINDIAHUB_PE_ID: Optional[str] = os.getenv("SMSINDIAHUB_PE_ID", None)
    SMSINDIAHUB_TEMPLATE_ID: Optional[str] = os.getenv("SMSINDIAHUB_TEMPLATE_ID", "1007282516644508833")
    SMSINDIAHUB_BASE_URL: str = os.getenv("SMSINDIAHUB_BASE_URL", "https://cloud.smsindiahub.in")

    # Google Maps API Configuration
    GOOGLE_MAPS_API_KEY: Optional[str] = os.getenv("GOOGLE_MAPS_API_KEY", "")

    # Firebase Cloud Messaging (Service Account JSON string or file path)
    FIREBASE_SERVICE_ACCOUNT_JSON: Optional[str] = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", None)
    FIREBASE_SERVICE_ACCOUNT_PATH: Optional[str] = os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", None)

    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()

