"""Generate a monochrome DXF fixture plate in mm, with four machining layers.

Run python make_panel.py panel.dxf from a writable directory. No CAD or
third-party package is required. Thickness and pocket depths are set on import.
"""
import argparse
import math
from pathlib import Path


LAYERS = ("OUTLINE", "HOLES", "WINDOWS", "POCKETS")
Q = math.tan(math.pi / 8)  # bulge of a 90 degree counterclockwise arc
HOLES = ((-84, 0, 7), (84, 0, 7), (-55, -39, 4.5), (55, -39, 4.5),
         (55, 39, 4.5), (-55, 39, 4.5))  # x, y, radius


def half_turn(points):
    return [(-x, -y, b) for x, y, b in points]


def offset(vertices, radius):
    """Round the outside of a convex CCW polygon by an exact parallel offset."""
    normals = []
    for (x, y), (u, v) in zip(vertices, vertices[1:] + vertices[:1]):
        scale = radius / math.hypot(u-x, v-y)
        normals.append(((v-y)*scale, (x-u)*scale))
    result = []
    for i, (x, y) in enumerate(vertices):
        (a, b), (c, d) = normals[i-1], normals[i]
        sweep = math.atan2(a*d-b*c, a*c+b*d)
        result.extend([(x+a, y+b, math.tan(sweep/4)), (x+c, y+d, 0)])
    return result


def contours():
    # Two identical ends. Negative bulges are the R6 shoulders at each ear.
    half = [(-58,-54,0), (58,-54,Q), (70,-42,0), (70,-22,-Q), (76,-16,0),
            (84,-16,1), (84,16,0), (76,16,-Q), (70,22,0), (70,42,Q)]
    window = offset([(-16,26), (16,26), (25,38), (-25,38)], 4)
    left = offset([(-53,-18), (-41,-18), (-17,0), (-41,18), (-53,18)], 6)
    # T-shaped key seat with R4 internal and external corners.
    right = [(15,-12,0), (32,-12,-Q), (36,-16,0), (36,-20,Q),
             (40,-24,0), (55,-24,Q), (59,-20,0), (59,20,Q),
             (55,24,0), (40,24,Q), (36,20,0), (36,16,-Q),
             (32,12,0), (15,12,Q), (11,8,0), (11,-8,Q)]
    return [("OUTLINE", half + half_turn(half)), ("WINDOWS", window),
            ("WINDOWS", half_turn(window)), ("POCKETS", left), ("POCKETS", right)]


def drawing():
    tags = []

    def add(*pairs):
        for code, value in pairs:
            tags.append(f"{code:3d}\r\n{value}\r\n")

    add((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"),
        (9, "$INSUNITS"), (70, 4), (9, "$MEASUREMENT"), (70, 1),
        (9, "$EXTMIN"), (10, -100), (20, -54), (30, 0),
        (9, "$EXTMAX"), (10, 100), (20, 54), (30, 0), (0, "ENDSEC"))
    add((0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"),
        (5, "1"), (100, "AcDbSymbolTable"), (70, len(LAYERS)+1))
    for handle, layer in enumerate(("0", *LAYERS), 2):
        add((0, "LAYER"), (5, handle), (330, "1"), (100, "AcDbSymbolTableRecord"),
            (100, "AcDbLayerTableRecord"), (2, layer), (70, 0), (62, 7), (6, "CONTINUOUS"))
    add((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
    for handle, (layer, points) in enumerate(contours(), 10):
        add((0, "LWPOLYLINE"), (5, handle), (100, "AcDbEntity"), (8, layer),
            (100, "AcDbPolyline"), (90, len(points)), (70, 1))
        for x, y, bulge in points:
            add((10, x), (20, y), (42, bulge))
    for handle, (x, y, r) in enumerate(HOLES, 20):
        add((0, "CIRCLE"), (5, handle), (100, "AcDbEntity"), (8, "HOLES"),
            (100, "AcDbCircle"), (10, x), (20, y), (30, 0), (40, r))
    add((0, "ENDSEC"), (0, "EOF"))
    return "".join(tags).encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("panel.dxf"))
    out = parser.parse_args().output
    if out.suffix.lower() != ".dxf" or ":" in out.name:
        parser.error("Choose a new .dxf file")
    raw = drawing()
    try:
        with out.open("xb") as stream:
            stream.write(raw)
    except OSError as exc:
        parser.error(str(exc))
    print(f"{out} | mm | OUTLINE 1 | HOLES 6 | WINDOWS 2 | POCKETS 2")


if __name__ == "__main__":
    main()
