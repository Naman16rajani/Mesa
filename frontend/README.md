# Mesa Frontend

Frontend application for Mesa's multi-agent marketing workflow.

## Purpose

The frontend provides:
- URL intake and pipeline launch
- live step-by-step progress over SSE
- per-agent output views (research, profile, audience, content, sales, ads)
- summary and history views for prior runs
- optional voice assistant interaction panel

## Tech Stack

- React + TypeScript
- Vite
- Zustand (`useMesaStore`) for state management
- SSE event consumption for live backend updates

## Local Development

```bash
bun install
bun run dev
```

Default dev URL: `http://localhost:5173`

## Environment

Create `frontend/.env` (or use `frontend/.env.demo`) with at least:

```env
VITE_API_BASE_URL=http://localhost:8001
```

## High-Level Structure

```text
src/
├── components/       # Reusable UI sections and step renderers
├── hooks/            # Runtime hooks (voice session, etc.)
├── pages/            # App screens (landing/home/history/past-run)
├── store/            # Zustand store and pipeline event handlers
└── demo/             # Demo fixtures and playback utilities
```

## Notes

- The canonical app documentation lives in the root `README.md`.
