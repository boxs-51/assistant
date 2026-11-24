"""Shared text-vector boundary for native embedding components."""
import math
from ..exceptions import ResponseValidationError


def text_embedding_request(body, *, default_model=None):
    """Validate the supported common text-only request before HTTP."""
    if not isinstance(body, dict):
        raise ValueError("Invalid embedding request.")
    model = body.get("model") or default_model
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Embedding model is required.")
    value = body.get("input")
    texts = [value] if isinstance(value, str) else value
    if not isinstance(texts, list) or not texts or any(
        not isinstance(text, str) or not text.strip() for text in texts
    ):
        raise ValueError("Embedding input must be nonempty text or a list of texts.")
    dimensions = body.get("dimensions")
    if dimensions is not None and (type(dimensions) is not int or dimensions <= 0):
        raise ValueError("Invalid embedding dimensions.")
    if body.get("encoding_format", "float") != "float":
        raise ValueError("Only float embedding encoding is supported.")
    return model, value, len(texts), dimensions


def invalid_embedding(provider):
    return ResponseValidationError("Invalid embedding response.", provider_name=provider)


def embedding_json(response, provider):
    try:
        raw = response.json()
    except (TypeError, ValueError):
        raise invalid_embedding(provider) from None
    if not isinstance(raw, dict) or "error" in raw:
        raise invalid_embedding(provider)
    return raw


def normalize_embeddings(vectors, *, provider, model, count=None, dimensions=None,
                         prompt_tokens=0, total_tokens=0):
    if (not isinstance(vectors, list) or not vectors
            or (count is not None and len(vectors) != count)):
        raise invalid_embedding(provider)
    width = dimensions
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise invalid_embedding(provider)
        if width is None:
            width = len(vector)
        if len(vector) != width:
            raise invalid_embedding(provider)
        try:
            valid = all(type(value) in (int, float) and math.isfinite(value)
                        for value in vector)
        except OverflowError:
            valid = False
        if not valid:
            raise invalid_embedding(provider)
    if any(type(n) is not int or n < 0 for n in (prompt_tokens, total_tokens)):
        raise invalid_embedding(provider)
    return {
        "object": "list", "model": model,
        "data": [{"object": "embedding", "index": i, "embedding": vector}
                 for i, vector in enumerate(vectors)],
        "usage": {"prompt_tokens": prompt_tokens, "total_tokens": total_tokens},
    }
