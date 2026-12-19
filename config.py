"""Logistics agent configuration loaded from environment and optional .env file."""
from dataclasses import dataclass
import os
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


@dataclass(frozen=True)
class Settings:
    memory_mode: str = os.getenv("MEMORY_MODE", "local").strip().lower()
    meko_url: str = os.getenv("MEKO_URL", "https://mcp.mekodata.ai/mcp").strip()
    meko_api_key: str = os.getenv("MEKO_API_KEY", "").strip()
    meko_datapack_id: str = os.getenv("MEKO_LOGISTICS_DATAPACK_ID", "").strip()
    llm_api_key: str = os.getenv("LLM_API_KEY", "").strip()
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4o-mini").strip()
    review_token: str = os.getenv("REVIEW_TOKEN", "").strip()
    state_db: str = os.getenv("LOGISTICS_STATE_DB", ".state/logistics_agent.sqlite3").strip()

    @property
    def is_meko_live(self) -> bool:
        return self.memory_mode == "meko"


settings = Settings()
