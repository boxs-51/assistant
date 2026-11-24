from typing import Dict, Any

from ...core.provider import BaseProvider, ApiType
from ...core.interfaces.embedding import EmbeddingProvider
from ...core.embedding_contract import text_embedding_request
from ..converters.embeddings.request import RequestEmbeddings 
from ..converters.embeddings.response import ResponseEmbeddings 

class GeminiEmbeddings(EmbeddingProvider):

    def __init__(self, provider : BaseProvider):
        self.request = RequestEmbeddings()
        self.response = ResponseEmbeddings()
        self.provider = provider


    async def embeddings(self, **kwargs) -> Dict[str, Any]:
        """Tạo embeddings cho văn bản bằng API của Gemini."""
        model, value, count, dimensions = text_embedding_request(
            kwargs.get("body"), default_model="gemini-embedding-001")
        embedding_model = model.removeprefix("models/")
        if not embedding_model or any(c in embedding_model for c in "/?#" + chr(92)) or embedding_model in (".", ".."):
            raise ValueError("Invalid Gemini embedding model identifier.")
        adapted_body = self.request.adapt_embeddings_request(
            {"model": embedding_model, "input": value})
        if dimensions is not None:
            for item in adapted_body.get("requests", [adapted_body]):
                item["outputDimensionality"] = dimensions

        action = "embedContent"
        # Nếu là batch request, action sẽ khác
        if "requests" in adapted_body:
            action = "batchEmbedContents"

        response = await self.provider.send(
            client=kwargs.get("http_client"),
            api_type=ApiType.EMBEDDINGS,
            json=adapted_body,
            timeout=kwargs.get("timeout"),
            model=embedding_model,
            action=action
        )
        return await self.response.adapt_embeddings_response(
            response=response,
            model=embedding_model,
            count=count, dimensions=dimensions,
        )