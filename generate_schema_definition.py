#!/usr/bin/python3
import argparse
import os.path

from squeak_api.schema import schema
from squeak_api.utils.generate_sdl import generate_sdl

if __name__ == "__main__":
    squeak_dir = os.path.dirname(__file__)
    parser = argparse.ArgumentParser()
    parser.add_argument("target_dir", type=str)
    args = parser.parse_args()

    if not os.path.isdir(args.target_dir):
        os.mkdir(args.target_dir)
    generate_sdl(
        os.path.join(squeak_dir, "squeak_api"), args.target_dir, schema
    )
