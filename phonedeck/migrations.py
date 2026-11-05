"""Config migrations. Each step upgrades one version; config.load_config backs the file up first."""

CURRENT_VERSION = 2


def _v1_to_v2(cfg):
    """V2 adds layout_rev, a counter that stops two phones silently overwriting each other's edits."""
    cfg.setdefault("layout_rev", 1)
    cfg["version"] = 2
    return ["added layout_rev (protects against two phones editing the deck at once)"]


MIGRATIONS = {1: _v1_to_v2}


def migrate(cfg):
    """Upgrade a config dict to CURRENT_VERSION. Returns (config, list of what changed)."""
    notes = []
    version = cfg.get("version", 1)
    while version < CURRENT_VERSION:
        notes += MIGRATIONS[version](cfg)
        version = cfg["version"]
    return cfg, notes
