
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    secret_key: str = "change-me-too"

    database_url: str = "sqlite:///./opportunities.db"
    database_backend: str = ""

    firebase_project_id: str = ""
    firebase_service_account_json: str = ""
    firebase_web_api_key: str = ""
    firebase_auth_domain: str = ""
    firebase_app_id: str = ""

    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""

    oi_v16_foundation_enabled: bool = False

    google_application_credentials: str = ""

    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    openai_classifier_model: str = "gpt-6-luna"
    enable_ai_classification: bool = False

    scan_interval_minutes: int = 30
    enable_scheduler: bool = True

    user_email: str = ""
    brave_search_api_key: str = ""
    brave_scan_interval_hours: int = 24

    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    adzuna_countries: str = (
        "gb,us,ca,au,de,fr,nl,ie,sg,in,za,ke,ng,ae"
    )

    greenhouse_board_tokens: str = ""
    ashby_board_names: str = ""
    lever_sites: str = ""
    smartrecruiters_companies: str = ""
    recruitee_companies: str = ""
    workable_accounts: str = ""
    personio_accounts: str = ""
    workday_boards: str = ""
    bamboohr_companies: str = ""
    breezy_boards: str = ""
    teamtailor_feeds: str = ""
    rippling_boards: str = ""

    usajobs_api_key: str = ""
    usajobs_user_agent: str = ""

    company_seed_urls: str = ""

    arbeitnow_enabled: bool = True
    jobicy_enabled: bool = True
    himalayas_enabled: bool = True
    weworkremotely_enabled: bool = True

    app_password: str = ""
    enable_basic_auth: bool = False

    max_jobs_per_source: int = 250

    # ---------------------------------------------------------
    # Billing: provider configuration
    # ---------------------------------------------------------

    billing_provider_manifest_path: str = (
        "billing_provider_catalog_sandbox.json"
    )

    billing_checkout_success_url: str = (
        "http://localhost:8000/billing/success"
    )

    billing_checkout_cancel_url: str = (
        "http://localhost:8000/pricing"
    )

    # ---------------------------------------------------------
    # Paddle
    # ---------------------------------------------------------

    paddle_environment: str = "sandbox"

    paddle_api_key: str = ""

    paddle_client_side_token: str = ""

    paddle_notification_secret: str = ""

    paddle_checkout_url: str = ""

    # ---------------------------------------------------------
    # Paystack
    # ---------------------------------------------------------

    paystack_secret_key: str = ""

    paystack_webhook_secret: str = ""

    # ---------------------------------------------------------
    # Pydantic configuration
    # ---------------------------------------------------------

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    @staticmethod
    def csv(v):
        return [
            x.strip()
            for x in (v or "").split(",")
            if x.strip()
        ]


settings = Settings()
