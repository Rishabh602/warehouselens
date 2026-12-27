# WarehouseLens – GenAI copilot for warehouse KPI investigation

Ask a warehouse question in plain English, such as *"Why is DC003 underperforming?"*. An LLM decides which analyses to run on the KPI data and SOP documents, the analyses run in Python, and the LLM writes an answer that uses only those results. Every answer shows the charts and data behind it. A second feature, the **DC briefing**, has three AI agents write a one-page action briefing for a chosen warehouse.

**Live demo (synthetic data):** [warehouselens.streamlit.app](https://warehouselens.streamlit.app)
*The free hosting sleeps when idle. Click "wake up" and wait about 30 seconds. Answers take a few seconds while the copilot runs its analyses.*

---

## The problem

Warehouse leaders track 13 KPIs across 12 distribution centres, managers, team leaders, shifts and 384 employees. Answering "what's wrong and what should we do?" means filtering dashboards, checking benchmark thresholds and looking up SOPs by hand. WarehouseLens brings these steps together in a single question.

## Example questions

| Question | What the copilot does |
|---|---|
| Which 3 warehouses have the worst overtime? | Knows lower overtime is better, ranks DCs by highest `Overtime_pct` and draws a chart |
| Why is DC003 underperforming? | Checks DC003 against the benchmarks for each KPI, searches the SOPs and explains the gaps with next steps, citing the source PDF |
| What is the acceptable idle time threshold? | Searches the KPI handbook and benchmark guide |
| Show overtime trend across shifts | Calculates the weekly trend per shift and draws a line chart |
| Which team leader has the most anomalies? | Counts benchmark breaches across all monitored KPIs |
| *Show me employee bank account details* | Blocked by the guardrail before it reaches the LLM |

## How it works – the copilot (LangGraph)

```mermaid
flowchart LR
    Q[User question] --> G{Guardrail}
    G -- blocked --> X[Polite refusal]
    G --> L["LLM (OpenAI or OpenRouter)"]
    L -- "tool call, e.g. worst_performers(Overtime_pct, DC_ID, 3)" --> T[Tool registry]
    T --> E["Analytics engines (pandas)<br/>KPI · benchmark · anomaly · recommendation"]
    T --> R["SOP search (RAG)<br/>MiniLM embeddings + Chroma"]
    E -- result table --> L
    R -- source passages --> L
    L -- grounded answer --> UI[Streamlit: answer, charts, data behind it]
```

1. **Guardrail:** `validate_question` blocks sensitive requests, such as passwords or personal data, before they reach the LLM.
2. **Function calling:** the LLM receives the question plus descriptions of 9 tools, whose allowed KPI and level names are fixed lists. It replies with the tools it wants to run, not with numbers.
3. **Python does the analysis:** each tool calls a tested pandas engine. Business rules, such as benchmark thresholds and recommended actions, live in CSV files that analysts can edit.
4. **A grounded answer:** the tool results go back to the LLM, which writes a short answer using only those numbers. If it forgets to name the SOP source, the code adds it.
5. **The loop is a LangGraph state graph** (`src/copilot.py`): `guardrail → agent ⇄ tools → answer`, with a `give_up` node after 4 LLM calls. The state carries the messages, every tool call with its result, and the round count.
6. **Transparency:** the app shows the answer, a chart for each result that suits one, and every tool call with its data.

## How it works – the DC briefing (CrewAI)

```mermaid
flowchart LR
    P["Python: rank the DC's KPI problems<br/>severity = gap ÷ distance target→critical"] --> A[Performance Analyst agent]
    A -- top 3 problems with numbers --> S[SOP Advisor agent]
    S -- "search_sop: actions, owners, source PDFs" --> W[Briefing Writer agent]
    A --> W
    W --> B[One-page briefing + each agent's output + the KPI facts]
```

A sequential CrewAI crew with three roles. Python chooses and ranks the problems; the agents report, look up the SOP actions and write. They are told not to re-rank, and not to invent owners ("owner not specified in SOP" instead). CrewAI is loaded only when a briefing is requested, because importing it takes about 15 seconds.

## How it works – the agent network (prototype)

```mermaid
flowchart LR
    R[Request] --> G[Guardrail] --> O{Orchestrator}
    O -->|question| C[Copilot agent]
    O -->|briefing| B[Briefing crew]
    O -->|fix| I[Investigator] --> A[Action agent] --> H{Manager approves?}
    H --> L[(Decision log)]
    O -->|unsure| Q[Ask the user]
```

- The orchestrator is a LangGraph graph. The LLM picks the route; code reads the warehouse ID and checks it exists.
- The action agent cannot invent actions: Python picks the problem, the action and owner come from `recommendation_rules.csv`, possible causes come from the SOP documents, and the LLM only chooses which of them to check first.
- Problems without an action rule are listed, not filled in.
- Nothing is logged until a person clicks, and nothing is sent. The log is a local CSV (not permanent on Streamlit Cloud); paused proposals are held in memory.
- Offline tests with stand-in AI calls: `python tests/test_orchestrator.py`. They test the flow, not how well the LLM routes.

## Design choices

- **The LLM never calculates.** It chooses the analysis and explains the result, while pandas produces every figure, so the numbers are exact and can be traced.
- **The right framework for each job.** The copilot is one agent in a loop, so LangGraph models it as an explicit graph with typed state: every step is visible and testable. The briefing is a fixed hand-off between specialised roles, which is what CrewAI is built for.
- **Rules in code, not in prompts.** When the LLM got a rule wrong (KPI direction, ranking problems), the rule moved into Python: `best_performers`/`worst_performers` apply each KPI's direction, and the briefing receives problems already ranked.
- **The provider is a setting.** With `OPENAI_API_KEY` set, the app uses OpenAI `gpt-4o-mini`. Otherwise it uses free models through OpenRouter's OpenAI-compatible API, with an automatic fallback model. Both use one OpenAI SDK client with a 60-second timeout and one retry. Adding Azure OpenAI or another provider means changing the `base_url` and the model name.
- **Local embeddings.** Chroma's built-in MiniLM model is free and private, and it runs the same way locally and in the cloud.

## Tech stack

Python · OpenAI SDK (OpenAI or OpenRouter) · function calling · LangGraph · CrewAI · RAG (LangChain loaders and splitters, ChromaDB, MiniLM embeddings) · pandas · Plotly · Streamlit

## Project structure

```
app/streamlit_app.py        Web app: dashboard, "Ask the Copilot", DC briefing
src/copilot.py              Tool descriptions, system prompt, LangGraph tool-calling graph
src/briefing_crew.py        CrewAI crew: analyst, SOP advisor, writer
src/llm_engine.py           LLM client: OpenAI or OpenRouter (model, fallback, timeout)
src/tool_engine.py          Tool registry: engine functions exposed to the LLM
src/kpi_engine.py           KPI averages, top/bottom, compare, weekly trend
src/benchmark_engine.py     World Class / On Target / Warning / Critical vs thresholds
src/anomaly_engine.py       Benchmark breaches per entity
src/recommendation_engine.py  Breach → recommended action + owner (rules CSV)
src/rag_engine.py           PDF → chunks → embeddings → Chroma → retrieval
src/quality_engine.py       Guardrail
src/data_loader.py          Cached CSV loading
datasets/                   Synthetic KPI data (25,550 rows), benchmarks, rules, SOP PDFs
eval/run_eval.py            20 test cases, scored automatically; results.csv, history.csv
```

## Run it locally

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env
# add an OpenAI key, or a free key from https://openrouter.ai/keys, to .env
streamlit run app/streamlit_app.py
```

The dashboard works without a key, but the copilot needs one. On first use, the SOP index is built automatically, which includes a one-time download of the small embedding model (80 MB).

## Data

All data is **synthetic**: a 2025 fact table with one row per employee per day across 12 DCs in Benelux and DACH, KPI benchmark thresholds, recommendation rules, and four SOP and handbook PDFs. No real company data is used.

## Status and next steps

- [x] LLM function calling with grounded answers, SOP retrieval and a guardrail
- [x] Evaluation: 20 test cases (rankings incl. KPI direction, comparisons, benchmarks, anomalies, trends, SOP retrieval, guardrail, off-topic). Expected answers are computed from the analytics engines and scored automatically: **20/20 pass on `gpt-4o-mini`, about 2.5 s per question**. The first run scored 17/20 and exposed two prompt gaps and a duplicated SOP index, all fixed. Run it with `python eval/run_eval.py`; results go to `eval/results.csv` and `eval/history.csv`.
- [x] Time study: average warehouse issue assessment time about 50% lower across 20 test cases (18 compared, 2 safety tests excluded). Copilot answer times and manual time (dashboard + SOP PDFs, about 2 minutes per question) were timed; answer-checking time is estimated at 1 minute. Synthetic data, not production impact.
- [x] Copilot loop on LangGraph (evaluation still 20/20) and a CrewAI multi-agent DC briefing
- [ ] A single "entity overview" tool, so broad questions need fewer tool calls
