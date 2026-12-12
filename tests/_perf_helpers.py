"""Shared timing helpers and the one authority for start-up limits (#4015, #5419, #5614).

Two things live here.

**The timing-budget assertion (#4015, FR-008, Decision 3).**
``tests/architectural/test_performance_marker_guard.py`` (#3665) forbids a
functional (non-timing) assertion inside a ``@pytest.mark.performance``
test: every ``assert`` in the function body must contain a
``TIMING_ASSERTION_VOCABULARY`` token (``elapsed``, ``budget``, ``seconds``,
...). Nine timing-only tests in the #4015 sweep are genuinely
timing-only-in-intent but assert a bare comparison whose local-variable name
(``p95``, ``avg_ms``, ``median_ms``, ``fastest``, ...) is not in that
vocabulary, so a bare ``assert`` trips the guard even though there is no
functional coverage to protect.

Decision 3 (``research.md``) rejects both workarounds the guard's own
docstring floats -- widening ``TIMING_ASSERTION_VOCABULARY`` (risks a real
functional assertion slipping through the widened vocabulary elsewhere) and
per-variable renames (bespoke, un-auditable, one-off per call site) -- in
favor of one shared helper. :func:`assert_timing_budget` raises the
assertion *inside this module*, not at the call site, so the call site never
contains a bare ``assert`` statement for the guard's ``ast.Assert`` walk to
inspect in the first place -- and its own name embeds the ``budget``
vocabulary token, so any call-site text (``assert_timing_budget(...)``) is
guard-clean by construction even if a future guard revision ever started
inspecting call expressions instead of only ``assert`` statements.

**Runner-relative measures and their limits (mission
``nightly-suites-green-01M44FEP``, FR-007 to FR-012).**
A wall-clock median compared with an absolute number measures the runner as
much as the code: a bare ``--help`` moved between 1.14 s and 1.95 s across
nightly runs with no product change (#5419, #5614). The tests that pay
interpreter cold start therefore assert a *ratio* of two medians sampled
*interleaved in the same run*, so drift in machine speed during the run
moves numerator and denominator together:

* the owned-checkout commands are divided by a **start-up floor**
  (:data:`STARTUP_FLOOR_ARGV`, a bare ``--version``);
* CLI start-up itself is divided by a **fixed interpreter workload**
  (:func:`fixed_workload_argv`, a fresh interpreter that imports a fixed list of
  standard-library modules and then compiles a fixed amount of generated
  source), which contains no product code.

Every limit, every sample count and the measuring helper are defined in this
module and nowhere else; ``tests/architectural/test_perf_limit_authority.py``
fails when another test file defines its own start-up limit. The figures
behind each constant are in
``docs/adr/4.x/2026-10-05-2-runner-relative-performance-budgets.md``.

The timing source is injectable: :class:`Sample` is what one timed run yields
and :func:`measure_interleaved` only needs callables returning samples, so the
pure parts (pairing, medians, ratios, failure naming) are unit-tested without a
subprocess. :func:`write_cpu_plant` produces the test-side slowdown used by the
planted-work tests to prove the relative assertions can fail.
"""

from __future__ import annotations

import os
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

#: Spawns per series in one measurement: 5 floor and 5 command runs, interleaved.
SAMPLE_RUNS = 5

