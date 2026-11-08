from pathlib import Path

# Display name; changing it won't affect saved data.
APP_NAME = "SSTU ROUTINE"

# Keep this unchanged so the data folder stays the same.
DATA_FOLDER_ID = "sstu_routine"


def get_data_dir() -> Path:
    """Create the per-user data folder if needed and return its path."""
    data_dir = Path.home() / f".{DATA_FOLDER_ID}"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


DATA_DIR = get_data_dir()
DATABASE_PATH = DATA_DIR / "routine.db"