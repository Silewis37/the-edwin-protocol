"""Settings.

Precedence (lowest → highest): built-in defaults → data/settings.json (edited from
the HUD) → environment variables / .env file.  Secrets (API keys) are never sent to
the browser; the HUD only sees whether they are set.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


SECRET_FIELDS = {
    "anthropic_api_key", "elevenlabs_api_key", "openai_api_key", "homeassistant_token",
    "smtp_password", "auth_token", "google_client_secret", "quickbooks_client_secret",
    "telegram_bot_token", "discord_webhook_url", "slack_webhook_url", "todoist_token", "github_token",
    "alphavantage_key", "api_keys", "rapidapi_key", "discord_bot_token", "phone_auth_token", "phone_pin",
}


@dataclass
class Settings:
    # ── Identity ────────────────────────────────────────────────────
    assistant_name: str = "Edwin"               # what the assistant is called (voice, HUD, phone, wake word)
    app_name: str = "The E.D.W.I.N. Protocol"   # the software's name in the title bar, tray and shortcuts ("" = the assistant's name)
    owner_name: str = ""
    honorific: str = "sir"            # how Edwin addresses the owner ("sir", "ma'am", a name…)
    personality: str = "jarvis"       # jarvis | concise | warm

    # ── Claude ──────────────────────────────────────────────────────
    anthropic_api_key: str = ""
    model: str = "claude-sonnet-5-5"          # everyday: fast + smart
    deep_model: str = "claude-opus-5-5"       # "deep mode" / hard problems
    fast_model: str = "claude-haiku-5-5"      # summaries, classification, background chores
    # Phone calls — see edwin/phone.py
    phone_provider: str = "signalwire"        # signalwire (cheapest) | twilio
    signalwire_space: str = ""                # e.g. yourname.signalwire.com
    phone_account_sid: str = ""               # SignalWire Project ID / Twilio Account SID
    phone_auth_token: str = ""                # SignalWire API token / Twilio Auth Token
    phone_number: str = ""                    # Edwin's number, e.g. +19195550100
    owner_phone: str = ""                     # your mobile: reminder calls go here; calls from it reach the full Edwin
    phone_allowed_callers: list = field(default_factory=list)   # more numbers allowed to talk to the full Edwin
    phone_pin: str = ""                       # optional PIN asked when you call in (protects against caller-ID spoofing)
    phone_reminder_calls: bool = False        # ring your phone for reminders (missed → normal alert)
    phone_model: str = ""                     # model for calls to businesses / messages (blank = fast model)
    owner_phone_verify: str = ""              # how YOUR calls are checked: caller_id | pin | voice | voice_or_pin ("" = PIN if set)
    phone_voice_threshold: float = 0.45       # voice match needed on a phone line (lower than the mic's: phone audio is thin)
    phone_owner_fast: bool = True             # use the fast model when you talk to Edwin by phone (cheaper, quicker)
    phone_max_minutes: int = 10
    phone_calls_per_hour: int = 6
    phone_allow_international: bool = False
    phone_keep_transcripts: bool = False      # save call transcripts with the summary
    vault_unlock_minutes: float = 5           # how long the password vault stays open after you verify
    vault_methods: dict = field(default_factory=dict)  # computer name → auto | hello | face | pin
    vault_check_window: bool = True           # only type a login when the window in front matches the site
    update_alerts: bool = True                # tell me once a week when a new version is waiting
    update_alert_day: str = "friday"          # monday … sunday
    update_alert_hour: int = 10               # local hour (24 h)
    auto_funnel: bool = True                  # keep Tailscale Funnel on when the Public URL is a …ts.net address
    # Text messages (SMS/MMS on Edwin's phone number) — see edwin/sms.py
    sms_enabled: bool = True                  # answer texts sent to Edwin's number
    sms_business_name: str = ""               # shown on /legal/terms, /legal/privacy and /legal/sms (A2P 10DLC)
    sms_business_desc: str = ""
    sms_contact_email: str = ""
    sms_unlock_minutes: int = 60              # after a texted PIN, how long that phone stays verified
    sms_auto_reply: bool = True               # unknown numbers get one polite "I've passed your message on" a day
    sms_per_hour: int = 30                    # texts Edwin may send per hour (protects against loops and cost)
    phone_blocked: list = field(default_factory=list)   # numbers that can't call or text Edwin
    phone_screening: bool = True              # unknown callers: show a live screening card with Pick up / Block
    call_notes: bool = True                   # notes and action items after every call
    # Morning brief and automations — see edwin/routines.py
    morning_brief: bool = True                # prepare a brief overnight and show it on the HUD each morning
    brief_time: str = "06:30"                 # when it's ready (local time)
    automations_poll_minutes: int = 5         # how often email/calendar automations check for new events
    intake_email: bool = True                 # forward to you+edwin@gmail.com (or label "Edwin") → suggestions
    intake_auto_add: bool = False             # add what Edwin finds right away instead of suggesting it
    memory_nightly_merge: bool = True         # merge duplicate memories at 3 am
    # Security center
    encrypt_secrets: bool = True              # keep API keys, tokens and PINs encrypted in settings.json
    label_untrusted: bool = True              # mark web pages, emails and texts as data, never instructions
    live_vision_seconds: float = 2.0          # how often live camera/screen frames are refreshed
    agent_callout: bool = True                # say an agent's name ("Forge, …") to switch to that agent and ask it
    agent_new_chat: str = "new"               # a call-out opens: "new" a fresh chat each time, "reuse" the agent's
                                              # own chat, "off" stays in the current chat. "Edwin, …" goes back.
    hud_layouts: dict = field(default_factory=dict)   # HUD looks: {"default": {...}, "<person>": {...}} (edwin/hud.py)
    # Worldwide location (OwnTracks / Shortcuts / MacroDroid) — see edwin/locations.py
    location_tracking: bool = True            # keep a history of GPS fixes from registered phones
    location_history_days: int = 30           # delete older points
    places: list = field(default_factory=list)   # "Work = 35.91, -79.05, 150" or "Gym = 12 Main St, Raleigh, 100"
    place_alerts: bool = True                 # notify when someone arrives at / leaves a named place
    # Local AI (Ollama) — see edwin/local_llm.py
    local_mode: str = "off"                   # off | helpers | smart | fallback | local
    ollama_url: str = "http://localhost:11434"
    local_model: str = ""                     # e.g. qwen3:30b
    local_helper_model: str = ""              # small model for titles/suggestions/summaries (blank = local_model)
    local_max_tools: int = 32                 # tools offered per step (0 = all); small models do better with fewer
    local_think: bool = False                 # let thinking models reason first (slower)
    local_num_ctx: int = 16384                # context window given to the local model
    local_keep_alive: str = "30m"             # keep the model loaded between requests
    effort: str = "medium"                    # low | medium | high | xhigh | max
    max_tokens: int = 16000
    daily_budget_usd: float = 5.0             # "power level" warning threshold
    web_search: bool = True
    web_search_max_uses: int = 8

    # ── Server ──────────────────────────────────────────────────────
    host: str = "127.0.0.1"
    port: int = 8750
    auth_token: str = ""                      # required for every client; generated on first run
    data_dir: str = ""

    # ── Location (weather, search localisation, geofence home point) ─
    city: str = ""
    region: str = ""
    country: str = "US"
    timezone: str = ""
    home_lat: float = 0.0
    home_lon: float = 0.0
    units: str = "imperial"                   # imperial | metric

    # ── Voice out ───────────────────────────────────────────────────
    tts_provider: str = "edge"                # edge | browser | elevenlabs | openai | none
    tts_voice: str = "en-GB-RyanNeural"       # edge voice; a crisp British butler by default
    tts_rate: str = "+6%"
    tts_pitch: str = "-2Hz"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_turbo_v2_5"   # eleven_flash_v2_5 (fastest) | eleven_turbo_v2_5 | eleven_multilingual_v2 (steadiest)
    elevenlabs_stability: float = 0.6         # higher = steadier pitch and pacing; lower = more expressive (and more drift)
    elevenlabs_similarity: float = 0.8
    elevenlabs_style: float = 0.0             # style exaggeration: 0 keeps the delivery even
    openai_api_key: str = ""
    openai_tts_voice: str = "onyx"

    # ── Voice in ────────────────────────────────────────────────────
    stt_provider: str = "whisper"             # whisper (on this machine) | browser
    whisper_model: str = "base.en"            # tiny.en | base.en | small.en | medium.en | large-v3
    whisper_device: str = "cpu"               # cpu (reliable) | cuda (NVIDIA GPU) | auto
    voice_isolation: bool = True              # run voice engines in separate processes so a crash can't stop Edwin
    wake_word: str = "edwin"
    follow_up_seconds: float = 8.0            # after Edwin speaks, reply without the wake word
    ambient_context: bool = False             # "third person in the room": keep ~3 min of room talk in RAM only
    ambient_minutes: float = 3.0
    custom_instructions: str = ""             # always-on instructions (like ChatGPT custom instructions)
    follow_up_suggestions: bool = True        # suggested follow-up questions under answers
    new_chat_on_open: bool = True             # HUD starts a fresh chat when it's opened/refreshed or Edwin restarts
    new_chat_daily: bool = True               # …and at midnight when the day rolls over
    standby_wake_on_arrival: bool = True      # coming home (the "home" zone) wakes Edwin from standby
    clap_wake: bool = True                    # two claps wake Edwin from standby
    personas: list = field(default_factory=lambda: [
        {"name": "Tutor", "instructions": "Act as a patient tutor. Teach step by step, check understanding with a short "
         "question before moving on, and never just hand over answers to homework-style problems."},
        {"name": "Fun mode", "instructions": "Be playful, cheeky and irreverent (still kind and accurate). More jokes, "
         "bolder opinions, shorter answers."},
        {"name": "Analyst", "instructions": "Be rigorous: state assumptions, quantify, show the numbers, give a confidence "
         "level, and end with a clear recommendation."},
        {"name": "Editor", "instructions": "Act as a sharp editor. Tighten, clarify, fix grammar; show the revised text "
         "first, then a short list of what changed and why."},
        {"name": "Coach", "instructions": "Act as an encouraging but honest coach: ask what outcome they want, suggest "
         "small concrete next steps, and hold them to commitments they mention."},
    ])
    daily_journal: bool = False               # write journal/YYYY-MM-DD.md every evening
    journal_time: str = "21:30"

    # ── Who's speaking ──────────────────────────────────────────────
    speaker_id: bool = True
    speaker_threshold: float = 0.50           # cosine similarity needed to recognise someone
    speaker_adapt: bool = True                # slowly refine voiceprints from confident matches
    guests_can_use_tools: bool = False

    # ── Powers ──────────────────────────────────────────────────────
    autonomy: str = "ask"                     # ask: confirm risky actions | auto: just do it
    enable_browser: bool = True
    browser_headless: bool = True
    enable_python: bool = True
    enable_shell: bool = False                # off by default — turn on deliberately
    workspace_dir: str = ""

    # ── Integrations ────────────────────────────────────────────────
    homeassistant_url: str = ""
    homeassistant_token: str = ""
    ntfy_topic: str = ""                      # free phone push notifications via ntfy.sh
    ntfy_server: str = "https://ntfy.sh"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    mcp_servers: list = field(default_factory=list)   # [{"name":..,"command":..,"args":[..],"env":{}}]
    public_base_url: str = ""                 # e.g. https://edwin.example.com (for OAuth redirects on a server)
    google_client_id: str = ""
    google_client_secret: str = ""
    quickbooks_client_id: str = ""
    quickbooks_client_secret: str = ""
    quickbooks_environment: str = "production"   # production | sandbox
    quickbooks_allow_create: bool = False        # allow creating invoices/estimates (always confirmed)
    integrations: dict = field(default_factory=dict)  # {"sports": true, ...} — toggled from HUD / CLI / voice
    telegram_bot_token: str = ""
    telegram_allowed_chats: str = ""          # comma-separated chat IDs allowed to talk to Edwin
    discord_webhook_url: str = ""
    discord_bot_token: str = ""
    discord_triggers: list = field(default_factory=lambda: ["edwin -", "edwin ~", "edwin-", "edwin~", "edwin,", "edwin:"])
    discord_reply_prefix: str = ""            # e.g. "Edwin ~ " to start every reply
    discord_channels: list = field(default_factory=list)   # channel IDs Edwin listens in (empty = every channel he can see)
    discord_users: dict = field(default_factory=dict)      # {"<discord user id>": "<person name in Edwin>"}
    discord_guest_hourly_limit: int = 15      # messages per hour for people not mapped to a person (protects API spend)
    discord_dms: bool = True                  # also answer direct messages
    discord_agents: bool = True               # agents answer by name ("Forge - …") and post under their own names
    discord_channel_agents: dict = field(default_factory=dict)  # {"<channel id>": "<agent>"}: answers everything there
    plugin_settings: dict = field(default_factory=dict)  # settings declared by plugins' INTEGRATION fields
    update_source: str = ""                   # git (auto) | URL of a .zip with a newer Edwin
    plugins_allow_create: bool = False        # let Edwin write new plugins himself (owner approves the code)
    slack_webhook_url: str = ""
    todoist_token: str = ""
    github_token: str = ""
    alphavantage_key: str = ""
    news_feeds: list = field(default_factory=list)  # extra RSS feed URLs
    sports_teams: list = field(default_factory=list)  # favourite teams, e.g. ["Carolina Panthers"]
    stock_watchlist: list = field(default_factory=list)
    api_keys: dict = field(default_factory=dict)        # {"api.nasa.gov": {"param": "api_key", "value": "..."}}
    api_categories_off: list = field(default_factory=list)  # public-API catalog categories switched off
    rapidapi_key: str = ""
    rapidapi_hosts: list = field(default_factory=list)  # approved hosts, e.g. ["api-football-v1.p.rapidapi.com"]
    rapidapi_daily_cap: int = 50
    vpn_min_role: str = "owner"               # who may switch VPNs: owner | member
    node_name: str = ""
    default_computer: str = ""                # where "launch Steam" happens when no computer is named
    apps_min_role: str = "member"             # who may launch/close apps: owner | member                       # name of this computer when Edwin runs locally (e.g. "desktop")

    # ── Presence ────────────────────────────────────────────────────
    presence_lan_scan: bool = True
    presence_ble_scan: bool = False           # needs Bluetooth on the machine running Edwin/sensor
    presence_interval: int = 20               # seconds between scans
    away_after_minutes: int = 10              # how long unseen before "left home"

    # ───────────────────────────────────────────────────────────────
    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir).expanduser() if self.data_dir else ROOT / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def workspace_path(self) -> Path:
        p = Path(self.workspace_dir).expanduser() if self.workspace_dir else self.data_path / "workspace"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def settings_file(self) -> Path:
        return self.data_path / "settings.json"

    def public_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in SECRET_FIELDS:
            d[k] = bool(d.get(k))
        ps = d.pop("plugin_settings", {}) or {}
        for k, v in ps.items():
            if k not in d:
                d[k] = bool(v) if is_secret_key(k) else v
        return d

    def get(self, key: str, default: Any = None) -> Any:
        """Built-in setting or a plugin's setting."""
        if hasattr(self, key) and key in {f.name for f in fields(self)}:
            return getattr(self, key)
        return (self.plugin_settings or {}).get(key, default)


