"""How every Claude process is started: which program, with which environment, and signed in to which provider.

Claude Code can use Anthropic directly, a gateway such as LiteLLM, or a cloud provider. The user sets that up with
environment variables or in the `env` block of their Claude settings. The voice conversation does not load those settings,
so what belongs to the provider is taken from them here, and nothing else. Never log a value from this module: some are
secrets.
"""
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from . import platforms
from .config import ROOT

log = logging.getLogger("voice.claude_cli")

# Names that do not start with CLAUDE always reach Claude from this process. These are also taken from the settings file.
_PROVIDER = re.compile(
    r"ANTHROPIC_\w+|AWS_\w+|GOOGLE_\w+|GCLOUD_\w+|CLOUDSDK_\w+|CLOUD_ML_\w+|VERTEX_\w+|AZURE_\w+"
    r"|(HTTPS?|NO|ALL)_PROXY|NODE_EXTRA_CA_CERTS|NODE_TLS_REJECT_UNAUTHORIZED|SSL_CERT_(FILE|DIR)|API_TIMEOUT_MS", re.I)
# Everything else that starts with CLAUDE can come from a surrounding Claude Code session, and then it must not get through.
_CLAUDE_PROVIDER = re.compile(
    r"CLAUDE_CODE_(USE_(BEDROCK|VERTEX|FOUNDRY|MANTLE|ANTHROPIC_AWS|ANTHROPIC_GOOGLE_CLOUD)|SKIP_\w+_AUTH"
    r"|API_KEY_HELPER_TTL_MS|CUSTOM_HEADERS_HELPER_TTL_MS|GATEWAY_HINT_HEADERS|EXTRA_BODY"
    r"|(ENABLE_)?GATEWAY_MODEL_DISCOVERY(_TIMEOUT_MS)?|AWS_CHAIN_RESOLVE_TIMEOUT_MS"
    r"|CLIENT_(CERT|KEY|KEY_PASSPHRASE)|CERT_STORE|PROXY_RESOLVES_HOSTS|GZIP_REQUEST_BODIES"
    r"|DISABLE_(EXPERIMENTAL_BETAS|ADAPTIVE_THINKING|STRUCTURED_OUTPUTS|ADVISOR_TOOL|NONESSENTIAL_TRAFFIC)"
    r"|ENABLE_FINE_GRAINED_TOOL_STREAMING)")
# Settings outside `env` that sign in to a provider or translate model names for it.
_KEYS = ("apiKeyHelper", "customHeadersHelper", "awsAuthRefresh", "awsCredentialExport", "gcpAuthRefresh", "modelOverrides")
_SECRET_NAME = re.compile(r"TOKEN|KEY|SECRET|PASSW|PASSPHRASE|CREDENTIAL|HEADERS", re.I)
_SECRET = re.compile(r"\bsk-[\w.-]{4,}|(?<=\bbearer )[^\s,;\"']+", re.I)


# --- the program ------------------------------------------------------------------------------------------------


def _usual_places() -> list[Path]:
    """Where installers put programs. An app that was opened from Finder does not get the PATH of the user's shell."""
    home = Path.home()
    return [home / ".local/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), home / ".claude/local",
            home / ".npm-global/bin"]


def find_claude() -> str:
    """The full path of the claude command. Raises RuntimeError with a text for the user."""
    windows = platforms.SYSTEM == "win32"
    exe = shutil.which("claude") or (None if windows else shutil.which(
        "claude", path=os.pathsep.join(str(p) for p in _usual_places())))
    if not exe:
        raise RuntimeError("The Claude Code CLI was not found on PATH.")
    if windows and not exe.lower().endswith(".exe"):
        # A .cmd shim runs through cmd.exe, which re-parses arguments. Do not pass a prompt through it.
        raise RuntimeError(f"Found {exe}, but claude.exe is needed. Install the native version of Claude Code.")
    return exe


# --- the environment --------------------------------------------------------------------------------------------


def claude_home() -> Path:
    home = os.environ.get("BRIDGE_CLAUDE_HOME") or os.environ.get("CLAUDE_CONFIG_DIR")  # the first is for tests
    return Path(home).expanduser() if home else Path.home() / ".claude"


def _settings_file() -> Path:
    return claude_home() / "settings.json"


def _user_settings() -> dict:
    """The user's Claude settings, read each time, so a change counts from the next process on."""
    path = _settings_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        log.warning("could not read the Claude settings for the provider: %s", type(error).__name__)
        return {}
    return data if isinstance(data, dict) else {}


def _settings_env(settings: dict) -> dict[str, str]:
    env = settings.get("env")
    return {k: str(v) for k, v in env.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)
            and (_PROVIDER.fullmatch(k) or _CLAUDE_PROVIDER.fullmatch(k) or k == "CLAUDE_CODE_OAUTH_TOKEN")
            } if isinstance(env, dict) else {}


