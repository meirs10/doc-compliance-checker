"""Reads the values Word saves with a chart, so no model has to guess them."""

from datetime import date, timedelta

from docx.opc.part import Part

from app.documents.ooxml import C, Element, drawing_lines, root_of

SPREADSHEET_DAY_ZERO = date(1899, 12, 30)


def read_chart(part: Part) -> tuple[str, bool]:
    """The chart as text, and whether any values were found in it."""
    root = root_of(part)
    lines = []
    for title in root.iter(C + "title"):
        label = "Chart" if title.getparent().tag == C + "chart" else "Axis"
        text = " ".join(drawing_lines(title) or _points(title).values())
        if text:
            lines.append(f"{label}: {text}")

    has_values = False
    for series in root.iter(C + "ser"):
        name = " ".join(_points(series.find(C + "tx")).values()) or "unnamed"
        labels = _points(_first(series, "cat", "xVal"))
        values = _points(_first(series, "val", "yVal"))
        sizes = _points(series.find(C + "bubbleSize"))
        points = []
        for index, number in values.items():
            size = f" (size {sizes[index]})" if index in sizes else ""
            points.append(f"{labels.get(index, f'point {index + 1}')} = {number}{size}")
        has_values = has_values or bool(points)
        lines.append(f"Series {name}: {' | '.join(points)}")

    # Text typed on the chart: data labels and shapes drawn over it.
    for rich in root.iter(C + "rich"):
        if not any(parent.tag == C + "title" for parent in rich.iterancestors()):
            lines += [f"Label: {line}" for line in drawing_lines(rich)]
    for rel in part.rels.values():
        if rel.reltype.endswith("/chartUserShapes"):
            lines += [f"Label: {line}" for line in drawing_lines(root_of(rel.target_part))]
    return "\n".join(lines), has_values


def _first(series: Element, *names: str) -> Element | None:
    return next((n for n in (series.find(C + name) for name in names) if n is not None), None)


def _points(node: Element | None) -> dict[int, str]:
    """The saved values by position. Categories with levels are joined."""
    points: dict[int, str] = {}
    if node is None:
        return points
    number_format = next((f.text or "" for f in node.iter(C + "formatCode")), "General")
    if (typed := node.findtext(C + "v")) is not None:  # A series name typed by hand.
        points[0] = typed
    for point in node.iter(C + "pt"):
        index = int(point.get("idx"))
        text = _formatted(point.findtext(C + "v") or "", number_format)
        points[index] = f"{text} / {points[index]}" if index in points else text
    return dict(sorted(points.items()))


def _formatted(text: str, number_format: str) -> str:
    """Dates and percentages are saved as plain numbers: 45292 and 0.5."""
    try:
        if "yy" in number_format:
            return str(SPREADSHEET_DAY_ZERO + timedelta(days=float(text)))
        if "%" in number_format:
            return f"{float(text) * 100:.10g}%"
    except (ValueError, OverflowError):
        pass
    return text
