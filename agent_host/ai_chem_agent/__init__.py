"""External workstation only. EI-C2-A has no live authorization path."""


class Stop(Exception):
    """Only local constants, never provider strings."""


def check(condition, code):
    if not condition:
        raise Stop(code)
