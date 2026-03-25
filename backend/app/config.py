from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    neo4j_uri: str
    neo4j_username: str = Field(validation_alias=AliasChoices("NEO4J_USERNAME", "NEO4J_USER"))
    neo4j_password: str
    groq_api_key: str
    llm_model: str = "llama-3.1-8b-instant"
    environment: str = "development"
    cors_origins: str = "*"
    max_query_result_rows: int = 500
    llm_confidence_threshold: float = 0.70

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