def clean_env() -> dict[str, str]:
    """The environment for a Claude process: without what a surrounding Claude Code session left, and with the provider
    from the user's Claude settings. Those win, as they do in Claude Code itself."""
    kept = {k: v for k, v in os.environ.items()
            if not k.startswith("CLAUDE") or k == "CLAUDE_CONFIG_DIR" or _CLAUDE_PROVIDER.fullmatch(k)}
    return {**kept, **_settings_env(_user_settings())}


def provider_options() -> list[str]:
    """For a Claude that does not load the user's settings: the settings outside `env` that it needs to sign in.

    They go through a file, because a helper command can contain a key and other programs can see a command line."""
    settings = _user_settings()
    needed = {k: settings[k] for k in _KEYS if settings.get(k)}
    if not needed:
        return []
    path = Path(os.environ.get("BRIDGE_DATA_DIR") or ROOT / "data") / "provider-settings.json"
    text = json.dumps(needed, indent=2)
    try:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(f"{path.name}.{os.getpid()}.part")
            part.unlink(missing_ok=True)
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(part, path)
    except OSError as error:
        log.warning("could not pass on the provider settings: %s", type(error).__name__)
        return []
    return ["--settings", str(path)]


_SHELL_MARK = "__CLAUDE_VOICE_ENV__"


def adopt_login_shell() -> None:
    """On a Mac, an app opened from Finder gets neither the PATH nor the variables from the user's shell profile. Ask the
    login shell once, and take over PATH and the provider's variables. Started from a terminal, they are there already."""
    if not platforms.is_mac():
        return
    if not os.environ.get("TERM"):
        shell = os.environ.get("SHELL") or "/bin/zsh"
        output = b""
        try:
            output = subprocess.run([shell, "-ilc", f"printf '%s' {_SHELL_MARK}; /usr/bin/env -0"], capture_output=True,
                                    timeout=8, stdin=subprocess.DEVNULL, start_new_session=True).stdout
        except subprocess.TimeoutExpired as error:  # something that the profile started can keep the output open
            output = error.stdout or b""
            log.warning("the login shell did not finish")
        except OSError as error:
            log.warning("could not start the login shell: %s", type(error).__name__)
        _, mark, text = output.decode("utf-8", "replace").partition(_SHELL_MARK)
        found = dict(line.split("=", 1) for line in text.split("\0") if "=" in line) if mark else {}
        taken = [k for k in found if k not in os.environ and (
            _PROVIDER.fullmatch(k) or _CLAUDE_PROVIDER.fullmatch(k) or k == "CLAUDE_CONFIG_DIR")]
        os.environ.update({k: found[k] for k in taken})
        _add_to_path(found.get("PATH", "").split(os.pathsep), first=True)
        log.info("taken from the login shell: PATH%s", "".join(f", {k}" for k in sorted(taken)))
    _add_to_path([str(p) for p in _usual_places()])


def _add_to_path(folders: list[str], first: bool = False) -> None:
    now = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    folders = [p for p in folders if p]
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys([*folders, *now] if first else [*now, *folders]))


# --- the provider -----------------------------------------------------------------------------------------------


def provider() -> str:
    """Who Claude signs in to: "login" (the user's Claude account), "key" (Anthropic with a key), "gateway" or "cloud"."""
    env = clean_env()
    if any(k.startswith("CLAUDE_CODE_USE_") and v.strip().lower() not in ("", "0", "false", "no", "off")
           for k, v in env.items()):
        return "cloud"
    base = env.get("ANTHROPIC_BASE_URL", "").strip()
    host = (urlsplit(base if "//" in base else f"//{base}").hostname or "") if base else ""
    if host and host != "anthropic.com" and not host.endswith(".anthropic.com"):
        return "gateway"
    if env.get("ANTHROPIC_API_KEY") or env.get("ANTHROPIC_AUTH_TOKEN") or _user_settings().get("apiKeyHelper"):
        return "key"
    return "login"


def redact(text: str) -> str:
    """Take keys and tokens out of a text before it is logged or shown. Gateways repeat them in error messages."""
    for name, value in clean_env().items():
        if _SECRET_NAME.search(name) and len(value) >= 8:
            parts = [v.split(":", 1)[-1].strip() for v in value.splitlines()] if "HEADERS" in name.upper() else [value]
            for part in (p for p in parts if len(p) >= 8):
                text = text.replace(part, "[hidden]")
    return _SECRET.sub("[hidden]", text)


