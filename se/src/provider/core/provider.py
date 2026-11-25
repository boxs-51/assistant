
from .auth import AuthStrategy
from .api import ApiType
from .endpoint import EndpointBuilder
from ...domain.schemas import ProviderCapability, ModelCapability
from .api_mapper import ApiTypeMapper
from .capability import ModelCapabilityManager
from .model_mapper import ModelMapper
from abc import ABC, abstractmethod
import httpx
import structlog
from typing import Dict, Any, Set, Union, AsyncIterator
from contextlib import asynccontextmanager

logger = structlog.get_logger(__name__)

class BaseProvider(ABC):
    """
    Một container cho các thành phần cấu thành nên một provider.
    Sử dụng Composition over Inheritance.
    """
    def __init__(
        self,
        provider_name: str,
        auth_strategy: AuthStrategy,
        endpoint_builder: EndpointBuilder,
        api_mapper: ApiTypeMapper,
        model_mapper: ModelMapper,
        capability_manager: ModelCapabilityManager,
        provider_capabilities: Set[ProviderCapability] = set(),
        *, follow_redirects: bool | None = None
    ):
        super().__init__()
        self.name = provider_name
        self.auth = auth_strategy
        self.endpoints = endpoint_builder
        self.api_mapper = api_mapper
        self.mapper = model_mapper
        self.capability_manager = capability_manager
        self.provider_capabilities = provider_capabilities
        self._redirect_options = ({} if follow_redirects is None
                                  else {"follow_redirects": follow_redirects})

    def has_provider_capability(self, capability: ProviderCapability) -> bool:
        """Kiểm tra xem nhà cung cấp có hỗ trợ một năng lực nhất định hay không."""
        return capability in self.provider_capabilities

    async def has_capability(self, model_name: str, capability: ModelCapability, http_client: httpx.AsyncClient, timeout: float) -> bool:
        """Kiểm tra xem một model cụ thể có hỗ trợ một năng lực nhất định hay không."""
        # Ủy quyền hoàn toàn cho capability_manager
        model_caps = await self.capability_manager.get_capabilities_for_model(
            provider=self,
            model_name=model_name,
            http_client=http_client,
            timeout=timeout
        )
        return capability in model_caps


    def build_endpoint(
        self,
        api_type: Union[ApiType, str],
        **kwargs
    ) -> str:
        """
        Xây dựng URL endpoint hoàn chỉnh.
        - Nếu `api_type` là ApiType (Enum): Tự động lấy template từ mapper hệ thống.
        - Nếu `api_type` là str: Sử dụng chuỗi đó trực tiếp làm template, bỏ qua mapper.
        """
        # 1. Xác định template dựa trên kiểu dữ liệu của api_type
        if isinstance(api_type, str):
            template = api_type
            logger.debug(
                "Building endpoint using direct string template",
                provider=self.name,
            )
        else:
            template = self.api_mapper.get_template(api_type)
            logger.debug(
                "Building endpoint using mapped ApiType template",
                provider=self.name,
            )

        # 2. Thực hiện compile/build URL từ template và các tham số truyền vào
        try:
            final_endpoint = self.endpoints.build(
                template,
                **kwargs
            )
            return final_endpoint
        except Exception as e:
            logger.error(
                "Failed to parse or format endpoint template",
                provider=self.name,
                error_type=type(e).__name__,
            )
            raise

    async def send(
        self,
        client: httpx.AsyncClient,
        api_type: Union[ApiType, str],
        *,
        method: str = "POST",
        json: Dict[str, Any] | None = None,
        data: Dict[str, Any] | None = None,
        params: Dict[str, Any] | None = None,
        files: Any = None,
        headers: Dict[str, str] | None = None,
        timeout: float,
        **endpoint_kwargs,
    ) -> httpx.Response:
        """
        Gom logic gửi request HTTP vào một nơi, hỗ trợ nhiều phương thức và loại body.
        Đã được bổ sung logger chi tiết để phục vụ truy vết lỗi.
        """
        if headers is None:
            headers = {"Content-Type": "application/json"}
            
        # 1. Log quá trình build URL và xử lý Auth
        try:
            request_url = self.build_endpoint(api_type, **endpoint_kwargs)
            auth_url, auth_headers = self.auth.prepare_request(request_url, headers)
            
            # Log only bounded operational metadata; never headers, URLs,
            # endpoint parameters or request bodies (even at DEBUG).
            logger.info(
                "Preparing Outgoing HTTP Request",
                provider=self.name,
                method=method,
            )

        except Exception as e:
            logger.error(
                "Failed to build endpoint or prepare auth strategy",
                provider=self.name,
                error_type=type(e).__name__,
            )
            raise

        # 2. Thực hiện gửi request và đo đạc phản hồi
        try:
            response = await client.request(
                method=method,
                url=auth_url,
                json=json,
                data=data,
                files=files,
                params=params,
                headers=auth_headers,
                timeout=timeout,
                **self._redirect_options,
            )
            
            logger.info(
                "Received HTTP Response",
                provider=self.name,
                status_code=response.status_code,
                elapsed_seconds=response.elapsed.total_seconds(),
            )
            
            # Kích hoạt raise_for_status để bắt các lỗi 4xx, 5xx
            response.raise_for_status()
            return response

        except httpx.HTTPStatusError as exc:
            # Provider error bodies and exception messages are untrusted and
            # can contain echoed API keys or personal content.
            logger.error(
                "HTTP Status Error from Provider",
                provider=self.name,
                status_code=exc.response.status_code,
            )
            raise

        except httpx.RequestError as exc:
            logger.error(
                "HTTP Request Network/Connection Error",
                provider=self.name,
                error_type=type(exc).__name__,
            )
            raise

    @asynccontextmanager
    async def send_stream(
        self,
        client: httpx.AsyncClient,
        api_type: Union[ApiType, str],
        *,
        method: str = "POST",
        json: Dict[str, Any] | None = None,
        data: Dict[str, Any] | None = None,
        params: Dict[str, Any] | None = None,
        files: Any = None,
        headers: Dict[str, str] | None = None,
        timeout: float,
        **endpoint_kwargs,
    ) -> AsyncIterator[httpx.Response]:
        """
        Gửi HTTP Streaming request (Real-time).
        Sử dụng client.stream(...) để nhận dữ liệu qua TCP stream ngay lập tức.
        """
        if headers is None:
            headers = {"Content-Type": "application/json"}
            
        request_url = self.build_endpoint(api_type, **endpoint_kwargs)
        auth_url, auth_headers = self.auth.prepare_request(request_url, headers)
        
        logger.info(
            "Starting Outgoing HTTP Stream Request",
            provider=self.name,
            method=method,
        )

        try:
            # ⚡ BẮT BUỘC DÙNG client.stream DẠNG ASYNC CONTEXT MANAGER
            async with client.stream(
                method=method,
                url=auth_url,
                json=json,
                data=data,
                files=files,
                params=params,
                headers=auth_headers,
                timeout=timeout,
                **self._redirect_options,
            ) as response:
                response.raise_for_status()
                yield response

        except httpx.HTTPStatusError as exc:
            # Preserve the readable response for callers without logging its
            # untrusted body, request URL or credential-bearing headers.
            await exc.response.aread()
            logger.error(
                "HTTP Status Error from Provider Stream",
                provider=self.name,
                status_code=exc.response.status_code,
            )
            raise

        except httpx.RequestError as exc:
            logger.error(
                "HTTP Request Stream Network/Connection Error",
                provider=self.name,
                error_type=type(exc).__name__,
            )
            raise

    @abstractmethod
    def is_configured(self) -> bool:
        """Kiểm tra xem provider đã được cấu hình đúng cách hay chưa."""
        raise NotImplementedError


    @abstractmethod
    async def moderation(self, **kwargs) -> Any: raise NotImplementedError
    # =========================
    # Computer Use
    # =========================
    @abstractmethod
    async def computer_use(self, **kwargs) -> Any: raise NotImplementedError

    # =========================
    # Metadata
    # =========================
    @abstractmethod
    async def provider_info(self, **kwargs) -> Any: raise NotImplementedError
    @abstractmethod
    async def health(self, **kwargs) -> Any: raise NotImplementedError