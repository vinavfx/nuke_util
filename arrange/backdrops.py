# -----------------------------------------------------------
# AUTHOR --------> Francisco Contreras
# OFFICE --------> Senior VFX Compositor, Software Developer
# WEBSITE -------> https://vinavfx.com
# -----------------------------------------------------------
import math
import re

import nuke  # type: ignore

from .model import (
    BACKDROP_CLUSTER_GAP,
    BACKDROP_FONT,
    BACKDROP_FONT_SIZE,
    BACKDROP_MARGIN,
    BACKDROP_PADDING,
    DESCRIPTION_FONT_SIZE,
    EXCLUDED_CLASSES,
    LABEL_FONT,
    MIN_BACKDROP_NODES,
    ROW_UNIT,
    TIGHT_GAP,
    TITLE_FONT_SIZE,
    column_step,
    connected_inputs,
    grid_width,
    hides_inputs,
    is_generation_read,
    is_gizmo,
    node_size,
    related_pairs,
    size_cache,
)
from .layout import (
    rects_overlap,
)

MAX_MEMBERSHIP_ROUNDS = 8


def node_bounds(node):
    width, height = node_size(node)
    return node.xpos(), node.ypos(), node.xpos() + width, node.ypos() + height


def backdrop_bounds(backdrop):
    left, top = backdrop.xpos(), backdrop.ypos()
    right = left + int(backdrop["bdwidth"].value())
    return left, top, right, top + int(backdrop["bdheight"].value())


def contains_center(bounds, node):
    left, top, right, bottom = node_bounds(node)
    center_x, center_y = (left + right) / 2.0, (top + bottom) / 2.0
    return bounds[0] <= center_x <= bounds[2] and bounds[1] <= center_y <= bounds[3]


def area(bounds):
    return (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])


def encloses(outer, inner):
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and (inner[2] <= outer[2] and inner[3] <= outer[3])
    )


def record_backdrops(backdrops, nodes):
    size_cache.clear()
    bounds = {backdrop: backdrop_bounds(backdrop) for backdrop in backdrops}
    by_area = sorted(backdrops, key=lambda backdrop: area(bounds[backdrop]))
    members = {backdrop: [] for backdrop in backdrops}
    for node in nodes:
        holders = [key for key in by_area if contains_center(bounds[key], node)]
        for backdrop in holders:
            if backdrop is holders[0] or encloses(bounds[backdrop], bounds[holders[0]]):
                members[backdrop].append(node)
    records = []
    for backdrop in backdrops:
        nested = [
            other
            for other in backdrops
            if encloses(bounds[backdrop], bounds[other])
            or encloses(bounds[other], bounds[backdrop])
        ]
        inner = [
            other
            for other in nested
            if other is not backdrop and encloses(bounds[backdrop], bounds[other])
        ]
        records.append((backdrop, members[backdrop], nested, inner))
    return records


def are_close(first, second):
    horizontal = max(first[0] - second[2], second[0] - first[2])
    vertical = max(first[1] - second[3], second[1] - first[3])
    return max(horizontal, vertical) <= BACKDROP_CLUSTER_GAP


def largest_cluster(nodes):
    bounds = [node_bounds(node) for node in nodes]
    remaining = set(range(len(nodes)))
    best = []
    while remaining:
        stack = [remaining.pop()]
        cluster = []
        while stack:
            index = stack.pop()
            cluster.append(index)
            near = [
                other for other in remaining if are_close(bounds[index], bounds[other])
            ]
            remaining.difference_update(near)
            stack.extend(near)
        if len(cluster) > len(best):
            best = cluster
    return [nodes[index] for index in sorted(best)]


def formatted_label(text):
    if re.search(r"<font[^>]*size={}".format(TITLE_FONT_SIZE), text):
        return text
    plain = re.sub(r"<[^>]*>", "", text)
    lines = [line.strip() for line in plain.splitlines() if line.strip()]
    if not lines:
        return ""
    title = LABEL_FONT.format(TITLE_FONT_SIZE, lines[0])
    if len(lines) == 1:
        return title
    description = "<i>{}</i>".format(" ".join(lines[1:]))
    return title + "\n" + LABEL_FONT.format(DESCRIPTION_FONT_SIZE, description)


def label_height(backdrop):
    lines = formatted_label(backdrop["label"].value()).count("\n") + 1
    return BACKDROP_FONT_SIZE * lines


def fitted_bounds(nodes, inner=(), header=BACKDROP_FONT_SIZE):
    bounds = [node_bounds(node) for node in nodes] + list(inner)
    return (
        min(item[0] for item in bounds) - BACKDROP_PADDING,
        min(item[1] for item in bounds) - BACKDROP_PADDING - header,
        max(item[2] for item in bounds) + BACKDROP_PADDING,
        max(item[3] for item in bounds) + BACKDROP_PADDING,
    )


