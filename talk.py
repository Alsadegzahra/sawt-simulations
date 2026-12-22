"""Talk to the agent from your terminal (LiveKit console mode).

    uv run python talk.py --version v1
    uv run python talk.py --version v2
    uv run python talk.py --version v2 --text     # type instead of speaking

Any extra options (like --text or --list-devices) are passed on to LiveKit's console command.
"""

import argparse
import os
import sys

import config

parser = argparse.ArgumentParser(description="Talk to the booking agent.")
parser.add_argument("--version", required=True, choices=config.VERSIONS)
args, console_args = parser.parse_known_args()

# LiveKit's CLI rejects unknown flags, so hand the version over as an environment variable
# (DECISIONS.md D6), then run its `console` command with the remaining options.
os.environ["AGENT_VERSION"] = args.version
sys.argv = [sys.argv[0], "console", *console_args]

from livekit.agents import cli  # noqa: E402

from agent import server  # noqa: E402

cli.run_app(server)