#: Ratio limit for an owned-checkout command median over the start-up floor
#: median (``agent tasks status``, ``agent mission setup-plan``,
#: ``agent context resolve``). Chosen from data, not in advance (D5).
#:
#: Recalibrated 2026-12-12 (#8140): #8045 stopped ordinary commands installing
#: agent assets at start-up, so owned commands lost about 1.1 s while the
#: ``--version`` floor did not, and clean ratios fell from about 1.39 to about 1.0.
#: Post-#8045 clean ratios: CI 0.979 to 1.0005 (6 values, 3 runner instances),
#: local 0.783 to 1.097 (12 values, a machine shared with other work). 1.30 is
#: 18 percent above the largest clean value (1.097) and about 31 percent above the
#: median (0.99), the headroom the first calibration gave (28 percent). Figures:
#: decision record, "CI recalibration 2026-12-12 (#8140)".
#:
#: First calibration (limit 1.78, superseded): of 450
#: clean evaluations (idle and CPU-throttled series, plus a 30-run robustness
#: campaign) the median is 1.39, 360 calibration ratios lay between 1.21 and 1.65,
#: and one campaign evaluation exceeded the first limit tried, 1.70 (its value was
#: not captured). Planted ratios with the first committed plant (12M iterations)
#: lay between 1.85 and 2.01 locally and reached 1.806 on the CI runner, 1.5 percent
#: above the limit (#5753); the plant was then enlarged (see ``OWNED_PLANT_ITERATIONS``).
#: The limit is 1.78: 4 percent below the smallest first-plant value, 8 percent
#: above the largest calibration value, 28 percent above the median clean ratio
#: and 18 percent above the largest ratio any nightly run showed (1.51). Figures
#: and method:
#: ``docs/adr/4.x/2026-10-05-2-runner-relative-performance-budgets.md``.
#: Replaces the absolute 2.5 s (#5419).
OWNED_CHECKOUT_RATIO_LIMIT = 1.30

#: Ratio limit for ``--help`` start-up over the fixed interpreter workload.
#: Catches the ~1.8 s import-time tax #4409 removed (``--help`` fell from
#: ~3.2 s to ~1.0 s) returning, without naming a number of seconds. Calibration
#: 1 (local): 60 clean ratios lay between 2.12 and 2.59 and 20 planted ratios
#: between 3.23 and 3.58, which gave 2.90. Calibration 2 (CI, #7454): the nightly
#: runner put clean ratios above 2.90 on 4 of 41 runs (2.927, 2.942, 2.950, 2.987;
#: the other 37 passed at or below 2.90), with no product change. 3.35 is 12 percent
#: above the largest CI clean ratio (2.987). Figures and method: decision record
#: ``docs/adr/4.x/2026-10-05-2-runner-relative-performance-budgets.md``,
#: "CI recalibration 2026-11-08 (#7454)".
STARTUP_RATIO_LIMIT = 3.35

#: Ratio limit for a WARM (second) ``context list --json`` over the fixed
#: interpreter workload. The regression it exists for is the ~11 s
#: from-scratch asset render coming back on a warm call (WP04's freshness
#: short-circuit dropped): a factor of about ten, against a warm call that
#: costs about a second. 60 warm ratios lay between 2.45 and 2.96; the
#: from-scratch render measured 12.6 to 14.3 (decision record). 6.0 is twice the
#: largest warm value and a little under half the smallest regressed one.
WARM_LEAF_RATIO_LIMIT = 6.0

#: Ratio limit for a charter write command (``charter activate``, ``charter deactivate``) at
#: REPOSITORY scale, over a READ floor (``charter list``) sampled interleaved in the same run.
#: The floor is a read rather than the interpreter start-up floor the owned-checkout ratio uses
#: because the guard is about the compiled-charter write path (#6506), not about start-up.
#:
#: This limit is a RUNAWAY guard, not a regression detector, and the distinction is measured:
#: the command costs 4-6x its own read floor, so its own variance dominates the ratio instead of
#: cancelling against the floor (the owned-checkout ratio works because those commands sit at
#: about 1.4x the floor). On this project size the measured ratio is 3.4-4.6 for the post-fix
#: code and 3.5-6.8 for the pre-fix code across series taken under different machine load, so no
#: limit can separate them reliably; a tighter limit would false-red on the clean tail, which is
#: the failure mode ADR ``2026-10-05-2`` exists to stop and the reason #3787 retired its own
#: ceiling after four ratchets.
#:
#: The exact regression gate for this class is structural and lives in
#: ``tests/charter/activation/test_charter_write_roundtrips.py``: it counts whole-document round
#: trips per recompile (6 after #6506, 18 for the two-cycle shape it replaced) and never consults
#: a clock. This limit catches what a count cannot: a change that makes the command pathologically
#: slow at scale without adding a round trip.
#:
#: Calibration: 8.0 is 74 percent above the largest clean ratio observed (4.58, three rounds under
#: heavy concurrent load) and above every pre-fix ratio measured (3.5 to 6.8). Figures and method:
#: ADR ``docs/adr/4.x/2026-10-31-1-charter-write-budget-for-repository-scale-projects.md``.
CHARTER_WRITE_RATIO_LIMIT = 8.0