def overlap_area(first, second):
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return max(width, 0) * max(height, 0)


def total_overlap(bounds, placed):
    return sum(overlap_area(bounds, other) for other in placed)


def without_overlap(nodes, placed, header):
    cluster = largest_cluster(nodes)
    while len(cluster) >= MIN_BACKDROP_NODES:
        if not total_overlap(fitted_bounds(cluster, (), header), placed):
            return cluster
        candidates = [
            [node for node in cluster if node is not removed] for removed in cluster
        ]
        best = min(
            candidates,
            key=lambda rest: total_overlap(fitted_bounds(rest, (), header), placed),
        )
        cluster = largest_cluster(best)
    return []


def fit_backdrop(backdrop, bounds):
    left, top, right, bottom = bounds
    backdrop.setXYpos(int(left), int(top))
    backdrop["bdwidth"].setValue(int(right - left))
    backdrop["bdheight"].setValue(int(bottom - top))
    label = backdrop["label"]
    label.setValue(formatted_label(label.value()))
    backdrop["note_font"].setValue(BACKDROP_FONT)
    backdrop["note_font_size"].setValue(BACKDROP_FONT_SIZE)


def choose_clusters(records, avoid_overlap):
    clusters = [(record, largest_cluster(record[1])) for record in records]
    clusters.sort(key=lambda item: (len(item[1]), item[0][0].fullName()))
    placed = {}
    chosen = []
    for record, cluster in clusters:
        backdrop, nested, inner = record[0], record[2], record[3]
        others = [bounds for key, bounds in placed.items() if key not in nested]
        header = label_height(backdrop)
        if avoid_overlap:
            cluster = without_overlap(cluster, others, header)
        if len(cluster) < MIN_BACKDROP_NODES:
            continue
        children = [placed[key] for key in inner if key in placed]
        placed[backdrop] = fitted_bounds(cluster, children, header)
        chosen.append((backdrop, cluster, [key for key in inner if key in placed]))
    return chosen


def fit_boxes(chosen):
    boxes = {}
    for backdrop, cluster, inner in chosen:
        children = [boxes[key] for key in inner]
        boxes[backdrop] = fitted_bounds(cluster, children, label_height(backdrop))
    return boxes


def owned_nodes(chosen):
    owned = {}
    for backdrop, cluster, inner in chosen:
        names = set(cluster)
        for key in inner:
            names.update(owned[key])
        owned[backdrop] = names
    return owned


def expand(bounds, margin):
    left, top, right, bottom = bounds
    return left - margin, top - margin, right + margin, bottom + margin


def content_bounds(box, header):
    left, top, right, bottom = expand(box, -BACKDROP_PADDING)
    return left, top + header, right, bottom


def push_options(rect, box, content):
    center_x = (rect[0] + rect[2]) / 2.0
    center_y = (rect[1] + rect[3]) / 2.0
    options = []
    if center_x < content[0]:
        options.append((rect[2] + BACKDROP_MARGIN - box[0], 0, -1, content[0]))
    if center_x > content[2]:
        options.append((box[2] + BACKDROP_MARGIN - rect[0], 0, 1, content[2]))
    if center_y < content[1]:
        options.append((rect[3] + BACKDROP_MARGIN - box[1], 1, -1, content[1]))
    if center_y > content[3]:
        options.append((box[3] + BACKDROP_MARGIN - rect[1], 1, 1, content[3]))
    return options


def are_nested(first, second, owned):
    return owned[first] <= owned[second] or owned[second] <= owned[first]


def find_conflict(chosen, boxes, nodes, separate_boxes):
    owned = owned_nodes(chosen)
    for backdrop, _, _ in chosen:
        box = boxes[backdrop]
        content = content_bounds(box, label_height(backdrop))
        free = [node for node in nodes if node not in owned[backdrop]]
        siblings = [
            boxes[other]
            for other, _, _ in chosen
            if separate_boxes and not are_nested(backdrop, other, owned)
        ]
        for rect in [node_bounds(node) for node in free] + siblings:
            if rects_overlap(rect, expand(box, BACKDROP_MARGIN - 1)):
                options = sorted(
                    push_options(rect, box, content),
                    key=lambda option: (splits_partners(free, option), option),
                )
                if options:
                    return options[0] + (box, owned[backdrop])
    return None


def beyond_cut(nodes, axis, direction, cut):
    beyond = {}
    for node in nodes:
        rect = node_bounds(node)
        if ((rect[axis] + rect[axis + 2]) / 2.0 - cut) * direction > 0:
            beyond[node] = node
    return beyond


def splits_partners(nodes, option):
    beyond = beyond_cut(nodes, *option[1:])
    pulled = dict(beyond)
    add_virtual_partners(nodes, pulled)
    return len(pulled) > len(beyond)


