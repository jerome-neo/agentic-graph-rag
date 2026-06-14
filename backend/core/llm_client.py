from __future__ import annotations

import logging

import dotenv
from dotenv import load_dotenv
from openai import OpenAI
from backend.core.config import get_settings

logger = logging.getLogger(__name__)

def get_llm_client() -> tuple[OpenAI, str]:
    """
    Get unified OpenAI client and the active model name.
    
    If an OpenAI API key is set, and either:
      1. use_local_llm is False, OR
      2. the model starts with 'gpt' or 'o1'
    Then we configure the client to communicate with the OpenAI API.
    
    Otherwise, we configure the client to communicate with the local Ollama
    OpenAI-compatible /v1 endpoint.
    
    Returns:
        tuple[OpenAI, str]: (client_instance, model_name)
    """
    settings = get_settings()
    api_key = settings.openai_api_key
    model = settings.llm_model

    # Check if we should use OpenAI API
    is_openai_model = model.lower().startswith(("gpt-", "o1-", "o3-"))
    use_openai = bool(api_key) and (not settings.use_local_llm or is_openai_model)

    if use_openai:
        logger.info("Initializing OpenAI API client for model: %s", model)
        client = OpenAI(api_key=api_key)
        return client, model
    else:
        # Build local Ollama url ending with /v1
        base_url = settings.llm_url
        if not base_url.endswith("/v1"):
            base_url = f"{base_url.rstrip('/')}/v1"
        
        logger.info("Initializing local Ollama client at %s for model: %s", base_url, model)
        client = OpenAI(base_url=base_url, api_key="ollama")
        return client, model