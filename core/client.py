"""Shad client connection management (interactive login via the library)."""
from __future__ import annotations

import os
from typing import Any, Optional

from utils.config import data_dir


class ShadError(Exception):
    """Recoverable error with a user-presentable (Persian) message."""


def describe_error(exc: BaseException) -> str:
    """Short, secret-free description of an exception."""
    return f"{type(exc).__name__}: {str(exc)[:150]}"


class ShadConnection:
    def __init__(self, session_name: Optional[str] = None):
        self.session_name = session_name or os.environ.get("CZX_SESSION_NAME", "shad_scheduler")
        self.client: Any = None

    @staticmethod
    def _logged_in(client: Any) -> bool:
        flag = getattr(getattr(client, "session", None), "is_logged_in", False)
        try:
            return bool(flag() if callable(flag) else flag)
        except Exception:
            return False

    async def connect(self) -> Any:
        """Start the client. Login (phone/OTP) is handled interactively by darkob itself."""
        try:
            from darkob import Shad
        except ImportError as exc:
            raise ShadError("کتابخانهٔ darkob نصب نیست. دستور pip install -r requirements.txt را اجرا کنید.") from exc

        # Keep session files inside the git-ignored data directory.
        directory = data_dir()
        directory.mkdir(parents=True, exist_ok=True)
        os.chdir(directory)

        try:
            client = Shad(session=self.session_name, platform="shad_web",
                          api_version=6, show_welcome=False)
            await client.start()
        except Exception as exc:
            raise ShadError(f"اتصال یا ورود ناموفق بود ({describe_error(exc)}).") from exc

        if not self._logged_in(client):
            await self._close_client(client)
            raise ShadError("ورود به حساب شاد کامل نشد.")
        self.client = client
        return client

    @staticmethod
    async def _close_client(client: Any) -> None:
        try:
            conn = getattr(client, "connection", None)
            if conn is not None:
                await conn.close()
        except Exception:
            pass
        try:
            client.session.close()
        except Exception:
            pass

    async def close(self) -> None:
        if self.client is not None:
            await self._close_client(self.client)
            self.client = None
