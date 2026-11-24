import asyncio
from typing import List
from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from authlib.integrations.starlette_client import OAuth

from .....domain.schemas.auth import (
    AccessTokenSchema,
    APIKeyCreateSchema,
    APIKeyInfoSchema,
    APIKeyResponseSchema,
    LoginRequestSchema,
    OAuthUserInfoSchema,
    RefreshRequestSchema,
    TokenSchema,
    UserCreateSchema,
    UserMeSchema,
    VerifyOTPRequest,
    GuestTokenSchema,
    AuthSessionSchema,
    PasswordResetRequestSchema,
    PasswordResetConfirmSchema,
)
from .....infrastructure.event_bus import EventBus
from .....domain.schemas.identity import Identity
from .....infrastructure.config import ConfigSchema 
from ...authentication.dependency import get_current_identity, get_optional_identity
from ...authentication.exceptions import (
    InvalidCredentialsError,
    OTPCooldownError,
    OTPInvalidError,
)
from ...authentication.services.api_key_service import APIKeyService
from ...authentication.authentication import Authentication

from ...authentication.dependency import get_api_key_service
from ...dependencies import get_config, get_event_bus, get_oauth, get_auth, get_container

router = APIRouter(prefix="/v1/auth", tags=["Authentication"])
logger = structlog.get_logger(__name__)


def _is_personal_single_owner_profile(config: ConfigSchema) -> bool:
    """Match the complete PS-F01 opt-in loopback signature, not just auth.enable.

    This path cannot modify the protected personal_server.py profile builder.
    """
    gw = config.gateway
    auth = config.auth
    agent = config.agent
    return (
        gw.host == "127.0.0.1"
        and gw.debug is False
        and list(gw.allowed_origins) == [
            f"http://localhost:{gw.port}", f"http://127.0.0.1:{gw.port}",
        ]
        and auth.enable is True
        and auth.allow_guest is False
        and agent.selection_policy.mode == "LEGACY"
        and not agent.durable_turn_writer_enabled
        and not agent.post_audit_lifecycle_enabled
    )


def _require_personal_self_service_disabled(config: ConfigSchema) -> None:
    if _is_personal_single_owner_profile(config):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-service account operations are disabled for personal mode.",
        )


@router.post("/register/initiate")
async def register_or_resend_otp(
    user_data: UserCreateSchema,
    auth_facade: Authentication = Depends(get_auth),
    config: ConfigSchema = Depends(get_config),
):
    """
    Endpoint xử lý Đăng ký ban đầu VÀ Gửi lại mã OTP (Resend).
    """
    _require_personal_self_service_disabled(config)
    try:
        result = await auth_facade.initiate_registration(user_data)
        return result
    except OTPCooldownError as cooldown_err:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "error": "otp_cooldown_active",
                "message": str(cooldown_err),
                "cooldown_remaining": cooldown_err.remaining_seconds,
            },
        )
    except InvalidCredentialsError as cred_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(cred_err))


@router.post("/register/verify", response_model=TokenSchema)
async def verify_otp_and_complete(
    payload: VerifyOTPRequest,
    response: Response,
    guest_identity: Identity | None = Depends(get_optional_identity),
    auth_facade: Authentication = Depends(get_auth),
    config: ConfigSchema = Depends(get_config),
):
    """
    Endpoint nhận OTP từ Client để xác thực hoàn tất đăng ký.
    """
    _require_personal_self_service_disabled(config)
    try:
        if guest_identity and guest_identity.auth_type == "guest":
            tokens = await auth_facade.confirm_registration(
                payload.email, payload.otp, guest_identity
            )
        else:
            tokens = await auth_facade.confirm_registration(payload.email, payload.otp)
        response.delete_cookie("guest_access_token")
        return tokens
    except OTPInvalidError as otp_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_or_expired_otp", "message": str(otp_err)},
        )


@router.post("/password-reset/initiate")
async def initiate_password_reset(
    payload: PasswordResetRequestSchema,
    auth_facade: Authentication = Depends(get_auth),
    config: ConfigSchema = Depends(get_config),
):
    _require_personal_self_service_disabled(config)
    try:
        return await auth_facade.initiate_password_reset(payload.email)
    except OTPCooldownError as cooldown_err:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "error": "otp_cooldown_active",
                "message": str(cooldown_err),
                "cooldown_remaining": cooldown_err.remaining_seconds,
            },
        )


