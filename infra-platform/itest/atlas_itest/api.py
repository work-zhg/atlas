from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any

import httpx

READ_ONLY = ("GET", "HEAD")


class ApiError(RuntimeError):
    def __init__(self, method: str, path: str, response: httpx.Response) -> None:
        super().__init__(f"{method} {path} 返回 {response.status_code}：{response.text[:500]}")
        self.status = response.status_code


class Api:
    def __init__(self, base_url: str, tenant: str, account: str, password: str) -> None:
        self._base_url = base_url
        again = httpx.HTTPTransport(retries=3)
        self._http = httpx.Client(base_url=base_url, timeout=120, trust_env=False, transport=again)
        self._login = {"tenant": tenant, "account": account, "password": password}
        self._sign_in()

    def _sign_in(self) -> None:
        path = "/uc/api/v1/auth/login"
        self._http.cookies.clear()
        response = self._http.post(path, json=self._login, headers={"Origin": self._base_url})
        if response.is_error:
            raise ApiError("POST", path, response)

    def _send(self, method: str, path: str, **kw: Any) -> httpx.Response:
        headers = dict(kw.pop("headers", None) or {})
        if method not in READ_ONLY:
            headers |= {
                "Origin": self._base_url,
                "X-UC-CSRF": self._http.cookies.get("uc_csrf") or "",
            }
        return self._http.request(method, path, headers=headers, **kw)

    def call(self, method: str, path: str, **kw: Any) -> Any:
        response = self._send(method, path, **kw)
        if response.status_code == httpx.codes.UNAUTHORIZED:
            self._sign_in()
            response = self._send(method, path, **kw)
        if response.is_error:
            raise ApiError(method, path, response)
        return response.json() if response.content else None

    def get(self, path: str, /, **params: Any) -> Any:
        return self.call("GET", path, params=params)

    def post(self, path: str, body: Any = None) -> Any:
        return self.call("POST", path, json=body if body is not None else {})

    def put(self, path: str, body: Any) -> Any:
        return self.call("PUT", path, json=body)

    def delete(self, path: str, /, **params: Any) -> Any:
        return self.call("DELETE", path, params=params)

    def patch(self, path: str, body: Any) -> Any:
        return self.call("PATCH", path, json=body)

    def attempt(self, method: str, path: str, **kw: Any) -> httpx.Response:
        return self._send(method, path, **kw)

    def status(self, method: str, path: str, body: Any = None) -> int:
        return self._send(method, path, json=body).status_code

    def raw(self, path: str, /, **params: Any) -> bytes:
        response = self._send("GET", path, params=params)
        if response.is_error:
            raise ApiError("GET", path, response)
        return response.content

    def traced(self, path: str) -> tuple[int, str]:
        response = self._send("GET", path)
        return response.status_code, response.headers.get("x-request-id", "")

    def stream(self, path: str) -> AbstractContextManager[httpx.Response]:
        return self._http.stream("GET", path)

    @property
    def head(self) -> dict[str, str]:
        cookies = self._http.cookies
        return {
            "Cookie": "; ".join(f"{name}={value}" for name, value in cookies.items()),
            "Origin": self._base_url,
            "X-UC-CSRF": cookies.get("uc_csrf") or "",
        }

    def refusal(self, method: str, path: str, body: Any = None) -> tuple[int, str]:
        response = self._send(method, path, json=body)
        found = response.json() if response.content else {}
        return response.status_code, str(found.get("code", "")) if response.is_error else ""

    def sign_out(self) -> None:
        self.post("/uc/api/v1/auth/logout")
        self.close()

    def close(self) -> None:
        self._http.close()
