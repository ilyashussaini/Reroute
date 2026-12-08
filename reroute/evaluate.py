"""Print the complete preliminary evaluation as JSON."""
import json

from .recovery import run
from .scenarios import scenarios


def main():
    print(json.dumps([run(s) for s in scenarios().values()], indent=2))


if __name__ == "__main__":
    main()
