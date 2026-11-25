import httpx
from abc import ABC, abstractmethod
from typing import Dict, Tuple
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

class AuthStrategy(ABC):
    """Interface cho các chiến lược xác thực khác nhau."""
    @abstractmethod
    def prepare_request(self, url: str, headers: Dict[str, str]) -> Tuple[str, Dict[str, str]]:
        """
        Chuẩn bị URL và headers cho việc xác thực.
        Trả về một tuple (url_mới, headers_mới).
        """
        pass

class BearerToken(AuthStrategy):
    """Xác thực bằng Bearer Token trong header Authorization."""
    def __init__(self, access_token: str):
        self.access_token = access_token

    def prepare_request(self, url: str, headers: Dict[str, str]) -> Tuple[str, Dict[str, str]]:
        headers["Authorization"] = f"Bearer {self.access_token}"
        return url, headers
    
class ApiKeyHeader(AuthStrategy):
    def __init__(self, api_key: str, header_name="x-goog-api-key", *, allowed_https_host=None):
        self.api_key = api_key
        self.header_name = header_name
        self.allowed_https_host = allowed_https_host

    def validate_url(self, url: str) -> None:
        if self.allowed_https_host is None:
            return
        try:
            target = httpx.URL(url)
            allowed = (target.scheme == "https"
                       and target.host == self.allowed_https_host
                       and target.port in (None, 443)
                       and not target.userinfo and not target.fragment)
        except (ValueError, httpx.InvalidURL):
            allowed = False
        if not allowed:
            raise PermissionError("Provider outbound origin denied.")

    def prepare_request(self, url, headers):
        self.validate_url(url)
        headers[self.header_name] = self.api_key
        return url, headers

class ApiKeyInQuery(AuthStrategy):
    """Xác thực bằng cách thêm API key vào query parameter của URL."""
    def __init__(self, api_key: str, key_name: str = "key"):
        self.api_key = api_key
        self.key_name = key_name

    def prepare_request(self, url: str, headers: Dict[str, str]) -> Tuple[str, Dict[str, str]]:
        # Thêm key vào URL
        separator = '&' if '?' in url else '?'
        new_url = f"{url}{separator}{self.key_name}={self.api_key}"
        return new_url, headers

def mask_auth_url(url: str, secret_names=("key", "api_key", "apikey", "token")) -> str:
    """Return a log-safe URL without exposing credentials in query parameters."""
    parts = urlsplit(url)
    if not parts.query:
        return url

    secret_names_lower = {name.lower() for name in secret_names}
    query = [
        (name, "***" if name.lower() in secret_names_lower else value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

class NoAuth(AuthStrategy):
    """Chiến lược không yêu cầu xác thực, dùng cho các provider local."""
    def prepare_request(self, url: str, headers: Dict[str, str]) -> Tuple[str, Dict[str, str]]:
        # Không làm gì cả, chỉ trả về URL và headers gốc
        return url, headers
    
    