@router.post("/password-reset/confirm")
async def confirm_password_reset(
    payload: PasswordResetConfirmSchema,
    auth_facade: Authentication = Depends(get_auth),
    config: ConfigSchema = Depends(get_config),
):
    _require_personal_self_service_disabled(config)
    try:
        return await auth_facade.confirm_password_reset(
            payload.email,
            payload.otp,
            payload.new_password,
        )
    except OTPInvalidError as otp_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_or_expired_otp", "message": str(otp_err)},
        )


@router.post("/login", response_model=TokenSchema)
async def login_for_access_token(
    login_data: LoginRequestSchema,
    response: Response,
    guest_identity: Identity | None = Depends(get_optional_identity),
    auth_facade: Authentication = Depends(get_auth),
    event_bus: EventBus = Depends(get_event_bus),
):
    """Endpoint để đăng nhập và nhận token."""
    try:
        if guest_identity and guest_identity.auth_type == "guest":
            tokens = await auth_facade.login(login_data, guest_identity)
        else:
            tokens = await auth_facade.login(login_data)
        response.delete_cookie("guest_access_token")
        return tokens
    except InvalidCredentialsError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=e.detail,
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post("/refresh", response_model=AccessTokenSchema)
async def refresh_token(
    refresh_data: RefreshRequestSchema,
    auth_facade: Authentication = Depends(get_auth),
    event_bus: EventBus = Depends(get_event_bus),
):
    """
    Làm mới access token bằng refresh token.
    """
    try:
        new_token = await auth_facade.refresh_access_token(refresh_data.refresh_token)
        return new_token
    except InvalidCredentialsError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=e.detail)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    refresh_data: RefreshRequestSchema,
    auth_facade: Authentication = Depends(get_auth),
    event_bus: EventBus = Depends(get_event_bus),
):
    """
    Đăng xuất và thu hồi refresh token.
    Client nên xóa access token và refresh token ở phía của mình sau khi gọi endpoint này.
    """
    try:
        await auth_facade.logout(refresh_data.refresh_token)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except Exception as e:
        logger.error("Error during logout", error=str(e), exc_info=True)
        return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/oauth/login/{provider}")
async def oauth_login_redirect(
    provider: str,
    request: Request,
    oauth: OAuth = Depends(get_oauth),
    config: ConfigSchema = Depends(get_config),
):
    """
    Bắt đầu luồng đăng nhập OAuth bằng cách redirect người dùng đến trang của provider.
    """
    _require_personal_self_service_disabled(config)
    if not oauth or provider not in oauth._clients:
        raise HTTPException(status_code=404, detail=f"OAuth provider '{provider}' not configured.")

    redirect_uri = request.url_for("oauth_callback", provider=provider)
    return await oauth.create_client(provider).authorize_redirect(request, redirect_uri)


@router.get("/oauth/callback/{provider}", name="oauth_callback")
async def oauth_callback(
    provider: str,
    request: Request,
    auth_facade: Authentication = Depends(get_auth),
    oauth: OAuth = Depends(get_oauth),
    config: ConfigSchema = Depends(get_config),
    guest_identity: Identity | None = Depends(get_optional_identity),
):
    """
    Xử lý callback từ OAuth provider sau khi người dùng xác thực.
    """
    _require_personal_self_service_disabled(config)
    oauth_client = oauth.create_client(provider) if oauth else None
    if not oauth_client:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OAuth client for provider '{provider}' is not configured.",
        )

    try:
        token = await oauth_client.authorize_access_token(request)
        user_info_resp = await oauth_client.userinfo(token=token)

        if provider == "github":
            emails = await oauth_client.get("user/emails", token=token)
            primary_email = next((email["email"] for email in emails.json() if email["primary"]), None)
            if not primary_email:
                raise HTTPException(status_code=400, detail="Could not find primary email from GitHub.")
            email = primary_email
            provider_user_id = str(user_info_resp.get("id"))
        else:
            email = user_info_resp.get("email")
            provider_user_id = user_info_resp.get("sub")

        user_schema = OAuthUserInfoSchema(
            email=email,
            provider=user_info_resp.get("provider"),
            provider_user_id=provider_user_id,
            name=user_info_resp.get("name"),
            profile_url=user_info_resp.get("picture_url"),
        )

        if guest_identity and guest_identity.auth_type == "guest":
            tokens = await auth_facade.handle_oauth_callback(
                provider, user_schema, guest_identity
            )
        else:
            tokens = await auth_facade.handle_oauth_callback(provider, user_schema)

        redirect_url = config.frontend.oauth_callback_url
        if not redirect_url:
            logger.warning("FRONTEND_OAUTH_CALLBACK_URL is not set. Returning tokens as JSON.")
            response = JSONResponse(content=tokens.model_dump())
            response.delete_cookie("guest_access_token")
            return response

        response = RedirectResponse(f"{redirect_url}?{urlencode(tokens.model_dump())}")
        response.delete_cookie("guest_access_token")
        return response
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error during OAuth callback", provider=provider, error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred during OAuth callback.")


