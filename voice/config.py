"""All settings, defined once. The app builds its settings page from `describe()`.

Values live in voice_config.json. Missing keys use the defaults below.
"""
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "voice_config.json"

GROUPS = {
    "conversation": "Conversation",
    "voice": "Voice",
    "audio": "Audio devices",
    "recognition": "Speech recognition",
    "claude": "Claude",
    "projects": "Projects",
    "agents": "Agents",
}


# Exact versions, so the settings page always shows which model runs. Add new ones here.
MODELS = [{"value": v, "label": n} for v, n in (
    ("claude-haiku-4-5", "Haiku 4.5"), ("claude-haiku-5-5", "Haiku 5.5"),
    ("claude-sonnet-5", "Sonnet 5.0"), ("claude-sonnet-5-5", "Sonnet 5.5"),
    ("claude-opus-5", "Opus 5.0"), ("claude-opus-5-5", "Opus 5.5"))]
# Older settings files hold a family name. Each becomes the version that name ran when this changed.
OLD_MODELS = {"haiku": "claude-haiku-4-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}


def setting(default: Any, group: str, label: str, kind: str, help: str = "", applies: str = "now", **extra) -> Any:
    """kind: bool, number, text, choice, list (of text) or project_rules.

    applies: "now", or "next_call" if a running call keeps the old value.
    """
    meta = {"group": group, "label": label, "type": kind, "help": help, "applies": applies, **extra}
    if isinstance(default, list):
        return field(default_factory=lambda: list(default), metadata=meta)
    return field(default=default, metadata=meta)


@dataclass
class Config:
    pause_seconds: float = setting(
        0.6, "conversation", "Pause before replying", "number",
        "How long you must be quiet before the app asks whether you have finished.", min=0.2, max=2.0, step=0.05, unit="s")
    max_pause_seconds: float = setting(
        3.0, "conversation", "Longest wait when you sound unfinished", "number",
        "If you clearly trail off, the app waits up to this long. If it is less sure, it waits less.", min=0.5, max=10.0, step=0.25, unit="s")
    finished_threshold: float = setting(
        0.5, "conversation", "How sure it must be that you finished", "number",
        "Lower replies sooner. Higher gives you more room to think.", min=0.1, max=0.95, step=0.05)
    headphones: bool = setting(
        True, "conversation", "I'm wearing headphones", "bool",
        "Lets you interrupt by speaking. Turn off for speakers, or Claude hears itself.")
    interrupt_seconds: float = setting(
        0.3, "conversation", "Speech needed to interrupt", "number",
        "Raise this if noises keep cutting Claude off.", min=0.1, max=1.5, step=0.05, unit="s")
    speech_threshold: float = setting(
        0.5, "conversation", "Speech detection level", "number",
        "Raise this in a noisy room. Lower it if quiet speech is missed.", min=0.1, max=0.95, step=0.05)

    voice: str = setting("af_heart", "voice", "Voice", "choice", options="voices")
    speech_speed: float = setting(1.1, "voice", "Speaking speed", "number", min=0.6, max=1.8, step=0.05, unit="×")
    volume: float = setting(1.0, "voice", "Volume", "number", min=0.0, max=1.5, step=0.05, unit="×")

    input_device: str | None = setting(
        None, "audio", "Microphone", "choice", "Empty means the Windows default.", "next_call", options="input_devices")
    output_device: str | None = setting(
        None, "audio", "Speakers", "choice", "Empty means the Windows default.", "next_call", options="output_devices")

    vocabulary: list[str] = setting(
        [], "recognition", "Words to listen for", "list", "Names the app tends to mishear. Project names are added for you.")
    language: str = setting("en", "recognition", "Language you speak", "choice", options=[
        {"value": v, "label": n} for v, n in (("en", "English"), ("es", "Spanish"), ("fr", "French"), ("it", "Italian"),
                                              ("pt", "Portuguese"), ("hi", "Hindi"), ("ja", "Japanese"), ("zh", "Chinese"))])

    model: str = setting(
        "claude-sonnet-5-5", "claude", "Model for the conversation", "choice", applies="next_call", options=MODELS)
    effort: str = setting(
        "low", "claude", "Thinking effort", "choice", "Higher thinks longer before it speaks.", "next_call", options=[
            {"value": v, "label": v.capitalize()} for v in ("low", "medium", "high")])
    reply_length: str = setting(
        "short", "claude", "Reply length", "choice", applies="next_call", options=[
            {"value": "short", "label": "Short"}, {"value": "medium", "label": "Medium"}, {"value": "long", "label": "Long"}])
    instructions: str = setting(
        "", "claude", "Extra instructions", "text", "Anything Claude should always know or do in calls.", "next_call",
        multiline=True)

    project_roots: list[str] = setting(
        ["D:\\Projects"], "projects", "Project folders", "list",
        "Each folder directly inside these is a project. Folders with a Claude session count as well.", folders=True)
    hidden_folders: list[str] = setting(
        [], "projects", "Hidden folders", "list",
        "Never listed, read or spoken. Includes everything inside them.", folders=True)
    private_files: list[str] = setting(
        [".env", ".env.*", "*.key", "*.pem", "*.pfx", "id_rsa*", "id_ed25519*", "*credentials*", "*secret*", ".npmrc",
         ".netrc"],
        "projects", "Private files", "list", "File name patterns Claude can never read.")
    recent_days: int = setting(
        14, "projects", "Recent means touched within", "number", min=1, max=90, step=1, unit="days")
    archived_days: int = setting(
        365, "projects", "Archived means untouched for", "number", min=30, max=1825, step=5, unit="days")

    allow_agents: bool = setting(
        True, "agents", "Let Claude propose new agents", "bool",
        "Nothing starts until you approve it.", "next_call")
    allow_messages: bool = setting(
        True, "agents", "Let Claude propose messages to open sessions", "bool",
        "The app reads each message aloud. Nothing is sent until you approve it.", "next_call")
    approve_by_voice: bool = setting(
        True, "agents", "Approve by voice", "bool",
        "A clear spoken yes starts the proposed agent or sends the message. When off, only the button does.")
    alerts: str = setting(
        "calls", "agents", "When a session finishes, gets stuck or replies", "choice",
        "Always listed in the agents panel. In a call, the app waits until nobody is talking.", options=[
            {"value": "show", "label": "Only show it"}, {"value": "calls", "label": "Say it during calls"},
            {"value": "always", "label": "Always say it, even without a call"}])
    alert_after_seconds: int = setting(
        60, "agents", "Report finished work that took at least", "number",
        "Keeps quick back-and-forth in other sessions from being announced.", min=0, max=1800, step=10, unit="s")
    refresh_seconds: int = setting(
        10, "agents", "Refresh the agents list every", "number", min=3, max=120, step=1, unit="s")
    agent_model: str = setting("claude-sonnet-5-5", "agents", "Model for new agents", "choice", options=MODELS)
    project_rules: list[dict] = setting(
        [], "agents", "Projects where agents may make changes", "project_rules",
        "Agents are read-only everywhere else.")

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> "Config":
        if not path.exists():
            return cls()
        config = cls()
        values = json.loads(path.read_text(encoding="utf-8"))
        for key in ("model", "agent_model"):
            if key in values:
                values[key] = OLD_MODELS.get(values[key], values[key])
        config.update(values)
        return config

    def save(self, path: Path = CONFIG_FILE) -> None:
        part = path.with_suffix(".part")
        part.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        os.replace(part, path)

    def update(self, values: dict[str, Any]) -> None:
        """Check every value first, so a bad one changes nothing."""
        known = {f.name: f for f in fields(self)}
        checked = {}
        for name, value in values.items():
            if name not in known:
                raise ValueError(f"Unknown setting: {name}")
            checked[name] = _check(known[name], value)
        for name, value in checked.items():
            setattr(self, name, value)

    def describe(self, options: dict[str, list[dict]] | None = None) -> list[dict]:
        """Settings grouped for the app. `options` fills in lists only known at run time, such as devices."""
        groups = {key: {"id": key, "label": label, "fields": []} for key, label in GROUPS.items()}
        for f in fields(self):
            meta = dict(f.metadata)
            group = meta.pop("group")
            if isinstance(meta.get("options"), str):
                meta["options"] = (options or {}).get(meta["options"], [])
            default = f.default_factory() if callable(f.default_factory) else f.default
            groups[group]["fields"].append(
                {"key": f.name, "value": getattr(self, f.name), "default": default, **meta})
        return list(groups.values())


def _check(f, value: Any) -> Any:
    meta, label = f.metadata, f.metadata["label"]
    kind = meta["type"]
    if kind == "bool" and isinstance(value, bool):
        return value
    if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
        if not meta["min"] <= value <= meta["max"]:
            raise ValueError(f"{label} must be between {meta['min']} and {meta['max']}")
        return int(value) if isinstance(f.default, int) else float(value)
    if kind == "text" and isinstance(value, str):
        return value
    if kind == "choice" and (isinstance(value, str) or (value is None and f.default is None)):
        if isinstance(meta["options"], list) and value not in [o["value"] for o in meta["options"]]:
            raise ValueError(f"{label}: {value!r} is not an option")
        return value or f.default
    if kind == "list" and isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [v.strip() for v in value if v.strip()]
    if kind == "project_rules" and isinstance(value, list):
        for rule in value:
            if not (isinstance(rule, dict) and set(rule) == {"folder", "allowed_tools"}
                    and isinstance(rule["folder"], str) and isinstance(rule["allowed_tools"], list)
                    and all(isinstance(t, str) for t in rule["allowed_tools"])):
                raise ValueError(f"{label}: each rule needs a folder and a list of allowed tools")
        return value
    raise ValueError(f"{label}: {value!r} is not a valid value")
