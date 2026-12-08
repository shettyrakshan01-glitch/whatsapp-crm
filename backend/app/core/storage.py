from pathlib import Path
from typing import Tuple

from app.core.config import get_settings

settings = get_settings()


class StorageService:
    """Abstraction over local filesystem storage (S3-compatible ready)."""

    def __init__(self) -> None:
        self.base_dir: Path = settings.storage_path

    def save_bytes(self, relative_path: str, content: bytes) -> str:
        safe_rel = relative_path.lstrip("/\\").replace("..", "")
        target = self.base_dir / safe_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return safe_rel.replace("\\", "/")

    def read_bytes(self, relative_path: str) -> Tuple[bytes, str]:
        safe_rel = relative_path.lstrip("/\\").replace("..", "")
        target = self.base_dir / safe_rel
        if not target.exists():
            raise FileNotFoundError(f"Stored file not found: {safe_rel}")
        return target.read_bytes(), target.name

    def resolve_path(self, relative_path: str) -> Path:
        safe_rel = relative_path.lstrip("/\\").replace("..", "")
        target = self.base_dir / safe_rel
        if not target.exists():
            raise FileNotFoundError(f"Stored file not found: {safe_rel}")
        return target


storage_service = StorageService()
