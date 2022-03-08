"""Collection of general utility functions."""


def check_value_non_empty(value: str, section: str, key: str) -> None:
    if not value:
        raise ValueError(f"[{section}] {key}: must not be empty.")
