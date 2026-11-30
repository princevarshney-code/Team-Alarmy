import os
from typing import Any

import requests


class ApiError(Exception):
    pass


class APIClient:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = (base_url or os.getenv("FASTAPI_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.token = token
        self.timeout = float(os.getenv("FASTAPI_TIMEOUT_SECONDS", "20"))

    def set_token(self, token: str | None) -> None:
        self.token = token

    def login(self, username: str, password: str) -> dict[str, Any]:
        try:
            response = requests.post(
                f"{self.base_url}/api/auth/login",
                json={"username": username, "password": password},
                timeout=self.timeout,
            )
        except requests.Timeout as error:
            raise ApiError("The backend request timed out.") from error
        except requests.ConnectionError as error:
            raise ApiError("Could not connect to the FastAPI backend.") from error
        except requests.RequestException as error:
            raise ApiError("The backend request failed.") from error
        return self._response(response)

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = requests.get(
                f"{self.base_url}{path}",
                headers=headers,
                params=params,
                timeout=self.timeout,
            )
        except requests.Timeout as error:
            raise ApiError("The backend request timed out.") from error
        except requests.ConnectionError as error:
            raise ApiError("Could not connect to the FastAPI backend.") from error
        except requests.RequestException as error:
            raise ApiError("The backend request failed.") from error
        return self._response(response)

    def post(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = requests.post(
                f"{self.base_url}{path}",
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
        except requests.Timeout as error:
            raise ApiError("The backend request timed out.") from error
        except requests.ConnectionError as error:
            raise ApiError("Could not connect to the FastAPI backend.") from error
        except requests.RequestException as error:
            raise ApiError("The backend request failed.") from error
        return self._response(response)

    def _response(self, response: requests.Response) -> Any:
        try:
            response.raise_for_status()
        except requests.Timeout as error:
            raise ApiError("The backend request timed out.") from error
        except requests.ConnectionError as error:
            raise ApiError("Could not connect to the FastAPI backend.") from error
        except requests.HTTPError as error:
            if response.status_code == 401:
                raise ApiError("Your session has expired. Please log in again.")
            if response.status_code == 403:
                raise ApiError("You do not have permission to access this information.")
            detail = None
            try:
                detail = response.json().get("detail")
            except ValueError:
                pass
            raise ApiError(str(detail or f"Backend returned HTTP {response.status_code}."))
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as error:
            raise ApiError("The backend returned invalid JSON.") from error
