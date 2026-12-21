"""Persisted event overrides shared by commands and scheduling."""
from datetime import datetime
import re

from calendar_core import normalize_reminder_time

CONFIG_KEY = "native_reminders"
MAX_DAYS = 365
MAX_MINUTES = 10080


def valid_trigger_links(links):
    """A lost or malformed alias could make a delivered reminder eligible again."""
    if not isinstance(links, dict):
        return False
    for event_id, times in links.items():
        if not isinstance(event_id, str) or not event_id.strip() or not isinstance(times, dict) or not times:
            return False
        prefix = event_id + ':reminder:'
        for instant, pair in times.items():
            if not (isinstance(pair, list) and len(pair)==2 and all(isinstance(s,str) for s in pair)
                    and re.fullmatch('[0-9a-f]{64}', pair[0]) and pair[1].startswith(prefix)
                    and isinstance(instant,str) and instant.endswith('+00:00')):
                return False
            marker = pair[1][len(prefix):]
            try:
                wall = datetime.fromisoformat(marker)
                if (datetime.fromisoformat(instant).isoformat()!=instant or wall.tzinfo is not None
                        or wall.isoformat(timespec='minutes')!=marker):
                    return False
            except ValueError:
                return False
    return True


def stored_event_rule(settings, event_id):
    config = settings.get(CONFIG_KEY)
    rules = config.get("events") if isinstance(config, dict) else None
    return rules.get(event_id) if isinstance(rules, dict) else None


def normalize_event_rule(rule):
    normalized = _normalize_event_rule(rule)
    if normalized and normalized["mode"] in ("relative", "absolute", "custom") and rule.get("explicit") is True:
        normalized["explicit"] = True
    return normalized


def _normalize_event_rule(rule):
    if not isinstance(rule, dict):
        return None
    mode = rule.get("mode")
    if mode in ("off", "disabled"):
        return {"mode": "off"}
    if mode == "default":
        return {"mode": "default"}
    if mode == "absolute":
        value = rule.get("at")
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", value):
            try:
                datetime.fromisoformat(value)
            except ValueError:
                return None
            return {"mode": "absolute", "at": value}
        return None
    if mode == "relative" and rule.keys() <= {"mode", "explicit"}:
        return {"mode": "relative"}
    if mode == "relative" and "minutes" in rule:
        minutes = rule["minutes"]
        if rule.keys() <= {"mode", "minutes", "explicit"} and type(minutes) is int and 0 <= minutes <= MAX_MINUTES:
            return {"mode": "relative", "minutes": minutes}
        return None
    if mode in ("relative", "custom"):
        days = rule.get("days")
        clock = normalize_reminder_time(rule.get("time"))
        if type(days) is int and 0 <= days <= MAX_DAYS and (clock or mode == "relative" and "time" not in rule):
            normalized = {"mode": mode, "days": days}
            if clock:
                normalized["time"] = clock
            return normalized
    return None


def effective_mode(event, rule):
    if rule:
        return {"off": "disabled", "custom": "relative"}.get(rule["mode"], rule["mode"])
    if not event.has_time:
        return "default"
    return "default" if type(event.reminder) is int and 0 <= event.reminder <= MAX_MINUTES else "disabled"


def rule_enabled(config, event, rule):
    mode = effective_mode(event, rule)
    if mode == "disabled":
        return False
    if mode == "default":
        return config["enabled"]
    return rule.get("explicit") is True or config["legacy_explicit"]
