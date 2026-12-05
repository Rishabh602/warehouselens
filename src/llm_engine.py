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


# Stop execution early if API key is missing
if not OPENROUTER_API_KEY:
    raise ValueError("OPENROUTER_API_KEY is missing. Please add it to your .env file.")


# Create reusable client pointed at OpenRouter instead of OpenAI
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY
)


# Generate response from the configured model
def get_llm_response(prompt, model=None, temperature=0):
    # Send user prompt to the chat completion API
    response = client.chat.completions.create(
        model=model or DEFAULT_MODEL,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=temperature,
        # OpenRouter-specific: try these models in order if one is rate-limited or down
        extra_body={"models": [model or DEFAULT_MODEL, FALLBACK_MODEL]}
    )

    # Return only the text response
    return response.choices[0].message.content


# Run quick test only when this file is executed directly
if __name__ == "__main__":
    # Test simple model response
    print(f"Model: {DEFAULT_MODEL}")
    answer = get_llm_response(
        prompt="Explain in one sentence what a warehouse KPI is."
    )

    # Print model answer
    print(answer)
