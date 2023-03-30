from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Union, get_type_hints

from squeak_api import cfg

__all__ = ["override_config"]


def _set_config(path: str, value: Any, *, typecheck: bool = True) -> Any:
    """
    Set a config option returning the previous value.
    """
    components = path.split(".")

    config: Any = cfg
    for component in components[:-1]:
        config = getattr(config, component)

    component = components[-1]
    if typecheck:
        typehint = get_type_hints(config.__class__).get(component)
        if (
            # Subscripted type hints can't be easily checked
            isinstance(typehint, type)
            and not isinstance(value, typehint)
        ):
            raise TypeError(
                f"override_config: type '{type(value)}' for config key"
                f" '{path}' does not match expected type '{typehint}'."
            )

    old = getattr(config, component)
    setattr(config, component, value)
    return old


@contextmanager
def override_config(
    kwargs_or_key: Union[dict[str, Any], str],
    value: Any = None,
    *,
    typecheck: bool = True,
) -> Iterator[None]:
    try:
        kwargs: dict[str, Any]
        if isinstance(kwargs_or_key, str):
            kwargs = {kwargs_or_key: value}
        else:
            kwargs = kwargs_or_key

        original: dict[str, Any] = {}

        for config in kwargs:
            original[config] = _set_config(
                config, kwargs[config], typecheck=typecheck
            )
        cfg.documents.initialize_plugin()

        yield
    finally:
        # Reset
        for config in kwargs:
            _set_config(config, original[config], typecheck=False)
        cfg.documents.initialize_plugin()
