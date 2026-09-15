from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "Service Industry CRM FastAPI"
    DATABASE_URL: str = "postgresql+asyncpg://crm_user:crm_password@postgres:5432/crm_db"

    class Config:
        env_file = ".env"

settings = Settings()