#: Lowest clean ratios seen in any calibration series or CI run. They feed the
#: detection threshold of each planted-work test: a plant is only detected when
#: ``clean ratio + cost fraction`` exceeds the limit, so the lower band edge below must
#: stay above ``limit - lowest clean ratio`` (owned: 0.52; start-up: ``limit / lowest - 1``,
#: 0.580 at the limit 3.35). Owned: 0.783 (local, ``agent tasks status``, after #8045; CI lowest
#: 0.979); it was 1.210 before #8045 (#8140).
#: Start-up: 2.120 (throttled calibration); CI sample 1 clean 2.482.
OWNED_LOWEST_CLEAN_RATIO = 0.78
STARTUP_LOWEST_CLEAN_RATIO = 2.12

#: Band, as fractions of the start-up FLOOR median, for the cost of the owned-checkout
#: plant (planted command median minus clean command median, both interleaved with
#: the floor). The lower edge keeps the plant meaningful and must clear the
#: detection threshold (0.52 at the lowest clean ratio): at 0.55 any in-band plant
#: is detected, since 0.78 + 0.55 = 1.33 > 1.30. The upper edge keeps an oversized
#: plant from passing under any limit: an in-band plant is still detected at a limit
#: up to 0.78 + 1.25 = 2.03, under the pinned 1.6 times the limit (2.08). Contains the
#: expected cost fractions at 22M iterations with margin: CI after #8045 0.666 to 0.777
#: at 20M (three runner instances), so about 0.73 to 0.85; local 0.53 to 0.65 at 20M;
#: the fastest earlier runner about 1.08 (0.98 at 20M, #5753). Recalibrated with the
#: limit (#8140; it was 0.62 to 1.30).
#: CI samples: decision record.
OWNED_PLANT_MIN_FRACTION_OF_FLOOR = 0.55
OWNED_PLANT_MAX_FRACTION_OF_FLOOR = 1.25

#: Band, as fractions of the CLEAN ``--help`` median (not the workload), for the cost
#: of the start-up plant. The ratio under test is ``--help`` over the workload, so a
#: plant of fraction ``f`` multiplies the clean ratio by ``1 + f``. Detection needs
#: ``f > 3.35 / clean ratio - 1``, which is 0.580 at the lowest clean ratio 2.12. At
#: 0.62, 2.12 * 1.62 = 3.43 > 3.35 for any in-band plant (2.4 percent above the limit).
#: The upper edge keeps an oversized plant from passing under any limit: an in-band plant
#: is still detected at a limit up to 2.12 * 2.50 = 5.30, 58 percent above 3.35, inside the
#: 1.6 * limit (5.36) that ``test_perf_limit_authority.py`` pins. The edges moved from
#: 0.45 / 1.10 with the limit (#7454); the plant grew from 15M to 25M iterations so the
#: expected cost fraction (about 0.85 to 0.95 on a CI runner, scaled linearly from 0.531
#: at 15M in CI sample 1; local readings in the decision record) sits well inside it.
STARTUP_PLANT_MIN_FRACTION_OF_CLEAN = 0.62
STARTUP_PLANT_MAX_FRACTION_OF_CLEAN = 1.50

#: Iterations of the planted CPU-bound loop (:func:`write_cpu_plant`) for the
#: owned-checkout test. About 47 ns per iteration on the runner, so about 1.0 s of CPU.
#: At 20,000,000 the runner measured 0.666 to 0.777 of the floor after #8045 (floors
#: 1.40 to 2.10 s) and a loaded local machine 0.53 to 0.65, too close to the band's
#: lower edge (0.55); 22,000,000 scales that to about 0.73 to 0.85 on the runner and
#: 0.59 to 0.71 locally, and the fastest earlier runner (0.98 at 20M, floor 1.14 s,
#: #5753) to about 1.08, under the upper edge 1.25 (#8140). At the lowest clean ratio
#: the planted ratio is then about 0.78 + 0.73 = 1.51, 16 percent above the limit 1.30.
#: It was 12,000,000 before #5753, then 20,000,000. The loop is CPU-bound, so it
#: scales with the runner; the test checks the realised cost against the band above on
#: every run.
OWNED_PLANT_ITERATIONS = 22_000_000