def is_secret_key(k: str) -> bool:
    return any(w in k.lower() for w in ("key", "token", "secret", "password"))


_lock = threading.Lock()
_settings: Settings | None = None
_env_overrides: set[str] = set()


def _coerce(value: str, typ: Any) -> Any:
    t = typ if isinstance(typ, type) else type(typ)
    if t is bool or typ == "bool":
        return value.strip().lower() in ("1", "true", "yes", "on")
    if t is int or typ == "int":
        return int(value)
    if t is float or typ == "float":
        return float(value)
    if t is list or typ == "list":
        return json.loads(value)
    return value


def load_settings() -> Settings:
    global _settings
    with _lock:
        _load_dotenv(ROOT / ".env")
        _load_dotenv(Path.cwd() / ".env")
        s = Settings()
        # data_dir may come from env before we read the file
        if os.environ.get("EDWIN_DATA_DIR"):
            s.data_dir = os.environ["EDWIN_DATA_DIR"]
        sf = s.settings_file
        from . import secretbox
        secretbox.init(s.data_path)
        if sf.exists():
            try:
                saved = json.loads(sf.read_text(encoding="utf-8"))
                for f in fields(s):
                    if f.name in saved:
                        v = secretbox.unseal(saved[f.name])
                        if v is not None:
                            setattr(s, f.name, v)
                if isinstance(s.plugin_settings, dict):
                    s.plugin_settings = {k: secretbox.unseal(v) for k, v in s.plugin_settings.items()}
            except Exception:
                pass
        _env_overrides.clear()
        for f in fields(s):
            env_key = "EDWIN_" + f.name.upper()
            raw = os.environ.get(env_key)
            if f.name == "anthropic_api_key" and not raw:
                raw = os.environ.get("ANTHROPIC_API_KEY")
            if raw is not None and raw != "":
                try:
                    setattr(s, f.name, _coerce(raw, type(getattr(s, f.name))))
                    _env_overrides.add(f.name)
                except Exception:
                    pass
        if not s.auth_token:
            tok_file = s.data_path / "auth_token"
            if tok_file.exists():
                s.auth_token = tok_file.read_text().strip()
            else:
                s.auth_token = secrets.token_urlsafe(24)
                tok_file.write_text(s.auth_token)
                try:
                    os.chmod(tok_file, 0o600)
                except Exception:
                    pass
        _settings = s
        return s


