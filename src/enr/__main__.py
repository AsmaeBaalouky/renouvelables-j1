"""python -m enr <étape>   avec étape = prepare | model | report | all"""

from __future__ import annotations

import argparse
import time

from enr.config import logger


def main() -> None:
    from enr import model, prepare, report

    steps = {"prepare": prepare.main, "model": model.main, "report": report.main}
    parser = argparse.ArgumentParser(prog="enr", description="Prévision J+1 éolien et solaire")
    parser.add_argument("step", choices=[*steps, "all"])
    args = parser.parse_args()
    t0 = time.perf_counter()
    for name in steps if args.step == "all" else [args.step]:
        logger("enr").info("━━━ %s ━━━", name)
        steps[name]()
    logger("enr").info("Terminé en %.0f s", time.perf_counter() - t0)


if __name__ == "__main__":
    main()
