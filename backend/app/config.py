from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "TestHub Delivery & Metrics Platform"
    database_url: str = (
        "mysql+pymysql://root:root@127.0.0.1:3306/test_platform?charset=utf8mb4"
    )
    storage_dir: str = "./storage"
    auto_create_tables: bool = True
    auto_seed_demo: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    config_key_file: Path = Path("./private/config.json")
    config_allow_local_http: bool = False
    config_gitlab_issuer: str = ""
    config_gitlab_audience: str = "test-platform"

    eval_inline_worker: bool = True
    autowonder_base_url: str = ""
    autowonder_mcp_url: str = ""
    feishu_project_base_url: str = ""
    feishu_project_space_key: str = ""

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
