from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    SHOPIFY_API_KEY: str = ""
    SHOPIFY_API_SECRET: str = ""
    SENDGRID_API_KEY: str = ""
    N8N_WEBHOOK_URL: str = "http://localhost:5678/webhook"
    
    class Config:
        env_file = ".env"

settings = Settings()