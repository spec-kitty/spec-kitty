"""``spec-kitty mission run``: start (or attach to) a Mission's run from its recorded definition.

The custom-mission discovery, validation and step-contract synthesis this
package used to hold are gone with the template discovery tiers they read
(Mission core-consumes-only-01MA3P9W, FR-003): a Mission runs only from the
definition recorded in it at create.
"""

from __future__ import annotations

from specify_cli.mission_loader.command import RunCustomMissionResult, run_custom_mission

__all__ = ["RunCustomMissionResult", "run_custom_mission"]
