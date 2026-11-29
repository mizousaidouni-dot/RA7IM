# RAHIM AI — Self-Hosted Platform

A full-stack self-hosted AI platform structure with:
- **FastAPI Backend (`backend/app/`)**: Unified login/registration, mandatory 6-digit Gmail OTP verification via SMTP, stealth owner account (`RAHIMOO` / `rahimcsc456`), tier routing (`lite` / `pro` / `ultra`), and owner management endpoints.
- **Self-Hosted Search & Inference (`services.py` + `docker-compose.yml`)**: Connects to **SearXNG** for live web results and **Ollama / vLLM** for self-hosted open-weight models without relying on third-party proprietary AI APIs.

## Quick Start
1. Copy `backend/.env.example` to `backend/.env` and set your `JWT_SECRET`, `OWNER_GMAIL`, and Gmail `SMTP_APP_PASSWORD`.
2. Start local model runtime (e.g., Ollama) with your chosen models (`qwen2.5:7b`, `qwen2.5:32b`, `deepseek-r1:32b`).
3. Run `docker compose up -d --build`.
