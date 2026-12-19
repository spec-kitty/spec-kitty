"""Walk the fresh-project establish-and-consult journey against a running Charter service (First Contact, #768).

Usage (the service and the generated client must exist; see generate_client.py):
    SPEC_KITTY_CHARTER_URL=http://127.0.0.1:<port> SPEC_KITTY_CHARTER_TOKEN_FILE=<file> \
        python scripts/charter_service/first_contact_journey.py <project-dir> [<arrangement>] [--action <a> ...]

It handshakes, establishes the arrangement under a new activation, records the pointer in the project, then reads the
context of each action and prints it. A write with no answer is read back before anything is repeated. Exit 0 when every
step answered, 1 on a refusal (printed with its code and remedy).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from specify_cli.charter_service import CharterEndpoint, CharterRefusal, CharterRefusalCode, CharterSession
from specify_cli.charter_service.presentation import render_for_agent
from specify_cli.charter_service.journey import (
    consult,
    establish,
    load_arrangement,
    new_activation_id,
    read_pointer,
    recover,
    write_pointer,
)

HERE = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", type=Path)
    parser.add_argument("arrangement", type=Path, nargs="?", default=HERE / "first-contact-arrangement.yaml")
    parser.add_argument("--mission-type", default="software-dev")
    parser.add_argument("--action", action="append", default=None)
    args = parser.parse_args()
    actions = args.action or ["specify", "plan", "implement", "review"]
    arrangement = load_arrangement(args.arrangement)
    try:
        with CharterSession(CharterEndpoint.from_env()) as session:
            info = session.handshake()
            print(f"Charter {info.service_version}, contract {info.contract_version}")
            activation_id = new_activation_id()
            try:
                established = establish(session, arrangement, activation_id)
            except CharterRefusal as refusal:
                if refusal.code is not CharterRefusalCode.WRITE_OUTCOME_UNKNOWN:
                    raise
                print(refusal, file=sys.stderr)
                held = recover(session, activation_id, arrangement.label)
                print(f"read back: {'held at ' + held.revision if held else 'not held'}; not repeating", file=sys.stderr)
                return 1
            path = write_pointer(args.project, established)
            print(f"established {established.activation_id} ({established.label}); pointer {path}")
            pointer = read_pointer(args.project)
            for action in actions:
                print()
                print(render_for_agent(consult(session, pointer.activation_id, args.mission_type, action)))
    except CharterRefusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
