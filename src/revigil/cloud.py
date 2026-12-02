"""Cloud AI providers (Claude, ChatGPT, DeepSeek): OFF by default, at the reviewer's own responsibility.

Sending an unpublished manuscript to a cloud AI service is forbidden by most journals and funders
(see data/AGREEMENT.md). Revigil allows it only when the reviewer has, for that provider,
  1. read the provider-specific warning and accepted a separate cloud agreement (typed, recorded), and
  2. saved their own API key (kept in the OS credential store, never in a file),
and then, for EACH article, confirmed that the journal allows it (typed, recorded with the article).
A call without a matching per-article consent is refused here, whatever the caller does.
Every call is logged (who, what article, which provider, how many characters) in cloud_ai_log.jsonl.
"""
import contextvars
import json
from datetime import datetime

import keyring

from .config import HOME, KEYRING_SERVICE, load_settings, log, save_settings

CLOUD_AGREEMENT_VERSION = 1
LOG = HOME / "cloud_ai_log.jsonl"
PHRASE = "I ACCEPT THE RISK"

PROVIDERS = {
    "claude": {
        "name": "Claude", "company": "Anthropic", "module": "cloud_claude",
        "default_model": "claude-opus-5-5",
        "models_hint": "claude-opus-5-5 (best), claude-sonnet-5-5 (cheaper), claude-haiku-5-5 (cheapest)",
        "key_url": "https://console.anthropic.com/settings/keys",
        "key_steps": ["Sign in at console.anthropic.com (an Anthropic API account, separate from a claude.ai subscription).",
                      "Add a payment method under Billing: the API is paid per use.",
                      "Open Settings → API keys → Create key, name it \"Revigil\", and copy it (it starts with sk-ant-).",
                      "Paste it below. Revigil stores it in your operating system's credential store."],
        "where": "Anthropic's servers (mainly in the United States).",
        "data": "Under Anthropic's commercial API terms, API inputs are not used to train models by default, and are kept "
                "for a limited period (typically up to 30 days) for safety and abuse monitoring. Check the current terms "
                "at anthropic.com/legal before relying on this.",
        "risk": "high",
        "cost": "A full manuscript reading costs roughly US$0.10–1 with Claude Opus 5.5 (less with Sonnet or Haiku).",
    },
    "openai": {
        "name": "ChatGPT", "company": "OpenAI", "module": "cloud_openai",
        "default_model": "gpt-5.5",
        "models_hint": "use \"List models\" after saving the key: OpenAI renames its models often",
        "key_url": "https://platform.openai.com/api-keys",
        "key_steps": ["Sign in at platform.openai.com (the API platform; a ChatGPT Plus subscription does not include API use).",
                      "Add credit under Settings → Billing.",
                      "Open API keys → Create new secret key, name it \"Revigil\", and copy it (it starts with sk-).",
                      "Paste it below. Revigil stores it in your operating system's credential store."],
        "where": "OpenAI's servers (mainly in the United States).",
        "data": "OpenAI states that API data is not used to train its models by default and is kept up to 30 days for "
                "abuse monitoring. This is the API, not the ChatGPT app: chats in the ChatGPT app can be used for "
                "training unless you opt out. Check openai.com/enterprise-privacy and the API data-controls page.",
        "risk": "high",
        "cost": "Costs depend on the model you choose; see openai.com/api/pricing.",
    },
    "deepseek": {
        "name": "DeepSeek", "company": "DeepSeek (Hangzhou, China)", "module": "cloud_openai",
        "base_url": "https://api.deepseek.com",
        "default_model": "deepseek-v4-flash",
        "models_hint": "use \"List models\" after saving the key: deepseek-chat and deepseek-reasoner were retired in 2026",
        "key_url": "https://platform.deepseek.com/api_keys",
        "key_steps": ["Sign in at platform.deepseek.com.",
                      "Top up your balance (the API is prepaid).",
                      "Open API keys → Create new API key, name it \"Revigil\", and copy it.",
                      "Paste it below. Revigil stores it in your operating system's credential store."],
        "where": "DeepSeek's servers in the People's Republic of China.",
        "data": "DeepSeek's privacy policy says it stores the data it collects on servers in mainland China, keeps it as "
                "long as necessary, and may use inputs to improve its services. Chinese law can require companies to "
                "share data with authorities. Many universities, companies and governments forbid DeepSeek for any "
                "confidential material. Revigil strongly advises against sending unpublished manuscripts to DeepSeek.",
        "risk": "very high",
        "cost": "Low per-token prices; see api-docs.deepseek.com/quick_start/pricing.",
    },
}

# the consent the current article run carries (set by aicheck.run after the server checked it)
CONSENT: contextvars.ContextVar = contextvars.ContextVar("revigil_cloud_consent", default=None)


def _key_name(provider: str) -> str:
    return f"ai:{provider}"


def get_key(provider: str):
    try:
        return keyring.get_password(KEYRING_SERVICE, _key_name(provider))
    except Exception:
        return None


