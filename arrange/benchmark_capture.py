import importlib
import json
import os
import sys
import time
import traceback
from pathlib import Path

import nuke  # type: ignore
from PySide2 import QtCore, QtGui, QtWidgets  # type: ignore

ARRANGE_DIRECTORY = Path(__file__).resolve().parent
BENCHMARK_SCRIPT = ARRANGE_DIRECTORY / "benchmark.nk"
POLL_DELAY = 500
DRAW_DELAY = 200
FIT_MARGIN = 0.9
CROP_MARGIN = 100
MAX_DIALOGS = 50
MAX_LISTED_NODES = 5
HIDDEN_ARROWS = ("expression_arrows", "link_knob_arrows", "clone_arrows")


def import_arrange(module):
    if str(ARRANGE_DIRECTORY.parent) not in sys.path:
        sys.path.insert(0, str(ARRANGE_DIRECTORY.parent))
    return importlib.import_module("arrange." + module)


model = import_arrange("model")
arrange_nodes = import_arrange("arrange_nodes")
metrics = import_arrange("benchmark_metrics")


class Benchmark(object):
    def __init__(self, output, names):
        self.output = output
        self.names = names
        self.groups = []
        self.results = []
        self.case = {}
        self.preferences = {}

    def start(self):
        self.output.mkdir(parents=True, exist_ok=True)
        self.hide_arrows()
        nuke.nodePaste(str(BENCHMARK_SCRIPT))
        for node in nuke.allNodes():
            node.setSelected(False)
        expand_pane(visible_dags()[-1])
        groups = sorted(nuke.allNodes("Group"), key=lambda group: group.name())
        self.groups = [group for group in groups if self.wanted(group.name())]
        later(self.next_case)

    def hide_arrows(self):
        preferences = nuke.toNode("preferences")
        for name in HIDDEN_ARROWS:
            self.preferences[name] = preferences[name].value()
            preferences[name].setValue(False)

    def restore_arrows(self):
        preferences = nuke.toNode("preferences")
        for name, value in self.preferences.items():
            preferences[name].setValue(value)

    def wanted(self, name):
        return not self.names or any(part in name for part in self.names)

    def next_case(self):
        if not self.groups:
            self.finish()
            return
        group = self.groups.pop(0)
        self.case = {"group": group, "name": group.name()}
        nuke.showDag(group)
        later(self.frame_before)

    def frame_before(self):
        group = self.case["group"]
        with group:
            self.case["before"] = metrics.snapshot(model.node_size)
        self.case["crop"] = fit_view(group, self.case["before"])
        later(self.shoot_before)

    def shoot_before(self):
        group = self.case["group"]
        self.case["before_image"] = capture(group, self.case["crop"], "before")
        started = time.perf_counter()
        with group:
            arrange_nodes.arrange_candidates(nuke.allNodes(), False, False)
        self.case["seconds"] = round(time.perf_counter() - started, 2)
        with group:
            self.case["unstable"] = moved_on_rearrange(group)
        later(self.frame_after)

    def frame_after(self):
        group = self.case["group"]
        model.size_cache.clear()
        with group:
            self.case["after"] = metrics.snapshot(model.node_size)
        self.case["crop"] = fit_view(group, self.case["after"])
        later(self.shoot_after)

    def shoot_after(self):
        group = self.case["group"]
        image = capture(group, self.case["crop"], "after")
        self.results.append(case_result(self.case, image))
        later(self.next_case)

    def finish(self):
        with nuke.root():
            for node in nuke.allNodes():
                node.setSelected(True)
            nuke.nodeCopy(str(self.output / "benchmark_after.nk"))
        self.write_report()
        quit_nuke()

    def write_report(self):
        report = self.output / "report.json"
        report.write_text(json.dumps(self.results, indent=4), encoding="utf-8")


def layout_positions(group):
    positions = {}
    for node in group.nodes():
        if node.Class() == "Dot":
            continue
        size = ()
        if node.Class() == "BackdropNode":
            size = (node["bdwidth"].value(), node["bdheight"].value())
        positions[node.name()] = (node.xpos(), node.ypos()) + size
    return positions


