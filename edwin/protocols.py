"""Protocols: named routines you trigger by voice ("Edwin, initiate the morning protocol").

Steps are plain-English instructions Edwin carries out with its tools. Built-ins are inspired by
J.A.R.V.I.S.'s behaviour in the films; you can add your own from the HUD, by voice, or the CLI.
"""
from __future__ import annotations

import json
import time

BUILTIN = {
    "morning": ("Morning briefing: greeting, weather, calendar, important mail, reminders, markets, news.", [
        "Greet the speaker by time of day.",
        "Get today's weather for home (high/low, rain chance, anything notable) and any severe weather alerts.",
        "If the Google integration is connected, list today's calendar events and flag unread important email.",
        "List reminders and scheduled items due today.",
        "Give tracked metrics that changed notably since yesterday.",
        "If enabled, 2-3 top headlines and results/next games for favourite teams.",
        "Close with one useful suggestion for the day. Spoken part under 45 seconds; details on screen.",
    ]),
    "welcome home": ("Arrival greeting when the owner gets home (triggered by presence).", [
        "Welcome the person home warmly and briefly, by time of day.",
        "Summarise anything that happened while they were out: notifications, alerts, completed background tasks, "
        "watched metrics that crossed thresholds, important new email.",
        "Mention what's coming up this evening/tomorrow morning.",
        "If Home Assistant is connected and an 'arrive home' scene exists, offer to run it (don't run unasked).",
    ]),
    "evening": ("End-of-day wrap-up.", [
        "Summarise what got done today (from activity, tasks, conversations).",
        "List open items and tomorrow's first commitments.",
        "Tomorrow's weather. Suggest one thing to prepare tonight.",
    ]),
    "update": ("Update Edwin to the newest version right away — no confirmation (owner only). "
               "Say \"run update protocol\".", [
        "Handled by Edwin directly: back up, install the newest version, restart. The update screen shows progress.",
    ]),
    "diagnostics": ("Full self-check of Edwin's systems.", [
        "Call system_status and report: model connectivity, voice (speech-to-text, text-to-speech, speaker "
        "recognition), browser, integrations enabled/configured, scheduler, presence sensors, disk/CPU/memory, "
        "today's API spend vs budget.",
        "Flag anything degraded with the fix in one line each.",
    ]),
    "research": ("Deep research report with citations (Perplexity/ChatGPT/Gemini-style deep research).", [
        "Clarify the question only if it is genuinely ambiguous; otherwise start.",
        "Plan 4-8 sub-questions. Search each separately, from different angles; fetch the most authoritative pages "
        "and primary sources. Note disagreements between sources.",
        "Write a structured report: executive summary, findings per sub-question, data/table where useful, "
        "caveats & open questions, and numbered sources with URLs. Save it as research/<topic>.md (file_write) and "
        "offer an audio overview of it.",
        "Spoken part: 3-sentence summary; full report on screen.",
    ]),
    "dossier": ("Background check / research dossier on a person, company or topic.", [
        "Ask for the subject if not given.",
        "Research thoroughly with several web searches from different angles; fetch the most authoritative pages.",
        "Compile: summary, key facts, timeline, people/organisations involved, recent news, risks/red flags, "
        "open questions, sources.",
        "Save the dossier as a markdown file in the workspace and show it with hud_display.",
        "Speak a 3-sentence summary.",
    ]),
    "reconstruct": ("Reconstruct what happened — a timeline from all available evidence.", [
        "Ask what event/topic to reconstruct if not given.",
        "Gather evidence: web/news, emails, calendar, activity log, tracked metrics, files in the workspace.",
        "Build a minute-by-minute (or day-by-day) timeline with confidence per entry and sources.",
        "Display it on the HUD and point out gaps or contradictions.",
    ]),
    "situation report": ("Quick status of everything Edwin watches.", [
        "Presence of known devices, active alerts, upcoming jobs, latest tracked metrics, any failing website "
        "monitors, unread important mail, spend today. Short and tabular on screen.",
    ]),
    "focus": ("Do-not-disturb work mode.", [
        "Ask how long (default 50 minutes). Schedule a reminder at the end.",
        "Tell the person notifications will be held (set kv focus_until via settings if available) and wish "
        "them a productive session.",
    ]),
    "departure": ("Heading out: what to know before leaving home (triggered when the phone leaves home).", [
        "Check the next 6 hours of weather; mention rain/snow/extreme temperatures only if relevant (umbrella, coat).",
        "If Google is connected, find the next calendar event with a location today; estimate drive time from home "
        "with drive_time and say when to leave if it's within 3 hours.",
        "List location reminders for when they leave or arrive elsewhere, if any.",
        "Send it as one short notification (notify, push=true). If nothing is worth saying, send nothing.",
    ]),
    "journal": ("End-of-day journal written to a dated file.", [
        "Review today's conversations, completed background tasks, notifications and tracked metrics "
        "(activity is summarised in context; use schedule_list, track_list and memory_search as needed).",
        "Write journal/YYYY-MM-DD.md in the workspace (file_write): Summary, Done today, Decisions, Open items, "
        "Numbers worth remembering, Tomorrow. Concise bullets.",
        "Reply with one sentence confirming it was written. Don't read it aloud.",
    ]),
    "interpreter": ("Live interpreter between the user and someone speaking another language.", [
        "Ask which language if not given. From now on, for each message: if it's in English, reply ONLY with the "
        "translation into the other language; if it's in the other language, reply ONLY with the English translation.",
        "Keep tone and politeness. No commentary. Continue until someone says 'stop interpreting'.",
    ]),
    "meeting summary": ("Summarise a recorded meeting transcript.", [
        "Read the transcript file named in the request.",
        "Write a summary file next to it (…-summary.md): attendees (speakers), key points, decisions, action items "
        "(owner, due date if mentioned), open questions.",
        "Show the action items on the HUD with hud_display and speak a 3-sentence recap.",
    ]),
    "clean slate": ("Wipe this conversation's working context (memories are kept).", [
        "Confirm with the person, then call conversation_clear.",
    ]),
    "lockdown": ("Privacy lockdown: stop listening and restrict to the owner.", [
        "Call privacy_mode with enabled=true. Confirm that the microphone is muted on all devices and guests are "
        "blocked until the owner lifts it.",
    ]),
}


def install_builtins(db) -> None:
    for name, (desc, steps) in BUILTIN.items():
        if not db.one("SELECT name FROM protocols WHERE name=?", (name,)):
            db.execute("INSERT INTO protocols(name,description,steps,builtin,created) VALUES(?,?,?,1,?)",
                       (name, desc, json.dumps(steps), time.time()))


def list_protocols(db) -> list[dict]:
    rows = db.query("SELECT name,description,steps,builtin FROM protocols ORDER BY builtin DESC, name")
    for r in rows:
        r["steps"] = json.loads(r["steps"])
    return rows


def find(db, name: str) -> dict | None:
    q = name.strip().lower().replace(" protocol", "").strip()
    for r in list_protocols(db):
        if r["name"] == q:
            return r
    for r in list_protocols(db):
        if q in r["name"] or r["name"] in q:
            return r
    return None
