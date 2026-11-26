# ORBIT STUDIO — Codex project instructions

## Purpose
Build and maintain a single-user local commerce-workflow automation app, with a verifiable AX portfolio case study.

## Non-negotiable constraints
- Never regenerate, stylize, or hallucinate actual product photos. Preserve source image bytes and SHA-256; use separate alpha masks and derived renders.
- Never commit `data/`, `.env`, API keys, real transaction histories, or private product photography. Follow `.gitignore`.
- Keep the existing FastAPI + SQLite + vanilla HTML/CSS/JS workflow operational before proposing a rewrite.
- Local development binds to `127.0.0.1`. User authorized cloud-ready implementation on 2026-11-26. Actual cloud deployment, paid signup, billable calls, GitHub push and main merge still require explicit approval.
- Cloud mode must fail closed without PostgreSQL, private S3 storage, HTTPS origin and administrator authentication. No unauthorized marketplace automation.
- GPT calls are optional, opt-in, and billable. Tests should run without credentials.
- Do not invent measurements, authenticity claims, inventory, performance metrics, or a PASS without execution.
- Preserve old data and transactional stock/sale consistency; tests required for stock, returns, profit snapshots, template lock, photo hash.

## Quick verification
- Install Python 3.11-3.13 dependencies from `requirements.txt` in a virtual environment.
- `python -m pytest tests -q`
- `python launch.py` starts the local server.
- Review `docs/PORTFOLIO_CASE_STUDY.md` and `docs/ROADMAP.md` for original design constraints.
