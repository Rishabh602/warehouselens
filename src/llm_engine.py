# Import os to read environment variables
import os

# Import dotenv to load values from the .env file
from dotenv import load_dotenv

# OpenAI and OpenRouter speak the same API, so one OpenAI SDK client serves both
from openai import OpenAI


# Load environment variables from .env file
load_dotenv()


# Provider is a setting, not code: an OpenAI key wins, otherwise OpenRouter's free models
# (.env locally, Streamlit secrets in the cloud)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
USE_OPENAI = bool(OPENAI_API_KEY)
PROVIDER = "OpenAI" if USE_OPENAI else "OpenRouter"

if USE_OPENAI:
    API_KEY = OPENAI_API_KEY
    BASE_URL = "https://api.openai.com/v1"
    DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
else:
    API_KEY = OPENROUTER_API_KEY
    BASE_URL = "https://openrouter.ai/api/v1"
    # Free models on OpenRouter come and go, so the model is a setting too
    DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3.5-super-vl:free")

# OpenRouter only: backup if the main model is busy (its router picks any free model that is up)
FALLBACK_MODEL = "openrouter/free"


# Create one reusable client
# ("missing" placeholder lets the dashboard load without a key; chat() then explains the problem)
client = OpenAI(
    base_url=BASE_URL,
    api_key=API_KEY or "missing",
    # Fail after 60s (one retry) instead of the SDK default of 10 minutes
    timeout=60,
    max_retries=1
)


# Send a full conversation (and optionally the list of tools) and return the model's message
def chat(messages, tools=None, model=None, temperature=0):
    if not API_KEY:
        raise ValueError("No API key. Add OPENAI_API_KEY or OPENROUTER_API_KEY to .env (local) or Streamlit secrets (cloud).")

    response = client.chat.completions.create(
        model=model or DEFAULT_MODEL,
        messages=messages,
        temperature=temperature,
        **({"tools": tools} if tools else {}),
        # OpenRouter-specific: try these models in order if one is rate-limited or down (OpenAI would reject it)
        **({} if USE_OPENAI else {"extra_body": {"models": [model or DEFAULT_MODEL, FALLBACK_MODEL]}})
    )

    # The message holds either text (content) or tool requests (tool_calls)
    return response.choices[0].message


# Simple one-question helper
def get_llm_response(prompt, model=None, temperature=0):
    return chat([{"role": "user", "content": prompt}], model=model, temperature=temperature).content


# Run quick test only when this file is executed directly
if __name__ == "__main__":
    # Test simple model response
    print(f"Provider: {PROVIDER}, model: {DEFAULT_MODEL}")
    answer = get_llm_response(
        prompt="Explain in one sentence what a warehouse KPI is."
    )

    # Print model answer
    print(answer)