SIGN_IN = "Claude needs you to sign in again. Run this in a terminal, then carry on here: claude auth login"
SIGN_IN_BUSY = "Claude is still renewing its sign-in. Try again in a minute. If it keeps happening, run: claude auth login"
NO_GATEWAY = ("Do you use a gateway? Then signing in does not help. This app found no gateway in {file} or in your shell profile. Put "
              "its address and key in the env block of that file, then carry on here.")
SIGN_IN_GATEWAY = ("Your Claude gateway did not accept the sign-in. Check ANTHROPIC_AUTH_TOKEN, ANTHROPIC_API_KEY or apiKeyHelper "
                   "in your Claude settings, then carry on here.")
SIGN_IN_KEY = ("Anthropic did not accept your API key. Check ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or apiKeyHelper in your "
               "Claude settings, then carry on here.")
SIGN_IN_CLOUD = ("Your cloud provider did not accept the sign-in. Renew it the way you do for the claude command, then carry on "
                 "here.")
UNREACHABLE = "Claude cannot reach your provider. Check the network or VPN, and the address in your Claude settings."
REFUSED = ("Your provider did not accept the key, or the key may not use this model. Check the key in your Claude settings, and "
           "the model under Settings, Claude. Then carry on here.")
NO_MODEL = "Your provider does not accept this model. Choose another one under Settings, Claude."
SPOKEN = {
    SIGN_IN: "Claude needs you to sign in again. The steps are on screen.",
    SIGN_IN_BUSY: "Claude is renewing its sign-in. Try again in a minute.",
    SIGN_IN_GATEWAY: "Your Claude gateway did not accept the sign-in. The steps are on screen.",
    SIGN_IN_KEY: "Your API key was not accepted. The steps are on screen.",
    SIGN_IN_CLOUD: "Your cloud provider did not accept the sign-in. The steps are on screen.",
    REFUSED: "Your provider did not accept the key or the model. The details are on screen.",
    UNREACHABLE: "I cannot reach your Claude provider. The details are on screen.",
    NO_MODEL: "Your provider does not accept this model. The details are on screen.",
}
_SIGN_INS = {"gateway": SIGN_IN_GATEWAY, "key": SIGN_IN_KEY, "cloud": SIGN_IN_CLOUD}
_LOGIN_SIGNS = ("oauth", "/login", "not logged in", "authentication_error", "invalid authentication")
_KEY_SIGNS = re.compile(r"api error: 401|\b401\b.{0,40}(unauthori|error|invalid)|unauthori[sz]ed|invalid.{0,20}(api.?key|bearer|token)"
                        r"|apikeyhelper|expiredtoken|security token|could not load credentials|unrecognizedclient", re.I)
_MODEL_SIGNS = re.compile(r"issue with the selected model|invalid model|model.{0,120}(not found|does not exist|not exist|not available"
                          r"|not allowed|no access)|model_not_found|(not allowed to|can only) access models?|model_access_denied|not_found_error.{0,80}model",
                          re.I | re.S)
_NETWORK_SIGNS = re.compile(r"unable to connect|connection (error|refused)|econnrefused|enotfound|etimedout|econnreset"
                            r"|certificate|getaddrinfo", re.I)


def _gateway_expected() -> bool:
    """No provider was found, but there are signs of one. On a Mac a work gateway is the usual case, so say it there too."""
    unreadable = _settings_file().exists() and not _user_settings()
    return platforms.is_mac() or unreadable or any(k.startswith("ANTHROPIC_DEFAULT_") for k in clean_env())


def _shown_settings_file() -> str:
    return str(_settings_file()).replace(str(Path.home()), "~", 1)


def explain(error: str) -> str:
    """What the user can do about a problem with the sign-in or the provider. Other errors are shown as they are."""
    error = redact(error)
    low, kind = error.lower(), provider()
    if kind == "login":
        if "another claude code process is refreshing" in low:
            return SIGN_IN_BUSY
        if not any(sign in low for sign in _LOGIN_SIGNS):
            return error
        return f"{SIGN_IN}\n\n{NO_GATEWAY.format(file=_shown_settings_file())}" if _gateway_expected() else SIGN_IN
    if _MODEL_SIGNS.search(error):  # first, because a gateway can refuse a model with an authentication error
        return f"{NO_MODEL}\n\n{error}"
    if any(sign in low for sign in _LOGIN_SIGNS) or _KEY_SIGNS.search(error):
        return f"{_SIGN_INS[kind]}\n\n{error}"
    if _NETWORK_SIGNS.search(error):
        return f"{UNREACHABLE}\n\n{error}"
    return error


def spoken(message: str) -> str:
    """The short version of an error from explain(), to say aloud."""
    return SPOKEN.get(message.split("\n\n", 1)[0], "Sorry, something went wrong with Claude. The details are on screen.")