#: Iterations of the planted loop for the start-up test: about 43 ns per
#: iteration on the runner, so about 1.1 s. It was 15,000,000 (0.53 of the clean
#: ``--help`` in CI sample 1), sized for the old limit 2.90; at 3.35 the band
#: minimum is 0.62, so the plant is scaled by 5/3 to about 0.88 (#7454).
STARTUP_PLANT_ITERATIONS = 25_000_000

#: The start-up floor for owned-checkout commands: the cheapest command that
#: still pays the full CLI import chain.
STARTUP_FLOOR_ARGV: tuple[str, ...] = ("--version",)

#: Standard-library modules the fixed interpreter workload imports. Fixed, so
#: the workload costs the same in every run on a given machine and carries no
#: product code.
FIXED_WORKLOAD_MODULES: tuple[str, ...] = (
    "argparse",
    "asyncio",
    "csv",
    "dataclasses",
    "decimal",
    "difflib",
    "email.message",
    "fractions",
    "http.client",
    "json",
    "logging",
    "pathlib",
    "pickle",
    "re",
    "shutil",
    "sqlite3",
    "subprocess",
    "tempfile",
    "typing",
    "unittest",
    "urllib.request",
    "xml.etree.ElementTree",
)

#: Generated functions the fixed interpreter workload compiles (about 0.3 s on the calibration machine).
FIXED_WORKLOAD_FUNCTIONS = 12000

_STDERR_TAIL_CHARS = 1500
_FLOOR_LABEL = "floor"


def assert_timing_budget(measured: float, budget: float, *, name: str = "elapsed") -> None:
    """Assert that a measured wall-clock duration stays within *budget*.

    Args:
        measured: the observed wall-clock value (seconds, ms, or whatever
            unit the caller and *budget* agree on -- this helper is
            unit-agnostic, it only compares the two numbers).
        budget: the maximum permitted value for *measured*.
        name: label used in the failure message (defaults to ``"elapsed"``,
            itself a ``TIMING_ASSERTION_VOCABULARY`` token).

    Raises:
        AssertionError: if ``measured > budget``, naming both values and
            *name* so a nightly failure is diagnosable without re-running
            the test.
    """
    assert measured <= budget, f"{name} budget exceeded: measured={measured!r} > budget={budget!r}"


#: Timed calls per in-process measurement (:func:`median_in_process_seconds`).
#: Five, as for the spawned series (:data:`SAMPLE_RUNS`): a one-off stall of the
#: shared runner lands in at most a minority of them, so it cannot decide the
#: median, while a real regression slows every call and still moves it (#7704).
IN_PROCESS_SAMPLE_RUNS = 5


def median_in_process_seconds(
    prepare: Callable[[str], Callable[[], object]],
    *,
    runs: int = IN_PROCESS_SAMPLE_RUNS,
    warmups: int = 1,
    clock: Callable[[], float] = time.perf_counter,
) -> float:
    """Median wall clock of *runs* timed in-process calls, after *warmups* untimed ones (#7704).

    ``prepare(label)`` builds one fresh, untimed fixture (a repository, a
    pipeline, a context) and returns the zero-argument call to time. Labels are
    ``"warmup-<n>"`` and ``"sample-<n>"``, so a caller can give every call its own
    directory.

    The warm-up keeps a once-per-process cost out of the figure: the first
    glossary event of a process imports ``jsonschema`` (about 1 s in the dev
    environment, where the ``lint`` extra pulls in ``rfc3987-syntax``), so a
    single-shot test measured whichever test ran first in the process, not the
    code. Every timed call counts: this is a fixed sampling design, not a retry,
    and a slower code path moves every sample.
    """
    if runs < 1:
        raise ValueError(f"runs must be at least 1, got {runs}")
    for index in range(warmups):
        prepare(f"warmup-{index}")()
    timings: list[float] = []
    for index in range(runs):
        call = prepare(f"sample-{index}")
        start = clock()
        call()
        timings.append(clock() - start)
    return statistics.median(timings)


