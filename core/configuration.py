"""Read and persist per-user OpenRoom configuration."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

import yaml

configuration_lock = RLock()


def user_config_folder():
    if os.name == "nt":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "OpenRoom"
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "openroom"


def config_path(category):
    folder = Path(os.environ["OPENROOM_CONFIG_DIR"]) if os.getenv("OPENROOM_CONFIG_DIR") else user_config_folder() / "config"
    return folder / f"{category}-config.yml"


def read_config(path):
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except yaml.YAMLError:
        raise ValueError(f"Invalid YAML in {path.name}") from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected a YAML mapping in {path.name}")
    return data


def write_config(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = None
    try:
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as output:
            staged = Path(output.name)
            yaml.safe_dump(data, output, allow_unicode=True)
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
