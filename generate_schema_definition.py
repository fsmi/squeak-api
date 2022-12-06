#!/usr/bin/python3
import argparse
import os.path

import squeak_api
from squeak_api import cfg
from squeak_api.error import errors
from squeak_api.schema import schema
from squeak_api.utils.generate_sdl import (generate_error_documentation,
                                           generate_sdl)

if __name__ == "__main__":
    squeak_dir = os.path.dirname(__file__)
    parser = argparse.ArgumentParser()
    parser.add_argument("target_dir", type=str)
    args = parser.parse_args()

    if not os.path.isdir(args.target_dir):
        os.mkdir(args.target_dir)

    # we need an initialized config to serialize scalar default values
    dir_path = os.path.dirname(os.path.realpath(__file__))
    cfg.initialize(squeak_api.__name__, f"{dir_path}/tests/config/minimal.cfg")

    error_doc = generate_error_documentation(errors)
    generate_sdl(
        os.path.join(squeak_dir, "squeak_api"),
        args.target_dir,
        schema,
        errors_out_file="error.gql",
        error_doc=error_doc,
    )
