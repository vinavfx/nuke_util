# -----------------------------------------------------------
# AUTHOR --------> Francisco Contreras
# OFFICE --------> Senior VFX Compositor, Software Developer
# WEBSITE -------> https://vinavfx.com
# -----------------------------------------------------------
import math
import os
import re

import nuke  # type: ignore

from .node_size import measure_node

BACKDROP_CLASS = "BackdropNode"

VIEWER_CLASS = "Viewer"

EXCLUDED_CLASSES = ("Dot", BACKDROP_CLASS, "StickyNote", VIEWER_CLASS, "Root")

DEFAULT_NODE_SIZE = (80, 18)

NODE_FONT_SIZE = 11

DOT_SIZE = (12, 12)

DEFAULT_GRID_WIDTH = 110.0

MIN_COLUMN_WIDTH = 100.0

ROW_UNIT = 26.0

TIGHT_GAP = 6.0

NORMAL_ROWS = 3

FAN_INPUTS = 4

UPWARD_NODE_LEAD = 10

BLOCK_GAP = 150.0

COLUMN_GAP = 20.0

TREE_GAP_COLUMNS = 1

MAX_ROUTE_COLUMNS = 2

LINE_CLEARANCE = 6.0

EPSILON = 0.5

HIDDEN_DOT_LABEL = "[value input.name]"

MIN_BACKDROP_NODES = 2

BACKDROP_CLUSTER_GAP = 150.0

BACKDROP_PADDING = 40

BACKDROP_FONT = "Verdana"

BACKDROP_FONT_SIZE = 20

LABEL_FONT = '<font face="Bitstream Vera Sans" size={}>{}</font>'

TITLE_FONT_SIZE = 4

DESCRIPTION_FONT_SIZE = 1

BACKDROP_MARGIN = 30

GIZMO_KNOB = "comfyui_gizmo"

GENERATION_SUFFIXES = ("Backup", "Restored")

GENERATION_SUFFIX = re.compile("(?={})".format("|".join(GENERATION_SUFFIXES)))

READ_CLASSES = ("Read", "DeepRead", "ReadGeo", "ReadGeo2")

WRITE_CLASSES = ("Write", "DeepWrite", "WriteGeo")

VIRTUAL_INDEX = -1

STACK_INDEX = -2

GENERATION_INDEX = -3

STACK_PER_ROW = 10

STACK_COLUMN_SPACING = 100

STACK_ROW_GAP = 20

MAX_LOOSE_CHAIN = 3

LOOSE_PER_ROW = 10

LOOSE_GAP = 10

LOOSE_COLUMN_GAP = 20

LOOSE_ROW_GAP = 40

LOOSE_GROUPS = (("Inputs", 0x5D6B80FF, True), ("Unused", 0x4D4D4DFF, False))

LINK_FLAGS = nuke.INPUTS | nuke.HIDDEN_INPUTS | nuke.EXPRESSIONS | nuke.LINKINPUTS

size_cache = {}

link_cache = {}

static_cache = {}


def static(function):
    def cached(*arguments):
        key = function, arguments
        if key not in static_cache:
            static_cache[key] = function(*arguments)
        return static_cache[key]

    return cached


class HiddenDot(object):
    def __init__(self, source, target, index):
        self.source = source
        self.target = target
        self.index = index
        self.in_fan_row = False


class RouteDot(HiddenDot):
    lifted = False


class ReadStack(object):
    def __init__(self, reads):
        self.reads = reads
        sizes = [node_size(read) for read in reads]
        columns = min(len(reads), STACK_PER_ROW)
        rows = int(math.ceil(len(reads) / float(STACK_PER_ROW)))
        self.read_height = max(height for _, height in sizes)
        self.pitch = self.read_height + STACK_ROW_GAP
        self.width = (columns - 1) * STACK_COLUMN_SPACING + max(
            width for width, _ in sizes
        )
        self.height = (rows - 1) * self.pitch + self.read_height


class Slots(object):
    def __init__(self):
        self.trunk = None
        self.continuation = False
        self.clear_exit = False
        self.sides = {}
        self.extras = []
        self.fan = []
        self.fan_center = None
        self.stacks = []

    def side_children(self):
        return [(side, self.sides[side]) for side in (-1, 1) if side in self.sides]