def moved_on_rearrange(group):
    before = layout_positions(group)
    arrange_nodes.arrange_candidates(group.nodes(), False, False)
    after = layout_positions(group)
    return sorted(name for name in after if before.get(name) != after[name])


def case_result(case, after_image):
    before = case["before"]
    after = case["after"]
    metrics_after = metrics.measure(after)
    problems = metrics.verdict(before, after, metrics_after)
    if case["unstable"]:
        names = ", ".join(case["unstable"][:MAX_LISTED_NODES])
        problems.append(
            "{} nodes move on a second arrange: {}".format(len(case["unstable"]), names)
        )
    return {
        "name": case["name"],
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "seconds": case["seconds"],
        "backdrop_retention": metrics.backdrop_retention(before, after),
        "sticky_retention": metrics.sticky_retention(before, after),
        "before": metrics.measure(before),
        "after": metrics_after,
        "images": [case["before_image"], after_image],
    }


def quit_nuke():
    BENCHMARK.restore_arrows()
    nuke.root().setModified(False)
    nuke.scriptExit()


def later(callback):
    QtCore.QTimer.singleShot(DRAW_DELAY, guarded(callback))


def guarded(callback):
    def run():
        try:
            callback()
        except Exception:
            BENCHMARK.results.append(
                {"status": "ERROR", "error": traceback.format_exc()}
            )
            BENCHMARK.write_report()
            quit_nuke()

    return run


def visible_dags():
    widgets = QtWidgets.QApplication.allWidgets()
    return [
        widget
        for widget in widgets
        if "DAG" in widget.objectName() and widget.isVisible()
    ]


def expand_pane(widget):
    child = widget
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QtWidgets.QSplitter):
            sizes = [0] * parent.count()
            sizes[parent.indexOf(child)] = 1
            parent.setSizes(sizes)
        child = parent
        parent = parent.parentWidget()


def open_dialogs():
    return [
        widget
        for widget in QtWidgets.QApplication.topLevelWidgets()
        if widget.isVisible()
        and (isinstance(widget, QtWidgets.QDialog) or widget.isModal())
    ]


def close_dialogs():
    for _ in range(MAX_DIALOGS):
        dialogs = open_dialogs()
        if not dialogs:
            return
        for widget in dialogs:
            widget.close()
        QtWidgets.QApplication.processEvents()


def deselect(group):
    with group:
        for node in nuke.allNodes():
            node.setSelected(False)


def fit_view(group, state):
    close_dialogs()
    deselect(group)
    dag = visible_dags()[-1]
    left, top, right, bottom = metrics.content_bounds(state)
    width = max(right - left, 1)
    height = max(bottom - top, 1)
    scale = FIT_MARGIN * min(dag.width() / float(width), dag.height() / float(height))
    with group:
        nuke.zoom(scale, ((left + right) / 2.0, (top + bottom) / 2.0))
    return crop_rect(dag, width * scale, height * scale)


def crop_rect(dag, width, height):
    crop_width = min(int(width) + 2 * CROP_MARGIN, dag.width())
    crop_height = min(int(height) + 2 * CROP_MARGIN, dag.height())
    origin = dag.mapToGlobal(QtCore.QPoint(0, 0))
    x = origin.x() + (dag.width() - crop_width) // 2
    y = origin.y() + (dag.height() - crop_height) // 2
    return x, y, crop_width, crop_height


def capture(group, crop, stage):
    close_dialogs()
    screen = QtGui.QGuiApplication.primaryScreen()
    image = screen.grabWindow(0, *crop)
    path = BENCHMARK.output / "{}_{}.png".format(group.name(), stage)
    image.save(str(path))
    return str(path)


def names_from_environment():
    text = os.environ.get("BENCHMARK_NAMES", "")
    return [name for name in text.split(",") if name]


BENCHMARK = Benchmark(
    Path(os.environ.get("BENCHMARK_OUTPUT", ARRANGE_DIRECTORY / "benchmark_output")),
    names_from_environment(),
)


def wait_for_dag():
    if visible_dags():
        later(BENCHMARK.start)
    else:
        QtCore.QTimer.singleShot(POLL_DELAY, guarded(wait_for_dag))


QtCore.QTimer.singleShot(POLL_DELAY, guarded(wait_for_dag))
