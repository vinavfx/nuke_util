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
    generation_groups,
    grid_width,
    has_virtual_links,
    hides_inputs,
    node_size,
    related_pairs,
    size_cache,
    static,
    static_cache,
    structural_key,
)

MAX_MEMBERSHIP_ROUNDS = 8
MAX_PUSHES_PER_NODE = 4
LABEL_SIDE_MARGIN = 12
TITLE_EM_WIDTH = 16.0
DESCRIPTION_EM_WIDTH = 12.5
UPPERCASE_WIDTH = 0.72
LOWERCASE_WIDTH = 0.55
DESCRIPTION_FONT = re.compile(
    r"<font[^>]*size=[\"']?{}\b".format(DESCRIPTION_FONT_SIZE)
)

bounds_cache = {}


class Conflicts(object):
    def __init__(self, chosen, nodes):
        self.nodes = nodes
        self.owned = owned_nodes(chosen)
        self.free = {}
        self.sources = {}
        self.separate = {
            backdrop: [
                other
                for other, _, _ in chosen
                if not are_nested(backdrop, other, self.owned)
            ]
            for backdrop, _, _ in chosen
        }

    def free_nodes(self, backdrop):
        if backdrop not in self.free:
            owned = self.owned[backdrop]
            free = [node for node in self.nodes if node not in owned]
            links = virtual_links({node: node for node in free})
            self.free[backdrop] = free, links
        return self.free[backdrop]

    def visible_sources(self, node):
        if node not in self.sources:
            hidden = hides_inputs(node)
            self.sources[node] = [] if hidden else connected_inputs(node)
        return self.sources[node]


def node_bounds(node):
    if node in bounds_cache:
        return bounds_cache[node]
    width, height = node_size(node)
    return node.xpos(), node.ypos(), node.xpos() + width, node.ypos() + height


def backdrop_bounds(backdrop):
    left, top = backdrop.xpos(), backdrop.ypos()
    right = left + int(backdrop["bdwidth"].value())
    return left, top, right, top + int(backdrop["bdheight"].value())


