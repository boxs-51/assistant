from decimal import Decimal
from pydantic import BaseModel, Field, AnyHttpUrl, model_validator, ConfigDict, SecretStr, field_serializer
from typing import Dict, Optional, Any, Literal
from types import MappingProxyType
from ...domain.schemas.tool_risk import ToolRiskSettings
from ...version import __version__
# =================================================================
# CONFIGURATION SCHEMAS
# Đây là các Pydantic Model định nghĩa cấu trúc của cấu hình.
# Chúng chỉ dùng để xác thực, không tự động tải từ bất kỳ nguồn nào.
# =================================================================

class GatewaySettings(BaseModel):
    name: str = "AI Gateway"
    version: str = __version__
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    response_idle_timeout_seconds: Optional[float] = Field(
        default=None,
        gt=0,
    )
    response_hard_timeout_seconds: Optional[float] = Field(
        default=None,
        gt=0,
    )

    allowed_origins: list[str] = ["*"]

    @model_validator(mode="after")
    def enforce_canonical_version(self) -> "GatewaySettings":
        if self.version != __version__:
            raise ValueError(
                f"gateway.version is code-owned and must be {__version__}."
            )
        return self
class OAuthClientConfig(BaseModel):
    client_id: str
    client_secret: str

class OAuthSettings(BaseModel):
    google: Optional[OAuthClientConfig] = None
    github: Optional[OAuthClientConfig] = None

class AuthenticationSettings(BaseModel):
    enable: bool = True
    allow_guest: bool = False

    admin_ips: Dict[str, str] = {}
    public_paths: list[str] = [
        "/docs",
        "/openapi.json",
        "/health*",
        "/ready",
        "/metrics",
        "/stats",
        "/v1/auth/register/initiate",
        "/v1/auth/register/verify",
        "/v1/auth/password-reset/initiate",
        "/v1/auth/password-reset/confirm",
        "/v1/auth/login",
        "/v1/auth/refresh",
        "/v1/auth/logout",
        "/v1/auth/oauth/login/*",
        "/v1/auth/oauth/callback/*",
        "/v1/auth/guest",
    ]
    session_secret_key: SecretStr = SecretStr("")

    jwt_secret_key: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    jwt_expiration: int = 3600

    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 30
    guest_token_ttl_seconds: int = 86400

    def validate_runtime_secrets(self) -> None:
        """Fail closed before authentication services are exposed."""
        jwt_secret = self.jwt_secret_key.get_secret_value()
        session_secret = self.session_secret_key.get_secret_value()
        insecure = {"", "change-me", "change-this-in-production"}

        def is_insecure(value: str) -> bool:
            return (
                value in insecure
                or value.startswith("replace-with-")
                or len(value.encode("utf-8")) < 32
            )

        if is_insecure(jwt_secret):
            raise ValueError("AUTH__JWT_SECRET_KEY must contain at least 32 bytes of non-default entropy.")
        if is_insecure(session_secret):
            raise ValueError("AUTH__SESSION_SECRET_KEY must contain at least 32 bytes of non-default entropy.")
        if jwt_secret == session_secret:
            raise ValueError("JWT and session secrets must be different.")

class FrontendSettings(BaseModel):
    oauth_callback_url: Optional[str] = None

class FillterSettings(BaseModel):
    enable_input_fillter: bool = True
    enable_output_fillter: bool = True

class RateLimitSettings(BaseModel):
    algorithm: str = "token_bucket"
    capacity: int = 100
    refill_rate: float = 5.0
    limit: int = 100
    window_size: int = 60
    cache_expire_seconds: int = 3600
    fail_mode: str = "open"  # 'open' hoặc 'closed'


class DriverConfig(BaseModel):
    enabled: bool = True
    required: bool = False

    options: Dict[str, Any] = Field(default_factory=dict)

class StorageSettings(BaseModel):
    drivers: Dict[str, DriverConfig] = Field(default_factory=dict)

