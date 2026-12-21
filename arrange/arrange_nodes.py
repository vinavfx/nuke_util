# -----------------------------------------------------------
# AUTHOR --------> Francisco Contreras
# OFFICE --------> Senior VFX Compositor, Software Developer
# WEBSITE -------> https://vinavfx.com
# -----------------------------------------------------------
import nuke  # type: ignore

from .model import (
    BACKDROP_CLASS,
    BACKDROP_MARGIN,
    BACKDROP_PADDING,
    BLOCK_GAP,
    EXCLUDED_CLASSES,
    Forest,
    Graph,
    HIDDEN_DOT_LABEL,
    LOOSE_COLUMN_GAP,
    LOOSE_GAP,
    LOOSE_GROUPS,
    LOOSE_PER_ROW,
    LOOSE_ROW_GAP,
    NODE_FONT_SIZE,
    READ_CLASSES,
    ReadStack,
    RouteDot,
    STACK_COLUMN_SPACING,
    STACK_PER_ROW,
    TIGHT_GAP,
    VIEWER_CLASS,
    chain_size,
    connected_inputs,
    grid_width,
    hides_inputs,
    integrate_generation_branches,
    link_cache,
    main_output,
    node_size,
    size_cache,
    static_cache,
    take_loose_chains,
    upstream_nodes,
)
from .layout import (
    rects_overlap,
    solve_layout,
)
from .backdrops import (
    backdrop_bounds,
    fit_backdrop,
    fitted_bounds,
    node_bounds,
    record_backdrops,
    restore_backdrops,
)
from .stickies import (
    STICKY_CLASS,
    place_stickies,
    record_stickies,
)


def normalize_node_font(node):
    knob = node.knob("note_font_size")
    if knob is not None:
        knob.setValue(NODE_FONT_SIZE)


def create_dot(dot, select):
    context = dot.target.parent()
    if context.fullName() == nuke.thisGroup().fullName():
        node = nuke.nodes.Dot()
    else:
        with context:
            node = nuke.nodes.Dot()
    normalize_node_font(node)
    node.setInput(0, dot.source)
    dot.target.setInput(dot.index, node)
    node.setSelected(select)
    return node


def create_hidden_dot(dot, select):
    node = create_dot(dot, select)
    node["hide_input"].setValue(True)
    node["label"].setValue(HIDDEN_DOT_LABEL)
    return node


def place_stack(stack, center):
    left = center[0] - stack.width / 2.0
    top = center[1] - stack.read_height / 2.0
    for index, read in enumerate(stack.reads):
        row, column = divmod(index, STACK_PER_ROW)
        x = left + column * STACK_COLUMN_SPACING
        read.setXYpos(int(round(x)), int(round(top + row * stack.pitch)))
    return stack.reads


def apply_placement(placement, hidden, select):
    nodes = {key: key for key in placement.centers if not isinstance(key, ReadStack)}
    for edge, dot in hidden.items():
        if dot is None:
            edge[1]["hide_input"].setValue(True)
        else:
            nodes[dot] = create_hidden_dot(dot, select)
    for key in placement.centers:
        if isinstance(key, RouteDot):
            nodes[key] = create_dot(key, select)
    for key, (center_x, center_y) in placement.centers.items():
        if isinstance(key, ReadStack):
            nodes.update(
                (read, read) for read in place_stack(key, (center_x, center_y))
            )
            continue
        width, height = node_size(key)
        x = int(round(center_x - width / 2.0))
        y = int(round(center_y - height / 2.0))
        nodes[key].setXYpos(x, y)
    return list(nodes.values())


def bypass_dot(dot):
    source = dot.input(0)
    name = dot.fullName()
    for consumer in dot.dependent(nuke.INPUTS | nuke.HIDDEN_INPUTS, False):
        for index in range(consumer.inputs()):
            node = consumer.input(index)
            if node is not None and node.fullName() == name:
                consumer.setInput(index, source)
    nuke.delete(dot)


def remove_dots(candidates):
    for node in candidates:
        if node.Class() == "Dot":
            bypass_dot(node)


def reset_hidden_inputs(nodes):
    members = set(nodes)
    for node in nodes:
        sources = connected_inputs(node)
        if not hides_inputs(node) or not sources:
            continue
        if all(source in members for source in sources):
            node["hide_input"].setValue(False)


def arrange_candidates(candidates, select_new_dots=False, replace_viewer=False):
    nodes = [node for node in candidates if node.Class() not in EXCLUDED_CLASSES]
    backdrops = [node for node in candidates if node.Class() == BACKDROP_CLASS]
    skipped = ("Dot", BACKDROP_CLASS) + ((VIEWER_CLASS,) if replace_viewer else ())
    untouched = [
        node
        for node in candidates
        if node.Class() in EXCLUDED_CLASSES and node.Class() not in skipped
    ]
    viewers = [node for node in candidates if node.Class() == VIEWER_CLASS]
    for node in nodes + viewers:
        normalize_node_font(node)
    records = record_backdrops(backdrops, nodes)
    stickies = [node for node in candidates if node.Class() == STICKY_CLASS]
    sticky_records = record_stickies(stickies, nodes)
    remove_dots(candidates)
    if not nodes:
        return backdrops + untouched
    placed, anchor, chains, output, principal = arrange(nodes, select_new_dots)
    loose = set(node for chain in chains for node in chain)
    records = [
        (record[0], [node for node in record[1] if node not in loose]) + record[2:]
        for record in records
    ]
    restored = restore_backdrops(records, placed, anchor)
    grouped = place_loose(chains, principal, select_new_dots)
    obstacles = [backdrop_bounds(backdrop) for backdrop in restored]
    lift_loose(grouped, obstacles + [node_bounds(node) for node in placed])
    if replace_viewer:
        untouched.append(replace_viewers(viewers, nodes[0].parent(), output))
    place_stickies(sticky_records)
    return placed + restored + grouped + untouched


