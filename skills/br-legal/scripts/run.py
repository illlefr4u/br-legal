"""Standalone JSON commands. Send arguments on stdin to keep them out of shell history."""

import argparse
import inspect
import json
import sys

from brlegal.base import SourceError, unavailable_sources
from brlegal.tools import TOOLS


def main():
    try:
        unavailable_sources()
    except SourceError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", choices=["list", *TOOLS])
    args = parser.parse_args()
    if args.tool == "list":
        result = {
            n: {"parameters": str(inspect.signature(f)), "description": f.__doc__}
            for n, f in TOOLS.items()
        }
    else:
        try:
            data = json.load(sys.stdin)
            if not isinstance(data, dict):
                raise SourceError("Send a JSON object on stdin.")
            fn = TOOLS[args.tool]
            inspect.signature(fn).bind(**data)
            result = fn(**data)
        except SourceError as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError) as exc:
            print(
                json.dumps(
                    {"error": "Invalid arguments or upstream format", "kind": type(exc).__name__}
                ),
                file=sys.stderr,
            )
            return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
