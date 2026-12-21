import itertools

import nuke  # type: ignore

IGNORED_CLASSES = ("BackdropNode", "Viewer", "Root")
TOLERANCE = 1.0
FAN_INPUTS = 4


def hides_input(node):
    knob = node.knob("hide_input")
    return knob is not None and bool(knob.value())


def resolve_source(node):
    visited = set()
    while node is not None and node.Class() == "Dot" and node not in visited:
        visited.add(node)
        node = node.input(0)
    return node


def node_keys(nodes):
    keys = {}
    counts = {}
    for node in nodes:
        count = counts.get(node.name(), 0) + 1
        counts[node.name()] = count
        suffix = "#{}".format(count) if count > 1 else ""
        keys[node] = node.name() + suffix
    return keys


def logical_edges(nodes, keys):
    edges = set()
    for node in nodes:
        if node.Class() == "Dot":
            continue
        for index in range(node.inputs()):
            source = resolve_source(node.input(index))
            if source in keys:
                edges.add((keys[source], keys[node], index))
    return sorted(edges)


def node_rect(node, node_size):
    width, height = node_size(node)
    return [node.xpos(), node.ypos(), node.xpos() + width, node.ypos() + height]


def backdrop_rect(backdrop):
    left, top = backdrop.xpos(), backdrop.ypos()
    right = left + int(backdrop["bdwidth"].value())
    return [left, top, right, top + int(backdrop["bdheight"].value())]


def visible_links(nodes, keys):
    links = []
    for node in nodes:
        if hides_input(node):
            continue
        for index in range(node.inputs()):
            source = node.input(index)
            if source in keys:
                links.append((keys[source], keys[node]))
    return links


def snapshot(node_size):
    everything = nuke.allNodes()
    nodes = [node for node in everything if node.Class() not in IGNORED_CLASSES]
    backdrops = [node for node in everything if node.Class() == "BackdropNode"]
    keys = node_keys(nodes)
    return {
        "nodes": {
            keys[node]: {"class": node.Class(), "rect": node_rect(node, node_size)}
            for node in nodes
        },
        "backdrops": {node.name(): backdrop_rect(node) for node in backdrops},
        "edges": logical_edges(nodes, keys),
        "links": visible_links(nodes, keys),
    }


def content_bounds(state):
    rects = [record["rect"] for record in state["nodes"].values()]
    rects += list(state["backdrops"].values())
    return (
        min(rect[0] for rect in rects),
        min(rect[1] for rect in rects),
        max(rect[2] for rect in rects),
        max(rect[3] for rect in rects),
    )


