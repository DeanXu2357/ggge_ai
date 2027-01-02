"""Run one stage on the phone with the ggge_ai_2 agent.

usage:
  uv run python scripts/run_loop_v2.py (--stage STAGE | --survey-stage STAGE)
      [--resurvey] [--keep-frames] [--auto-checked]
      [--serial R5CRC37JBYJ] [--device adb|service] [--device-socket PATH]
      [--llm-config PATH] [--stages PATH] [--trace-plans] [--otlp-endpoint HOST:PORT]

docs/spec/run-loop-options.md describes each option.

Start on any screen that the agent knows. --stage and --survey-stage give the id of the stage
that the run enters, for example story-1-1-hard. With --stage, the run clears the stage. With
--survey-stage, the run surveys the map, ends when the map sync ends, and leaves the battle
open. The run finds the stage in the lists. A battle that is open at the start is always given
up, also when it is a battle of the same stage. With --auto-checked, the run stays in the open
battle and does not check its stage.
--llm-config names the models that the run asks, and the order of their fallback. The run needs
ANTHROPIC_API_KEY in the environment only when the config uses a model of Anthropic. The stage
store reads GGGE_DATABASE_URL. Evidence:
data/runs/<timestamp>/run.json, run.log, steps.jsonl and frames/. run.json gives the
versions, the start options, and the start and the end of the run. frames/ holds the frame of
each cycle without loss, as <seq>.png. The run never deletes it: the caller deletes it after
the check of the result. With --keep-frames, stream/ holds each frame that the interpreter
reads, and frames.csv gives the capture time of each seq. At the end, the run deletes stream/
of each run before the newest 20 runs that have one, as scripts/prune_runs.py does.
--device service reaches the phone through the device service on --device-socket; the
service must run.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
from contextlib import ExitStack
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from random import Random
from threading import Event
from types import FrameType
from typing import Any


from ggge_ai_2.actuator.adb import AdbActuator
from ggge_ai_2.actuator.contract import Actuator
from ggge_ai_2.actuator.service import ServiceActuator
from ggge_ai_2.actuator.traced import TracedActuator
from ggge_ai_2.belief.contract import Belief, UiBasis, UiSource
from ggge_ai_2.belief.decisions import DecisionLog
from ggge_ai_2.agent.loop import Agent, RunResult, cycle_log
from ggge_ai_2.agent.stage_plan_controller import (
    StagePlanController,
    StageSurvey,
)
from ggge_ai_2.agent.traced import TracedPlanController
from ggge_ai_2.agent.unreadable_recovery import HandleUnreadablePlanController
from ggge_ai_2.planner.find_stage import StageTarget
from ggge_ai_2.planner.map_sync import MapSyncPlanner
from ggge_ai_2.planner.traced import TracedMapSyncFactory
from ggge_ai_2.agent.retention import prune_frames
from ggge_ai_2.agent.runlog import RunLog
from ggge_ai_2.agent.runmeta import RunMeta, llm_config, script_version
from ggge_ai_2.interpreter.auto_cue import AutoCueInterpreter
from ggge_ai_2.interpreter.contract import Interpreter
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.interpreter.llm import LlmInterpreter
from ggge_ai_2.interpreter.llm_prompt import system_prompt
from ggge_ai_2.interpreter.kept import KeptInterpreter
from ggge_ai_2.interpreter.logged import LoggedInterpreter
from ggge_ai_2.interpreter.power_save_cue import PowerSaveCueInterpreter
from ggge_ai_2.interpreter.traced import TracedInterpreter
from ggge_ai_2.interpreter.unit_list_cue import UnitListCueInterpreter
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.unitdetailparser.unmatched import UnmatchedFrameSaver
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from ggge_ai_2.stagedata.store import PostgresStageStore
from ggge_ai_2.device.session import DeviceSession
from ggge_ai_2.device.status import read_environment, service_info
from ggge_ai_2.stream.adb import AdbScreencapStream
from ggge_ai_2.stream.service import ServiceStream
from ggge_ai_2.textreader.background import BackgroundTextReader
from ggge_ai_2.textreader.config import load_workers
from ggge_ai_2.textreader.llm import LlmTextReader
from ggge_ai_2.llm.config import load_llm
from ggge_ai_2.llm.contract import LlmCaller, LlmUnavailable
from ggge_ai_2.textreader.traced import TracedTextReader
from ggge_ai_2.telemetry.log_filter import TraceContextFilter
from ggge_ai_2.telemetry.setup import start_tracing
from ggge_ai_2.stream.contract import Stream
from ggge_ai_2.stream.files import FrameFiles
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.contract import Outcome, UiScreen, UiState
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.stages import load_chart

SCREEN = (2340, 1080)
PACKAGE = "com.bandainamcoent.gget_WW"
_RECORD_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": record.created,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **{key: value for key, value in vars(record).items() if key not in _RECORD_FIELDS},
        }
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=str)


@dataclass(frozen=True)
class NullDomain:
    def absorb(self, intent: object, outcome: Outcome | None) -> NullDomain:
        return self


# The first delay and the pair gap of the still check, in seconds. On adb, each screencap
# takes about 1.3 s and spaces the frames by itself.
SPACING = {"adb": (0.0, 0.0), "service": (0.4, 0.6)}


def default_socket() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "ggge-device.sock"


def service_target(socket: Path) -> str:
    return f"unix://{socket.resolve()}"


def connect(stack: ExitStack, device: str, serial: str, socket: Path) -> tuple[Stream, Actuator]:
    if device == "adb":
        return AdbScreencapStream(serial), AdbActuator(serial)
    stream = ServiceStream()
    session = DeviceSession.open(
        service_target(socket), "run_loop_v2", stream.on_packet, stream.on_interrupted
    )
    stack.callback(session.close)
    return stream, ServiceActuator(session)


def stage_id(text: str) -> str:
    if StageTarget.parse(text) is None:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a stage id such as 'story-1-1-hard': the place of the series in"
            " the list, the number of the stage, and the difficulty"
        )
    return text


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one stage on the phone.")
    parser.add_argument("--serial", default="R5CRC37JBYJ")
    parser.add_argument(
        "--device",
        choices=sorted(SPACING),
        default="adb",
        help="reach the phone with adb directly, or through the device service",
    )
    parser.add_argument(
        "--device-socket",
        type=Path,
        default=default_socket(),
        help="the Unix socket of the device service",
    )
    parser.add_argument("--stages", type=Path, default=Path("assets/ui_stages/stages.json"))
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--stage", type=stage_id, help="the id of the stage that the run clears")
    target.add_argument(
        "--survey-stage",
        type=stage_id,
        metavar="STAGE",
        help="the id of the stage that the run surveys; the run ends when the map sync ends",
    )
    parser.add_argument(
        "--trace-plans",
        action="store_true",
        help="write the input and the output of each plan step to run.log",
    )
    parser.add_argument(
        "--keep-frames",
        action="store_true",
        help="also keep each frame that the interpreter reads, and its capture time, in the stream"
        " directory of the run",
    )
    parser.add_argument(
        "--auto-checked",
        action="store_true",
        help="start on the overview of a stage in progress; AUTO was turned off by hand",
    )
    parser.add_argument(
        "--llm-config",
        type=Path,
        default=Path("config/llm.yaml"),
        help="the models that name the unknown screens and read the text of the survey",
    )
    parser.add_argument(
        "--otlp-endpoint",
        help="also send the spans to this OTLP gRPC endpoint, for example localhost:4317"
        " of the Jaeger that scripts/fetch_jaeger.sh downloads",
    )
    parser.add_argument(
        "--resurvey",
        action="store_true",
        help="survey the stage again when the store has its data; --survey-stage always does",
    )
    return parser.parse_args(argv)


def app_version(serial: str) -> str:
    result = subprocess.run(
        ["adb", "-s", serial, "shell", "dumpsys", "package", PACKAGE],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    for line in result.stdout.splitlines():
        before, _, value = line.strip().partition("versionName=")
        if not before and value:
            return value
    raise RuntimeError(f"dumpsys shows no versionName of {PACKAGE}")


def on_terminal(record: logging.LogRecord) -> bool:
    if record.name == cycle_log.name:
        return True
    return record.levelno >= logging.WARNING and record.name.startswith("ggge_ai_2")


def configure_logging(run_dir: Path) -> None:
    to_file = logging.FileHandler(run_dir / "run.log", encoding="utf-8")
    to_file.setFormatter(JsonLineFormatter())
    to_file.addFilter(TraceContextFilter())
    to_stderr = logging.StreamHandler(sys.stderr)
    to_stderr.setLevel(logging.INFO)
    to_stderr.addFilter(on_terminal)
    to_stderr.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[to_file, to_stderr])
    for noisy in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def run_phase(agent: Agent) -> RunResult:
    try:
        return agent.run()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # Ctrl-C sends SIGINT to the adb child too. The adb call then fails.
        if agent.stop.is_set():
            return RunResult.STOPPED
        raise


def stop_on_interrupt(stop: Event) -> None:
    def handle(signum: int, frame: FrameType | None) -> None:
        if stop.is_set():
            signal.default_int_handler(signum, frame)
        stop.set()

    signal.signal(signal.SIGINT, handle)


def main() -> int:
    args = parse_args()
    survey_stage = args.survey_stage is not None
    stage = args.survey_stage if survey_stage else args.stage
    with args.stages.open(encoding="utf-8") as stages_file:
        raw_stages = json.load(stages_file)
    uisim = ChartUiSim(load_chart(args.stages))
    interpreter_llm = load_llm(args.llm_config, LlmCaller.INTERPRETER)
    text_llm = load_llm(args.llm_config, LlmCaller.TEXT_READER)
    text_workers = load_workers(args.llm_config)
    used_llm_config = llm_config(args.llm_config)
    try:
        interpreter_llm.check()
        text_llm.check()
    except LlmUnavailable as error:
        print(f"LLM not ready: {error}", file=sys.stderr)
        return 2
    started = datetime.now().astimezone()
    run_dir = Path("data/runs") / started.strftime("%Y%m%d-%H%M%S")
    files = FrameFiles(run_dir)
    runlog = RunLog(run_dir, files)
    decisions = DecisionLog(path=run_dir / "decisions.jsonl")
    # Warning: the AUTO and unit list cues serve only the LLM interpreter. Remove them
    # together with it.
    fallback = TracedInterpreter(
        AutoCueInterpreter(
            UnitListCueInterpreter(
                LoggedInterpreter(LlmInterpreter(interpreter_llm, system_prompt(raw_stages)))
            )
        ),
        "fallback",
    )

    service, device_environment = None, None
    if args.device == "service":
        target = service_target(args.device_socket)
        service, device_environment = service_info(target), read_environment(target, PACKAGE)
        # The service can hold a different phone than '--serial' names.
        game_version = device_environment["game"]["version_name"]
    else:
        game_version = app_version(args.serial)
    script = script_version(Path(__file__).resolve().parent)
    environment = {"script": script, "device_service": device_environment}
    code_version = script["revision"][:8] + ("-dirty" if script["modified"] else "")
    versions = game_version, code_version
    # The run log keeps the seed, so that a replay of the survey takes the same swipes.
    seed = Random().getrandbits(32)
    meta = RunMeta(
        run_id=run_dir.name,
        started_at=started,
        command=tuple(sys.argv),
        code_version=versions[1],
        app_version=versions[0],
        stage=stage,
        survey_stage=survey_stage,
        seed=seed,
        device=args.device,
        serial=args.serial,
        service=service,
        environment=environment,
        llm_config=used_llm_config,
    )
    meta.write(run_dir)
    exit_code: int | None = None
    error: str | None = None
    try:
        with (
            files,
            PostgresStageStore() as store,
            BackgroundTextReader(
                TracedTextReader(LlmTextReader(text_llm)), text_workers
            ) as text_reader,
        ):
            interpreter = TracedInterpreter(
                PowerSaveCueInterpreter(
                    LoggedInterpreter(
                        ElementFirstInterpreter(
                            DETECTORS,
                            DefinitionScreenModel(load_definitions(SCREENS)),
                            OpenCvMapParser(),
                            UnmatchedFrameSaver(OpenCvUnitDetailParser(), files),
                            text_reader,
                        )
                    )
                ),
                "primary",
            )
            survey = StageSurvey(
                store,
                stage,
                *versions,
                run_dir.name,
                args.resurvey,
                StitchMapGeometry(),
                Random(seed),
                args.auto_checked,
                text_reader,
                run_dir,
                TracedMapSyncFactory(MapSyncPlanner),
                survey_stage,
                decisions,
            )
            exit_code = play(
                run_dir,
                runlog,
                decisions,
                args.serial,
                KeptInterpreter(interpreter, files) if args.keep_frames else interpreter,
                fallback,
                uisim,
                survey,
                seed,
                args.trace_plans,
                args.device,
                args.device_socket,
                args.otlp_endpoint,
                environment,
            )
            return exit_code
    except BaseException as raised:
        error = type(raised).__name__
        raise
    finally:
        meta.ended(datetime.now().astimezone(), exit_code, error).write(run_dir)
        pruned = prune_frames(run_dir.parent)
        if pruned:
            print(f"deleted the frames of {len(pruned)} older runs")


def play_stage(
    stream: Stream,
    actuator: Actuator,
    interpreter: Interpreter,
    fallback: Interpreter,
    uisim: ChartUiSim,
    survey: StageSurvey,
    stop: Event,
    runlog: RunLog | None = None,
    decisions: DecisionLog | None = None,
    first_delay: float = 0.0,
    pair_gap: float = 0.0,
) -> RunResult:
    search = BfsUiSearch(uisim)

    def controller(goal: UiScreen, setup: StageSurvey | None) -> TracedPlanController[Any]:
        stage = StagePlanController(goal, uisim, search, SCREEN, setup)
        return TracedPlanController(HandleUnreadablePlanController(stage, SCREEN))

    agent = Agent(
        stream=stream,
        actuator=actuator,
        interpreter=interpreter,
        fallback=fallback,
        uisim=uisim,
        plan_controller=controller(UiScreen.DROP_REWARD_RESULT, survey),
        belief=Belief(
            ui=UiState(UiScreen.STORY_STAGE_LIST),
            ui_basis=UiBasis(UiSource.ASSUMED),
            domain=NullDomain(),
        ),
        stop=stop,
        runlog=runlog,
        first_delay=first_delay,
        pair_gap=pair_gap,
        decisions=decisions if decisions is not None else DecisionLog(),
    )
    result = run_phase(agent)
    if survey.survey_stage:
        print(f"survey of {survey.stage}: {result}")
        return result
    print(f"phase 1 (to {UiScreen.DROP_REWARD_RESULT}): {result}")
    if result is RunResult.DONE:
        agent = replace(agent, plan_controller=controller(UiScreen.STORY_STAGE_LIST, None))
        result = run_phase(agent)
        print(f"phase 2 (to {UiScreen.STORY_STAGE_LIST}): {result}")
    return result


def play(
    run_dir: Path,
    runlog: RunLog,
    decisions: DecisionLog,
    serial: str,
    interpreter: Interpreter,
    fallback: Interpreter,
    uisim: ChartUiSim,
    survey: StageSurvey,
    seed: int,
    trace_plans: bool,
    device: str,
    device_socket: Path,
    otlp_endpoint: str | None,
    environment: dict[str, Any],
) -> int:
    configure_logging(run_dir)
    if trace_plans:
        logging.getLogger("ggge_ai_2.agent.trace").setLevel(logging.DEBUG)
    stop = Event()
    stop_on_interrupt(stop)
    logging.getLogger(__name__).info(
        "stage",
        extra={
            "stage": survey.stage,
            "survey_stage": survey.survey_stage,
            "app_version": survey.app_version,
            "code_version": survey.code_version,
            "resurvey": survey.resurvey,
            "seed": seed,
            "device": device,
        },
    )
    logging.getLogger(__name__).info("environment", extra=environment)
    first_delay, pair_gap = SPACING[device]
    with ExitStack() as stack:
        provider = start_tracing(
            run_dir / "spans.jsonl",
            run_dir.name,
            survey.code_version,
            survey.stage,
            otlp_endpoint,
        )
        stack.callback(provider.shutdown)
        stream, actuator = connect(stack, device, serial, device_socket)
        actuator = TracedActuator(actuator)
        result = play_stage(
            stream,
            actuator,
            interpreter,
            fallback,
            uisim,
            survey,
            stop,
            runlog,
            decisions,
            first_delay,
            pair_gap,
        )
    print(f"run directory: {run_dir}")
    return 0 if result is RunResult.DONE else 1


if __name__ == "__main__":
    sys.exit(main())
