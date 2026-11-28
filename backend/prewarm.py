"""Pre-warm the example cache: run the REAL pipeline for each showcase brand and
freeze the full trace + result to backend/cache/{slug}.json.

An example chip then replays a recorded real run (same trace, same dashboard)
instantly and without spending quota; the live Groq/Qloo pipeline is kept for
brands people type themselves. Re-run this after any pipeline change.

    cd backend && USE_MOCK_QLOO=0 python prewarm.py
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

from config import settings
from llm import make_llm
from qloo import get_qloo_client
from synthesize import analyze

CACHE_DIR = Path(__file__).parent / "cache"
PER_BRAND_TIMEOUT = 150  # abort a single brand that the slow LLM endpoint wedges
PACE_SECONDS = 90        # wait between brands so Groq's per-minute token bucket refills

# Common brands people are likely to type also replay a recorded run, which keeps
# Groq's per-minute token budget free under load. Generated with pacing
# (PACE_SECONDS) to stay under the free-tier cap, then rsync backend/cache/ to the
# server. Pass brands as args to override the list.
EXAMPLES = [
    "Patagonia", "A24", "Blue Bottle Coffee", "Liquid Death",
    "Nike", "Spotify", "Notion", "Glossier", "Duolingo", "Allbirds",
    "Aesop", "Supreme", "Oatly", "Trader Joe's", "Red Bull", "Starbucks",
    "Netflix", "Tesla", "Rivian", "Lululemon", "Chipotle", "Airbnb",
    "Figma", "Warby Parker",
]


def _slug(brand: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", brand.lower()).strip("-")


async def warm_one(brand: str) -> None:
    events: list[dict] = []

    async def emit(ev):
        events.append(ev)

    async with get_qloo_client() as qloo, make_llm() as llm:
        result = await asyncio.wait_for(
            analyze(brand, qloo, llm, emit=emit), timeout=PER_BRAND_TIMEOUT
        )

    payload = {"brand": brand, "events": events, "result": result.model_dump()}
    CACHE_DIR.mkdir(exist_ok=True)
    out = CACHE_DIR / f"{_slug(brand)}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Quality gate: print the headline facts so a weak example is obvious.
    persona = result.persona.name if result.persona else "—"
    blind = f"{result.blind_spot.entity.name} [{result.blind_spot.entity.domain}]" if result.blind_spot else "—"
    print(
        f"OK {brand}: persona={persona!r} blind_spot={blind} "
        f"domains={len(result.domains)} collabs={len(result.collaborations)} "
        f"opps={len(result.opportunities)} qloo_calls={len(result.qloo_calls)} "
        f"events={len(events)} -> {out.name}"
    )


async def main() -> None:
    if settings.use_mock_qloo:
        print("REFUSING: USE_MOCK_QLOO=1 — cache would be synthetic. Set USE_MOCK_QLOO=0.")
        return
    brands = sys.argv[1:] or EXAMPLES
    print(f"Pre-warming {len(brands)} brand(s) into {CACHE_DIR} ...")
    for i, brand in enumerate(brands):
        if i:
            await asyncio.sleep(PACE_SECONDS)  # let Groq's per-minute token bucket refill
        for attempt in (1, 2):
            try:
                await warm_one(brand)
                break
            except Exception as exc:  # noqa: BLE001 - retry once (TPM), then give up
                if attempt == 1:
                    print(f"retry {brand} after {exc!r}")
                    await asyncio.sleep(PACE_SECONDS)
                else:
                    print(f"FAIL {brand}: {exc!r}")


if __name__ == "__main__":
    asyncio.run(main())
