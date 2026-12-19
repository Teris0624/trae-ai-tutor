from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Tuple

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


def _load_env_file() -> None:
    """轻量 .env 读取，避免额外依赖 python-dotenv。"""
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    return _env(name, "true" if default else "false").lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path = field(
        default_factory=lambda: Path(_env("DATA_DIR", str(BASE_DIR / "data")))
    )

    # 对话模型
    chat_provider: str = field(default_factory=lambda: _env("CHAT_PROVIDER", "deepseek").lower())
    chat_model_override: str = ""
    deepseek_base_url: str = field(
        default_factory=lambda: _env("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    )
    deepseek_api_key: str = field(default_factory=lambda: _env("DEEPSEEK_API_KEY"))
    deepseek_model: str = field(default_factory=lambda: _env("DEEPSEEK_MODEL", "deepseek-chat"))

    doubao_base_url: str = field(
        default_factory=lambda: _env(
            "DOUBAO_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"
        )
    )
    doubao_api_key: str = field(default_factory=lambda: _env("DOUBAO_API_KEY"))
    doubao_model: str = field(
        default_factory=lambda: _env("DOUBAO_MODEL", "doubao-seed-1-6-flash-250828")
    )

    # 向量化
    embedding_provider: str = field(
        default_factory=lambda: _env("EMBEDDING_PROVIDER", "local").lower()
    )
    embedding_api_key: str = field(default_factory=lambda: _env("EMBEDDING_API_KEY"))
    embedding_base_url: str = field(
        default_factory=lambda: _env(
            "EMBEDDING_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"
        )
    )
    embedding_model: str = field(
        default_factory=lambda: _env("EMBEDDING_MODEL", "doubao-embedding-text-240715")
    )
    embedding_dim: int = field(default_factory=lambda: _env_int("EMBEDDING_DIM", 512))

    # 分块与检索
    chunk_size: int = field(default_factory=lambda: _env_int("CHUNK_SIZE", 700))
    chunk_overlap: int = field(default_factory=lambda: _env_int("CHUNK_OVERLAP", 120))
    top_k: int = field(default_factory=lambda: _env_int("TOP_K", 5))

    verify_llm: bool = field(default_factory=lambda: _env_bool("VERIFY_LLM", False))
    max_upload_mb: int = field(default_factory=lambda: _env_int("MAX_UPLOAD_MB", 50))
    llm_timeout: int = field(default_factory=lambda: _env_int("LLM_TIMEOUT", 60))

    # 联网搜索
    web_search_enabled: bool = field(
        default_factory=lambda: _env_bool("WEB_SEARCH_ENABLED", True)
    )
    web_search_limit: int = field(default_factory=lambda: _env_int("WEB_SEARCH_LIMIT", 8))
    web_search_fetch_pages: bool = field(
        default_factory=lambda: _env_bool("WEB_SEARCH_FETCH_PAGES", True)
    )
    web_search_rewrite: bool = field(
        default_factory=lambda: _env_bool("WEB_SEARCH_REWRITE", True)
    )
    web_search_timeout: int = field(
        default_factory=lambda: _env_int("WEB_SEARCH_TIMEOUT", 12)
    )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def uploads_dir(self) -> Path:
        path = self.data_dir / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def chroma_dir(self) -> Path:
        path = self.data_dir / "chroma"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def provider_conf(
        self, provider: Optional[str] = None
    ) -> Tuple[str, str, str, str]:
        name = (provider or self.chat_provider or "deepseek").lower()
        if name == "doubao":
            return name, self.doubao_base_url, self.doubao_api_key, self.doubao_model
        if name == "deepseek":
            return (
                name,
                self.deepseek_base_url,
                self.deepseek_api_key,
                self.deepseek_model,
            )
        raise ValueError(f"未知的模型提供方: {name}")

    def providers_available(self) -> Dict[str, bool]:
        return {
            "deepseek": bool(self.deepseek_api_key),
            "doubao": bool(self.doubao_api_key),
        }

    def public_dict(self) -> Dict[str, object]:
        provider, _, _, model = self.provider_conf()
        return {
            "chat_provider": provider,
            "chat_model": self.chat_model_override or model,
            "providers": self.providers_available(),
            "embedding_provider": self.embedding_provider,
            "embedding_model": self.embedding_model,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "top_k": self.top_k,
            "verify_llm": self.verify_llm,
            "web_search_enabled": self.web_search_enabled,
            "web_search_limit": self.web_search_limit,
            "web_search_rewrite": self.web_search_rewrite,
        }


settings = Settings()