class AssetStorageSettings(BaseModel):
    storage_driver: str = Field(default="object-local", min_length=1)
    max_upload_bytes: int = Field(default=268_435_456, gt=0)
    upload_chunk_bytes: int = Field(
        default=262_144,
        ge=16_384,
        le=8_388_608,
    )
    list_default_limit: int = Field(default=50, ge=1, le=500)
    list_max_limit: int = Field(default=100, ge=1, le=1000)

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def validate_list_limits(self) -> "AssetStorageSettings":
        if self.list_default_limit > self.list_max_limit:
            raise ValueError(
                "assets.list_default_limit cannot exceed assets.list_max_limit"
            )
        return self


class CircuitBreakerProviderSettings(BaseModel):
    """Cấu hình ngưỡng cho một Circuit Breaker cụ thể."""
    failure_threshold: int = 3
    reset_timeout: int = 10 # seconds
    success_threshold: int = 1

class CircuitBreakerSettings(BaseModel):
    default: CircuitBreakerProviderSettings = Field(default_factory=CircuitBreakerProviderSettings)
    providers: dict[str, CircuitBreakerProviderSettings] = Field(default_factory=dict)

class ProviderConfig(BaseModel):
    enabled: bool = False
    api_key: str = ""
    base_url: Optional[AnyHttpUrl] = None
    # Stable server-owned provider tenancy identity used by CAS-F5 bindings.
    # It is intentionally independent from API key material so credential
    # rotation for the same logical provider tenancy preserves binding scope.
    file_binding_namespace: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    options: Dict[str, Any] = Field(default_factory=dict)
    
class ProviderSettings(BaseModel):
    timeout: int = 60
    context_compaction_enabled: bool = False
    summary_model: Optional[str] = None
    provider_first_response_timeout_seconds: Optional[float] = Field(
        default=None,
        gt=0,
    )
    provider_stream_idle_timeout_seconds: Optional[float] = Field(
        default=None,
        gt=0,
    )
    retry: int = 2
    enable_fallback: bool = True
    priority: list[str] = Field(default=["openai", "anthropic", "gemini", "ollama", "mock"])
    routing_rules_path: str = "config/routing/routing_rules.yaml"
    
    # Danh sách cấu hình chi tiết cho từng provider
    configs: Dict[str, ProviderConfig] = Field(
        default_factory=lambda: {
            "openai": ProviderConfig(base_url="https://api.openai.com/v1"),
            "anthropic": ProviderConfig(base_url="https://api.anthropic.com"),
            "gemini": ProviderConfig(base_url="https://generativelanguage.googleapis.com"),
            "ollama": ProviderConfig(base_url="http://127.0.0.1:11434"),
            "mock": ProviderConfig(base_url="http://mock.invalid"),
        }
    )

class LoggingSettings(BaseModel):
    level: str = "INFO"
    file: str = "gateway.log"

class MetricsSettings(BaseModel):
    enable: bool = True
    port: int = 9090

class TracingSettings(BaseModel):
    enable: bool = False
    otlp_endpoint: str = "http://localhost:4318"

class SemanticCacheSettings(BaseModel):
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_device: str = "cpu"
    embedding_cache_folder: str = "./data/embedding_models"

class TokenBudgetSettings(BaseModel):
    max_input_tokens: int = 32000
    max_output_tokens: int = 4096


class AgentTaskExecutionGuardSettings(BaseModel):
    """Task-scoped execution, branch, and delegation guards."""

    deny_recursive_agent_cycle: bool = True
    max_total_executions: int = Field(default=64, gt=0)
    max_active_executions: int = Field(default=8, gt=0)
    max_active_branches: int = Field(default=16, gt=0)
    max_parallel_agents: int = Field(default=4, gt=0)
    max_delegation_depth: int = Field(default=8, gt=0)

    model_config = ConfigDict(frozen=True)


class LegacyTaskBudgetResourceFallbackSettings(BaseModel):
    """Finite TaskBudget resource fallback retained for compatibility."""

    max_total_tool_calls: int = Field(default=256, gt=0)
    max_total_inference_calls: int = Field(default=128, gt=0)
    max_total_tokens: int | None = Field(default=1_000_000, gt=0)
    max_total_cost_usd: Decimal | None = Field(default=None, gt=Decimal("0"))

    model_config = ConfigDict(frozen=True)


