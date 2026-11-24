from ...core import ApiType
from ...core.interfaces.embedding import EmbeddingProvider
from ...core.embedding_contract import (
    text_embedding_request, embedding_json, invalid_embedding, normalize_embeddings,
)


class OllamaEmbeddings(EmbeddingProvider):
    def __init__(self, provider):
        self.provider = provider

    async def embeddings(self, **kwargs):
        model, value, count, dimensions = text_embedding_request(kwargs.get("body"))
        model = self.provider.mapper.translate(model)
        body = {"model": model, "input": value, "truncate": False}
        # Verify requested width on return; do not assume older Ollama servers
        # implement provider-side dimension projection.
        response = await self.provider.send(
            client=kwargs.get("http_client"), api_type=ApiType.EMBEDDINGS,
            json=body, timeout=kwargs.get("timeout"))
        raw = embedding_json(response, "ollama")
        if raw.get("model") != model:
            raise invalid_embedding("ollama")
        tokens = raw.get("prompt_eval_count", 0)
        return normalize_embeddings(raw.get("embeddings"),
            provider="ollama", model=model, count=count, dimensions=dimensions,
            prompt_tokens=tokens, total_tokens=tokens)
