import asyncio
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

try:
    from copilot import CopilotClient, PermissionHandler
except ImportError:
    CopilotClient = None
    PermissionHandler = None


class LLMCleaner:
    START_TIMEOUT_SECONDS = 15
    LIST_MODELS_TIMEOUT_SECONDS = 15
    CLEANUP_TIMEOUT_SECONDS = 45
    STOP_TIMEOUT_SECONDS = 10

    def __init__(self, model: str, prompt: str) -> None:
        self.model = model
        self.prompt = prompt
        self._client: Optional[Any] = None
        self._cached_models: Optional[list[str]] = None
        self._lifecycle_lock = asyncio.Lock()

    async def start(self) -> None:
        if self._client is not None:
            return

        async with self._lifecycle_lock:
            if self._client is not None:
                return

            if CopilotClient is None:
                logger.error("github-copilot-sdk is not installed; using raw text fallback.")
                return

            client = CopilotClient()

            try:
                await asyncio.wait_for(client.start(), timeout=self.START_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                logger.warning("Timed out while starting Copilot client; using raw text fallback.")
                return
            except Exception:
                logger.exception("Failed to start Copilot client; using raw text fallback.")
                return

            self._client = client

    async def list_models(self) -> list[str]:
        if self._cached_models is not None:
            return self._cached_models

        fallback_models = ["gpt-4.1", "gpt-4"]

        if self._client is None:
            await self.start()

        client = self._client
        if client is None:
            self._cached_models = fallback_models
            return self._cached_models

        try:
            models = await asyncio.wait_for(
                client.list_models(),
                timeout=self.LIST_MODELS_TIMEOUT_SECONDS,
            )
            self._cached_models = sorted(
                str(model.id)
                for model in models
                if getattr(model, "id", None)
            )
        except asyncio.TimeoutError:
            logger.warning("Timed out while listing Copilot models; using fallback models.")
            self._cached_models = fallback_models
        except Exception:
            logger.exception("Failed to list Copilot models; using fallback models.")
            self._cached_models = fallback_models

        return self._cached_models

    async def cleanup(self, raw_text: str) -> str:
        if not raw_text:
            return raw_text

        if self._client is None:
            await self.start()

        client = self._client
        if client is None:
            return raw_text

        prompt = f"{self.prompt}\n\nText to clean up:\n{raw_text}"

        try:
            session_config = {
                "model": self.model,
                "on_permission_request": PermissionHandler.approve_all,
            }
            session = await asyncio.wait_for(
                client.create_session(session_config),
                timeout=self.CLEANUP_TIMEOUT_SECONDS,
            )
            response = await asyncio.wait_for(
                session.send_and_wait({"prompt": prompt}),
                timeout=self.CLEANUP_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning("Timed out while cleaning text with Copilot; returning raw text.")
            return raw_text
        except Exception:
            logger.exception("Copilot cleanup failed; returning raw text.")
            return raw_text

        cleaned_text = getattr(getattr(response, "data", None), "content", None)
        if not isinstance(cleaned_text, str) or not cleaned_text.strip():
            logger.warning("Copilot returned an empty response; returning raw text.")
            return raw_text

        return cleaned_text

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            client = self._client
            self._client = None

        if client is None:
            return

        try:
            await asyncio.wait_for(client.stop(), timeout=self.STOP_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            logger.warning("Timed out while stopping Copilot client.")
        except Exception:
            logger.exception("Failed to stop Copilot client cleanly.")
