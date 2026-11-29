import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    database_url: str
    llm_enabled: bool
    data_dir: Path  # campaigns live here; must stay git-ignored (institute data)


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("P37_DATABASE_URL", "sqlite:///./p37.db"),
        llm_enabled=os.getenv("P37_LLM_ENABLED", "false").lower() == "true",
        data_dir=Path(os.getenv("P37_DATA_DIR", REPO_ROOT / "data" / "private" / "campaigns")),
    )
