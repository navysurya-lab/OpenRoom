"""Launch a packaged OpenRoom Core with per-user storage."""
import os
import sys
from pathlib import Path

import uvicorn


def main():
    if os.name == "nt":
        data = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OpenRoom"
    else:
        data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "openroom"
    os.environ.setdefault("OPENROOM_DB", str(data / "openroom.sqlite3"))
    from core.main import app

    uvicorn.run(
        app, host="127.0.0.1", port=int(os.getenv("OPENROOM_PORT", "8765")),
        loop="asyncio", http="h11", ws="none", lifespan="off",
        log_config=None if getattr(sys, "frozen", False) else uvicorn.config.LOGGING_CONFIG,
    )


if __name__ == "__main__":
    main()
