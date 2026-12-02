"""Representative packaging fixture; deliberately has no devices or network access."""

import json
import sys
from pathlib import Path


def main():
    if "--self-test" in sys.argv:
        if "--require-static" in sys.argv:
            assert (
                "UC build fixture"
                in (Path(__file__).parent / "static/index.html").read_text()
            )
        print(json.dumps({"status": "ok", "python": sys.version.split()[0]}))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
