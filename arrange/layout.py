# -----------------------------------------------------------
# AUTHOR --------> Francisco Contreras
# OFFICE --------> Senior VFX Compositor, Software Developer
# WEBSITE -------> https://vinavfx.com
# -----------------------------------------------------------
import math

from .model import (
    BLOCK_GAP,
    COLUMN_GAP,
    DEFAULT_NODE_SIZE,
    EPSILON,
    FAN_INPUTS,
    GENERATION_INDEX,
    HiddenDot,
    LINE_CLEARANCE,
    MAX_ROUTE_COLUMNS,
    NORMAL_ROWS,
    Placement,
    ROW_UNIT,
    ReadStack,
    RouteDot,
    STACK_INDEX,
    Slots,
    TIGHT_GAP,
    TREE_GAP_COLUMNS,
    UPWARD_NODE_LEAD,
    VIRTUAL_INDEX,
    column_step,
    connected_inputs,
    is_gizmo,
    is_tight_link,
    main_output,
    mask_input_index,
    node_size,
)


def new_balance():
    return {-1: 0, 1: 0}


def choose_side(slots, balance, blocked, is_mask):
    preference = (1, -1) if is_mask else (-1, 1)
    sides = [side for side in preference if side != blocked]
    sides = [side for side in sides if side not in slots.sides]
    if not sides:
        return None
    return min(sides, key=lambda side: (balance[side], preference.index(side)))


def upward_child(primary, candidates, weights):
    heaviest = max(candidates, key=lambda item: weights.get(item[1], 1))
    lead = weights.get(heaviest[1], 1) - weights.get(primary[1], 1)
    return heaviest[1] if lead >= UPWARD_NODE_LEAD else primary[1]


