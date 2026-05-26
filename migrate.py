#!/usr/bin/env python3
from alembic.config import Config

from subprocess import run
from alembic import command

from configparser import ConfigParser

cfg = ConfigParser()
with open("config.cfg","r") as defaults:
    cfg.read_file(defaults)
    database_url = cfg["database"]["url"]

config = Config("alembic.ini")

config.set_main_option("sqlalchemy.url", database_url)

print("running alembic upgrade")
command.upgrade(config, "heads")

print("generating python model")
run(['sqlacodegen', database_url, "--outfile", "squeak_api/models.py"])
print("done")