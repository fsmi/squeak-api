=============
Configuration
=============

Application configuration will be read from configuration files, with the
defaults coming from ``squeak_api/defaults.cfg``, on application startup.

Configuration is accessed via the global :data:`squeak_api.cfg` instance.
There should be no need to construct additional :class:`.Config` instances
during runtime.

.. autodata:: squeak_api.cfg

.. automodule:: squeak_api.config