def get_settings() -> Settings:
    return _settings or load_settings()


def update_settings(changes: dict[str, Any]) -> Settings:
    """Apply changes from the HUD and persist them to data/settings.json."""
    s = get_settings()
    valid = {f.name: f for f in fields(s)}
    with _lock:
        sf = s.settings_file
        saved = {}
        if sf.exists():
            try:
                saved = json.loads(sf.read_text(encoding="utf-8"))
            except Exception:
                saved = {}
        for k, v in changes.items():
            if k not in valid:
                # unknown keys belong to plugins
                if isinstance(k, str) and k.replace("_", "").isalnum() and not (is_secret_key(k) and v in (True, None, "")):
                    s.plugin_settings = {**(s.plugin_settings or {}), k: v}
                    saved["plugin_settings"] = s.plugin_settings
                continue
            if k in ("data_dir", "auth_token"):
                continue
            if k in SECRET_FIELDS and (v is True or v is None):
                continue  # HUD echoes booleans for secrets; ignore
            cur = getattr(s, k)
            try:
                if isinstance(cur, bool):
                    v = bool(v) if not isinstance(v, str) else _coerce(v, bool)
                elif isinstance(cur, int) and not isinstance(cur, bool):
                    v = int(v)
                elif isinstance(cur, float):
                    v = float(v)
            except Exception:
                continue
            setattr(s, k, v)
            saved[k] = v
        write_saved(s, saved)
    return s


