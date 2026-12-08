# Compatibility entry point for existing Inventor configurations.
from .ili9488 import ILI9488


def load_config(config):
    if config.has_section('ili9488'):
        raise config.error("Use [ili9488] and remove [powerspec_display]")
    return ILI9488(config)
