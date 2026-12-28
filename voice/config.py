"""All settings, defined once. The app builds its settings page from `describe()`.

Values live in voice_config.json. Missing keys use the defaults below, and keys that no longer exist are ignored.
"""
import json
import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from voice import platforms

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "voice_config.json"

GROUPS = {
    "conversation": "Conversation",
    "voice": "Voice",
    "audio": "Audio devices",
    "recognition": "Speech recognition",
    "claude": "Claude",
    "memory": "Memory",
    "projects": "Projects",
    "agents": "Agents",
    "screen": "Screen",
}


# Exact versions, so the settings page always shows which model runs. Add new ones here.
MODELS = [{"value": v, "label": n} for v, n in (
    ("claude-haiku-4-5", "Haiku 4.5"), ("claude-haiku-5-5", "Haiku 5.5"),
    ("claude-sonnet-5", "Sonnet 5.0"), ("claude-sonnet-5-5", "Sonnet 5.5"),
    ("claude-opus-5", "Opus 5.0"), ("claude-opus-5-5", "Opus 5.5"))]
# A gateway or cloud provider has its own names, such as my-team/claude-sonnet or an ARN. Never starts like an option.
CUSTOM_MODEL = re.compile(r"[A-Za-z0-9_][^\s\"'`<>|&;$%^*?\\]{0,199}")
# Older settings files hold a family name. Each becomes the version that name ran when this changed.
OLD_MODELS = {"haiku": "claude-haiku-4-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}


def setting(default: Any, group: str, label: str, kind: str, help: str = "", applies: str = "now", **extra) -> Any:
    """kind: bool, number, text, choice or list (of text).

    applies: "now", or "next_call" if a running call keeps the old value.
    custom: a choice that also takes a model name that is not in its options.
    where: a function that says whether the setting exists on this system. If not, it is not shown.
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
        None, "audio", "Microphone", "choice", f"Empty means the {platforms.name()} default.", "next_call", options="input_devices")
    output_device: str | None = setting(
        None, "audio", "Speakers", "choice", f"Empty means the {platforms.name()} default.", "next_call", options="output_devices")

    vocabulary: list[str] = setting(
        [], "recognition", "Words to listen for", "list", "Names the app tends to mishear. Project names are added for you.")
    language: str = setting("en", "recognition", "Language you speak", "choice", options=[
        {"value": v, "label": n} for v, n in (("en", "English"), ("es", "Spanish"), ("fr", "French"), ("it", "Italian"),
                                              ("pt", "Portuguese"), ("hi", "Hindi"), ("ja", "Japanese"), ("zh", "Chinese"))])

    model: str = setting(
        "claude-sonnet-5-5", "claude", "Model for the conversation", "choice",
        "With a gateway or another provider, choose Other and type the model name it uses. haiku, sonnet and opus also work: "
        "they follow your ANTHROPIC_DEFAULT_ settings.", "next_call", options=MODELS, custom=True)
    message_model: str = setting(
        "haiku", "claude", "Model that delivers messages", "choice",
        "A small, quick model that only passes your words to a session. Change it if your gateway has no model for haiku.",
        options=[{"value": "haiku", "label": "Haiku (newest)"}, *MODELS], custom=True)
    effort: str = setting(
        "low", "claude", "Thinking effort", "choice", "Higher thinks longer before it speaks.", "next_call", options=[
            {"value": v, "label": v.capitalize()} for v in ("low", "medium", "high")])
    allow_web_search: bool = setting(
        True, "claude", "Let Claude search the web", "bool",
        "Turn this off if your provider or gateway does not support Claude's web search.", "next_call")
    reply_length: str = setting(
        "short", "claude", "Reply length", "choice", applies="next_call", options=[
            {"value": "short", "label": "Short"}, {"value": "medium", "label": "Medium"}, {"value": "long", "label": "Long"}])
    instructions: str = setting(
        "", "claude", "Extra instructions", "text", "Anything Claude should always know or do in calls.", "next_call",
        multiline=True)

    allow_memory: bool = setting(
        True, "memory", "Remember things between calls", "bool",
        f"Claude saves a note only when you ask it to. Your notes stay on this {platforms.computer()} and go to Claude in each "
        "call. If you turn this off, the notes are kept but not used.", "next_call")

    project_roots: list[str] = setting(
        platforms.default_project_roots(), "projects", "Project folders", "list",
        "Each folder directly inside these is a project. Folders with a Claude session count as well.", folders=True)
    hidden_folders: list[str] = setting(
        [], "projects", "Hidden folders", "list",
        "Never listed, read or spoken in a call. Includes everything inside them.", folders=True)
    private_files: list[str] = setting(
        [".env", ".env.*", "*.key", "*.pem", "*.pfx", "id_rsa*", "id_ed25519*", "*credentials*", "*secret*", ".npmrc",
         ".netrc"],
        "projects", "Private files", "list",
        "File name patterns Claude cannot read in a call. Sessions follow your own Claude settings instead.")
    recent_days: int = setting(
        14, "projects", "Recent means touched within", "number", min=1, max=90, step=1, unit="days")
    archived_days: int = setting(
        365, "projects", "Archived means untouched for", "number", min=30, max=1825, step=5, unit="days")

    allow_agents: bool = setting(
        True, "agents", "Let Claude start sessions", "bool",
        "They start as soon as you ask, with your own Claude settings and the project's.", "next_call")
    allow_messages: bool = setting(
        True, "agents", "Let Claude talk to sessions", "bool",
        "Your words are sent as soon as you ask. Updates shows exactly what was sent.", "next_call")
    start_in: str = setting(
        "terminal", "agents", "Where new sessions go", "choice",
        "Desktop sessions also start in the background, so you can talk to them, and open in the desktop app when they "
        "finish. You can ask for either one in a call.", options=[
            {"value": "terminal", "label": "Terminal (claude agents)"}, {"value": "desktop", "label": "Claude desktop app"}], where=platforms.desktop_app)
    session_model: str | None = setting(
        None, "agents", "Model for new sessions", "choice",
        options=[{"value": None, "label": "As in your Claude settings"}, *MODELS], custom=True)
    alerts: str = setting(
        "calls", "agents", "When a session finishes, gets stuck or replies", "choice",
        "Always listed under Updates. In a call, the app waits until nobody is talking.", options=[
            {"value": "show", "label": "Only show it"}, {"value": "calls", "label": "Say it during calls"},
            {"value": "always", "label": "Always say it, even without a call"}])
    alert_after_seconds: int = setting(
        60, "agents", "Report finished work that took at least", "number",
        "Keeps quick back-and-forth from being announced. Sessions started here are always reported.", min=0, max=1800, step=10, unit="s")
    refresh_seconds: int = setting(
        10, "agents", "Refresh the agents list every", "number", min=3, max=120, step=1, unit="s")

    allow_screenshots: bool = setting(
        True, "screen", "Let Claude look at the screen", "bool",
        "It takes a picture when you ask it to look. The picture goes to Claude, and Updates lists each one.", "next_call",
        where=platforms.screenshots)
    private_windows: list[str] = setting(
        ["*1password*", "*bitwarden*", "*keepass*", "*lastpass*", "*dashlane*", "*proton pass*", "*nordpass*",
         "*authenticator*", "*password*", "credentialuibroker", "*inprivate*", "*private browsing*"],
        "screen", "Private windows", "list",
        "Window titles or program names Claude never sees or hears about. In a picture of the whole screen they are black.",
        where=platforms.screenshots)

    @property
    def can_see_screen(self) -> bool:
        return self.allow_screenshots and platforms.screenshots()

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> "Config":
        if not path.exists():
            return cls()
        config = cls()
        values = json.loads(path.read_text(encoding="utf-8"))
        if "model" in values and "message_model" not in values:  # written before "sonnet" could be chosen on purpose
            values["model"] = OLD_MODELS.get(values["model"], values["model"])
        known = {f.name for f in fields(cls)}
        config.update({name: value for name, value in values.items() if name in known})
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
            if (where := meta.pop("where", None)) and not where():
                continue
            if isinstance(meta.get("options"), str):
                meta["options"] = (options or {}).get(meta["options"], [])
            default = f.default_factory() if callable(f.default_factory) else f.default
            groups[group]["fields"].append(
                {"key": f.name, "value": getattr(self, f.name), "default": default, **meta})
        return [g for g in groups.values() if g["fields"]]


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
        if meta.get("custom") and isinstance(value, str) and CUSTOM_MODEL.fullmatch(value.strip()):
            return value.strip()
        if isinstance(meta["options"], list) and value not in [o["value"] for o in meta["options"]]:
            if meta.get("custom") and value:
                raise ValueError(f"{label}: {value!r} is not a model name")
            raise ValueError(f"{label}: {value!r} is not an option")
        return value or f.default
    if kind == "list" and isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [v.strip() for v in value if v.strip()]
    raise ValueError(f"{label}: {value!r} is not a valid value")