def center(rect):
    return (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0


def rects_overlap(first, second):
    horizontal = first[0] < second[2] and second[0] < first[2]
    return horizontal and first[1] < second[3] and second[1] < first[3]


def orientation(first, second, third):
    value = (second[0] - first[0]) * (third[1] - first[1])
    value -= (second[1] - first[1]) * (third[0] - first[0])
    if abs(value) < 1e-9:
        return 0
    return 1 if value > 0 else -1


def segments_cross(first, second, third, fourth):
    turns = (
        orientation(first, second, third),
        orientation(first, second, fourth),
        orientation(third, fourth, first),
        orientation(third, fourth, second),
    )
    return 0 not in turns and turns[0] != turns[1] and turns[2] != turns[3]


def segment_hits_rect(start, end, rect):
    left, top, right, bottom = rect
    if max(start[0], end[0]) <= left or min(start[0], end[0]) >= right:
        return False
    if max(start[1], end[1]) <= top or min(start[1], end[1]) >= bottom:
        return False
    corners = ((left, top), (right, top), (right, bottom), (left, bottom))
    for index, corner in enumerate(corners):
        if segments_cross(start, end, corner, corners[(index + 1) % 4]):
            return True
    return left < start[0] < right and top < start[1] < bottom


def link_segments(state):
    nodes = state["nodes"]
    segments = []
    for source, target in state["links"]:
        start = center(nodes[source]["rect"])
        end = center(nodes[target]["rect"])
        segments.append((source, target, start, end))
    return segments


def count_overlaps(nodes):
    rects = [record["rect"] for record in nodes.values()]
    pairs = itertools.combinations(rects, 2)
    return sum(rects_overlap(first, second) for first, second in pairs)


def encloses(outer, inner):
    return outer[0] <= inner[0] and outer[1] <= inner[1] and (
        inner[2] <= outer[2] and inner[3] <= outer[3]
    )


def count_backdrop_overlaps(backdrops):
    pairs = itertools.combinations(backdrops.values(), 2)
    return sum(
        rects_overlap(first, second)
        and not (encloses(first, second) or encloses(second, first))
        for first, second in pairs
    )


def fan_targets(segments):
    counts = {}
    for _, target, _, _ in segments:
        counts[target] = counts.get(target, 0) + 1
    return set(target for target, count in counts.items() if count >= FAN_INPUTS)


def count_diagonals(segments):
    total = 0
    fans = fan_targets(segments)
    for _, target, start, end in segments:
        if target in fans:
            continue
        vertical = abs(start[0] - end[0]) <= TOLERANCE
        horizontal = abs(start[1] - end[1]) <= TOLERANCE
        total += not (vertical or horizontal)
    return total


def count_crossings(segments):
    total = 0
    for first, second in itertools.combinations(segments, 2):
        if set(first[:2]) & set(second[:2]):
            continue
        total += segments_cross(first[2], first[3], second[2], second[3])
    return total


def count_links_through_nodes(segments, nodes):
    total = 0
    for source, target, start, end in segments:
        for name, record in nodes.items():
            if name in (source, target):
                continue
            total += segment_hits_rect(start, end, record["rect"])
    return total


def bounding_area(nodes):
    rects = [record["rect"] for record in nodes.values()]
    if not rects:
        return 0
    width = max(rect[2] for rect in rects) - min(rect[0] for rect in rects)
    height = max(rect[3] for rect in rects) - min(rect[1] for rect in rects)
    return width * height


def measure(state):
    segments = link_segments(state)
    nodes = state["nodes"]
    process = {
        name: record for name, record in nodes.items() if record["class"] != "Dot"
    }
    return {
        "nodes": len(process),
        "dots": len(nodes) - len(process),
        "backdrops": len(state["backdrops"]),
        "overlaps": count_overlaps(nodes),
        "backdrop_overlaps": count_backdrop_overlaps(state["backdrops"]),
        "diagonal_links": count_diagonals(segments),
        "crossings": count_crossings(segments),
        "links_through_nodes": count_links_through_nodes(segments, nodes),
        "area_per_node": int(bounding_area(nodes) / max(len(process), 1)),
    }


def members(state, backdrop):
    rect = state["backdrops"][backdrop]
    names = set()
    for name, record in state["nodes"].items():
        x, y = center(record["rect"])
        if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
            names.add(name)
    return names


def backdrop_retention(before, after):
    kept = 0
    total = 0
    for backdrop in before["backdrops"]:
        original = members(before, backdrop) & set(after["nodes"])
        total += len(original)
        if backdrop in after["backdrops"]:
            kept += len(original & members(after, backdrop))
    return round(kept / float(total), 3) if total else 1.0


def rect_gap(first, second):
    horizontal = max(first[0] - second[2], second[0] - first[2], 0)
    vertical = max(first[1] - second[3], second[1] - first[3], 0)
    return (horizontal**2 + vertical**2) ** 0.5


def closeness(first, second):
    first_center, second_center = center(first), center(second)
    spread = (first_center[0] - second_center[0]) ** 2
    spread += (first_center[1] - second_center[1]) ** 2
    return rect_gap(first, second), spread**0.5


def sticky_anchors(state):
    nodes = state["nodes"]
    anchors = {
        name: record["rect"]
        for name, record in nodes.items()
        if record["class"] not in ("Dot", "StickyNote")
    }
    result = {}
    for name, record in nodes.items():
        if record["class"] == "StickyNote" and anchors:
            result[name] = min(
                anchors, key=lambda key: (closeness(record["rect"], anchors[key]), key)
            )
    return result


def sticky_retention(before, after):
    original = sticky_anchors(before)
    if not original:
        return 1.0
    final = sticky_anchors(after)
    kept = sum(final.get(name) == anchor for name, anchor in original.items())
    return round(kept / float(len(original)), 3)


def verdict(before, after, metrics):
    problems = []
    if before["edges"] != after["edges"]:
        problems.append("connections changed")
    keys = ("overlaps", "backdrop_overlaps", "diagonal_links", "links_through_nodes")
    for key in keys:
        if metrics[key]:
            problems.append("{} {}".format(metrics[key], key.replace("_", " ")))
    return problems
