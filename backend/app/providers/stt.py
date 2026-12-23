"""Speech-to-text through any OpenAI-compatible /audio/transcriptions endpoint."""

import httpx

from .base import ProviderError

# Speech recognisers condition on the prompt as if it were the speech just before, so a
# hesitant, unpolished prompt makes them keep fillers and repeats instead of tidying them.
VERBATIM_PROMPT = "Um, so, uh, I think the the article is about, er, it says that"


def transcription_prompt(names: list[str]) -> str:
    """The verbatim-style prompt, plus names the speaker may say, so they are spelt right."""
    return f"{VERBATIM_PROMPT} {', '.join(names)}." if names else VERBATIM_PROMPT


class OpenAICompatibleSTT:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        if not api_key:
            raise ProviderError("STT_API_KEY is not set.")
        self._model = model
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=120,
        )

    def transcribe(self, audio: bytes, filename: str, content_type: str, prompt: str = "") -> str:
        data = {"model": self._model, "language": "en", "response_format": "json", "temperature": "0"}
        if prompt:
            data["prompt"] = prompt
        try:
            response = self._client.post(
                "/audio/transcriptions",
                data=data,
                files={"file": (filename, audio, content_type)},
            )
        except httpx.HTTPError as e:
            raise ProviderError("Could not reach the speech-to-text service.") from e
        if response.status_code == 401:
            raise ProviderError("The speech-to-text API key is invalid.")
        if response.status_code >= 400:
            raise ProviderError(f"Speech-to-text error {response.status_code}: {response.text[:200]}")
        return response.json().get("text", "")
