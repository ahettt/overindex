# Overindex

[![CI](https://github.com/ahettt/overindex/actions/workflows/ci.yml/badge.svg)](https://github.com/ahettt/overindex/actions/workflows/ci.yml)

Audience research from a brand name. You type a brand; an AI agent queries
[Qloo's Taste AI](https://docs.qloo.com) and writes up what that brand's audience likes
across music, film, TV, books, podcasts and other brands, with ideas for collaborations
and content.

**Demo:** https://overindex.overpro.fit. The four example brands open instantly from
recorded runs; any other brand runs live and takes about 30 seconds.

![Overindex report](docs/screenshots/report.png)

## How it works

1. **The agent investigates.** An LLM (Groq `gpt-oss-120b`, function calling) gets two
   tools: find the brand in Qloo, and scan one domain for what its audience likes. It
   decides which of the eight domains to scan and when it has enough. If the brand is not
   in Qloo, it scans similar brands instead and the report says so.
2. **Code ranks the data.** Rankings are computed from Qloo's two numbers for each
   entity: *affinity* (how much this audience likes it) and *popularity* (how widely
   known it is). Opportunities are ranked by `affinity × (1 − popularity)`, so the list
   favours things the audience likes that are not yet mainstream. Franchise volumes are
   merged and the brand itself is excluded.
3. **The agent writes the summary.** A second call writes the audience description,
   content ideas and channels. It can only pick entities from the lists built in step 2,
   and the headline lines are generated in code from the numbers, so the model cannot
   invent facts about an entity.

The page streams each step (agent reasoning, every Qloo call) over Server-Sent Events.

```
brand ─► agent loop (Groq) ─► Qloo /search, /v2/insights
              │
              ▼
        ranking in code ─► summary (Groq) ─► report
```

Every section of the report is labelled either **Qloo data** or **Agent's suggestion**.
No demographics are claimed, because none are fetched.

## Run locally

Needs Python 3.13, Node 22, a [Groq API key](https://console.groq.com/keys) and a Qloo
API key. Without a Qloo key the backend uses a mock client with made-up data.

```bash
cd backend
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cp .env.example .env              # add QLOO_API_KEY and GROQ_API_KEYS
./.venv/bin/uvicorn main:app --port 8000

cd ../frontend
npm install && npm run dev        # proxies /api to localhost:8000
```

The example brands replay runs stored in `backend/cache/` (not in the repository).
Create them with `./.venv/bin/python prewarm.py "Brand name" ...`.

## Tests

```bash
cd backend
./.venv/bin/pip install -r requirements-dev.txt
./.venv/bin/pytest
```

The tests use a mock Qloo client and a scripted model, so they need no keys or network.
They cover response parsing, the ranking and blind-spot rules, the agent loop (tool
errors, the step limit, a model that stops too early), and the API: cached replays,
live runs, rate limits and error messages.

## Limits

- Live runs are rate-limited per IP and per day, because the Groq and Qloo keys are on
  free tiers.
- Runs are kept in memory and expire a minute after they finish.

## Code layout

| Path | Contents |
|---|---|
| `backend/agent_core.py` | The agent loop and its two tools |
| `backend/synthesize.py` | Ranking, blind spot, collaborations, summary prompt |
| `backend/qloo/` | Qloo client, response parsers, mock client |
| `backend/llm.py` | Groq client with key rotation and model fallback |
| `backend/main.py` | FastAPI app: start a run, SSE stream, result, rate limits |
| `backend/prewarm.py` | Records example runs |
| `frontend/src` | React UI |

**Stack:** Python, FastAPI, httpx, Pydantic, Groq · React, TypeScript, Vite, Tailwind.

Built for the Qloo Agentic Hackathon, 2026.

## License

[MIT](./LICENSE)