class Graph(object):
    def __init__(self, nodes):
        self.nodes = sorted(nodes, key=structural_key)
        members = {node: node for node in self.nodes}
        self.inputs = {node: [] for node in self.nodes}
        self.consumers = {node: [] for node in self.nodes}
        self.hidden_sources = set()
        self.linked = set()
        self.generation_inputs = {}
        self.generation_roots = set()
        self.principal = None
        for target in self.nodes:
            hidden = hides_inputs(target)
            for index in range(target.inputs()):
                source = members.get(target.input(index))
                if source is None:
                    continue
                self.linked.update((source, target))
                if hidden:
                    self.hidden_sources.add(source)
                    continue
                self.inputs[target].append((index, source))
                self.consumers[source].append((target, index))
        for owner, reads in generation_reads(self):
            self.add_stack(owner, reads)
        for source, target in related_pairs(self.nodes):
            self.add_virtual_link(source, target)

    def add_edge(self, source, target, index):
        self.inputs[target].insert(0, (index, source))
        self.consumers[source].append((target, index))
        self.linked.update((source, target))

    def add_stack(self, owner, reads):
        stack = ReadStack(reads)
        stacked = set(reads)
        self.nodes = [node for node in self.nodes if node not in stacked]
        self.inputs[stack] = []
        self.consumers[stack] = []
        self.add_edge(stack, owner, STACK_INDEX)

    def add_virtual_link(self, source, target):
        if self.consumers[source]:
            return
        if any(index == VIRTUAL_INDEX for index, _ in self.inputs[target]):
            return
        if target in upstream_nodes(self, source):
            return
        self.add_edge(source, target, VIRTUAL_INDEX)
        link_cache[source, target] = True


class Forest(object):
    def __init__(self, graph, chains=()):
        self.loose_width = loose_groups_width(chains)
        self.principal = graph.principal
        self.roots = [
            node
            for node in graph.nodes
            if not graph.consumers[node] and node not in graph.generation_roots
        ]
        self.children = {}
        self.cross_edges = []
        self.generation_sources = {
            source
            for inputs in graph.generation_inputs.values()
            for index, source in inputs
            if index == GENERATION_INDEX
        }
        claimed = set()
        sizes = {root: upstream_count(graph, root) for root in self.roots}
        self.sizes = sizes
        claim_order = sorted(
            self.roots,
            key=lambda root: (
                root is self.principal,
                sizes[root],
                root.fullName(),
            ),
            reverse=True,
        )
        for root in claim_order:
            claimed.add(root)
            self.claim_upstream(graph, root, claimed)
        self.top_aligned = set(
            root
            for root in self.roots
            if root in graph.hidden_sources or root not in graph.linked
        )
        self.isolated = set(root for root in self.roots if root not in graph.linked)
        output = main_output(self) if self.roots else None
        self.principal_nodes = upstream_nodes(graph, output) if output else set()

    def claim_upstream(self, graph, root, claimed):
        stack = [(root, None, None)]
        while stack:
            node, consumer, index = stack.pop()
            if consumer is not None:
                deferred = node in self.generation_sources and index != GENERATION_INDEX
                if node in claimed or deferred:
                    if index is not None and index >= 0:
                        self.cross_edges.append((node, consumer, index))
                    continue
                claimed.add(node)
                self.children.setdefault(consumer, []).append((index, node))
            inputs = graph.inputs[node] + graph.generation_inputs.get(node, [])
            for input_index, source in reversed(inputs):
                stack.append((source, node, input_index))

    def children_with(self, hidden):
        children = {key: list(items) for key, items in self.children.items()}
        for (_, target, index), dot in hidden.items():
            if dot is not None:
                children.setdefault(target, []).append((index, dot))
        return children

    def ordered_roots(self, excluded=()):
        roots = [root for root in self.roots if root not in excluded]
        connected = [root for root in roots if root not in self.isolated]
        isolated = [root for root in roots if root in self.isolated]
        return connected + isolated


