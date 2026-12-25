"""python -m edgehold COMMAND ... Each command is main(argv) in the module named here, so streams never edit this file."""
import importlib
import sys

COMMANDS = {
    "fixture": ("edgehold.fixture", "rebuild the tiny test fixture"),
    "simulate": ("edgehold.sim.scenarios", "simulate or draw labelled runs: motion files"),
    "render": ("edgehold.sim.render", "turn a motion file into sensor recordings"),
    "analyse": ("edgehold.analysis.pipeline", "recording in, run report out"),
    "coach": ("edgehold.coach.cards", "run reports in, one review card out"),
    "endtoend": ("edgehold.endtoend", "simulate runs, record, analyse, coach, score against the truth, write a report"),
    "validate": ("edgehold.validate.api", "score the validation ladder"),
    "data": ("edgehold.data.manifest", "check and convert the open data sets"),
}


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print("usage: python -m edgehold COMMAND ...\n" + "\n".join(f"  {k:9s} {d}" for k, (_, d) in COMMANDS.items()))
        return int(bool(argv) and argv[0] not in ("-h", "--help"))
    mod = COMMANDS[argv[0]][0]
    try:
        m = importlib.import_module(mod)
    except ModuleNotFoundError as e:
        if e.name and mod.startswith(e.name):
            print(f"{argv[0]}: {mod} is not built yet")
            return 3
        raise
    return m.main(argv[1:]) or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