class AgentTaskBudgetSettings(BaseModel):
    """Application-owned durable TaskBudget policy and compatibility config."""

    policy_version: str = Field(default="r5-v1", min_length=1, max_length=64)
    execution_guards: AgentTaskExecutionGuardSettings = Field(
        default_factory=AgentTaskExecutionGuardSettings
    )
    legacy_resource_fallback: LegacyTaskBudgetResourceFallbackSettings = Field(
        default_factory=LegacyTaskBudgetResourceFallbackSettings
    )

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_flat_input(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value

        normalized = dict(value)
        guard_fields = (
            "deny_recursive_agent_cycle",
            "max_total_executions",
            "max_active_executions",
            "max_active_branches",
            "max_parallel_agents",
            "max_delegation_depth",
        )
        fallback_fields = (
            "max_total_tool_calls",
            "max_total_inference_calls",
            "max_total_tokens",
            "max_total_cost_usd",
        )

        execution_guards = dict(normalized.get("execution_guards") or {})
        legacy_resource_fallback = dict(
            normalized.get("legacy_resource_fallback") or {}
        )

        for field_name in guard_fields:
            if field_name in normalized:
                execution_guards[field_name] = normalized.pop(field_name)

        for field_name in fallback_fields:
            if field_name in normalized:
                legacy_resource_fallback[field_name] = normalized.pop(field_name)

        if execution_guards:
            normalized["execution_guards"] = execution_guards
        if legacy_resource_fallback:
            normalized["legacy_resource_fallback"] = legacy_resource_fallback
        return normalized


class AgentSelectionPolicySettings(BaseModel):
    """Operator-owned, opt-in product Agent Chat selection policy."""

    mode: Literal["LEGACY", "ENFORCED"] = "LEGACY"
    # UAR-01 opt-in for personal AGENT chat; independent of ENFORCED.
    server_default_enabled: bool = Field(default=False, strict=True)
    version: str = "mod01-s2-v1"
    canonical_agent_id: str = "agent-coordinator"
    canonical_manifest_sha256: str | None = None
    canonical_instruction_sha256: str | None = None
    aliases: dict[str, str] = Field(default_factory=dict)
    scope: Literal["PRODUCT_AGENT_CHAT"] = "PRODUCT_AGENT_CHAT"

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def validate_selection_policy(self) -> "AgentSelectionPolicySettings":
        import re

        if not self.version.strip() or self.version != self.version.strip():
            raise ValueError("Agent selection policy version is invalid")
        canonical = self.canonical_agent_id
        if not canonical or canonical != canonical.strip() or "*" in canonical:
            raise ValueError("Canonical Agent ID must be a single exact name")
        for key, target in self.aliases.items():
            if (
                not isinstance(key, str)
                or not key
                or key != key.strip()
                or "*" in key
                or key == canonical
                or not isinstance(target, str)
                or target != canonical
            ):
                raise ValueError("Agent alias must map directly to the canonical Agent")
        if self.mode == "ENFORCED":
            if self.server_default_enabled:
                raise ValueError("UAR server default opt-in is a LEGACY foundation only")
            # A new policy version must be explicitly reviewed and implemented.
            if self.version != "mod01-s2-v1":
                raise ValueError("Unsupported ENFORCED Agent selection policy version")
            if self.canonical_agent_id != "agent-coordinator" or self.aliases:
                raise ValueError("S2 v1 permits only agent-coordinator with no aliases")
            for digest in (
                self.canonical_manifest_sha256,
                self.canonical_instruction_sha256,
            ):
                if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                    raise ValueError("ENFORCED Agent requires two pinned SHA-256 digests")
        object.__setattr__(self, "aliases", MappingProxyType(dict(self.aliases)))
        return self

    @field_serializer("aliases")
    def serialize_aliases(self, aliases):
        return dict(aliases)

    def __deepcopy__(self, memo):
        # MappingProxyType cannot be pickled; reconstruct the immutable,
        # validated policy from its JSON-safe representation.
        return type(self).model_validate(self.model_dump())


class AgentSettings(BaseModel):
    selection_policy: AgentSelectionPolicySettings = Field(default_factory=AgentSelectionPolicySettings)
    # Operator-owned rollout gate. Even with a migrated DB, retain LEGACY as
    # the default and never opt in from client request metadata.
    durable_turn_writer_enabled: bool = False
    # Distinct post-audit rollout gate: no public behavior is changed simply
    # because the older 32a Durable Writer has been opted in.
    post_audit_lifecycle_enabled: bool = False
    task_budget: AgentTaskBudgetSettings = Field(
        default_factory=AgentTaskBudgetSettings
    )

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def validate_durable_writer_gate(self) -> "AgentSettings":
        if self.durable_turn_writer_enabled and self.selection_policy.mode != "ENFORCED":
            raise ValueError("Durable Agent writer requires ENFORCED server policy")
        if self.post_audit_lifecycle_enabled and not self.durable_turn_writer_enabled:
            raise ValueError("Post-audit chat lifecycle requires Durable Writer")
        return self


class UserBudgetDualAccountingSettings(BaseModel):
    enabled: bool = False
    policy_version: str = Field(
        default="ubq2-shadow-v1",
        min_length=1,
        max_length=64,
    )
    window_duration_seconds: int = Field(default=86400, gt=0)

    model_config = ConfigDict(frozen=True)


class UserBudgetToolQuotaSettings(BaseModel):
    enabled: bool = False
    max_conflict_retries: int = Field(default=8, ge=1, le=64)

    model_config = ConfigDict(frozen=True)


class UserBudgetInferenceQuotaSettings(BaseModel):
    enabled: bool = False
    max_conflict_retries: int = Field(default=8, ge=1, le=64)
    estimator_policy_version: str = Field(
        default="ubq4-estimator-v1",
        min_length=1,
        max_length=64,
    )
    usage_normalization_version: str = Field(
        default="ubq4-usage-v1",
        min_length=1,
        max_length=64,
    )
    default_output_token_reservation: int | None = Field(
        default=None,
        gt=0,
    )

    model_config = ConfigDict(frozen=True)


class UserBudgetSettings(BaseModel):
    dual_accounting: UserBudgetDualAccountingSettings = Field(
        default_factory=UserBudgetDualAccountingSettings
    )
    tool_quota: UserBudgetToolQuotaSettings = Field(
        default_factory=UserBudgetToolQuotaSettings
    )
    inference_quota: UserBudgetInferenceQuotaSettings = Field(
        default_factory=UserBudgetInferenceQuotaSettings
    )

    model_config = ConfigDict(frozen=True)

class ConfigSchema(BaseModel):
    """
    Schema xác thực cuối cùng cho toàn bộ cấu hình ứng dụng.
    Đây là "Single Source of Truth" sau khi cấu hình đã được tải và hợp nhất.
    """
    gateway: GatewaySettings = Field(default_factory=GatewaySettings)
    fillter: FillterSettings = Field(default_factory=FillterSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    circuit_breaker: CircuitBreakerSettings = Field(default_factory=CircuitBreakerSettings)
    provider: ProviderSettings = Field(default_factory=ProviderSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    metrics: MetricsSettings = Field(default_factory=MetricsSettings)
    tracing: TracingSettings = Field(default_factory=TracingSettings)
    semantic_cache: SemanticCacheSettings = Field(default_factory=SemanticCacheSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    tool_risk: ToolRiskSettings = Field(default_factory=ToolRiskSettings)
    user_budget: UserBudgetSettings = Field(default_factory=UserBudgetSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    assets: AssetStorageSettings = Field(default_factory=AssetStorageSettings)
    auth: AuthenticationSettings = Field(default_factory=AuthenticationSettings)
    oauth: OAuthSettings = Field(default_factory=OAuthSettings)
    frontend: FrontendSettings = Field(default_factory=FrontendSettings)

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    @model_validator(mode='after')
    def check_config_consistency(self) -> 'ConfigSchema':
        if self.provider.enable_fallback and not self.provider.priority:
            raise ValueError(
                "Provider 'priority' list cannot be empty when 'enable_fallback' is true."
            )
        return self