def expect_budget_exceeded(measured: float, budget: float, *, name: str) -> None:
    """Assert that *measured* is over *budget*: the planted-work counterpart of :func:`assert_timing_budget`.

    Raises:
        AssertionError: if ``measured <= budget``, i.e. the planted slowdown was
            not detected, naming both values and *name* so the failure carries
            the figures a calibration needs.
    """
    if measured > budget:
        return
    raise AssertionError(f"{name} planted work not detected: the budget was not exceeded: measured={measured!r} <= budget={budget!r}")


@dataclass(frozen=True)
class Sample:
    """One timed run: wall-clock seconds, whether it succeeded, and why not."""

    seconds: float
    ok: bool = True
    detail: str = ""


SampleFn = Callable[[], Sample]


@dataclass(frozen=True)
class Series:
    """All samples of one labelled command taken during a measurement."""

    label: str
    samples: tuple[Sample, ...]

    @property
    def failure(self) -> str:
        """The first failed sample's detail, or an empty string when every run succeeded."""
        for sample in self.samples:
            if not sample.ok:
                return f"{self.label}: {sample.detail}"
        return ""

    @property
    def median(self) -> float:
        """Median seconds, or ``inf`` when any run failed or none ran."""
        if not self.samples or self.failure:
            return float("inf")
        return statistics.median(sample.seconds for sample in self.samples)

    @property
    def raw(self) -> list[float]:
        """The sampled durations rounded for a failure message."""
        return [round(sample.seconds, 3) for sample in self.samples]


@dataclass(frozen=True)
class Measurement:
    """The result of one interleaved measurement: the floor and each variant."""

    floor: Series
    variants: Mapping[str, Series]

    def ratio(self, label: str) -> float:
        """Variant median over floor median; ``inf`` when either side failed."""
        floor_median = self.floor.median
        variant_median = self.variants[label].median
        if floor_median == float("inf") or variant_median == float("inf") or floor_median <= 0:
            return float("inf")
        return variant_median / floor_median

    def cost(self, label: str, baseline: str) -> float:
        """Median of *label* minus median of *baseline*, both from this run."""
        return self.variants[label].median - self.variants[baseline].median

    def describe(self, label: str, limit: float, *, title: str) -> str:
        """The assertion name: both medians, the ratio, the limit, the raw samples, any failure."""
        variant = self.variants[label]
        text = (
            f"{title}: command median {variant.median:.3f} s / start-up floor median {self.floor.median:.3f} s "
            f"= ratio {self.ratio(label):.3f} (limit {limit}); command samples {variant.raw}; floor samples {self.floor.raw}"
        )
        failures = [item for item in (self.floor.failure, variant.failure) if item]
        return f"{text}; {'; '.join(failures)}" if failures else text


def measure_group(floor: SampleFn, variants: Mapping[str, SampleFn], *, runs: int = SAMPLE_RUNS) -> Measurement:
    """Take *runs* samples of the floor and of every variant, alternating them.

    Each round runs the floor and every variant once. The order flips on odd
    rounds (floor first, then floor last), so a drift in machine speed during
    the run lands on all series alike. Sampling stops at the first failed run:
    the failure is carried in the result, and a failed series has an infinite
    median.
    """
    order: list[tuple[str, SampleFn]] = [(_FLOOR_LABEL, floor), *variants.items()]
    collected: dict[str, list[Sample]] = {label: [] for label, _ in order}
    for round_index in range(runs):
        spawns = order if round_index % 2 == 0 else list(reversed(order))
        failed = False
        for label, spawn in spawns:
            sample = spawn()
            collected[label].append(sample)
            failed = failed or not sample.ok
        if failed:
            break
    return Measurement(
        floor=Series(_FLOOR_LABEL, tuple(collected.pop(_FLOOR_LABEL))),
        variants={label: Series(label, tuple(samples)) for label, samples in collected.items()},
    )


def measure_interleaved(command: SampleFn, floor: SampleFn, *, runs: int = SAMPLE_RUNS) -> Measurement:
    """Interleave *runs* spawns of one command with *runs* spawns of the floor."""
    return measure_group(floor, {"command": command}, runs=runs)


