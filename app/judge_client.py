"""Local validation and bounded, authenticated transport for private judge services."""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import requests


def validate(code, tests, language, compare):
    if not isinstance(language, str) or language not in ("python", "java", "c", "cpp"):
        raise ValueError("请选择 Python、Java、C 或 C++。")
    if not isinstance(code, str) or not code.strip() or "\0" in code or len(code.encode()) > 65536:
        raise ValueError("请提供不超过 64 KiB 的非空源码，不能包含空字节。")
    if not isinstance(tests, list) or not 1 <= len(tests) <= 32:
        raise ValueError("每次需提供 1 至 32 个测试用例。")
    for case in tests:
        if not isinstance(case, dict) or not isinstance(case.get("input"), str):
            raise ValueError("每个测试用例需提供字符串 input。")
        if compare and not isinstance(case.get("output"), str):
            raise ValueError("每个测试用例需提供字符串 output。")
        if len(case["input"].encode()) > 1048576 or (
            compare and len(case["output"].encode()) > 65536
        ):
            raise ValueError("单个测试用例输入上限 1 MiB，输出上限 64 KiB。")


class JudgeClient:
    service: str
    error: type[RuntimeError]
    auth_header: str
    auth_prefix = ""
    max_response = 4 * 1024 * 1024

    def __init__(self, base_url: str, token: str = ""):
        try:
            url = urlsplit(base_url)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.port == 0
                or url.username is not None
                or url.query
                or url.fragment
                or re.search(r"[\s\\?#]", base_url)
                or not re.fullmatch(r"[!-~]*", token)
            ):
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise self.error(f"请检查 {self.service} 地址及认证配置。") from None
        self._url = base_url.rstrip("/")
        self._token = token

    def _client(self):
        # One connection pool per call. No shared cookies, .netrc or environment proxies.
        client = requests.Session()
        client.trust_env = False
        client.hooks["response"].append(self._check_status)
        if self._token:
            client.headers[self.auth_header] = self.auth_prefix + self._token
        return client

    def _check_status(self, response, **kwargs):
        # Abort before requests prepares a redirect, even when the body is very large.
        if response.status_code not in (200, 201, 204):
            response.close()
            raise self.error(f"{self.service} 服务请求失败（HTTP {response.status_code}）。")

    def _request(self, client, method, path, timeout, **kwargs):
        # Never surface URLs, authentication headers or raw service errors.
        try:
            with client.request(
                method,
                self._url + path,
                timeout=(min(3, timeout), timeout),
                allow_redirects=False,
                stream=True,
                **kwargs,
            ) as response:
                data = bytearray()
                for chunk in response.iter_content(65536):
                    if len(data) + len(chunk) > self.max_response:
                        raise self.error(f"{self.service} 响应过大。")
                    data.extend(chunk)
                if method != "DELETE":
                    return json.loads(data)
        except (requests.RequestException, OSError):
            raise self.error(f"无法连接 {self.service}，请检查服务和网络。") from None
        except (ValueError, RecursionError):
            raise self.error(f"{self.service} 返回了无效的评测数据。") from None
