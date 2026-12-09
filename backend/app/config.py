from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / ".env"), str(BASE_DIR.parent / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ListingFlow AI"
    app_env: str = "development"
    demo_mode: bool = True
    secret_key: str = "dev-listingflow-secret-key-change-in-prod-9f8e7d6c5b4a3210"
    access_token_expire_minutes: int = 480
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    database_url: str = f"sqlite:///{(BASE_DIR / 'listingflow.db').as_posix()}"
    storage_dir: str = str(BASE_DIR / "storage")

    max_upload_mb: int = 20
    min_image_dimension: int = 200
    max_image_dimension: int = 12000
    default_image_padding_ratio: float = 0.06
    output_canvas_size: int = 2048

    segmentation_provider: str = "auto"  # auto | rembg | opencv_grabcut
    rembg_model: str = "u2netp"

    ai_provider: str = "demo"  # demo | gemini | openai | claude
    gemini_api_key: str = ""
    gemini_fast_model: str = "gemini-2.5-flash"
    gemini_pro_model: str = "gemini-2.5-pro"
    openai_api_key: str = ""
    openai_fast_model: str = "gpt-4o-mini"
    openai_pro_model: str = "gpt-4o"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-sonnet-latest"

    research_provider: str = "demo"  # demo | custom_catalog_api
    research_api_url: str = ""
    research_api_key: str = ""
    research_cache_ttl_hours: int = 168

    shopify_mode: str = "demo"  # demo | live
    shopify_shop_domain: str = "demo-collectibles-vault.myshopify.com"
    shopify_access_TOKEN: str = ""
    shopify_access_token: str = ""
    shopify_api_version: str = "2024-10"
    shopify_location_id: str = "gid://shopify/Location/9011223344"
    shopify_default_status: str = "DRAFT"

    manual_listing_minutes_baseline: float = 18.0
    job_concurrency_limit: int = 2
    rate_limit_requests_per_minute: int = 240

    @property
    def origins_list(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir)
        if not p.is_absolute():
            p = BASE_DIR / p
        for sub in ("originals", "processed", "masks", "thumbnails", "samples"):
            (p / sub).mkdir(parents=True, exist_ok=True)
        return p

    @property
    def effective_shopify_token(self) -> str:
        return self.shopify_access_token or self.shopify_access_TOKEN or ""


settings = Settings()
