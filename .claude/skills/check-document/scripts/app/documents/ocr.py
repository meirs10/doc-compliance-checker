"""First picture reader: RapidOCR, which runs on this computer."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import cache

from PIL import Image
from rapidocr import RapidOCR

from app.contracts import OcrLine

LOW_CONFIDENCE = 0.9
"""A starting guess. Wrong readings often score higher, so comparing the two
readers matters more than this mark."""

# OCR keeps the processor busy, so only a few pictures run at the same time.
_threads = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ocr")


@cache
def _engine() -> RapidOCR:
    return RapidOCR(
        params={
            "Global.log_level": "error",
            # The defaults would drop lines below 0.5 and shrink pictures above 2,000 pixels.
            "Global.text_score": 0.0,
            "Global.max_side_len": 100_000,
            # By default OCR takes every core. That is slower, and it holds up the
            # rest of the app, including new connections to the vision model.
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
        }
    )


async def read_text(image: Image.Image) -> list[OcrLine]:
    return await asyncio.get_running_loop().run_in_executor(_threads, _read, image)


def _read(image: Image.Image) -> list[OcrLine]:
    result = _engine()(image)
    if result.txts is None or result.scores is None:
        return []
    return [
        OcrLine(text=text, confidence=round(score, 3), low_confidence=score < LOW_CONFIDENCE)
        for text, score in zip(result.txts, map(float, result.scores), strict=True)
    ]
