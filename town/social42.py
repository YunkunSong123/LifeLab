"""Respect an explicit refusal, without muting messages or changing appointments."""

COOLDOWN = {"meet": 0, "friend": 7, "date": 7, "home": 7, "child": 7}


def record(w, item, event):
    actor, peer, action = item["actor"], item["peer"], item["action"]
    if event == "declined":
        sender = w["people"][actor]
        limits = sender.setdefault("declines42", {})
        limits[f"{action}/{peer}"] = w["day"] + COOLDOWN[action]
    elif event in ("accepted", "mutual"):
        # A new agreement, including one initiated in reverse, supersedes a refusal.
        for left, right in ((actor, peer), (peer, actor)):
            limits = w["people"][left].get("declines42", {})
            limits.pop(f"{action}/{right}", None)


def cooling(w, sender, target, action):
    return sender.get("declines42", {}).get(f"{action}/{target}", -1) >= w["day"]


def expire(w, sender):
    limits = sender.get("declines42")
    if limits is None:
        return
    for key, until in list(limits.items()):
        if until < w["day"]:
            del limits[key]
    if not limits:
        del sender["declines42"]
