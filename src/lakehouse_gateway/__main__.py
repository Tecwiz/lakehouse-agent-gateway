"""Run the gateway as an MCP server over stdio.

python -m lakehouse_gateway --config gateway.yaml --catalog catalog.yaml
"""

from __future__ import annotations

import argparse

from .server import create_from_files


def main() -> None:
    parser = argparse.ArgumentParser(description="Governed, read-only MCP gateway to lakehouse data.")
    parser.add_argument("--config", default="gateway.yaml")
    parser.add_argument("--catalog", default="catalog.yaml")
    args = parser.parse_args()
    create_from_files(args.config, args.catalog).run(transport="stdio")


if __name__ == "__main__":
    main()
