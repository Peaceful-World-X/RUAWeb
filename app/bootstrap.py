"""Isolate Kit logs from the worker's line-delimited event stream."""

import os
from pathlib import Path
import traceback

ROOT = Path(__file__).resolve().parents[1]
out = os.fdopen(os.dup(1), "w", buffering=1)


def say(message):
    print("RDW " + message, file=out, flush=True)


def run(main):
    folder = Path(os.environ.get("RD_RUN", ROOT / "runtime/dojo/live")).resolve()
    folder.mkdir(exist_ok=True, parents=True)
    with (folder / "kit.log").open("w") as log:
        os.dup2(log.fileno(), 1)
        os.dup2(log.fileno(), 2)
    try:
        from adapters.robodojo import launch

        os.chdir(folder)
        with launch(folder) as app:
            main(app)
    except BaseException:
        traceback.print_exc()
        say(traceback.format_exc()[-1400:])
        raise
