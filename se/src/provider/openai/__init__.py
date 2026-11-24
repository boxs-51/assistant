from urllib.parse import quote
from typing import Dict, Any, AsyncGenerator

from ..core import (
    BaseProvider, ApiType,
    BearerToken, ApiTypeMapper,
    EndpointBuilder, 
    ModelCapabilityManager, ProviderCapability,
    ModelMapper
)

from ...infrastructure.config.schemas import ProviderConfig
from ...domain.schemas import ModelList, ModelInfo, ContextLimits

from .api.chats import OpenAIChats
from ..core.interfaces.model import ModelProvider
from ..core.interfaces.embedding import EmbeddingProvider
from ..core.embedding_contract import (text_embedding_request, embedding_json,
    invalid_embedding, normalize_embeddings)
from ..exceptions import ResponseValidationError

# Mapping model cho OpenAI, có thể mở rộng cho các model fallback
OPENAI_MODEL_MAP = {
    "gpt-4o": "gpt-4o",
    "gpt-4-turbo": "gpt-4-turbo",
    "gpt-3.5-turbo": "gpt-3.5-turbo",
    # Fallback mapping
    "gemini-1.5-pro": "gpt-4o",
}

# Ánh xạ ApiType sang endpoint template của OpenAI
OPENAI_API_MAP = {
    ApiType.CHAT_COMPLETIONS: "chat/completions",
    ApiType.MODELS: "models",
    ApiType.EMBEDDINGS: "embeddings",
}

class OpenAIProvider(BaseProvider):
    """Nhà cung cấp cho các mô hình của OpenAI hoặc các API tương thích OpenAI."""
    def __init__(self, config: ProviderConfig):
        super().__init__(
            provider_name="openai",
            auth_strategy=BearerToken(access_token=config.api_key),
            endpoint_builder=EndpointBuilder(base_url=str(config.base_url)),
            api_mapper=ApiTypeMapper(api_map=OPENAI_API_MAP),
            model_mapper=ModelMapper(model_map=OPENAI_MODEL_MAP),
            capability_manager=ModelCapabilityManager(provider_name="openai"),
            provider_capabilities={
                ProviderCapability.FILES,
                ProviderCapability.ASSISTANTS,
                ProviderCapability.FINE_TUNING,
            }
        )
        self.config = config
        self.chat = OpenAIChats(provider=self)
        # Runtime model handlers use the canonical provider.models component contract.
        self.models = OpenAIModels(self)
        self.embeddings = OpenAIEmbeddings(self)

    def is_configured(self) -> bool:
        """Kiểm tra xem OpenAI API key đã được cung cấp hay chưa."""
        return bool(self.config.api_key)



    async def moderation(self, **kwargs): raise NotImplementedError
    async def computer_use(self, **kwargs): raise NotImplementedError
    async def provider_info(self, **kwargs): raise NotImplementedError
    async def health(self, **kwargs): raise NotImplementedError

class OpenAIEmbeddings(EmbeddingProvider):
    def __init__(self, provider):
        self.provider = provider

    async def embeddings(self, **kwargs):
        model, value, count, dimensions = text_embedding_request(kwargs.get("body"))
        model = self.provider.mapper.translate(model)
        body = {"model": model, "input": value, "encoding_format": "float"}
        if dimensions is not None:
            body["dimensions"] = dimensions
        response = await self.provider.send(
            client=kwargs.get("http_client"), api_type=ApiType.EMBEDDINGS,
            json=body, timeout=kwargs.get("timeout"))
        raw = embedding_json(response, "openai")
        if raw.get("model") != model or not isinstance(raw.get("data"), list):
            raise invalid_embedding("openai")
        indexed = {}
        for item in raw["data"]:
            if not isinstance(item, dict):
                raise invalid_embedding("openai")
            index = item.get("index")
            if type(index) is not int or index in indexed or not 0 <= index < count:
                raise invalid_embedding("openai")
            indexed[index] = item.get("embedding")
        if len(indexed) != count:
            raise invalid_embedding("openai")
        usage = raw.get("usage", {})
        if not isinstance(usage, dict):
            raise invalid_embedding("openai")
        return normalize_embeddings([indexed[i] for i in range(count)],
            provider="openai", model=model, count=count, dimensions=dimensions,
            prompt_tokens=usage.get("prompt_tokens", 0),
            total_tokens=usage.get("total_tokens", 0))


class OpenAIModels(ModelProvider):
    """Canonical model component; capability enrichment stays in the manager."""

    def __init__(self, provider):
        self.provider = provider

    def _map(self, item):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise ResponseValidationError("Invalid OpenAI model entry.", provider_name="openai")
        model_id = item["id"]
        return ModelInfo(
            id=model_id, display_name=model_id, provider=self.provider.name,
            family=model_id.split("-")[0], version="v1", description="",
            limits=ContextLimits(context_window=32768, max_output_tokens=4096),
            capabilities=set(), owned_by=item.get("owned_by", "openai"),
        )

    async def models(self, **kwargs):
        response = await self.provider.send(
            client=kwargs.get("http_client"), method="GET",
            api_type=ApiType.MODELS, timeout=kwargs.get("timeout"))
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise ResponseValidationError("Invalid OpenAI model list.", provider_name="openai")
        return ModelList(data=[self._map(item) for item in data["data"]])

    async def model(self, **kwargs):
        model_id = kwargs.get("model_id")
        if (not isinstance(model_id, str) or not model_id
                or model_id in (".", "..") or "/" in model_id or chr(92) in model_id):
            raise ValueError("Invalid OpenAI model identifier.")
        response = await self.provider.send(
            client=kwargs.get("http_client"), method="GET",
            api_type="models/" + quote(model_id, safe=""), timeout=kwargs.get("timeout"))
        result = self._map(response.json())
        if result.id != model_id:
            raise ResponseValidationError("OpenAI model identity mismatch.", provider_name="openai")
        return result

    async def model_capabilities(self, **kwargs): raise NotImplementedError
