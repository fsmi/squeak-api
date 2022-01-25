from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Union

from squeak_api import cfg

__all__ = ["override_config"]


def _set_config(path: str, value: Any) -> Any:
    """
    Set a config option returning the previous value.
    """
    components = path.split(".")

    config: Any = cfg
    for component in components[:-1]:
        config = getattr(config, component)

    component = components[-1]
    old = getattr(config, component)
    setattr(config, component, value)
    return old


@contextmanager
def override_config(
    kwargs_or_key: Union[dict[str, Any], str],
    value: Any = None,
) -> Iterator[None]:
    kwargs: dict[str, Any]
    if isinstance(kwargs_or_key, str):
        kwargs = {kwargs_or_key: value}
    else:
        kwargs = kwargs_or_key

    original: dict[str, Any] = {}

    for config in kwargs:
        original[config] = _set_config(config, kwargs[config])

    yield

    # Reset
    for config in original:
        _set_config(config, original[config])
