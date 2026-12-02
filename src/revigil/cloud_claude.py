"""Claude through the official Anthropic Python SDK (pip install "revigil[cloud]").

Only ever called through cloud.chat(), which refuses without the reviewer's per-article consent.
"""
import json
import time

import anthropic


def strict_schema(schema: dict) -> dict:
    """Structured outputs need additionalProperties: false and every property required, on every object."""
    if not isinstance(schema, dict):
        return schema
    s = dict(schema)
    if s.get("type") == "object":
        props = {k: strict_schema(v) for k, v in (s.get("properties") or {}).items()}
        s.update(properties=props, required=list(props), additionalProperties=False)
    if s.get("type") == "array" and "items" in s:
        s["items"] = strict_schema(s["items"])
    return s


def _client(key: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=key, max_retries=3, timeout=600.0)


def list_models(provider: str, key: str) -> list:
    return [m.id for m in _client(key).models.list()]


def chat(provider: str, key: str, model: str, system: str, prompt: str, schema: dict | None = None) -> dict:
    kwargs = {"model": model, "max_tokens": 16000, "system": system,
              "messages": [{"role": "user", "content": prompt}],
              "output_config": {"effort": "medium"}}
    if schema:
        kwargs["output_config"]["format"] = {"type": "json_schema", "schema": strict_schema(schema)}
    t = time.time()
    try:
        # server-side fallback: if a model declines on a safety classifier, the API retries on a fallback Claude model
        r = _client(key).beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
    except anthropic.AuthenticationError:
        raise RuntimeError("Claude rejected the API key: check it in Settings → Cloud AI")
    except anthropic.PermissionDeniedError as e:
        raise RuntimeError(f"Claude refused the request (permission): {e.message}")
    except anthropic.NotFoundError:
        raise RuntimeError(f"Claude does not know the model '{model}': choose another in Settings → Cloud AI")
    except anthropic.RateLimitError:
        raise RuntimeError("Claude rate limit reached: wait a minute and run again")
    except anthropic.BadRequestError as e:
        raise RuntimeError(f"Claude rejected the request: {e.message}")
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise RuntimeError("could not reach the Claude API (network)")
    if r.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    text = next((b.text for b in r.content if b.type == "text"), "")
    out = {"seconds": round(time.time() - t, 1), "tokens": r.usage.output_tokens, "tokens_per_s": None,
           "provider": provider, "model_used": r.model}
    if schema:
        try:
            out["json"] = json.loads(text)
        except ValueError:
            out["json"], out["raw"] = None, text[:2000]
    else:
        out["text"] = text
    return out
