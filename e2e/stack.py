"""E2E backend: fake murmur-asr + real backend (AUTH_MODE=dev) with a scripted LLM.

Started by start-backend.js, in the app image (Docker) or locally from backend/ with uv; the
working directory is the backend root either way. Every start gets a
fresh, empty data directory, so runs are reproducible. The LLM is mocked through LiteLLM's own
`mock_response`, passed in via LLM_EXTRA_PARAMS: no network, same code path as production.
"""

import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.getcwd())  # the backend root: `app` and `tests.fake_asr`

from tests.fake_asr import FakeASR, run_fake_asr  # noqa: E402

HOST = os.environ.get("E2E_API_HOST", "127.0.0.1")
PORT = int(os.environ.get("E2E_API_PORT", "8765"))

# One reply serves every LLM step: the speaker step reads `speakers`, the summary step the rest
# (extra fields are ignored). Refs point at the fake murmur-asr's segments S0000..S0002.
LLM_REPLY = {
    "speakers": [],
    "title": "E2E weekly sync",
    "summary": "The team greeted each other and agreed on the plan.",
    "topics": [{"title": "Plan", "summary": "The plan was agreed.", "refs": ["S0001"]}],
    "decisions": [{"text": "The plan is decided.", "refs": ["S0002"]}],
    "tasks": [{"text": "Prepare the follow-up.", "owner": "@A", "refs": ["S0000"]}],
    "open_points": [],
    "next_steps": [{"text": "Meet again next week.", "refs": ["S0002"]}],
}


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="murmur-e2e-"))
    with run_fake_asr(FakeASR()) as asr_url:
        os.environ.update(
            SESSION_SECRET=secrets.token_urlsafe(48),
            AUTH_MODE="dev",
            DEV_USERS="alice:alice,bob:bob",
            DATA_DIR=str(tmp / "data"),
            DATABASE_URL=f"sqlite:///{tmp / 'murmur.db'}",
            ASR_BASE_URL=asr_url,
            LLM_EXTRA_PARAMS=json.dumps({"mock_response": json.dumps(LLM_REPLY)}),
            AUDIO_RETENTION_DAYS="0",
            LOG_LEVEL="WARNING",
        )
        import uvicorn

        from app.main import create_app

        # no static dir: Vite serves the PWA and proxies /api here (the dev stack)
        app = create_app(static_dir=tmp / "no-static")
        uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
