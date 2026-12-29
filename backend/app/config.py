"""Runtime configuration. Every value can be overridden with an EARSHOT_* environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("EARSHOT_DATA_DIR", ROOT / "data")).resolve()
DB_PATH = Path(os.getenv("EARSHOT_DB", DATA_DIR / "earshot.db"))
MEDIA_DIR = DATA_DIR / "media"      # private originals, never modified
CACHE_DIR = DATA_DIR / "cache"      # derived artefacts, safe to delete
MODEL_DIR = Path(os.getenv("EARSHOT_MODEL_DIR", DATA_DIR / "models"))
ASR_MODEL_REPO = "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
ASR_MODEL_NAME = "parakeet-tdt-0.6b-v2-int8"
ASR_THREADS = int(os.getenv("EARSHOT_ASR_THREADS", "2"))
ACCESS_TOKEN = os.getenv("EARSHOT_ACCESS_TOKEN", "")
MAX_AUTO_RETRIES = int(os.getenv("EARSHOT_JOB_RETRIES", "2"))

for d in (MEDIA_DIR, CACHE_DIR, MODEL_DIR):
    d.mkdir(parents=True, exist_ok=True)
