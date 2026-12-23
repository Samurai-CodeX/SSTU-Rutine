import sys
from pathlib import Path
from app_metadata import APP_VERSION

# Display name; changing it won't affect saved data.
APP_NAME = "SSTU Prohor"

# Keep this unchanged so the data folder stays the same.
DATA_FOLDER_ID = "sstu_routine"

# Disabled for release builds so the app opens on the logged-out Overview page.
AUTO_LOGIN_DEMO = False


def get_data_dir() -> Path:
    """Create the per-user data folder if needed and return its path."""
    data_dir = Path.home() / f".{DATA_FOLDER_ID}"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


DATA_DIR = get_data_dir()
DATABASE_PATH = DATA_DIR / "routine.db"
REMEMBER_TOKEN_PATH = DATA_DIR / "session.token"

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ASSETS_DIR = BASE_DIR / "assets"
DARK_LOGO_PATH = ASSETS_DIR / "SSTU_Prohor_dark_mode.svg"
LIGHT_LOGO_PATH = ASSETS_DIR / "SSTU_Prohor_light_mode.svg"
# The initial app appearance uses the light theme.
LOGO_PATH = LIGHT_LOGO_PATH


def get_logo_path(theme: str | None = None) -> Path:
    """Return the logo path matching the requested theme ('dark' or 'light')."""
    if theme is None:
        from styles import theme_name
        theme = theme_name()
    if theme.lower() == "light":
        return LIGHT_LOGO_PATH
    return DARK_LOGO_PATH
