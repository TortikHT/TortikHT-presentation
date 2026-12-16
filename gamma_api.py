from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from models import PresentationRequest


class GammaError(RuntimeError):
    pass


class GammaAPI:
    BASE_URL = "https://public-api.gamma.app/v1.0"

    def __init__(
        self,
        api_key: str,
        quality: str = "lite",
        engine: str = "classic",
    ):
        self.headers = {
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "SchoolPresentationBot/1.0",
        }
        self.quality = quality
        self.engine = engine

    def request(self, path: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(data).encode("utf-8") if data is not None else None
        request = urllib.request.Request(
            self.BASE_URL + path,
            data=body,
            headers=self.headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", errors="replace")
            if error.code == 403 and "error code: 1010" in raw.lower():
                raise GammaError(
                    "Gamma blocked the HTTP client signature (Cloudflare 1010)"
                ) from error
            try:
                parsed = json.loads(raw)
                detail = parsed.get("message") or parsed.get("error") or raw
            except json.JSONDecodeError:
                detail = raw
            raise GammaError(f"Gamma HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise GammaError(f"Gamma network error: {error.reason}") from error

    def account(self) -> dict[str, Any]:
        return self.request("/me")

    def generate(
        self,
        presentation: PresentationRequest,
        on_started: Callable[[str], None],
    ) -> tuple[bytes, str | None, int | None, int | None]:
        if self.engine == "classic":
            start_path = "/generations"
            status_prefix = "/generations/"
            payload = self.classic_payload(presentation)
        else:
            start_path = "/agent/generations"
            status_prefix = "/agent/generations/"
            payload = {
                "prompt": presentation.gamma_prompt(),
                "format": "presentation",
                "numCards": presentation.slides,
                "exportAs": "pdf",
                "quality": self.quality,
                "disableConnectors": True,
            }
        job = self.request(start_path, payload)
        generation_id = job.get("generationId")
        if not generation_id:
            raise GammaError("Gamma did not return generationId")
        on_started(generation_id)

        for _ in range(300):
            time.sleep(5)
            result = self.request(f"{status_prefix}{generation_id}")
            if result.get("status") == "failed":
                raise GammaError(str(result.get("error") or "Gamma generation failed"))
            if result.get("status") != "completed":
                continue
            export_url = result.get("exportUrl")
            if not export_url:
                raise GammaError("Gamma created the presentation but did not export PDF")
            try:
                download_request = urllib.request.Request(
                    export_url,
                    headers={"User-Agent": "SchoolPresentationBot/1.0"},
                )
                with urllib.request.urlopen(download_request, timeout=180) as response:
                    pdf = response.read(45 * 1024 * 1024 + 1)
            except urllib.error.URLError as error:
                raise GammaError(f"Could not download PDF: {error}") from error
            if len(pdf) > 45 * 1024 * 1024:
                raise GammaError("PDF is larger than 45 MB")
            gamma_url = (
                result.get("gammaUrl")
                or (result.get("gamma") or {}).get("gammaUrl")
            )
            credit_info = result.get("credits") or {}
            return (
                pdf,
                gamma_url,
                credit_info.get("remaining"),
                credit_info.get("deducted"),
            )

        raise GammaError("Gamma did not finish within 25 minutes")

    @staticmethod
    def classic_payload(presentation: PresentationRequest) -> dict[str, Any]:
        language = "ru" if presentation.language == "ru" else "en"
        title_rule = (
            "First card is a title slide with student, class and subject."
            if presentation.has_title
            else "Do not add a separate title slide."
        )
        extra = f" User wishes: {presentation.extra}" if presentation.extra else ""
        return {
            "inputText": presentation.topic,
            "title": presentation.topic,
            "textMode": "generate",
            "format": "presentation",
            "numCards": presentation.slides,
            "cardSplit": "auto",
            "exportAs": "pdf",
            "textOptions": {
                "amount": "brief",
                "language": language,
                "tone": "clear, factual, academic",
                "audience": f"school students, class {presentation.grade}",
            },
            "imageOptions": {"source": "pexels"},
            "cardOptions": {"dimensions": "16x9"},
            "additionalInstructions": (
                f"Subject: {presentation.subject}. Student: {presentation.student_name}. "
                f"{title_rule} {presentation.STYLE_PROMPTS[presentation.style]} "
                "STRICT QUALITY RULES: use only high-resolution Pexels photos. Never use Shutterstock, "
                "Adobe Stock, stock previews, screenshots, logos, or any image containing a watermark "
                "or embedded text. Keep body text large enough for a classroom screen (about 24 pt or "
                "larger) and use no more than 50 words per card. Never leave an empty comparison column: "
                "when a card presents several people or items, give every item equal visual treatment, "
                "or use no portraits at all. Never invent or paraphrase quotations; do not include quotes. "
                "Do not invent statistics, dates, books, websites, or sources. End with a concise conclusion "
                "and a sources card containing only the primary work and recognizable authoritative sources "
                "with readable full URLs. Use short factual text and balanced spacing."
                f"{extra}"
            ),
        }
