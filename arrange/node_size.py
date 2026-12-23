import re

import nuke  # type: ignore

DEFAULT_NODE_WIDTH = 80
DOT_SIZE = (12, 12)
STICKY_CLASS = "StickyNote"
UNDRAWN_STICKY_HEIGHT = 18
STICKY_MARGIN = 8
STICKY_CHARACTER_WIDTH = 0.55
BASE_HEIGHT = 20
LINE_HEIGHT = 12
POSTAGE_STAMP_HEIGHT = 46
RICH_TEXT_MARGIN = 8
CENTER_BLOCK_HEIGHT = 14
DEFAULT_HTML_SIZE = 3
HTML_LINE_HEIGHTS = (8, 8, 9, 12, 14, 17, 24, 28)
HTML_TAG = re.compile(r"<\s*(/?)\s*([a-zA-Z]+)([^>]*)>")
FONT_SIZE = re.compile(r"size\s*=\s*[\"']?([+-]?\d+)")


def measure_node(node):
    width, height = node.screenWidth(), node.screenHeight()
    if node.Class() == STICKY_CLASS and height <= UNDRAWN_STICKY_HEIGHT:
        return estimated_sticky_size(node)
    if width > 0 and height > 0:
        if height == unlabelled_height(node):
            height = max(height, estimated_height(node))
        return width, height
    if node.Class() == "Dot":
        return DOT_SIZE
    return DEFAULT_NODE_WIDTH, estimated_height(node)


def estimated_sticky_size(node):
    lines = HTML_TAG.sub("", node["label"].value()).split("\n")
    font_size = node["note_font_size"].value()
    longest = max(len(line) for line in lines)
    width = longest * font_size * STICKY_CHARACTER_WIDTH + STICKY_MARGIN
    height = len(lines) * (font_size + 1) + STICKY_MARGIN
    return max(DEFAULT_NODE_WIDTH, round(width)), round(height)


def unlabelled_height(node):
    return BASE_HEIGHT + POSTAGE_STAMP_HEIGHT * has_postage_stamp(node)


def estimated_height(node):
    text = displayed_text(node)
    if HTML_TAG.search(text):
        height = BASE_HEIGHT - LINE_HEIGHT + RICH_TEXT_MARGIN + html_height(text)
    else:
        height = BASE_HEIGHT + LINE_HEIGHT * text.count("\n")
    if has_postage_stamp(node):
        height += POSTAGE_STAMP_HEIGHT
    return height


def displayed_text(node):
    try:
        with nuke.root():
            text = nuke.runIn(node.fullName(), "__import__('autolabel').autolabel()")
    except Exception:
        text = None
    if not isinstance(text, str):
        label = node.knob("label")
        text = node.name() + "\n" + (label.value() if label is not None else "")
    return text.strip()


def has_postage_stamp(node):
    knob = node.knob("postage_stamp")
    return knob is not None and bool(knob.value())


def html_size(attributes, current):
    match = FONT_SIZE.search(attributes)
    if match is None:
        return current
    value = match.group(1)
    size = int(value)
    if value[0] in "+-":
        size += DEFAULT_HTML_SIZE
    return min(max(size, 1), len(HTML_LINE_HEIGHTS) - 1)


def html_height(text):
    sizes = [DEFAULT_HTML_SIZE]
    line = 0
    total = 0
    position = 0
    for match in list(HTML_TAG.finditer(text)) + [None]:
        end = match.start() if match is not None else len(text)
        for index, chunk in enumerate(text[position:end].split("\n")):
            if index:
                total += HTML_LINE_HEIGHTS[max(line, sizes[-1])]
                line = 0
            if chunk:
                line = max(line, sizes[-1])
        if match is None:
            break
        position = match.end()
        closing, tag, attributes = match.groups()
        tag = tag.lower()
        if tag == "center" and not closing:
            total += CENTER_BLOCK_HEIGHT
        elif tag == "br":
            total += HTML_LINE_HEIGHTS[max(line, sizes[-1])]
            line = 0
        elif tag == "font" and closing:
            if len(sizes) > 1:
                sizes.pop()
        elif tag == "font":
            sizes.append(html_size(attributes, sizes[-1]))
    return total + HTML_LINE_HEIGHTS[line or sizes[-1]]
