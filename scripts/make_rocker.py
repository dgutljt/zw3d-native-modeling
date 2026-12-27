"""Write rocker.dxf in millimetres using only the Python standard library.

The pin centres form a 63-84-105 right triangle. Offset all three sides
outwards by 16 mm and join them with tangent arcs centred on the pins.
The fourth circle is a lightening hole. All four circles are through cuts.
"""
import argparse
import math
from pathlib import Path


X, Y, R = 84, 63, 16
HOLES = ((0, 0, 11), (X, 0, 6), (0, Y, 7), (28, 21, 18))  # x, y, radius


def outline():
    """Counterclockwise vertices with DXF bulge = tan(outgoing sweep / 4)."""
    diagonal = math.hypot(X, Y)
    dx, dy = R * Y / diagonal, R * X / diagonal
    return (
        (0, -R, 0),
        (X, -R, math.tan(math.atan2(Y, -X) / 4)),
        (X + dx, dy, 0),
        (dx, Y + dy, math.tan(math.atan2(X, -Y) / 4)),
        (-R, Y, 0),
        (-R, 0, math.tan(math.pi / 8)),
    )


def net_area():
    # Triangle + three rectangular strips + one full disc - four holes.
    strips = R * (X + Y + math.hypot(X, Y))
    return X * Y / 2 + strips + math.pi * (R**2 - sum(r**2 for _, _, r in HOLES))


def drawing():
    tags = []

    def add(*pairs):
        for code, value in pairs:
            tags.append(f"{code:3d}\r\n{value}\r\n")

    add((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"),
        (9, "$INSUNITS"), (70, 4), (9, "$MEASUREMENT"), (70, 1),
        (9, "$EXTMIN"), (10, -R), (20, -R), (30, 0),
        (9, "$EXTMAX"), (10, X + R), (20, Y + R), (30, 0), (0, "ENDSEC"))
    add((0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"),
        (5, "1"), (100, "AcDbSymbolTable"), (70, 3))
    for handle, layer, colour in ((2, "0", 7), (3, "OUTLINE", 7), (4, "HOLES", 4)):
        add((0, "LAYER"), (5, handle), (330, "1"), (100, "AcDbSymbolTableRecord"),
            (100, "AcDbLayerTableRecord"), (2, layer), (70, 0), (62, colour),
            (6, "CONTINUOUS"))
    add((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
    points = outline()
    add((0, "LWPOLYLINE"), (5, "10"), (100, "AcDbEntity"), (8, "OUTLINE"),
        (100, "AcDbPolyline"), (90, len(points)), (70, 1))
    for x, y, bulge in points:
        add((10, x), (20, y), (42, bulge))
    for handle, (x, y, r) in enumerate(HOLES, 11):
        add((0, "CIRCLE"), (5, handle), (100, "AcDbEntity"), (8, "HOLES"),
            (100, "AcDbCircle"), (10, x), (20, y), (30, 0), (40, r))
    add((0, "ENDSEC"), (0, "EOF"))
    return "".join(tags).encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("rocker.dxf"))
    out = parser.parse_args().output
    if out.suffix.lower() != ".dxf" or ":" in out.name:
        parser.error("Choose a new .dxf file")
    raw = drawing()
    try:
        with out.open("xb") as stream:
            stream.write(raw)
    except OSError as exc:
        parser.error(str(exc))
    area = net_area()
    print(f"{out} | OUTLINE + HOLES | {area:.6f} mm^2 | at 12 mm: {12 * area:.6f} mm^3")


if __name__ == "__main__":
    main()
