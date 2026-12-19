from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://dental:dental@127.0.0.1:5432/dental"
    # Also the number of worker threads, so a request never waits for a connection.
    db_pool_size: int = 20


settings = Settings()
