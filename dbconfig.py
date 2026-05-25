# config.py
import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import computed_field
from dotenv import dotenv_values

variant = os.getenv("VARIANT")
if not variant:
    variant = dotenv_values(".env").get("VARIANT", "dev")

if variant == "prod":
    ENV_FILE = ".prod.env"
elif variant == "test":
    ENV_FILE = ".test.env"
else:
    ENV_FILE = ".dev.env"

class Settings(BaseSettings):
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "secret"
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "app_dev"

    @computed_field
    @property
    def DATABASE_URL(self) -> str:
        # Erstellt die vollständige SQLAlchemy-URL
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    # Lädt automatisch die passende .env Datei, falls vorhanden
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

settings = Settings()