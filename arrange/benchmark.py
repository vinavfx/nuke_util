import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ARRANGE_DIRECTORY = Path(__file__).resolve().parent
CAPTURE_SCRIPT = ARRANGE_DIRECTORY / "benchmark_capture.py"
OUTPUT_DIRECTORY = ARRANGE_DIRECTORY / "benchmark_output"
SCREEN = "3840x2160x24"
DISPLAYS = range(90, 100)
SOCKET_TIMEOUT = 10.0


def free_display():
    for number in DISPLAYS:
        if not Path("/tmp/.X11-unix/X{}".format(number)).exists():
            return number
    raise RuntimeError("No free X display between :90 and :99")


def start_server(executable, number):
    command = [executable, ":{}".format(number), "-screen", "0", SCREEN]
    command += ["+extension", "GLX"]
    server = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    socket = Path("/tmp/.X11-unix/X{}".format(number))
    deadline = time.monotonic() + SOCKET_TIMEOUT
    while not socket.exists():
        if server.poll() is not None or time.monotonic() > deadline:
            server.kill()
            raise RuntimeError("Xvfb did not start on :{}".format(number))
        time.sleep(0.2)
    return server


def run_capture(nuke_executable, arguments, number):
    environment = dict(os.environ)
    environment["DISPLAY"] = ":{}".format(number)
    environment["BENCHMARK_OUTPUT"] = str(arguments.output)
    environment["BENCHMARK_NAMES"] = ",".join(arguments.names)
    log_path = arguments.output / "nuke.log"
    with log_path.open("w", encoding="utf-8") as log:
        subprocess.run(
            [nuke_executable, str(CAPTURE_SCRIPT)],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=arguments.timeout,
            check=False,
        )


def summary_line(result):
    if result["status"] == "ERROR":
        return "ERROR " + result.get("error", "")
    after = result["after"]
    return (
        "{status:4} {name:32} {seconds:6.2f}s overlaps={overlaps} "
        "diagonal={diagonal} through={through} crossings={crossings} "
        "backdrops={kept} stickies={stickies} {problems}"
    ).format(
        status=result["status"],
        name=result["name"],
        seconds=result["seconds"],
        overlaps=after["overlaps"],
        diagonal=after["diagonal_links"],
        through=after["links_through_nodes"],
        crossings=after["crossings"],
        kept=result["backdrop_retention"],
        stickies=result.get("sticky_retention", 1.0),
        problems="; ".join(result["problems"]),
    )


def print_report(output):
    report = output / "report.json"
    if not report.exists():
        print("No report was written. See {}".format(output / "nuke.log"))
        return 1
    results = json.loads(report.read_text(encoding="utf-8"))
    for result in results:
        print(summary_line(result))
    passed = sum(result["status"] == "PASS" for result in results)
    print("{}/{} passed. Report: {}".format(passed, len(results), report))
    return 0 if passed == len(results) else 1


def parse_arguments():
    parser = argparse.ArgumentParser(
        description=(
            "Arrange the benchmark groups in Nuke and capture "
            "before/after node graph images."
        )
    )
    parser.add_argument("names", nargs="*", help="Substrings of groups to run")
    parser.add_argument("--output", type=Path, default=OUTPUT_DIRECTORY)
    parser.add_argument("--timeout", type=float, default=900.0)
    return parser.parse_args()


def main():
    arguments = parse_arguments()
    nuke_executable = os.environ.get("NUKE_EXECUTABLE")
    xvfb = shutil.which("Xvfb")
    if not nuke_executable or not xvfb:
        sys.exit("NUKE_EXECUTABLE and Xvfb are required")
    arguments.output.mkdir(parents=True, exist_ok=True)
    report = arguments.output / "report.json"
    if report.exists():
        report.unlink()
    number = free_display()
    server = start_server(xvfb, number)
    try:
        run_capture(nuke_executable, arguments, number)
    finally:
        server.terminate()
        server.wait()
    sys.exit(print_report(arguments.output))


if __name__ == "__main__":
    main()