def status(settings=None) -> dict:
    s = settings or load_settings()
    out = {}
    for p, meta in PROVIDERS.items():
        c = (s.get("cloud") or {}).get(p) or {}
        accepted = (c.get("agreement") or {}).get("version") == CLOUD_AGREEMENT_VERSION
        out[p] = {**{k: v for k, v in meta.items() if k not in ("module", "base_url")},
                  "accepted": accepted, "accepted_at": (c.get("agreement") or {}).get("at"),
                  "has_key": bool(get_key(p)), "model": c.get("model") or meta["default_model"],
                  "ready": accepted and bool(get_key(p))}
    return out


def agreement_text(provider: str) -> str:
    m = PROVIDERS[provider]
    return (f"Sending a manuscript to {m['name']} ({m['company']}) means its full text leaves your computer and is processed on "
            f"{m['where']} See below what the company does with it.\n\n"
            "Most journals and funders forbid uploading an unpublished manuscript, or any part of it, to a generative AI "
            "service: among them Elsevier, the ICMJE recommendations, the US NIH (NOT-OD-23-149) and the Science journals. "
            "Breaking a journal's confidentiality rules can end your work as a reviewer for it and can be treated as "
            "misconduct. The authors did not agree to their unpublished work being sent to an AI company.\n\n"
            f"If you go ahead, you alone are responsible. Revigil will ask you again for every article to confirm that "
            f"that journal allows it, and will record each use.")


def accept(provider: str, body: dict) -> dict:
    """Record the provider agreement and store the API key. Every condition must be met."""
    if provider not in PROVIDERS:
        raise ValueError("unknown provider")
    checks = body.get("checks") or {}
    need = ("read_warning", "journal_policies", "responsible")
    if not all(checks.get(k) is True for k in need):
        raise ValueError("tick every statement to continue")
    if str(body.get("phrase", "")).strip() != PHRASE:
        raise ValueError(f'type the sentence exactly: {PHRASE}')
    if provider == "deepseek" and checks.get("deepseek_china") is not True:
        raise ValueError("confirm that you understand the data goes to servers in China")
    key = str(body.get("api_key") or "").strip()
    if not key and not get_key(provider):
        raise ValueError("paste your API key")
    s = load_settings()
    cloud = s.setdefault("cloud", {})
    cloud[provider] = {"agreement": {"version": CLOUD_AGREEMENT_VERSION, "at": datetime.now().isoformat(timespec="seconds"),
                                     "statements": sorted(k for k, v in checks.items() if v is True)},
                       "model": str(body.get("model") or PROVIDERS[provider]["default_model"]).strip()[:80]}
    if key:
        keyring.set_password(KEYRING_SERVICE, _key_name(provider), key)
    save_settings(s)
    log(f"cloud AI: {provider} agreement v{CLOUD_AGREEMENT_VERSION} accepted")
    return status()[provider]


def set_model(provider: str, model: str) -> None:
    s = load_settings()
    c = (s.setdefault("cloud", {}).setdefault(provider, {}))
    c["model"] = str(model or PROVIDERS[provider]["default_model"]).strip()[:80]
    save_settings(s)


def remove(provider: str) -> None:
    s = load_settings()
    (s.get("cloud") or {}).pop(provider, None)
    save_settings(s)
    try:
        keyring.delete_password(KEYRING_SERVICE, _key_name(provider))
    except Exception:
        pass
    log(f"cloud AI: {provider} removed (agreement and key)")


def _client_module(provider: str):
    import importlib
    try:
        return importlib.import_module(f".{PROVIDERS[provider]['module']}", __package__)
    except ImportError as e:
        raise RuntimeError(f"the {PROVIDERS[provider]['name']} connector needs an extra package: "
                           f"pip install \"revigil[cloud]\" ({e.name})")


def list_models(provider: str) -> list:
    key = get_key(provider)
    if not key:
        raise RuntimeError("save the API key first")
    return _client_module(provider).list_models(provider, key)


# ---- the per-article consent ----
def journal_matches(typed: str, journal: str) -> bool:
    norm = lambda x: " ".join(str(x or "").lower().split())
    return bool(norm(typed)) and (norm(typed) == norm(journal) or (not norm(journal) and norm(typed) == "allowed"))


def record_consent(round_dir, article: dict, provider: str, typed: str) -> dict:
    c = {"provider": provider, "model": status().get(provider, {}).get("model", provider), "journal": article.get("journal") or "",
         "typed": typed, "at": datetime.now().isoformat(timespec="seconds"), "article": article.get("id")}
    d = round_dir / "checks"
    d.mkdir(exist_ok=True)
    with (d / "cloud_consent.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")
    return c


def chat(provider: str, model: str, system: str, prompt: str, schema: dict | None = None) -> dict:
    """One call to a cloud provider. Refused unless the run carries a consent for this provider."""
    consent = CONSENT.get()
    if not consent or consent.get("provider") != provider:
        raise PermissionError("cloud AI refused: no per-article confirmation for this provider")
    if not status()[provider]["ready"]:
        raise PermissionError(f"{PROVIDERS[provider]['name']} is not set up (agreement and API key)")
    key = get_key(provider)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "provider": provider, "model": model,
                            "article": consent.get("article"), "journal": consent.get("journal"),
                            "chars_sent": len(system) + len(prompt)}, ensure_ascii=False) + "\n")
    return _client_module(provider).chat(provider, key, model, system, prompt, schema)