def assign_fan(node, items, blocked, weights):
    slots = Slots()
    ordered = sorted(items, key=lambda item: item[0])
    center = fan_center_item(node, ordered, weights)
    rest = [item for item in ordered if item is not center]
    for side, (_, child) in zip((-1, 1), (rest[0], rest[-1])):
        if side != blocked:
            slots.sides[side] = child
    used = list(slots.sides.values())
    slots.fan = [child for _, child in rest if all(child is not item for item in used)]
    slots.fan.insert(len(slots.fan) // 2, center[1])
    slots.fan_center = center[1]
    return slots


def fan_center_item(node, ordered, weights):
    middle = ordered[(len(ordered) - 1) // 2]
    mask = mask_input_index(node)
    candidates = [item for item in ordered if item[0] != mask]
    heaviest = max(candidates, key=lambda item: weights.get(item[1], 1))
    if weights.get(heaviest[1], 1) > weights.get(middle[1], 1):
        return heaviest
    return middle


def assign_slots(node, items, blocked, balance, weights):
    inputs = [item for item in items if item[0] != STACK_INDEX]
    continuation = any(index == GENERATION_INDEX for index, _ in inputs)
    if len(inputs) >= FAN_INPUTS and not continuation:
        slots = assign_fan(node, inputs, blocked, weights)
    else:
        slots = assign_inputs(node, inputs, blocked, balance, weights)
    slots.stacks = [child for index, child in items if index == STACK_INDEX]
    return slots


def assign_inputs(node, items, blocked, balance, weights):
    slots = Slots()
    mask = mask_input_index(node)
    ordered = sorted(items, key=lambda item: item[0])
    candidates = [item for item in ordered if item[0] != mask]
    generation = [item for item in candidates if item[0] == GENERATION_INDEX]
    primary = [item for item in candidates if item[0] == 0]
    virtual = [item for item in candidates if item[0] == VIRTUAL_INDEX]
    if generation:
        slots.trunk = generation[0][1]
    elif primary:
        slots.trunk = upward_child(primary[0], candidates, weights)
    elif virtual:
        slots.trunk = virtual[0][1]
    elif candidates:
        slots.trunk = max(candidates, key=lambda item: weights.get(item[1], 1))[1]
    slots.continuation = any(
        index == GENERATION_INDEX and child is slots.trunk for index, child in ordered
    )
    slots.clear_exit = slots.continuation and blocked > 0
    balance = dict(balance)
    side_items = [item for item in ordered if item[1] is not slots.trunk]
    for index, child in sorted(side_items, key=lambda item: -weights.get(item[1], 1)):
        side = choose_side(slots, balance, blocked, index == mask)
        if side is None:
            slots.extras.append(child)
            continue
        slots.sides[side] = child
        balance[side] += weights.get(child, 1)
    return slots


def commit_balance(slots, balance, weights):
    for side, child in slots.side_children():
        balance[side] += weights.get(child, 1)


def insert_elbow(key, link, children, slots, weights, lifted):
    parent, index, side = link
    elbow = RouteDot(key, parent, index)
    elbow.lifted = lifted
    children[parent] = [
        (item_index, elbow if item is key else item)
        for item_index, item in children[parent]
    ]
    children[elbow] = [(0, key)]
    slots[parent].sides[side] = elbow
    weights[elbow] = weights.get(key, 1)
    items = children[elbow]
    slots[elbow] = assign_slots(elbow, items, -side, new_balance(), weights)


def subtree_weights(root, children):
    weights = {}
    for key in post_order(root, children):
        items = children.get(key, ())
        weights[key] = 1 + sum(weights[child] for _, child in items)
    return weights


def compute_slots(root, children):
    weights = subtree_weights(root, children)
    slots = {}
    stack = []
    stack.append((root, 0, None, new_balance()))
    while stack:
        key, blocked, link, balance = stack.pop()
        items = children.get(key, [])
        current = assign_slots(key, items, blocked, balance, weights)
        lifted = is_gizmo_read(items)
        if blocked and (current.extras or lifted):
            insert_elbow(key, link, children, slots, weights, lifted)
            current = assign_slots(key, items, 0, balance, weights)
        commit_balance(current, balance, weights)
        slots[key] = current
        if current.trunk is not None:
            stack.append((current.trunk, 0, None, balance))
        for side, child in current.side_children():
            index = child_index(children, key, child)
            stack.append((child, -side, (key, index, side), new_balance()))
        for child in current.extras + current.fan + current.stacks:
            stack.append((child, 0, None, new_balance()))
    return slots


def is_gizmo_read(items):
    return any(index == VIRTUAL_INDEX and is_gizmo(child) for index, child in items)


def child_index(children, parent, child):
    for index, item in children.get(parent, ()):
        if item is child:
            return index


def side_offset(contour, child_contour, side, row_shift, step):
    distance = step
    for row, (left, right) in child_contour.items():
        parent_row = contour.get(row + row_shift)
        if parent_row is None:
            continue
        if side < 0:
            needed = right + COLUMN_GAP - parent_row[0]
        else:
            needed = parent_row[1] + COLUMN_GAP - left
        distance = max(distance, needed)
    return side * math.ceil(distance / step - 1e-9) * step


def merge_contour(contour, child_contour, offset, row_shift):
    for row, (left, right) in child_contour.items():
        bounds = contour.setdefault(row + row_shift, [left + offset, right + offset])
        bounds[0] = min(bounds[0], left + offset)
        bounds[1] = max(bounds[1], right + offset)


def attach_child(child, offset, row_shift, contour, contours, relative):
    relative[child] = (offset, row_shift)
    merge_contour(contour, contours.pop(child), offset, row_shift)


def fan_rows(offsets, step):
    reach = max(abs(offsets[0]), abs(offsets[-1]))
    return NORMAL_ROWS + int(math.ceil(reach / step - 1e-9))


def pack_row(children, contours, step, center):
    row = {}
    offsets = []
    for child in children:
        offset = side_offset(row, contours[child], 1, 0, step) if offsets else 0.0
        merge_contour(row, contours[child], offset, 0)
        offsets.append(offset)
    middle = offsets[children.index(center)]
    return [offset - middle for offset in offsets]


def layout_fan(contour, slots, contours, relative, step):
    offsets = pack_row(slots.fan, contours, step, slots.fan_center)
    rows = fan_rows(offsets, step)
    for child, offset in zip(slots.fan, offsets):
        if isinstance(child, HiddenDot):
            child.in_fan_row = True
        attach_child(child, offset, -rows, contour, contours, relative)
    reserve_link(contour, -rows, offsets[0])
    reserve_link(contour, -rows, offsets[-1])
    for side, child in slots.side_children():
        offset = side_offset(contour, contours[child], side, 0, step)
        attach_child(child, offset, 0, contour, contours, relative)


def with_spine(contour, child_contour, row_shift):
    spine = {row: list(bounds) for row, bounds in contour.items()}
    for row in child_contour:
        if row + row_shift < 0:
            bounds = spine.setdefault(row + row_shift, [0.0, 0.0])
            bounds[0] = min(bounds[0], -LINE_CLEARANCE)
            bounds[1] = max(bounds[1], LINE_CLEARANCE)
    return spine


def collides(contour, child_contour, row_shift):
    for row, (left, right) in child_contour.items():
        bounds = contour.get(row + row_shift)
        if bounds and left - COLUMN_GAP < bounds[1] and bounds[0] < right + COLUMN_GAP:
            return True
    return False


def block_gap_rows():
    return int(math.ceil(BLOCK_GAP / ROW_UNIT - 1e-9))


def padded_contour(contour):
    padded = {}
    for row, (left, right) in contour.items():
        rows = range(row - block_gap_rows(), row + 1) if row < 0 else (row,)
        for target in rows:
            bounds = padded.setdefault(target, [left, right])
            bounds[0] = min(bounds[0], left)
            bounds[1] = max(bounds[1], right)
    return padded


def trunk_shift(contour, child_contour, start):
    if not collides(contour, child_contour, start):
        return start
    padded = padded_contour(contour)
    shift = start - 1
    while collides(padded, child_contour, shift):
        shift -= 1
    return shift


def stack_contour(stack):
    half_width = stack.width / 2.0
    rows = int(math.ceil(stack.height / ROW_UNIT)) + 1
    return {row: [-half_width, half_width] for row in range(rows)}


def layout_node(key, slots, contours, relative, step):
    if isinstance(key, HiddenDot):
        key.in_fan_row = False
    if isinstance(key, ReadStack):
        return stack_contour(key)
    half_width = node_size(key)[0] / 2.0
    contour = {0: [-half_width, half_width]}
    if slots.fan:
        layout_fan(contour, slots, contours, relative, step)
    else:
        layout_inputs(key, contour, slots, contours, relative, step)
    for child in slots.stacks:
        offset = side_offset(contour, contours[child], 1, 0, step)
        attach_child(child, offset, 0, contour, contours, relative)
    return contour


def layout_trunk(key, contour, trunk, contours, relative, clear_exit=False):
    if trunk is None:
        return
    start = -1 if is_tight_link(trunk, key) else -NORMAL_ROWS
    if isinstance(key, RouteDot) and key.lifted:
        start -= extra_height_rows(trunk)
    if clear_exit:
        start = min(start, -max(contours[trunk]) - NORMAL_ROWS)
    shift = trunk_shift(contour, contours[trunk], start)
    attach_child(trunk, 0.0, shift, contour, contours, relative)
    reserve_link(contour, shift, 0.0)


def extra_height_rows(key):
    extra = (node_size(key)[1] - DEFAULT_NODE_SIZE[1]) / 2.0
    return max(int(math.ceil(extra / ROW_UNIT - 1e-9)), 0)


def layout_inputs(key, contour, slots, contours, relative, step):
    if slots.continuation:
        layout_trunk(key, contour, slots.trunk, contours, relative, slots.clear_exit)
    for side, child in slots.side_children():
        spine = with_spine(contour, contours[child], 0)
        offset = side_offset(spine, contours[child], side, 0, step)
        attach_child(child, offset, 0, contour, contours, relative)
    if not slots.continuation:
        layout_trunk(key, contour, slots.trunk, contours, relative)
    for child in slots.extras:
        offset = side_offset(contour, contours[child], -1, -NORMAL_ROWS, step)
        attach_child(child, offset, -NORMAL_ROWS, contour, contours, relative)
        reserve_link(contour, -NORMAL_ROWS, offset)


def reserve_link(contour, row_shift, offset):
    left = min(offset, 0.0) - LINE_CLEARANCE
    right = max(offset, 0.0) + LINE_CLEARANCE
    for row in range(row_shift + 1, 0):
        bounds = contour.setdefault(row, [left, right])
        bounds[0] = min(bounds[0], left)
        bounds[1] = max(bounds[1], right)


def post_order(root, children):
    order = []
    stack = [(root, False)]
    while stack:
        key, expanded = stack.pop()
        if expanded:
            order.append(key)
            continue
        stack.append((key, True))
        for _, child in children.get(key, ()):
            stack.append((child, False))
    return order


def resolve_tree(root, children, relative):
    absolute = {root: (0.0, 0)}
    stack = [root]
    while stack:
        key = stack.pop()
        column, row = absolute[key]
        for _, child in children.get(key, ()):
            offset, row_offset = relative[child]
            absolute[child] = (column + offset, row + row_offset)
            stack.append(child)
    return absolute


def layout_tree(root, children, step):
    slots = compute_slots(root, children)
    contours = {}
    relative = {}
    for key in post_order(root, children):
        contours[key] = layout_node(key, slots[key], contours, relative, step)
    return contours[root], resolve_tree(root, children, relative)


def tree_shift(contour, cursor, step):
    left = min(bounds[0] for bounds in contour.values())
    if cursor is None:
        return 0.0
    return math.ceil((cursor - left) / step - 1e-9) * step


def place_trees(forest, children, step, pendants):
    trees = []
    principal = main_output(forest)
    roots = forest.ordered_roots(pendants)
    roots = [principal] + [root for root in roots if root is not principal]
    for root in roots:
        contour, absolute = layout_tree(root, children, step)
        trees.append((root, contour, absolute))
    secondary_bottom = min(trees[0][1]) - math.ceil(BLOCK_GAP / ROW_UNIT)
    placement = Placement()
    cursor = None
    for root, contour, absolute in trees:
        row_shift = 0 if root is principal else secondary_bottom
        shift = tree_shift(contour, cursor, step)
        right = max(bounds[1] for bounds in contour.values()) + shift
        if root is principal and forest.loose_width:
            left = min(bounds[0] for bounds in contour.values()) + shift
            right = max(right, left + forest.loose_width)
        cursor = right + COLUMN_GAP + TREE_GAP_COLUMNS * step
        for key, (column, row) in absolute.items():
            placement.columns[key] = column + shift
            placement.rows[key] = row + row_shift
    return placement


def row_heights(placement):
    heights = {}
    for key, row in placement.rows.items():
        heights[row] = max(heights.get(row, 0), node_size(key)[1])
    return heights


def row_pitch(upper_height, lower_height, row_grid):
    return max(row_grid, upper_height / 2.0 + lower_height / 2.0 + TIGHT_GAP)


def horizontal_links(placement, children):
    links = {}
    for parent, items in children.items():
        row = placement.rows.get(parent)
        for index, child in items:
            if index == STACK_INDEX or row is None:
                continue
            if placement.rows.get(child) == row:
                columns = placement.columns[parent], placement.columns[child]
                links.setdefault(row, []).append((min(columns), max(columns), 0.0))
    return links


def row_offsets(placement, children, row_grid):
    nodes_by_row = {}
    for key, row in placement.rows.items():
        nodes_by_row.setdefault(row, []).append(key)
    links = horizontal_links(placement, children)
    first, last = min(nodes_by_row), max(nodes_by_row)
    offsets = {}
    previous = []
    for row in range(first, last + 1):
        offset = offsets[row - 1] + row_grid if row > first else 0.0
        current = list(links.get(row, ()))
        for key in nodes_by_row.get(row, ()):
            width, height = node_size(key)
            column = placement.columns[key]
            left, right = column - width / 2.0, column + width / 2.0
            current.append((left, right, height / 2.0))
        for left, right, half in current:
            for upper_left, upper_right, bottom in previous:
                if left < upper_right and upper_left < right:
                    offset = max(offset, bottom + TIGHT_GAP + half)
        offsets[row] = offset
        previous.extend((left, right, offset + half) for left, right, half in current)
    return offsets


def resolve_centers(placement, children, anchor, row_grid):
    width, height = node_size(anchor)
    anchor_x = anchor.xpos() + width / 2.0
    anchor_y = anchor.ypos() + height / 2.0
    offsets = row_offsets(placement, children, row_grid)
    anchor_offset = offsets[placement.rows[anchor]]
    placement.origin = anchor_x - placement.columns[anchor]
    for row, offset in offsets.items():
        placement.row_centers[row] = anchor_y + offset - anchor_offset
    placement.last_height = row_heights(placement)[max(offsets)]
    for key, row in placement.rows.items():
        center_x = placement.origin + placement.columns[key]
        placement.centers[key] = (center_x, placement.row_centers[row])


def row_center(placement, row, row_grid):
    centers = placement.row_centers
    last = max(centers)
    upper_height = placement.last_height
    while row > last:
        pitch = row_pitch(upper_height, DEFAULT_NODE_SIZE[1], row_grid)
        centers[last + 1] = centers[last] + pitch
        upper_height = DEFAULT_NODE_SIZE[1]
        last += 1
    return centers[row]


def rects_overlap(first, second):
    horizontal = first[0] < second[2] and second[0] < first[2]
    return horizontal and first[1] < second[3] and second[1] < first[3]


def set_position(placement, key, column, row, row_grid):
    placement.columns[key] = column
    placement.rows[key] = row
    center_y = row_center(placement, row, row_grid)
    placement.centers[key] = (placement.origin + column, center_y)
    placement.rects.pop(key, None)


def remove_position(placement, key):
    values_list = (
        placement.columns,
        placement.rows,
        placement.centers,
        placement.rects,
    )
    for values in values_list:
        values.pop(key, None)


def is_free(placement, key):
    rect = node_rect(placement, key)
    for other in placement.centers:
        if other is not key and rects_overlap(rect, node_rect(placement, other)):
            return False
    return True


def route_is_clear(placement, route):
    if not (is_free(placement, route) and is_free(placement, route.target)):
        return False
    for source, target in ((route.source, route), (route, route.target)):
        if not path_is_clear(placement, source, target):
            return False
    return True


def route_columns(base, step):
    columns = []
    for distance in range(1, MAX_ROUTE_COLUMNS + 1):
        columns.extend((base + distance * step, base - distance * step))
    return columns


def place_route(placement, edge, row_grid, step):
    source, pendant, index = edge
    route = RouteDot(source, pendant, index)
    row = placement.rows[source]
    for column in route_columns(placement.columns[source], step):
        set_position(placement, route, column, row, row_grid)
        set_position(placement, pendant, column, row + NORMAL_ROWS, row_grid)
        if route_is_clear(placement, route):
            add_segment(placement, source, route)
            add_segment(placement, route, pendant)
            placement.routes[edge] = route
            return True
        remove_position(placement, route)
        remove_position(placement, pendant)
    return False


def find_pendants(forest, children, hidden):
    pendants = []
    for root in forest.roots:
        if root in forest.top_aligned or children.get(root):
            continue
        edges = [edge for edge in forest.cross_edges if edge[1] is root]
        if (
            len(edges) == 1
            and edges[0] not in hidden
            and edges[0][0] not in forest.principal_nodes
        ):
            pendants.append((root, edges[0]))
    return pendants


def pendant_order(placement, pendant, source):
    return placement.rows[source], placement.columns[source], pendant.fullName()


def place_pendants(placement, pendants, row_grid, step):
    failed = []
    ordered = sorted(
        pendants, key=lambda item: pendant_order(placement, item[0], item[1][0])
    )
    for _, edge in ordered:
        if not place_route(placement, edge, row_grid, step):
            failed.append(edge)
    return failed


def add_segment(placement, source, target):
    start = placement.centers[source]
    end = placement.centers[target]
    placement.segments.append((source, target, start, end))


def collect_segments(placement, children):
    for parent, items in children.items():
        for index, child in items:
            if index != STACK_INDEX:
                add_segment(placement, child, parent)


def compact_hidden_dots(placement, step):
    for dot in placement.centers:
        if not isinstance(dot, HiddenDot) or isinstance(dot, RouteDot):
            continue
        if dot.in_fan_row:
            continue
        original = placement.centers[dot]
        target_x, target_y = placement.centers[dot.target]
        delta_x = original[0] - target_x
        delta_y = original[1] - target_y
        if abs(delta_x) < EPSILON and delta_y < 0:
            direction_x, direction_y = 0, -1
            original_distance = -delta_y
            spacing = NORMAL_ROWS * ROW_UNIT
            increment = ROW_UNIT
        elif abs(delta_y) < EPSILON and abs(delta_x) >= EPSILON:
            direction_x = -1 if delta_x < 0 else 1
            direction_y = 0
            original_distance = abs(delta_x)
            spacing = step
            increment = step
        else:
            continue
        distance = spacing
        while distance < original_distance:
            placement.centers[dot] = (
                target_x + direction_x * distance,
                target_y + direction_y * distance,
            )
            placement.rects.pop(dot, None)
            if is_free(placement, dot) and path_is_clear(placement, dot, dot.target):
                break
            distance += increment
        else:
            placement.centers[dot] = original
            placement.rects.pop(dot, None)


def compute_placement(forest, hidden, grid):
    children = forest.children_with(hidden)
    step = column_step(grid)
    pendants = find_pendants(forest, children, hidden)
    pendant_nodes = [pendant for pendant, _ in pendants]
    placement = place_trees(forest, children, step, pendant_nodes)
    anchor = main_output(forest)
    placement.anchor = anchor
    resolve_centers(placement, children, anchor, ROW_UNIT)
    compact_hidden_dots(placement, step)
    collect_segments(placement, children)
    failed = place_pendants(placement, pendants, ROW_UNIT, step)
    return placement, failed


def orientation(first, second, third):
    value = (second[0] - first[0]) * (third[1] - first[1]) - (second[1] - first[1]) * (
        third[0] - first[0]
    )
    if value > 1e-9:
        return 1
    if value < -1e-9:
        return -1
    return 0


def on_segment(first, second, point):
    within_x = min(first[0], second[0]) - 1e-9 <= point[0]
    within_x = within_x and point[0] <= max(first[0], second[0]) + 1e-9
    within_y = min(first[1], second[1]) - 1e-9 <= point[1]
    within_y = within_y and point[1] <= max(first[1], second[1]) + 1e-9
    return within_x and within_y


def segments_cross(first, second, third, fourth):
    turns = (
        orientation(first, second, third),
        orientation(first, second, fourth),
        orientation(third, fourth, first),
        orientation(third, fourth, second),
    )
    if turns[0] != turns[1] and turns[2] != turns[3]:
        return True
    touching = (
        (turns[0] == 0 and on_segment(first, second, third)),
        (turns[1] == 0 and on_segment(first, second, fourth)),
        (turns[2] == 0 and on_segment(third, fourth, first)),
        (turns[3] == 0 and on_segment(third, fourth, second)),
    )
    return any(touching)


def node_rect(placement, key):
    if key not in placement.rects:
        placement.rects[key] = measure_rect(placement, key)
    return placement.rects[key]


def measure_rect(placement, key):
    center_x, center_y = placement.centers[key]
    width, height = node_size(key)
    if isinstance(key, ReadStack):
        left = center_x - width / 2.0 - LINE_CLEARANCE
        top = center_y - height / 2.0 - LINE_CLEARANCE
        bottom = top + key.height + 2 * LINE_CLEARANCE
        return left, top, left + width + 2 * LINE_CLEARANCE, bottom
    half_width = width / 2.0 + LINE_CLEARANCE
    half_height = height / 2.0 + LINE_CLEARANCE
    return (
        center_x - half_width,
        center_y - half_height,
        center_x + half_width,
        center_y + half_height,
    )


def segment_hits_rect(start, end, rect):
    left, top, right, bottom = rect
    if max(start[0], end[0]) < left or min(start[0], end[0]) > right:
        return False
    if max(start[1], end[1]) < top or min(start[1], end[1]) > bottom:
        return False
    for point in (start, end):
        if left <= point[0] <= right and top <= point[1] <= bottom:
            return True
    corners = ((left, top), (right, top), (right, bottom), (left, bottom))
    for index, corner in enumerate(corners):
        following = corners[(index + 1) % 4]
        if segments_cross(start, end, corner, following):
            return True
    return False


def is_orthogonal(placement, edge):
    source, target, _ = edge
    source_x, source_y = placement.centers[source]
    target_x, target_y = placement.centers[target]
    if abs(source_x - target_x) < EPSILON:
        return source_y < target_y
    return abs(source_y - target_y) < EPSILON


def path_is_clear(placement, source, target):
    start = placement.centers[source]
    end = placement.centers[target]
    for key in placement.centers:
        if key is source or key is target:
            continue
        if segment_hits_rect(start, end, node_rect(placement, key)):
            return False
    for first, second, other_start, other_end in placement.segments:
        if any(key is source or key is target for key in (first, second)):
            continue
        if segments_cross(start, end, other_start, other_end):
            return False
    return True


def rejected_edges(forest, hidden, placement):
    rejected = []
    for edge in forest.cross_edges:
        if edge in hidden or edge in placement.routes:
            continue
        source, target, _ = edge
        orthogonal = is_orthogonal(placement, edge)
        if orthogonal and path_is_clear(placement, source, target):
            add_segment(placement, source, target)
        else:
            rejected.append(edge)
    return rejected


def hidden_marker(edge):
    source, target, index = edge
    if len(connected_inputs(target)) == 1:
        return None
    return HiddenDot(source, target, index)


def solve_layout(forest, grid):
    hidden = {}
    while True:
        placement, failed = compute_placement(forest, hidden, grid)
        rejected = failed or rejected_edges(forest, hidden, placement)
        if not rejected:
            return placement, hidden
        for edge in rejected:
            hidden[edge] = hidden_marker(edge)
