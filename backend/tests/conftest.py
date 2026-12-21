import os
import tempfile

# Use an isolated temporary SQLite file for fast self-contained unit tests
# (Production runtime uses MySQL 8.0 via DATABASE_URL in .env)
_tmp_dir = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_dir.name}/tests.db"
os.environ["STORAGE_DIR"] = f"{_tmp_dir.name}/storage"
os.environ["CONFIG_KEY_FILE"] = f"{_tmp_dir.name}/private/config.json"
os.environ["CONFIG_ALLOW_LOCAL_HTTP"] = "false"
os.environ["AUTO_CREATE_TABLES"] = "true"
os.environ["AUTO_SEED_DEMO"] = "true"
