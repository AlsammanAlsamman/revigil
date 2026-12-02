"""ChatGPT (OpenAI) and DeepSeek through the official OpenAI Python SDK (pip install "revigil[cloud]").

DeepSeek's API is OpenAI-compatible (base_url https://api.deepseek.com). It supports JSON mode
but not JSON schemas, so the schema is given in the prompt there.
Only ever called through cloud.chat(), which refuses without the reviewer's per-article consent.
"""
import json
import time

import openai

from .cloud import PROVIDERS


def _client(provider: str, key: str) -> openai.OpenAI:
    return openai.OpenAI(api_key=key, base_url=PROVIDERS[provider].get("base_url"), max_retries=3, timeout=600.0)


def list_models(provider: str, key: str) -> list:
    return sorted(m.id for m in _client(provider, key).models.list())


def _strict(schema: dict) -> dict:
    if not isinstance(schema, dict):
        return schema
    s = dict(schema)
    if s.get("type") == "object":
        props = {k: _strict(v) for k, v in (s.get("properties") or {}).items()}
        s.update(properties=props, required=list(props), additionalProperties=False)
    if s.get("type") == "array" and "items" in s:
        s["items"] = _strict(s["items"])
    return s


def chat(provider: str, key: str, model: str, system: str, prompt: str, schema: dict | None = None) -> dict:
    name = PROVIDERS[provider]["name"]
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    kwargs = {"model": model, "messages": msgs, "max_completion_tokens": 8000}
    if schema and provider == "openai":
        kwargs["response_format"] = {"type": "json_schema",
                                     "json_schema": {"name": "result", "schema": _strict(schema), "strict": True}}
    elif schema:
        msgs[1]["content"] = (prompt + "\n\nAnswer with one JSON object only, matching this JSON schema:\n"
                              + json.dumps(schema))
        kwargs["response_format"] = {"type": "json_object"}
        kwargs["max_tokens"] = kwargs.pop("max_completion_tokens")
    t = time.time()
    try:
        r = _client(provider, key).chat.completions.create(**kwargs)
    except openai.AuthenticationError:
        raise RuntimeError(f"{name} rejected the API key: check it in Settings → Cloud AI")
    except openai.NotFoundError:
        raise RuntimeError(f"{name} does not know the model '{model}': use \"List models\" in Settings → Cloud AI")
    except openai.RateLimitError:
        raise RuntimeError(f"{name} rate limit or credit exhausted: check your balance, or wait and run again")
    except openai.BadRequestError as e:
        raise RuntimeError(f"{name} rejected the request: {getattr(e, 'message', e)}")
    except openai.APIStatusError as e:
        raise RuntimeError(f"{name} API error {e.status_code}")
    except openai.APIConnectionError:
        raise RuntimeError(f"could not reach the {name} API (network)")
    text = (r.choices[0].message.content or "") if r.choices else ""
    out = {"seconds": round(time.time() - t, 1), "tokens": getattr(r.usage, "completion_tokens", None),
           "tokens_per_s": None, "provider": provider, "model_used": r.model}
    if schema:
        try:
            out["json"] = json.loads(text)
        except ValueError:
            out["json"], out["raw"] = None, text[:2000]
    else:
        out["text"] = text
    return out
