from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./meetflow.db"
    redis_url: str = ""
    qdrant_url: str = ":memory:"
    qdrant_api_key: str = ""
    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 720
    encryption_key: str = ""  # Fernet key; derived from jwt_secret if empty (dev only)
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    embedding_backend: str = "hash"  # hash | fastembed
    embedding_dim: int = 384
    mock_mode: bool = True  # accounts without Google connection use the built-in mock provider
    inline_jobs: bool = True  # False => enqueue to Redis (RQ worker)
    retry_base_delay: float = 0.5
    max_upload_mb: int = 10
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/integrations/google/callback"


settings = Settings()