def spawn_timed(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    accepted_returncodes: Sequence[int] = (0,),
    clock: Callable[[], float] = time.monotonic,
    timeout: float = 120.0,
) -> Sample:
    """Run *argv* once and time it; a rejected exit code fails the sample with the stderr tail."""
    started = clock()
    completed = subprocess.run(list(argv), cwd=cwd, env=dict(env), capture_output=True, text=True, timeout=timeout, check=False)
    seconds = clock() - started
    if completed.returncode in accepted_returncodes:
        return Sample(seconds)
    return Sample(seconds, ok=False, detail=f"exit={completed.returncode}; stderr={completed.stderr[-_STDERR_TAIL_CHARS:]}")


_WORKLOAD_COMPILE = (
    "source = '\\n'.join("
    "f'def f{{i}}(a, b=1):\\n    x = [a, b, {{i}}]\\n    y = {{{{\\'k\\': x, \\'n\\': {{i}}}}}}\\n    return sum(x) + len(y)\\n'"
    " for i in range({functions})); exec(compile(source, 'workload', 'exec'), {{}})"
)


def fixed_workload_argv() -> list[str]:
    """A fresh interpreter doing fixed work: import :data:`FIXED_WORKLOAD_MODULES`, then compile a fixed generated source.

    The standard-library imports alone cost about a tenth of the CLI start-up
    (they come from cached bytecode), a denominator too small for a stable
    ratio. Compiling and executing a fixed amount of generated source adds the
    parse/compile/allocate work that import itself spends its time on. No
    product code and no third-party package is involved.
    """
    imports = "; ".join(f"import {module}" for module in FIXED_WORKLOAD_MODULES)
    return [sys.executable, "-c", f"{imports}; {_WORKLOAD_COMPILE.format(functions=FIXED_WORKLOAD_FUNCTIONS)}"]


def cli_argv(*args: str, module: str = "specify_cli") -> list[str]:
    """The real CLI entry point: ``python -m <module> <args>`` in a fresh interpreter."""
    return [sys.executable, "-m", module, *args]


_PLANT_TEMPLATE = '''\
"""Test-side planted slowdown: chains to any later sitecustomize, then burns CPU."""
import os
import sys


def _burn(iterations):
    value = 0
    for step in range(iterations):
        value = (value * 31 + step) & 0xFFFFFFFF
    return value


def _chain():
    here = os.path.dirname(os.path.abspath(__file__))
    for entry in sys.path:
        if os.path.abspath(entry or ".") == here:
            continue
        candidate = os.path.join(entry or ".", "sitecustomize.py")
        if os.path.isfile(candidate):
            with open(candidate, encoding="utf-8") as handle:
                exec(compile(handle.read(), candidate, "exec"), {{"__name__": "sitecustomize", "__file__": candidate}})
            return


_TOKEN = {token!r}
_BURNED = _TOKEN is None or _TOKEN in sys.argv[1:]
if _BURNED:
    _burn({iterations})
_chain()
'''


def plant_source(iterations: int, *, argv_token: str | None = None) -> str:
    """The ``sitecustomize.py`` text: a fixed-iteration CPU-bound loop, optionally gated on an argv token."""
    return _PLANT_TEMPLATE.format(iterations=int(iterations), token=argv_token)


def write_cpu_plant(directory: Path, iterations: int, *, argv_token: str | None = None) -> Path:
    """Write the planted ``sitecustomize.py`` into *directory* and return the directory.

    Put it first on the child's ``PYTHONPATH`` with :func:`with_plant`. The
    loop is CPU-bound and fixed-iteration, so it scales with the machine the
    way real work does; a sleep would not.
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sitecustomize.py").write_text(plant_source(iterations, argv_token=argv_token), encoding="utf-8")
    return directory


def with_plant(env: Mapping[str, str], plant_directory: Path) -> dict[str, str]:
    """A copy of *env* with *plant_directory* first on ``PYTHONPATH``."""
    existing = env.get("PYTHONPATH", "")
    return {**env, "PYTHONPATH": f"{plant_directory}{os.pathsep}{existing}" if existing else str(plant_directory)}
