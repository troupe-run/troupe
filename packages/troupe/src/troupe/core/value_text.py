"""A recorded typed value as a person reads it, for briefs, status and logs (pause-and-resume D11,
D12): a duration as ``10m``, an instant as recorded, yes-no as ``yes``. Light to load, so the
CLI's rendering can use it."""


def value_text(data: object) -> str:
    """A recorded typed value (``{type, value}``) as text; anything else as ``str`` gives it."""
    if not isinstance(data, dict):
        return str(data)
    value = data.get("value")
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
