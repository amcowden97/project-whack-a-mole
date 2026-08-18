from typing import Any, Protocol


class AIProvider(Protocol):
    name: str
    def generate(self, prompt_name: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]: ...


class UnavailableProvider:
    name = "unavailable"

    def generate(self, prompt_name: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("AI provider is unavailable")


class RuleBasedProvider:
    """Provider-compatible fallback; the service owns factual calculations."""
    name = "rules"

    def generate(self, prompt_name: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        if prompt_name == "daily_briefing":
            health = payload["home_health"]
            count = len(payload["allowed_actions"])
            hour = payload.get("context", {}).get("hour", 8)
            timing = "this morning" if hour < 12 else "when it suits you today"
            return {"summary": (
                f"Your home is in a good rhythm—keep it comfortable with one small step {timing}."
                if health >= 75 else
                f"A focused start will help: {count} realistic action{'s' if count != 1 else ''} can move things forward {timing}."
            )}
        if prompt_name == "weekly_report":
            count = payload["completed_count"]
            return {"summary": f"You completed {count} maintenance action{'s' if count != 1 else ''} this week. Build on that progress with a manageable next focus."}
        return {}


class ChainedProvider:
    """Tries local/cloud providers in order and always permits a rules fallback."""
    def __init__(self, *providers: AIProvider) -> None:
        self.providers = providers or (RuleBasedProvider(),)
        self.name = "chain"

    def generate(self, prompt_name: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        for provider in self.providers:
            try:
                result = provider.generate(prompt_name, prompt, payload)
                if isinstance(result, dict):
                    return {**result, "_provider": provider.name}
            except Exception:
                continue
        return {**RuleBasedProvider().generate(prompt_name, prompt, payload), "_provider": "rules"}
