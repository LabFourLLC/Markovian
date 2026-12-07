from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    secret_key: str = "development-only-change-me"
    auth_mode: Literal["development", "authenticated"] = "authenticated"
    local_auth_enabled: bool = True
    session_cookie_name: str = "cc_session"
    session_cookie_secure: bool = False
    session_ttl_hours: int = 24 * 14
    frontend_base_url: str = "http://localhost:13000"
    public_api_url: str | None = None
    github_webhooks_enabled: bool = False
    github_webhook_url: str | None = None

    oidc_enabled: bool = False
    oidc_display_name: str = "Single sign-on"
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    oidc_server_metadata_url: str | None = None
    oidc_redirect_uri: str = "http://localhost:18000/api/v1/auth/oidc/callback"
    oidc_scopes: str = "openid email profile"
    oidc_allowed_domains: list[str] = Field(default_factory=list)
    oidc_auto_provision: bool = False

    bootstrap_owner_email: str | None = None
    bootstrap_owner_password: str | None = None
    bootstrap_owner_name: str = "Workspace Owner"
    database_url: str = (
        "postgresql+asyncpg://control_center:control_center@localhost:5432/control_center"
    )

    s3_endpoint_url: str = "http://localhost:9000"
    s3_region: str = "us-east-1"
    s3_bucket: str = "control-center-artifacts"
    s3_access_key: str = "rustfsadmin"
    s3_secret_key: str = "rustfsadmin"
    s3_use_ssl: bool = False

    agent_runtime: str = "pyagent"
    pyagent_base_url: str = "http://localhost:8001"
    pyagent_provider: str = "openai"
    pyagent_model: str = "gpt-4.1-mini"
    pyagent_api_mode: str = "responses"
    pyagent_max_iterations: int = -1
    pyagent_provider_base_url: str | None = None
    pyagent_api_key: str = ""
    openai_api_key: str = ""
    tool_gateway_url: str = "http://tool-gateway:8002/mcp"
    tool_gateway_allowed_hosts: list[str] = [
        "tool-gateway:8002",
        "localhost:8002",
        "127.0.0.1:8002",
    ]
    executor_url: str | None = None
    executor_shared_secret: str = "development-executor-secret"
    executor_network: str = "control-center_control-center"
    agent_runner_image: str = "control-center-pyagent:latest"
    agent_run_memory: str = "2g"
    agent_run_cpus: float = 1.0
    agent_run_pids_limit: int = 512
    isolated_agent_slugs: list[str] = [
        "software-engineer",
        "code-reviewer",
        "experimenter",
    ]
    agent_definitions_dir: Path = Path("packages/agent-definitions")
    agent_workspace_root: Path = Path("/work")
    agent_run_timeout_seconds: int = 900
    agent_run_max_total_tokens: int = 0
    agent_run_max_cost_usd: float = 0.0
    agent_input_cost_per_million_tokens: float = 0.0
    agent_output_cost_per_million_tokens: float = 0.0

    # Isolated agent containers use an internal egress network and an
    # allowlisting HTTP CONNECT proxy for model/provider access.
    agent_egress_network: str = ""
    agent_tool_network: str = ""
    agent_http_proxy: str = "http://egress-proxy:3128"
    agent_egress_allowed_domains: str = (
        "api.openai.com,router.huggingface.co,huggingface.co,github.com,"
        "api.github.com,objects.githubusercontent.com,codeload.github.com,"
        "pypi.org,files.pythonhosted.org"
    )
    agent_egress_allow_private_hosts: str = ""

    rate_limit_enabled: bool = True
    rate_limit_api_per_minute: int = 1200
    rate_limit_auth_per_minute: int = 30
    rate_limit_webhook_per_minute: int = 120
    rate_limit_trust_proxy: bool = False

    retention_enabled: bool = True
    retention_webhook_days: int = 30
    retention_run_event_days: int = 90
    retention_feedback_days: int = 90

    default_workspace_name: str = "My Team"
    default_workspace_slug: str = "my-team"
    default_user_email: str = "owner@localhost"
    default_user_name: str = "Team Owner"

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:13000"]
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
