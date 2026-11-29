from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    APP_NAME: str = "RAHIM AI Core"
    JWT_SECRET: str = "CHANGE_THIS_TO_A_LONG_RANDOM_SECRET_KEY_2026"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Owner credentials (RAHIMOO / rahimcsc456) with mandatory 6-digit Gmail OTP
    OWNER_USERNAME: str = "RAHIMOO"
    OWNER_PASSWORD: str = "rahimcsc456"
    OWNER_GMAIL: str = "rahimcsc9671@gmail.com"

    # SMTP settings for real Gmail OTP delivery
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = "rahimcsc9671@gmail.com"  # بريد Gmail المرسل لرمز التحقق
    SMTP_APP_PASSWORD: str = "yvpk mdjn jgra stsp"

    # Self-hosted Search & Inference endpoints (no external proprietary AI APIs)
    SEARXNG_URL: str = "http://searxng:8080/search"
    OLLAMA_URL: str = "http://host.docker.internal:11434/api/chat"

    MODEL_LITE: str = "qwen2.5:7b"
    MODEL_PRO: str = "qwen2.5:32b"
    MODEL_ULTRA: str = "deepseek-r1:32b"

    class Config:
        env_file = ".env"

settings = Settings()