class Placement(object):
    def __init__(self):
        self.columns = {}
        self.rows = {}
        self.centers = {}
        self.segments = []
        self.row_centers = {}
        self.rects = {}
        self.routes = {}
        self.origin = 0.0
        self.anchor = None
        self.last_height = DEFAULT_NODE_SIZE[1]


def upstream_nodes(graph, root):
    visited = set([root])
    stack = [root]
    while stack:
        node = stack.pop()
        inputs = graph.inputs[node] + graph.generation_inputs.get(node, [])
        for _, source in inputs:
            if source not in visited:
                visited.add(source)
                stack.append(source)
    return visited


def upstream_count(graph, root):
    return len(upstream_nodes(graph, root))


@static
def generation_prefixes(node):
    if not is_read(node):
        return ()
    name = structural_key(node)
    return [name[: match.start()] for match in GENERATION_SUFFIX.finditer(name)]


def generation_groups(nodes):
    gizmos = [node for node in nodes if is_gizmo(node)]
    reads = {gizmo: [] for gizmo in gizmos}
    by_name = {}
    for gizmo in reads:
        by_name.setdefault(structural_key(gizmo), []).append(gizmo)
    for node in nodes:
        for prefix in generation_prefixes(node):
            for gizmo in by_name.get(prefix, ()):
                reads[gizmo].append(node)
    return [(gizmo, reads[gizmo]) for gizmo in gizmos]


def stack_order(node):
    return node.ypos(), node.xpos(), node.fullName()


def generation_reads(graph):
    by_name = {structural_key(node): node for node in graph.nodes}
    stacked = set()
    for gizmo, family in generation_groups(graph.nodes):
        reads = [
            node for node in family if node not in graph.linked and node not in stacked
        ]
        if reads:
            owner = by_name.get(structural_key(gizmo) + "Read", gizmo)
            stacked.update(reads)
            yield owner, sorted(reads, key=stack_order)


@static
def file_key(node):
    path = nuke.filename(node) or ""
    path = re.sub(r"%0?(\d*)d", lambda match: "#" * int(match.group(1) or 1), path)
    return os.path.normcase(os.path.normpath(path)) if path else None


def is_isolated(node, names, is_top):
    if len(connected_indices(node)) != (0 if is_top else 1):
        return False
    links = dependents(node) + node.dependencies(LINK_FLAGS)
    return all(
        other.fullName() in names or other.Class() in EXCLUDED_CLASSES
        for other in links
    )


def dependents(node):
    force = static_cache.get(dependents, True)
    static_cache[dependents] = False
    return node.dependent(LINK_FLAGS, force)


def loose_chain(graph, bottom):
    chain = [bottom]
    while graph.inputs[chain[0]]:
        inputs = graph.inputs[chain[0]]
        if len(chain) >= MAX_LOOSE_CHAIN or len(inputs) != 1 or inputs[0][0] < 0:
            return None
        source = inputs[0][1]
        if len(graph.consumers[source]) != 1:
            return None
        chain.insert(0, source)
    if any(node in graph.generation_inputs for node in chain):
        return None
    is_input = chain[0].Class() in READ_CLASSES
    if is_input and any(connected_indices(node) not in ([], [0]) for node in chain):
        return None
    names = set(node.fullName() for node in chain)
    if all(is_isolated(node, names, node is chain[0]) for node in chain):
        return chain


def generation_families(graph):
    by_name = {structural_key(node): node for node in graph.nodes}
    for gizmo, reads in generation_groups(graph.nodes):
        owner = by_name.get(structural_key(gizmo) + "Read", gizmo)
        yield gizmo, owner, reads


def integrate_generation_branches(graph):
    if not graph.nodes:
        return
    principal = main_output(Forest(graph))
    families = list(generation_families(graph))
    processed = set()
    while True:
        members = upstream_nodes(graph, principal)
        added = False
        for _, owner, reads in families:
            for read in reads:
                if read not in members or read in processed:
                    continue
                graph.generation_inputs[read] = [(GENERATION_INDEX, owner)]
                link_cache[owner, read] = True
                processed.add(read)
                graph.principal = principal
                added = True
        if not added:
            graph.generation_roots = {
                node
                for node in graph.nodes
                if node is not principal
                and node in members
                and not graph.consumers[node]
            }
            return


