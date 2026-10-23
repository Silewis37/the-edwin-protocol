## Home Assistant — setup guide

**What it does:** control lights (on/off, brightness, colour), switches, thermostats, fans, media players, scenes and scripts; read any sensor (temperature, doors, energy). **Locks, alarm panels and covers/garage doors always ask first.**

**Prerequisite:** a running Home Assistant (home-assistant.io) on your network.

**Setup (3 minutes)**
1. In Home Assistant, click your **profile** (bottom-left) → **Security** tab → **Long-lived access tokens** → **Create token** → name "Edwin" → copy it (shown once).
2. Edwin → Settings → **Integrations** → *Home Assistant*:
   - **URL**: e.g. `http://homeassistant.local:8123` or `http://192.168.1.50:8123` (use your Nabu Casa / external https URL if Edwin runs elsewhere)
   - **Long-lived token**: paste
   Save → switch **on**.

**Test it:** "Lights to 30 percent in the living room" · "Set the thermostat to 70" · "Is the garage door closed?" · "Turn on movie scene" · "What's the temperature outside?"
**With presence:** Settings → Protocols → edit "welcome home" and add a step like "Turn on the entry lights and set the thermostat to 70". Then your phone arriving home does it.
