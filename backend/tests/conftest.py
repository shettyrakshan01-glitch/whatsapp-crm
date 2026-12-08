import os
import sys
from pathlib import Path

# Configure isolated test DB and storage before importing app
TEST_DIR = Path(__file__).resolve().parent
TEST_DB_PATH = TEST_DIR / "test_pulsedesk.db"
TEST_STORAGE_PATH = TEST_DIR / "test_storage"

if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["LOCAL_STORAGE_DIR"] = TEST_STORAGE_PATH.as_posix()
os.environ["ENV"] = "development"

BACKEND_ROOT = TEST_DIR.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