def replace_viewers(viewers, context, output):
    for viewer in viewers:
        nuke.delete(viewer)
    with context:
        viewer = nuke.nodes.Viewer()
    normalize_node_font(viewer)
    if output is not None:
        viewer.setInput(0, output)
        width, height = node_size(output)
        x = output.xpos() + (width - node_size(viewer)[0]) / 2.0
        y = output.ypos() + height + TIGHT_GAP
        viewer.setXYpos(int(round(x)), int(round(y)))
    return viewer


def layout_chains(chains, left, bottom):
    pitch = max(chain_size(chain)[0] for chain in chains) + LOOSE_COLUMN_GAP
    starts = range(0, len(chains), LOOSE_PER_ROW)
    rows = [chains[start:][:LOOSE_PER_ROW] for start in starts]
    heights = [max(chain_size(chain)[1] for chain in row) for row in rows]
    top = bottom - sum(heights) - (len(rows) - 1) * LOOSE_ROW_GAP
    for row, height in zip(rows, heights):
        for column, chain in enumerate(row):
            center_x = left + column * pitch + (pitch - LOOSE_COLUMN_GAP) / 2.0
            y = top
            for node in chain:
                width, node_height = node_size(node)
                node.setXYpos(int(round(center_x - width / 2.0)), int(round(y)))
                y += node_height + LOOSE_GAP
        top += height + LOOSE_ROW_GAP


def create_backdrop(context, label, color, select):
    with context:
        backdrop = nuke.nodes.BackdropNode(label=label, tile_color=color)
    backdrop.setSelected(select)
    return backdrop


def layout_bounds(chains, principal):
    if not principal:
        bounds = [node_bounds(node) for chain in chains for node in chain]
        return min(item[0] for item in bounds), max(item[3] for item in bounds)
    bounds = [node_bounds(node) for node in principal]
    left = min(item[0] for item in bounds)
    bottom = min(item[1] for item in bounds) - BLOCK_GAP - BACKDROP_PADDING
    return left + BACKDROP_PADDING, bottom


def place_loose(chains, principal, select):
    if not chains:
        return []
    left, bottom = layout_bounds(chains, principal)
    context = chains[0][0].parent()
    grouped = []
    for label, color, is_input in LOOSE_GROUPS:
        group = [
            chain for chain in chains if (chain[0].Class() in READ_CLASSES) is is_input
        ]
        if not group:
            continue
        layout_chains(group, left, bottom)
        members = [node for chain in group for node in chain]
        bounds = fitted_bounds(members)
        backdrop = create_backdrop(context, label, color, select)
        fit_backdrop(backdrop, bounds)
        left = bounds[2] + BACKDROP_MARGIN * 2 + BACKDROP_PADDING
        grouped += members + [backdrop]
    return grouped


def loose_box(grouped):
    boxes = [
        backdrop_bounds(node) for node in grouped if node.Class() == BACKDROP_CLASS
    ]
    if not boxes:
        return None
    return (
        min(box[0] for box in boxes) - BACKDROP_MARGIN,
        min(box[1] for box in boxes) - BACKDROP_MARGIN,
        max(box[2] for box in boxes) + BACKDROP_MARGIN,
        max(box[3] for box in boxes) + BACKDROP_MARGIN,
    )


def lift_loose(grouped, obstacles):
    box = loose_box(grouped)
    while box is not None:
        tops = [rect[1] for rect in obstacles if rects_overlap(box, rect)]
        if not tops:
            return
        offset = int(min(tops) - box[3])
        for node in grouped:
            node.setXYpos(node.xpos(), node.ypos() + offset)
        box = box[0], box[1] + offset, box[2], box[3] + offset


def arrange(nodes, select_new_dots=False):
    size_cache.clear()
    link_cache.clear()
    static_cache.clear()
    reset_hidden_inputs(nodes)
    graph = Graph(nodes)
    integrate_generation_branches(graph)
    chains = take_loose_chains(graph)
    if not graph.nodes:
        return [], None, chains, None, []
    forest = Forest(graph, chains)
    placement, hidden = solve_layout(forest, grid_width())
    placed = apply_placement(placement, hidden, select_new_dots)
    output = main_output(forest)
    principal = []
    for key in upstream_nodes(graph, output):
        principal.extend(key.reads if isinstance(key, ReadStack) else [key])
    return placed, placement.anchor, chains, output, principal


def main():
    selected = nuke.selectedNodes()
    candidates = selected or nuke.allNodes()
    has_nodes = any(node.Class() not in EXCLUDED_CLASSES for node in candidates)
    undo = nuke.Undo()
    undo.begin("Arrange Nodes")
    try:
        arrange_candidates(candidates, bool(selected), not selected)
    finally:
        undo.end()
    if not has_nodes:
        nuke.message("No nodes to arrange.")
