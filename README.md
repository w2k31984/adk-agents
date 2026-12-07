# Support Multi-Agent System (ADK)

A comprehensive multi-agent support system built with the Google Agent Development Kit (ADK). This project leverages large language models (LLMs) to automatically route, diagnose, and resolve user support queries. When human intervention is required, the system automatically creates support tickets and routes them to the appropriate external system based on the issue category.

## Guided tutorial (paso a paso)

Sigue el codelab completo del proyecto aquí:

**https://remarkable-blini-28964d.netlify.app/#step-1**

## Architecture

The system utilizes a hierarchy of specialized agents to ensure accurate responses and clean separation of concerns:

*   **Root / Triage Agent**: The entry point for all queries. It analyzes the user's intent and routes the conversation to the correct specialized sub-agent.
*   **Technical Support Agent**: Handles software issues, code errors, and performance bugs.
*   **Billing Support Agent**: Manages inquiries about invoices, subscriptions, payments, and refunds.

### The Ticket System (Strategy Pattern)

When an agent cannot resolve an issue autonomously, it utilizes the `create_ticket` tool. This tool implements the **Strategy Pattern** to dynamically route tickets to different tracking systems based on the `category`:

1.  **Technical Tickets (`category: technical`)**: Routed to **GitHub Issues** via the GitHub REST API. This ensures developers can track bugs in their natural workflow.
2.  **Billing Tickets (`category: billing`)**: Routed to a **Google Spreadsheet** via the Google Sheets API. This ensures non-technical staff and administrators can manage administrative tasks easily.

The architecture is highly extensible. To add a new provider (e.g., Jira or Zendesk), you simply implement the `TicketProvider` protocol and register it in the `TicketManager`.

### Memory Integration

The system integrates with the ADK's `InMemoryMemoryService`. Every ticket creation attempt generates a `MemoryEntry` that is asynchronously stored in the system. This provides the agent with persistent historical context about the operations it has performed during a session.

## Prerequisites & Setup

### 1. Ollama (local LLM)

The agents run against **Ollama** via LiteLLM (`ollama_chat/...`). No Gemini/OpenCode required.

1. Install and start [Ollama](https://ollama.com/).
2. Pull at least one model with **tools** support, for example:

```bash
ollama pull qwen2.5-coder-3b-64k:latest
# optional fallbacks
ollama pull qwen2.5-coder:7b
ollama pull qwen3:4b
```

3. Confirm the server is up:

```bash
ollama list
curl http://127.0.0.1:11434/api/tags
```

### 2. Environment Variables

Create a `.env` file in the project root:

```env
# Local Ollama
OLLAMA_API_BASE=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5-coder-3b-64k:latest
OLLAMA_FALLBACK_MODELS=qwen2.5-coder:7b,qwen3:4b

# GitHub (technical tickets)
GITHUB_TOKEN=your_github_personal_access_token
GITHUB_REPO=your_github_username/your_repository_name

# Google Sheets (billing tickets)
GOOGLE_SHEET_ID=your_google_spreadsheet_id
```

### 3. Google Cloud Service Account

For the Google Sheets integration to work, you must provide a Service Account JSON key:

1. Go to the Google Cloud Console.
2. Enable the **Google Sheets API**.
3. Create a Service Account and download the JSON key.
4. Rename the file to `google_credentials.json` and place it in the root of the project.
5. **Important:** Share your target Google Spreadsheet with the email address found inside the `google_credentials.json` file (give it Editor access).

### 4. Installation

Python 3.10+ required.

```bash
cd multi-agent-support
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## How to run the agent

### Start the ADK web UI

From the project root, with the venv active and Ollama running:

```bash
cd multi-agent-support
source .venv/bin/activate

export PYTHONPATH=src
export OLLAMA_API_BASE=http://127.0.0.1:11434

adk web src
```

Then open **http://127.0.0.1:8000**.

### In the UI

1. Select the app **`support_app`** (the full multi-agent system).
2. Do **not** pick the nested entries alone (`billing_support`, `technical_support`, `triage_agent`) unless you intentionally want a single specialist.
3. Create a session and chat in Spanish (or any language); the agents respond in Spanish.

### Quick checks

```bash
# Models available locally
ollama list

# Unit tests for the resilient Ollama model wrapper
PYTHONPATH=src python -m unittest tests.test_resilient_model -v
```

### Optional: create a ticket from Python

```python
from support_app.tools.create_ticket import create_ticket

create_ticket(
    subject="Bug in login page",
    description="The login button is unresponsive on mobile devices.",
    priority="alta",
    category="technical",
)

create_ticket(
    subject="Overcharged on last invoice",
    description="My credit card was charged twice for the monthly subscription.",
    priority="media",
    category="billing",
)
```

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| `POST /run_sse` 404 / `No root_agent found` | Restart `adk web src` and select **`support_app`**. |
| `mode='chat'` / `single_turn` error | Restart the server after pulling latest agent code (`mode="chat"` is required on root agents). |
| LiteLLM / Ollama import or model errors | Confirm `litellm==1.106.2`, `OLLAMA_API_BASE=http://127.0.0.1:11434`, and `ollama list` shows your model. |
| `address already in use` on `ollama serve` | Ollama is already running; use `ollama list` as-is. |
| Harmless `GET /v1/models` 404 in ADK logs | Ignore; something probes ADK as if it were an OpenAI endpoint. |

## Contributing

When modifying the tools or agents, ensure that system prompts remain updated with any parameter changes (always use English parameters such as `subject`, `description`, `priority`, and `category`).

For new ticket providers, add them to `src/support_app/services/tickets/`.
