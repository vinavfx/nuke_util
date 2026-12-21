# -----------------------------------------------------------
# AUTHOR --------> Francisco Contreras
# OFFICE --------> Senior VFX Compositor, Software Developer
# WEBSITE -------> https://vinavfx.com
# -----------------------------------------------------------
import math

import nuke  # type: ignore

from .model import (
    BACKDROP_CLASS,
    VIEWER_CLASS,
    connected_inputs,
    hides_inputs,
    node_size,
)
from .layout import (
    rects_overlap,
    segment_hits_rect,
)
from .backdrops import (
    node_bounds,
)

STICKY_CLASS = "StickyNote"

STICKY_FONT_SIZE = 14

STICKY_GAP = 10

MAX_ANCHOR_GAP = 40

SEARCH_RADIUS = 800

DETOUR = 400

EDGE_OBSTACLES = 40


def rect_distance(first, second):
    horizontal = max(first[0] - second[2], second[0] - first[2], 0)
    vertical = max(first[1] - second[3], second[1] - first[3], 0)
    return math.hypot(horizontal, vertical)


def closeness(first, second):
    first_center, second_center = rect_center(first), rect_center(second)
    spread = math.hypot(
        first_center[0] - second_center[0], first_center[1] - second_center[1]
    )
    return rect_distance(first, second), spread


def nearest_node(rect, nodes, places):
    if not nodes:
        return None
    return min(
        nodes, key=lambda node: (closeness(rect, places[node][0]), places[node][1])
    )


def record_stickies(stickies, nodes):
    records = []
    places = {node: (node_bounds(node), node.name()) for node in nodes}
    for sticky in stickies:
        sticky["note_font_size"].setValue(STICKY_FONT_SIZE)
        anchor = nearest_node(node_bounds(sticky), nodes, places)
        if anchor is not None:
            offset = (sticky.xpos() - anchor.xpos(), sticky.ypos() - anchor.ypos())
            records.append((sticky, anchor, offset))
    return records


def clamp_gap(start, length, low, high):
    gap = max(low - (start + length), start - high, 0)
    if gap <= MAX_ANCHOR_GAP:
        return start
    shift = gap - MAX_ANCHOR_GAP
    return start + shift if start + length < low else start - shift


def preferred_position(anchor, offset, size):
    left, top, right, bottom = node_bounds(anchor)
    x = clamp_gap(left + offset[0], size[0], left, right)
    y = clamp_gap(top + offset[1], size[1], top, bottom)
    return x, y


def expand(rect, margin):
    return rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin


def segment_bounds(segment):
    (start_x, start_y), (end_x, end_y) = segment
    left, right = min(start_x, end_x), max(start_x, end_x)
    return left, min(start_y, end_y), right, max(start_y, end_y)


def rect_center(rect):
    return (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0


def visible_segments(nodes):
    bounds = {node: node_bounds(node) for node in nodes}
    segments = []
    for node in nodes:
        if hides_inputs(node) or node.Class() == BACKDROP_CLASS:
            continue
        for source in connected_inputs(node):
            if source in bounds:
                start = rect_center(bounds[source])
                segments.append((start, rect_center(bounds[node])))
    return segments


class Surroundings(object):
    def __init__(self, obstacles, anchors, segments):
        self.obstacles = list(obstacles)
        self.anchors = anchors
        self.segments = segments

    def add_obstacle(self, rect):
        self.obstacles.append(rect)

    def near(self, rect):
        region = expand(rect, SEARCH_RADIUS)
        obstacles = [item for item in self.obstacles if rects_overlap(item, region)]
        anchors = [item for item in self.anchors if rects_overlap(item, region)]
        segments = [
            item
            for item in self.segments
            if rects_overlap(segment_bounds(item), region)
        ]
        return Surroundings(obstacles, anchors, segments)

    def is_free(self, rect):
        padded = expand(rect, STICKY_GAP)
        return not any(rects_overlap(padded, item) for item in self.obstacles)

    def keeps_anchor(self, rect, anchor):
        distance = closeness(rect, anchor)
        return all(
            closeness(rect, bounds) > distance
            for bounds in self.anchors
            if bounds != anchor
        )

    def crosses_link(self, rect):
        return any(segment_hits_rect(start, end, rect) for start, end in self.segments)


def axis_candidates(origin, size, anchor, obstacles, axis):
    low, high = anchor[axis], anchor[axis + 2]
    values = {origin, (low + high - size) / 2.0, low, high - size}
    for item in obstacles:
        values.add(item[axis] - STICKY_GAP - size)
        values.add(item[axis + 2] + STICKY_GAP)
    return values


def candidate_positions(origin, size, anchor, obstacles):
    center = rect_center(anchor)
    closest = sorted(
        obstacles,
        key=lambda item: math.hypot(
            rect_center(item)[0] - center[0], rect_center(item)[1] - center[1]
        ),
    )[:EDGE_OBSTACLES]
    xs = axis_candidates(origin[0], size[0], anchor, closest, 0)
    ys = axis_candidates(origin[1], size[1], anchor, closest, 1)
    positions = []
    for x in xs:
        for y in ys:
            distance = math.hypot(x - origin[0], y - origin[1])
            if distance <= SEARCH_RADIUS:
                positions.append((distance, x, y))
    return sorted(positions)


def candidate_tier(surroundings, rect, anchor):
    if not surroundings.is_free(rect):
        return None
    tier = 0 if surroundings.keeps_anchor(rect, anchor) else 1
    return tier + (2 if surroundings.crosses_link(rect) else 0)


def free_position(record, surroundings):
    sticky, anchor, offset = record
    size = node_size(sticky)
    origin = preferred_position(anchor, offset, size)
    anchor_bounds = node_bounds(anchor)
    rect = (origin[0], origin[1], origin[0] + size[0], origin[1] + size[1])
    surroundings = surroundings.near(rect)
    positions = candidate_positions(origin, size, anchor_bounds, surroundings.obstacles)
    best = None
    for distance, x, y in positions:
        if best is not None and best[0] == 1 and distance > best[1] + DETOUR:
            break
        rect = (x, y, x + size[0], y + size[1])
        tier = candidate_tier(surroundings, rect, anchor_bounds)
        if tier == 0:
            return x, y
        if tier is not None and (best is None or tier < best[0]):
            best = (tier, distance, x, y)
    return (best[2], best[3]) if best else origin


def context_nodes(node):
    with node.parent():
        return nuke.allNodes()


def place_stickies(records):
    if not records:
        return
    moving = set(record[0].fullName() for record in records)
    nodes = [
        node
        for node in context_nodes(records[0][0])
        if node.Class() != BACKDROP_CLASS and node.fullName() not in moving
    ]
    obstacles = [node_bounds(node) for node in nodes]
    anchors = [
        node_bounds(node)
        for node in nodes
        if node.Class() not in ("Dot", STICKY_CLASS, VIEWER_CLASS)
    ]
    surroundings = Surroundings(obstacles, anchors, visible_segments(nodes))
    for record in records:
        x, y = free_position(record, surroundings)
        sticky = record[0]
        sticky.setXYpos(int(round(x)), int(round(y)))
        surroundings.add_obstacle(node_bounds(sticky))