def _secret_name(k: str) -> bool:
    return k in SECRET_FIELDS and k != "auth_token"


def protect_saved(s: Settings, saved: dict) -> dict:
    """The settings.json content as it should sit on disk: secrets encrypted (or decrypted if switched off)."""
    from . import secretbox
    on = bool(getattr(s, "encrypt_secrets", True)) and secretbox.available()
    fn = secretbox.seal if on else secretbox.unseal
    out = dict(saved)
    try:
        for k, v in saved.items():
            if _secret_name(k):
                out[k] = fn(v)
        if isinstance(saved.get("plugin_settings"), dict):
            out["plugin_settings"] = {k: (fn(v) if is_secret_key(k) and isinstance(v, str) else v)
                                      for k, v in saved["plugin_settings"].items()}
    except Exception as ex:   # never lose settings because encryption failed
        import logging
        logging.getLogger("edwin").warning("couldn't encrypt secrets: %s", ex)
        return saved
    return out


def write_saved(s: Settings, saved: dict) -> None:
    sf = s.settings_file
    sf.write_text(json.dumps(protect_saved(s, saved), indent=2), encoding="utf-8")
    try:
        os.chmod(sf, 0o600)
    except Exception:
        pass


def secrets_report(s: Settings) -> dict:
    """How many secrets in settings.json are stored encrypted vs. plain text."""
    from . import secretbox
    try:
        saved = json.loads(s.settings_file.read_text(encoding="utf-8")) if s.settings_file.exists() else {}
    except Exception:
        saved = {}
    vals = [v for k, v in saved.items() if _secret_name(k) and v not in ("", None, {}, [])]
    vals += [v for k, v in (saved.get("plugin_settings") or {}).items() if is_secret_key(k) and v]
    sealed = sum(1 for v in vals if secretbox.is_sealed(v))
    return {"total": len(vals), "encrypted": sealed, "plain": len(vals) - sealed}


def reseal_all(s: Settings) -> dict:
    """Rewrite settings.json so every secret matches the encrypt_secrets choice."""
    with _lock:
        saved = json.loads(s.settings_file.read_text(encoding="utf-8")) if s.settings_file.exists() else {}
        from . import secretbox
        saved = {k: secretbox.unseal(v) if _secret_name(k) else v for k, v in saved.items()}
        write_saved(s, saved)
    return secrets_report(s)
