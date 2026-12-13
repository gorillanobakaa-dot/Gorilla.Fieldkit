"""Where the SECOND.BRAIN data is on this computer. Never a fixed home path (the Linux launcher had one).

Order: the environment variable, then fieldkit.local.json {"brain": {"root": ..., "uk_db": ...}}, then
~/Documents/SECOND.BRAIN. Nothing is created here: a missing folder is reported, never made."""
import os
from pathlib import Path

UK_DB_NAME = "UK.Geospatial.and.Demographic.db"


def _local():
    try:
        from fieldkit.core import settings
        return (settings.local_settings() or {}).get("brain") or {}
    except Exception:
        return {}


def root(local=None, env=None):
    env = os.environ if env is None else env
    local = _local() if local is None else local
    for v in (env.get("FIELDKIT_BRAIN_DIR"), local.get("root")):
        if v:
            return Path(os.path.expandvars(str(v))).expanduser()
    return Path.home() / "Documents" / "SECOND.BRAIN"


def uk_db(local=None, env=None):
    env = os.environ if env is None else env
    local = _local() if local is None else local
    for v in (env.get("FIELDKIT_UK_DB"), local.get("uk_db")):
        if v:
            return Path(os.path.expandvars(str(v))).expanduser()
    return root(local, env) / "UK.Geospatial.and.Demographic.DB" / UK_DB_NAME


def store(local=None, env=None):
    """The folder with brain.db and Brain/ (the XML concepts)."""
    return root(local, env) / "Chroma.DB.and.Brain.xml"


def estate(local=None, env=None):
    return root(local, env) / "Estate.Memory"