def push_nodes(nodes, conflict, step):
    distance, axis, direction, cut, box, members = conflict
    unit = step if axis == 0 else ROW_UNIT
    offset = direction * math.ceil(distance / unit - 1e-9) * unit
    shift = (offset, 0) if axis == 0 else (0, offset)
    free = [node for node in nodes if node not in members]
    beyond = beyond_cut(free, axis, direction, cut)
    add_virtual_partners(free, beyond)
    low = box[1 - axis] - BACKDROP_MARGIN
    high = box[3 - axis] + BACKDROP_MARGIN
    seeds = [
        name
        for name, node in beyond.items()
        if node_bounds(node)[3 - axis] >= low and node_bounds(node)[1 - axis] <= high
    ]
    for name in pushed_sector(beyond, seeds, shift):
        node = beyond[name]
        node.setXYpos(int(node.xpos() + shift[0]), int(node.ypos() + shift[1]))


def visible_links(nodes):
    links = {name: set() for name in nodes}
    for name, node in nodes.items():
        if hides_inputs(node):
            continue
        for source in connected_inputs(node):
            if source in links:
                links[name].add(source)
                links[source].add(name)
    for name, partners in virtual_links(nodes).items():
        links[name].update(partners)
    return links


def virtual_links(nodes):
    links = {name: set() for name in nodes}
    for first, second in virtual_pairs(list(nodes.values())):
        links[first].add(second)
        links[second].add(first)
    return links


def add_virtual_partners(nodes, beyond):
    links = virtual_links({node: node for node in nodes})
    pending = list(beyond)
    while pending:
        for partner in links[pending.pop()] - set(beyond):
            beyond[partner] = partner
            pending.append(partner)


def virtual_pairs(nodes):
    pairs = list(related_pairs(nodes))
    by_name = {node.fullName(): node for node in nodes}
    for gizmo in [node for node in nodes if is_gizmo(node)]:
        owner = by_name.get(gizmo.fullName() + "Read", gizmo)
        reads = [node for node in nodes if is_generation_read(node, gizmo)]
        pairs.extend((owner, read) for read in reads if read is not owner)
    return pairs


def shifted_bounds(node, shift):
    left, top, right, bottom = node_bounds(node)
    return left + shift[0], top + shift[1], right + shift[0], bottom + shift[1]


def pushed_sector(nodes, seeds, shift):
    links = visible_links(nodes)
    sector = set()
    pending = list(seeds)
    while pending:
        while pending:
            name = pending.pop()
            if name not in sector:
                sector.add(name)
                pending.extend(links[name] - sector)
        moved = [
            expand(shifted_bounds(nodes[name], shift), TIGHT_GAP) for name in sector
        ]
        pending = [
            name
            for name, node in nodes.items()
            if name not in sector
            and any(rects_overlap(node_bounds(node), rect) for rect in moved)
        ]
    return sector


def resolve_conflicts(chosen, nodes, step, separate_boxes):
    positions = [(node, node.xpos(), node.ypos()) for node in nodes]
    for _ in range(len(nodes) + 1):
        boxes = fit_boxes(chosen)
        conflict = find_conflict(chosen, boxes, nodes, separate_boxes)
        if conflict is None:
            return True
        push_nodes(nodes, conflict, step)
    for node, x, y in positions:
        node.setXYpos(x, y)
    return False


def membership(records):
    return {
        record[0]: (frozenset(record[1]), frozenset(record[3])) for record in records
    }


def restore_backdrops(records, nodes, anchor):
    layout = [(node, node.xpos(), node.ypos()) for node in nodes]
    members = [node for node in nodes if node.Class() not in EXCLUDED_CLASSES]
    restored = []
    for round_index in range(MAX_MEMBERSHIP_ROUNDS):
        if round_index:
            for node, x, y in layout:
                node.setXYpos(x, y)
        expected = membership(records)
        restored = place_backdrops(records, nodes, anchor)
        records = record_backdrops(restored, members)
        if membership(records) == expected:
            break
    return restored


def place_backdrops(records, nodes, anchor):
    step = column_step(grid_width())
    origin = (anchor.xpos(), anchor.ypos()) if anchor else (0, 0)
    chosen = choose_clusters(records, False)
    if not resolve_conflicts(chosen, nodes, step, True):
        chosen = choose_clusters(records, True)
        resolve_conflicts(chosen, nodes, step, False)
    kept = [backdrop for backdrop, _, _ in chosen]
    for record in records:
        if record[0] not in kept:
            nuke.delete(record[0])
    offset_x = origin[0] - anchor.xpos() if anchor else 0
    offset_y = origin[1] - anchor.ypos() if anchor else 0
    if offset_x or offset_y:
        for node in nodes:
            node.setXYpos(node.xpos() + offset_x, node.ypos() + offset_y)
    for backdrop, bounds in fit_boxes(chosen).items():
        fit_backdrop(backdrop, bounds)
    return [backdrop for backdrop, _, _ in chosen]
