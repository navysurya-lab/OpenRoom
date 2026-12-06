"""Launch a packaged OpenRoom Core with per-user storage."""
import os
import sys
from pathlib import Path

import uvicorn


def main(on_server=None):
    if os.name == "nt":
        data = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OpenRoom"
    else:
        data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "openroom"
    os.environ.setdefault("OPENROOM_DB", str(data / "openroom.sqlite3"))
    from core.main import app
    from core.updates import start_update_check

    start_update_check(app.version, data)

    settings = uvicorn.Config(
        app, host="127.0.0.1", port=int(os.getenv("OPENROOM_PORT", "8765")),
        loop="asyncio", http="h11", ws="none", lifespan="off", access_log=False,
        log_config=None if getattr(sys, "frozen", False) else uvicorn.config.LOGGING_CONFIG,
    )
    server = uvicorn.Server(settings)
    if on_server is not None:
        on_server(server)
    server.run()


if __name__ == "__main__":
    main()
