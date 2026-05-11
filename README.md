# Mesa

Winner HackHayward 
Link: https://devpost.com/software/mesa

Enter a company URL and generate a complete AI marketing pipeline.

Mesa is a multi-agent marketing system that turns one company URL into:
- market and competitor research
- brand profile and positioning
- audience segments
- content strategy and calendar
- sales outreach assets
- paid ad copy and optional ad visuals

## What You Are Building

Mesa is an orchestration layer around specialized AI agents. The product goal is to give founders and growth teams a "one-click strategy engine" that can go from discovery to campaign-ready assets in a single run.

At a high level:
1. User submits a company URL.
2. Backend runs 6 LangGraph agents in sequence.
3. Each agent writes outputs to shared run context in ChromaDB.
4. Frontend receives streaming updates over SSE.
5. User reviews outputs step-by-step in a guided UI and can trigger follow-up actions (voice and ads).

## Agent Pipeline

| Step | Agent | Primary Output |
|------|-------|----------------|
| 0 | Research Scout | Dossier, category, competitors, AEO analysis |
| 1 | Profile Creator | Brand DNA, positioning, core messaging |
| 2 | Audience Identifier | Synthetic ICP segments and buying signals |
| 3 | Content Strategist | Multi-channel content plan and 30-day calendar |
| 4 | Sales Agent | Email/LinkedIn sequences and lead scoring plan |
| 5 | Ad Creative Generator | Channel-specific ad copy and variants |

## Architecture

```mermaid
flowchart TB
    subgraph FE["Frontend (React + TypeScript + Zustand)"]
        Landing["Landing / Home"]
        Wizard["Wizard + Timeline Views"]
        History["Past Runs / History Views"]
        VoicePanel["Voice Agent Panel"]
        Store["useMesaStore"]
    end

    subgraph BE["Backend (FastAPI + LangGraph)"]
        API["main.py API routes + SSE"]
        Graph["graph.py StateGraph"]
        Agents["agents/agent_0..5 + agent_voice"]
        Chroma["chroma_db.py"]
        Leads["leads_db.py (SQLite)"]
        LLM["llm.py + llm_config.py"]
    end

    subgraph Ext["External Services"]
        OpenAI["OpenAI"]
        Gemini["Gemini"]
        Tavily["Tavily"]
        Firecrawl["Firecrawl"]
        ElevenLabs["ElevenLabs"]
    end

    Landing -->|"POST /pipeline/start"| API
    API -->|"SSE events"| Store
    Store --> Wizard
    Store --> History
    Wizard --> VoicePanel

    API --> Graph
    Graph --> Agents
    Agents --> Chroma
    API --> Leads
    Agents --> LLM
    Agents --> Tavily
    Agents --> Firecrawl
    LLM --> OpenAI
    LLM --> Gemini
    API --> ElevenLabs
```

### Runtime Data Flow

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant API as FastAPI
    participant G as LangGraph
    participant C as ChromaDB
    participant M as LLM Router

    U->>FE: Submit company URL
    FE->>API: POST /pipeline/start
    API->>G: Start graph with MesaState

    loop Agent 0 -> Agent 5
        G->>C: Read prior run context
        G->>M: Generate structured output
        M-->>G: Model response
        G->>C: Persist agent output
        G-->>API: State update
        API-->>FE: SSE event
    end

    API-->>FE: pipeline_complete
    FE-->>U: Render summary + per-step outputs
```

## Tech Stack

| Layer | Tools |
|------|-------|
| Orchestration | LangGraph `StateGraph` |
| Backend API | FastAPI + SSE |
| LLM routing | LiteLLM/OpenAI + Gemini fallback |
| Context storage | ChromaDB |
| Lead persistence | SQLite (`mesa.db`) via `leads_db.py` |
| Frontend | React, TypeScript, Vite, Zustand |
| Research inputs | Tavily, Firecrawl |
| Voice | ElevenLabs conversational API |

## Repository Structure

```text
mesa/
├── backend/
│   ├── agents/
│   │   ├── agent_0_research/
│   │   ├── agent_1_profile/
│   │   ├── agent_2_audience/
│   │   ├── agent_3_content/
│   │   ├── agent_4_sales/
│   │   ├── agent_5_ads/
│   │   └── agent_voice/
│   ├── main.py
│   ├── graph.py
│   ├── state.py
│   ├── chroma_db.py
│   ├── leads_db.py
│   ├── llm.py
│   ├── llm_config.py
│   └── logging_config.py
├── frontend/
│   ├── src/components/
│   ├── src/pages/
│   ├── src/store/useMesaStore.ts
│   └── src/demo/
└── README.md
```

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/pipeline/start` | Start full agent pipeline and stream events |
| `POST` | `/ads/{run_id}/generate-image` | Generate ad image variant |
| `GET` | `/voice/setup-check` | Validate ElevenLabs setup |
| `POST` | `/voice/session` | Build session-specific prompt and return conversation token |
| `GET` | `/voice/transcript/{conversation_id}` | Fetch voice transcript |
| `GET` | `/health` | Health check |

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+
- [uv](https://docs.astral.sh/uv/)
- API keys for OpenAI, Gemini, Tavily, Firecrawl

### Backend

```bash
cd backend
cp .env.example .env
uv sync
uv run uvicorn main:app --host 0.0.0.0 --port 8001
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Environment Variables

```env
DATABASE_URL=

# Google Gemini (alternative provider with generous free tier)
GEMINI_API_KEY=

# Ollama (optional - for local/offline models)
OLLAMA_BASE_URL=

# Perplexity
PERPLEXITY_API_KEY=

TAVILY_API_KEY=
FIRECRAWL_API_KEY=

# ============================================================================
# Optional Services
# ============================================================================
ELEVENLABS_API_KEY=
ELEVENLABS_AGENT_ID=
ELEVENLABS_VOICE_ID=
DEMO_MODE=live
EMBEDDING_DEVICE=auto

LOG_LEVEL=INFO
LITELLM_DEBUG=true
LITELLM_LOG='DEBUG'
```

## Current Status

Mesa is actively evolving with:
- run history and past-run review pages
- improved voice session setup with dynamic agent prompts
- stricter schema-driven outputs in later pipeline stages
- expanded test coverage per-agent
