"""A recorded typed value as a person reads it, for briefs, status, logs (pause-and-resume D11,
D12) and the step tools (agent-step-tools design D3): a duration as ``10m``, an instant as
recorded, yes-no as ``yes``, a choice as its labels. Light to load, so the CLI's rendering can use
it."""


def value_text(data: object) -> str:
    """A recorded typed value (``{type, value}``) as text, or a shaped one's (``{shape, data}``)
    data: a choice as its labels, or ``other: "<text>"`` (questions D12); anything else as
    ``str`` gives it."""
    if not isinstance(data, dict):
        return str(data)
    if "shape" in data and "data" in data:
        return value_text(data["data"])
    value = data.get("value")
    if data.get("type") == "choice":
        if "other" in data:
            return f'other: "{data["other"]}"'
        if isinstance(value, list):
            return ", ".join(str(label) for label in value)
    if data.get("type") == "duration" and isinstance(value, int):
        return duration_text(value)
    if data.get("type") == "time" and isinstance(data.get("zone"), str):
        return f"{value} {data['zone']}"
    return str(value)


def duration_text(seconds: int) -> str:
    """A whole number of seconds as days, hours, minutes and seconds: ``1h30m``, ``0s``."""
    if seconds == 0:
        return "0s"
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count}{unit}")
    return "".join(parts)