def contains_center(bounds, rect):
    center_x, center_y = (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0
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
    static_cache.clear()
    bounds = {backdrop: backdrop_bounds(backdrop) for backdrop in backdrops}
    by_area = sorted(backdrops, key=lambda backdrop: area(bounds[backdrop]))
    members = {backdrop: [] for backdrop in backdrops}
    for node in nodes:
        rect = node_bounds(node)
        holders = [key for key in by_area if contains_center(bounds[key], rect)]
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


def text_width(text, em_width):
    uppercase = sum(character.isupper() for character in text)
    lowercase = len(text) - uppercase
    return em_width * (uppercase * UPPERCASE_WIDTH + lowercase * LOWERCASE_WIDTH)


def wrapped_line_count(line, width):
    is_description = DESCRIPTION_FONT.search(line)
    em_width = DESCRIPTION_EM_WIDTH if is_description else TITLE_EM_WIDTH
    count = 1
    current = ""
    for word in re.sub(r"<[^>]*>", "", line).split():
        candidate = (current + " " + word).strip()
        if current and text_width(candidate, em_width) > width:
            count += 1
            candidate = word
        current = candidate
    return count


@static
def label_text(backdrop):
    return formatted_label(backdrop["label"].value())


@static
def label_height(label, backdrop_width):
    width = backdrop_width - LABEL_SIDE_MARGIN
    lines = sum(wrapped_line_count(line, width) for line in label.split("\n"))
    return BACKDROP_FONT_SIZE * lines


def fitted_bounds(nodes, inner=(), label=""):
    bounds = [node_bounds(node) for node in nodes] + list(inner)
    left = min(item[0] for item in bounds) - BACKDROP_PADDING
    right = max(item[2] for item in bounds) + BACKDROP_PADDING
    header = label_height(label, right - left)
    return (
        left,
        min(item[1] for item in bounds) - BACKDROP_PADDING - header,
        right,
        max(item[3] for item in bounds) + BACKDROP_PADDING,
    )


def overlap_area(first, second):
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return max(width, 0) * max(height, 0)


def total_overlap(bounds, placed):
    return sum(overlap_area(bounds, other) for other in placed)


def without_overlap(nodes, placed, label):
    cluster = largest_cluster(nodes)
    while len(cluster) >= MIN_BACKDROP_NODES:
        if not total_overlap(fitted_bounds(cluster, (), label), placed):
            return cluster
        candidates = [
            [node for node in cluster if node is not removed] for removed in cluster
        ]
        best = min(
            candidates,
            key=lambda rest: total_overlap(fitted_bounds(rest, (), label), placed),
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
        label = label_text(backdrop)
        if avoid_overlap:
            cluster = without_overlap(cluster, others, label)
        if len(cluster) < MIN_BACKDROP_NODES:
            continue
        children = [placed[key] for key in inner if key in placed]
        placed[backdrop] = fitted_bounds(cluster, children, label)
        chosen.append((backdrop, cluster, [key for key in inner if key in placed]))
    return chosen


def fit_box(boxes, backdrop, cluster, inner):
    children = [boxes[key] for key in inner]
    boxes[backdrop] = fitted_bounds(cluster, children, label_text(backdrop))


def fit_boxes(chosen):
    boxes = {}
    for backdrop, cluster, inner in chosen:
        fit_box(boxes, backdrop, cluster, inner)
    return boxes


def refit_boxes(chosen, boxes, owned, moved):
    for backdrop, cluster, inner in chosen:
        if not owned[backdrop].isdisjoint(moved):
            fit_box(boxes, backdrop, cluster, inner)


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


def find_conflict(chosen, boxes, conflicts, separate_boxes):
    for backdrop, _, _ in chosen:
        box = boxes[backdrop]
        left, top, right, bottom = expand(box, BACKDROP_MARGIN - 1)
        header = label_height(label_text(backdrop), box[2] - box[0])
        content = content_bounds(box, header)
        free, links = conflicts.free_nodes(backdrop)
        separate = conflicts.separate[backdrop] if separate_boxes else ()
        rects = [bounds_cache[node] for node in free]
        rects += [boxes[other] for other in separate]
        overlapping = [
            rect
            for rect in rects
            if rect[0] < right and left < rect[2] and rect[1] < bottom and top < rect[3]
        ]
        for rect in overlapping:
            choices = [
                (pulled_nodes(free, links, option), option)
                for option in push_options(rect, box, content)
            ]
            if choices:
                best = min(choices, key=lambda choice: (choice[0][0], choice[1]))
                return best[1] + (box, best[0][1])
    return None


def beyond_cut(nodes, axis, direction, cut):
    beyond = {}
    for node in nodes:
        rect = bounds_cache[node]
        if ((rect[axis] + rect[axis + 2]) / 2.0 - cut) * direction > 0:
            beyond[node] = node
    return beyond


def pulled_nodes(nodes, links, option):
    beyond = beyond_cut(nodes, *option[1:])
    count = len(beyond)
    add_virtual_partners(links, beyond)
    return len(beyond) > count, beyond


def push_nodes(conflict, step, conflicts):
    distance, axis, direction, _, box, beyond = conflict
    unit = step if axis == 0 else ROW_UNIT
    offset = direction * math.ceil(distance / unit - 1e-9) * unit
    shift = (offset, 0) if axis == 0 else (0, offset)
    low = box[1 - axis] - BACKDROP_MARGIN
    high = box[3 - axis] + BACKDROP_MARGIN
    seeds = [
        name
        for name in beyond
        if bounds_cache[name][3 - axis] >= low and bounds_cache[name][1 - axis] <= high
    ]
    sector = pushed_sector(beyond, seeds, shift, conflicts)
    for name in sector:
        left, top, right, bottom = bounds_cache[name]
        x, y = int(left + shift[0]), int(top + shift[1])
        bounds_cache[name] = x, y, x + right - left, y + bottom - top
    return sector


def visible_links(nodes, conflicts):
    links = {name: set() for name in nodes}
    for name, node in nodes.items():
        for source in conflicts.visible_sources(node):
            if source in links:
                links[name].add(source)
                links[source].add(name)
    add_virtual_links(nodes, links)
    return links


def virtual_links(nodes):
    links = {name: set() for name in nodes}
    add_virtual_links(nodes, links)
    return links


def add_virtual_links(nodes, links):
    for first, second in virtual_pairs(list(nodes.values())):
        links[first].add(second)
        links[second].add(first)


def add_virtual_partners(links, beyond):
    pending = [node for node in beyond if links[node]]
    while pending:
        for partner in links[pending.pop()].difference(beyond):
            beyond[partner] = partner
            pending.append(partner)


def virtual_pairs(nodes):
    nodes = [node for node in nodes if has_virtual_links(node)]
    pairs = list(related_pairs(nodes))
    by_name = {structural_key(node): node for node in nodes}
    for gizmo, reads in generation_groups(nodes):
        owner = by_name.get(structural_key(gizmo) + "Read", gizmo)
        pairs.extend((owner, read) for read in reads if read is not owner)
    return pairs


def shifted_bounds(node, shift):
    left, top, right, bottom = node_bounds(node)
    return left + shift[0], top + shift[1], right + shift[0], bottom + shift[1]


def pushed_sector(nodes, seeds, shift, conflicts):
    links = visible_links(nodes, conflicts)
    sector = set()
    pending = list(seeds)
    while pending:
        added = []
        while pending:
            name = pending.pop()
            if name not in sector:
                sector.add(name)
                added.append(name)
                pending.extend(links[name] - sector)
        moved = [
            expand(shifted_bounds(nodes[name], shift), TIGHT_GAP) for name in added
        ]
        pending = touched_nodes(nodes, sector, moved)
    return sector


def touched_nodes(nodes, sector, moved):
    touched = []
    for name in nodes:
        if name in sector:
            continue
        left, top, right, bottom = bounds_cache[name]
        for rect in moved:
            if (
                left < rect[2]
                and rect[0] < right
                and top < rect[3]
                and rect[1] < bottom
            ):
                touched.append(name)
                break
    return touched


def push_until_clear(chosen, nodes, step, separate_boxes):
    conflicts = Conflicts(chosen, nodes)
    boxes = fit_boxes(chosen)
    for _ in range(MAX_PUSHES_PER_NODE * len(nodes) + 1):
        conflict = find_conflict(chosen, boxes, conflicts, separate_boxes)
        if conflict is None:
            return True
        moved = push_nodes(conflict, step, conflicts)
        refit_boxes(chosen, boxes, conflicts.owned, moved)
    return False


def resolve_conflicts(chosen, nodes, step, separate_boxes):
    positions = {node: node_bounds(node) for node in nodes}
    bounds_cache.update(positions)
    try:
        solved = push_until_clear(chosen, nodes, step, separate_boxes)
        moved = [node for node in positions if bounds_cache[node] != positions[node]]
        for node in moved if solved else ():
            node.setXYpos(*bounds_cache[node][:2])
    finally:
        bounds_cache.clear()
    return solved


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
