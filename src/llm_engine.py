# Import os to read environment variables
import os

# Import dotenv to load values from the .env file
from dotenv import load_dotenv

# OpenRouter speaks the same API as OpenAI, so the OpenAI SDK works unchanged
from openai import OpenAI


# Load environment variables from .env file
load_dotenv()


# Read OpenRouter API key from environment (.env locally, Streamlit secrets in the cloud)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

# Model is a setting, not code: free models on OpenRouter come and go
DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3.5-super-vl:free")

# Backup if the main model is busy: OpenRouter's router picks any free model that is up
FALLBACK_MODEL = "openrouter/free"


# Create reusable client pointed at OpenRouter instead of OpenAI
# ("missing" placeholder lets the dashboard load without a key; chat() then explains the problem)
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY or "missing",
    # Free models sometimes stall; fail after 60s (one retry) instead of the SDK default of 10 minutes
    timeout=60,
    max_retries=1
)


# Send a full conversation (and optionally the list of tools) and return the model's message
def chat(messages, tools=None, model=None, temperature=0):
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY is missing. Add it to .env (local) or Streamlit secrets (cloud).")

    response = client.chat.completions.create(
        model=model or DEFAULT_MODEL,
        messages=messages,
        temperature=temperature,
        **({"tools": tools} if tools else {}),
        # OpenRouter-specific: try these models in order if one is rate-limited or down
        extra_body={"models": [model or DEFAULT_MODEL, FALLBACK_MODEL]}
    )

    # The message holds either text (content) or tool requests (tool_calls)
    return response.choices[0].message


# Simple one-question helper
def get_llm_response(prompt, model=None, temperature=0):
    return chat([{"role": "user", "content": prompt}], model=model, temperature=temperature).content


# Run quick test only when this file is executed directly
if __name__ == "__main__":
    # Test simple model response
    print(f"Model: {DEFAULT_MODEL}")
    answer = get_llm_response(
        prompt="Explain in one sentence what a warehouse KPI is."
    )

    # Print model answer
    print(answer)
