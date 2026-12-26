from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_bytes: int = 150 * 1024 * 1024
    max_job_bytes: int = 150 * 1024 * 1024
    max_zip_bytes: int = 150 * 1024 * 1024
    max_urls_per_request: int = 5
    max_items_per_post: int = 20
    max_duration_seconds: int = 180
    download_timeout_seconds: int = 90
    job_timeout_seconds: int = 360
    stage_timeout_seconds: int = 240
    transcode_timeout_seconds: int = 150
    transcode_max_dimension: int = 1920
    worker_memory_limit_mb: int = 320
    job_ttl_seconds: int = 600
    rate_limit: str = "8/minute"
    download_root: str = ""
    max_concurrent_jobs: int = 1
    max_jobs_per_client: int = 1
    max_jobs_per_ip: int = 12
    max_queued_jobs: int = 12
    queued_ttl_seconds: int = 1800
    max_temp_bytes: int = 600 * 1024 * 1024
    trust_proxy: bool = False
    metrics_token: str = ""
    blob_threshold_bytes: int = 8 * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
