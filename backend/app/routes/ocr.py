"""POST /api/ocr-photo — turn a photo of handwritten notes into a transcript.

Pipeline:
  1. Accept a multipart image upload.
  2. Base64-encode it and send to Foundry's Claude Sonnet 4.5 via the
     OpenAI-compatible Responses API with an `input_image` content block.
  3. Prompt the model to OCR the page AND normalize it into a transcript-
     style text rendering (speaker labels if visible, otherwise just clean
     paragraphs) — same shape as a Read.ai transcript so the downstream
     identify + extract agents don't need to care where the text came from.
  4. Return `{transcript: "..."}` JSON.

Why one step instead of two (OCR → format):
  Foundry/Claude can do both in a single call cheaply, and we save a round
  trip. The agent prompt below is explicit that the output must be a clean
  transcript-shaped text, not raw OCR with errors.

Failure modes:
  - File > 8MB or non-image → 400 with an explanation.
  - Foundry auth issue (expired token) → 500, surfaces the underlying error
    so the frontend can show it.
  - Model returns nothing readable → 200 with an empty transcript; the
    frontend treats <30 chars as "couldn't read, try a better photo".
"""

from __future__ import annotations

import base64
import logging
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.integrations.foundry import FoundryConfig

router = APIRouter()
log = logging.getLogger("relay.ocr")

# Hard cap to stop someone uploading a 50MB phone photo and OOM-ing us / the
# Foundry endpoint. Claude can handle up to ~5MB images well; we trim at 8MB.
MAX_BYTES = 8 * 1024 * 1024

# Accepted MIME prefixes. We also accept octet-stream when the browser
# doesn't sniff (HEIC from iOS sometimes lands as octet-stream).
ALLOWED_PREFIXES = ("image/",)
ALLOWED_FALLBACK_TYPES = {"application/octet-stream", ""}


OCR_INSTRUCTION = """You are reading a photo of meeting notes. Your job:

1. Transcribe every legible word from the photo accurately.
2. Format the output as a clean meeting transcript — speaker labels in the
   form "Name: text" if speaker names are visible, otherwise plain
   paragraphs.
3. Preserve dollar amounts, dates, names of people, names of companies,
   and any vendor / initiative names exactly as written.
4. If a word is illegible, write [illegible] rather than guessing.
5. If the photo is too blurry or contains no text, respond with exactly
   the string: NO_TEXT_FOUND

Output ONLY the transcript text. No preamble, no markdown, no explanation
of what you did. Just the transcript.
"""


class OcrResponse(BaseModel):
    transcript: str


@router.post("/api/ocr-photo", response_model=OcrResponse)
async def ocr_photo(image: UploadFile = File(...)) -> OcrResponse:
    # Validate the upload BEFORE reading the body so we don't waste memory
    # on a huge file that would have been rejected anyway. UploadFile
    # streams so we can peek the content-type cheaply.
    ctype = (image.content_type or "").lower()
    if not (
        any(ctype.startswith(p) for p in ALLOWED_PREFIXES)
        or ctype in ALLOWED_FALLBACK_TYPES
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported content type {ctype!r}. Please upload an image.",
        )

    raw = await image.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file.")
    if len(raw) > MAX_BYTES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Image is too large ({len(raw) // 1024} KB). "
                f"Please upload < {MAX_BYTES // (1024 * 1024)} MB."
            ),
        )

    # Foundry's OpenAI-compatible Responses API accepts data-URL images on
    # `input_image` content blocks. Build the data URL with the actual
    # content type so it routes correctly to the model.
    # Pillow/PNG/JPG/HEIC/WebP all work; Foundry-Claude tolerates them.
    media_type = ctype if ctype.startswith("image/") else "image/jpeg"
    b64 = base64.b64encode(raw).decode("ascii")
    data_url = f"data:{media_type};base64,{b64}"

    cfg = FoundryConfig.from_env()
    client = cfg.build_async_client()

    try:
        resp: Any = await client.responses.create(
            model=cfg.model,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": OCR_INSTRUCTION},
                        {"type": "input_image", "image_url": data_url},
                    ],
                }
            ],
            max_output_tokens=4000,
            stream=False,
        )
    except Exception as e:
        # Surface the Foundry error so the frontend can show it. Don't
        # leak the data URL.
        log.exception("Foundry OCR call failed")
        raise HTTPException(status_code=500, detail=f"OCR call failed: {e}") from e

    # The Responses API returns `output_text` directly on the response object
    # for plain-text outputs. Fall back to walking `output` if that's missing
    # (older shape).
    text = (getattr(resp, "output_text", None) or "").strip()
    if not text:
        output = getattr(resp, "output", None) or []
        for block in output:
            content = getattr(block, "content", None) or []
            for c in content:
                if getattr(c, "type", None) in ("output_text", "text"):
                    t = getattr(c, "text", "") or ""
                    if t:
                        text = (text + "\n" + t) if text else t

    text = (text or "").strip()
    if text == "NO_TEXT_FOUND":
        return OcrResponse(transcript="")
    return OcrResponse(transcript=text)