@router.post("/oauth/{provider}", response_model=TokenSchema)
async def oauth_login(
    provider: str,
    user_info: OAuthUserInfoSchema,
    response: Response,
    guest_identity: Identity | None = Depends(get_optional_identity),
    auth_facade: Authentication = Depends(get_auth),
):
    """
    Endpoint để xử lý callback sau khi người dùng xác thực thành công với OAuth provider.
    Client (frontend) sẽ chịu trách nhiệm thực hiện luồng OAuth 2.0 với provider,
    lấy thông tin người dùng và gửi đến endpoint này.
    """
    del provider, user_info, response, guest_identity, auth_facade
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail=(
            "Direct OAuth profile submission is disabled. "
            "Use the verified OAuth redirect/callback flow."
        ),
    )


@router.post("/guest", response_model=GuestTokenSchema)
async def create_guest_identity(
    request: Request,
    response: Response,
    config: ConfigSchema = Depends(get_config),
    container=Depends(get_container),
):
    if config.auth.enable and not config.auth.allow_guest:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guest access is disabled.",
        )
    issued = await container.require("guest_session_service").create_guest()
    response.set_cookie(
        "guest_access_token",
        issued.token.access_token,
        max_age=issued.token.expires_in,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
    )
    return issued.token


@router.get("/session", response_model=AuthSessionSchema)
async def get_auth_session(
    identity: Identity = Depends(get_current_identity),
):
    """Return the authenticated principal for client session restoration."""
    if not identity.user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated principal has no user id.",
        )
    return AuthSessionSchema(
        user_id=identity.user_id,
        principal_type="guest" if identity.auth_type == "guest" else "user",
        organization_id=identity.organization_id,
        roles=identity.roles,
    )


@router.post("/api-keys", response_model=APIKeyResponseSchema, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    key_data: APIKeyCreateSchema,
    identity: Identity = Depends(get_current_identity),
    api_key_service: APIKeyService = Depends(get_api_key_service),
    event_bus: EventBus = Depends(get_event_bus),
):
    """
    Tạo một API key mới cho người dùng đã được xác thực (qua JWT).
    """
    if identity.auth_type != "jwt":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API keys can only be created by authenticated users.",
        )

    try:
        response = await api_key_service.create_api_key(key_data, identity)
        return response
    except Exception as e:
        logger.error("Failed to create API key", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred while creating the API key.")


@router.get("/api-keys", response_model=List[APIKeyInfoSchema])
async def list_api_keys(
    identity: Identity = Depends(get_current_identity),
    api_key_service: APIKeyService = Depends(get_api_key_service),
    event_bus: EventBus = Depends(get_event_bus),
):
    """
    Liệt kê tất cả các API key của người dùng đã xác thực.
    """
    if identity.auth_type != "jwt":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This action requires user authentication.")

    keys = await api_key_service.list_api_keys(identity)
    return keys


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(
    key_id: str,
    identity: Identity = Depends(get_current_identity),
    api_key_service: APIKeyService = Depends(get_api_key_service),
    event_bus: EventBus = Depends(get_event_bus),
):
    """
    Thu hồi (vô hiệu hóa) một API key.
    """
    if identity.auth_type != "jwt":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This action requires user authentication.")

    success = await api_key_service.revoke_api_key(key_id, identity)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found or you do not have permission to revoke it.",
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserMeSchema)
async def get_current_user(
    identity: Identity = Depends(get_current_identity),
    auth_facade: Authentication = Depends(get_auth),
    event_bus: EventBus = Depends(get_event_bus),
):
    """
    Lấy thông tin của người dùng đã được xác thực (qua JWT).
    """
    if identity.auth_type != "jwt":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action requires user authentication via JWT.",
        )

    try:
        user_info = await auth_facade.get_current_user_info(identity)
        return user_info
    except InvalidCredentialsError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.detail)
