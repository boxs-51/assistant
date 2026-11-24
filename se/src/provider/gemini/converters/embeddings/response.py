import httpx
from typing import Dict, Any
from ....core.embedding_contract import (
    embedding_json, invalid_embedding, normalize_embeddings,
)


class ResponseEmbeddings:
    async def adapt_embeddings_response(
        self, response: httpx.Response, model: str,
        *, count=None, dimensions=None,
    ) -> Dict[str, Any]:
        raw = embedding_json(response, "gemini")
        if ("embedding" in raw) == ("embeddings" in raw):
            raise invalid_embedding("gemini")
        items = [raw["embedding"]] if "embedding" in raw else raw["embeddings"]
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise invalid_embedding("gemini")
        usage = raw.get("usageMetadata", {})
        if not isinstance(usage, dict):
            raise invalid_embedding("gemini")
        return normalize_embeddings([item.get("values") for item in items],
            provider="gemini", model=model, count=count, dimensions=dimensions,
            prompt_tokens=usage.get("promptTokenCount", 0),
            total_tokens=usage.get("totalTokenCount", 0))