def take_loose_chains(graph):
    roots = [node for node in graph.nodes if not graph.consumers[node]]
    chains = [loose_chain(graph, root) for root in roots]
    chains = [chain for chain in chains if chain]
    loose = set(node for chain in chains for node in chain)
    graph.nodes = [node for node in graph.nodes if node not in loose]
    return sorted(chains, key=lambda chain: stack_order(chain[0]))


@static
def is_gizmo(node):
    return node.knob(GIZMO_KNOB) is not None


@static
def written_file(node):
    if node.Class() in WRITE_CLASSES:
        return file_key(node)
    if isinstance(node, nuke.Group):
        for inner in node.nodes():
            if inner.Class() in WRITE_CLASSES:
                return file_key(inner)


def related_pairs(nodes):
    by_name = {structural_key(node): node for node in nodes}
    reads = {}
    for node in nodes:
        if is_read(node):
            reads.setdefault(file_key(node), node)
    reads.pop(None, None)
    for node in nodes:
        main_read = by_name.get(structural_key(node) + "Read")
        if is_gizmo(node) and main_read is not None:
            yield node, main_read
        elif written_file(node) in reads:
            yield node, reads[written_file(node)]


@static
def has_virtual_links(node):
    if structural_key(node).endswith("Read") or is_read(node) or is_gizmo(node):
        return True
    return written_file(node) is not None


@static
def is_read(node):
    return node.Class() in READ_CLASSES


@static
def structural_key(node):
    return node.fullName()


def hides_inputs(node):
    knob = node.knob("hide_input")
    return knob is not None and bool(knob.value())


def connected_inputs(node):
    return [node.input(index) for index in range(node.inputs()) if node.input(index)]


def node_size(key):
    if isinstance(key, HiddenDot):
        return DOT_SIZE
    if isinstance(key, ReadStack):
        return key.width, key.read_height
    if key not in size_cache:
        size_cache[key] = measure_node(key)
    return size_cache[key]


def mask_input_index(node):
    if isinstance(node, (HiddenDot, ReadStack)):
        return None
    has_mask = any(
        node.knob(name) is not None for name in ("maskChannelInput", "maskChannel")
    )
    if has_mask and node.minInputs() >= 2:
        return node.minInputs() - 1


def grid_width():
    preferences = nuke.toNode("preferences") if nuke.GUI else None
    knob = preferences.knob("GridWidth") if preferences is not None else None
    if knob is None:
        return DEFAULT_GRID_WIDTH
    return max(float(knob.value()), 1.0)


def connected_indices(node):
    return [index for index in range(node.inputs()) if node.input(index)]


def is_tight_link(child, parent):
    if isinstance(child, HiddenDot) or isinstance(parent, HiddenDot):
        return False
    if (child, parent) not in link_cache:
        link_cache[child, parent] = measure_tight_link(child, parent)
    return link_cache[child, parent]


def measure_tight_link(child, parent):
    return connected_inputs(parent) == [child]


def column_step(grid_width):
    return grid_width * math.ceil(MIN_COLUMN_WIDTH / grid_width)


def main_output(forest):
    if forest.principal is not None:
        return forest.principal
    roots = [root for root in forest.roots if root not in forest.isolated]
    return max(
        roots or forest.roots,
        key=lambda root: (forest.sizes[root], root.ypos(), root.fullName()),
    )


def chain_size(chain):
    sizes = [node_size(node) for node in chain]
    height = sum(size[1] for size in sizes) + (len(chain) - 1) * LOOSE_GAP
    return max(size[0] for size in sizes), height


def loose_group_width(chains):
    columns = min(len(chains), LOOSE_PER_ROW)
    pitch = max(chain_size(chain)[0] for chain in chains) + LOOSE_COLUMN_GAP
    return columns * pitch - LOOSE_COLUMN_GAP + 2 * BACKDROP_PADDING


def loose_groups_width(chains):
    groups = [
        [chain for chain in chains if (chain[0].Class() in READ_CLASSES) is is_input]
        for _, _, is_input in LOOSE_GROUPS
    ]
    widths = [loose_group_width(group) for group in groups if group]
    return sum(widths) + max(len(widths) - 1, 0) * BACKDROP_MARGIN * 2
