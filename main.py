#!/usr/bin/env python3
"""Draw a midnight refrigerator cartoon, using only the Python standard library.

All artwork is constructed in memory. No assets, fonts, network requests, clock
values, randomness, or working-directory paths participate in the render.
"""

import math
import os
from pathlib import Path
import struct
import zlib


WIDTH = HEIGHT = 960
SCALE = 2


def rgb(value):
    return tuple(bytes.fromhex(value.lstrip("#")))


NIGHT = rgb("08111F")
BACK = rgb("14263F")
SIDE = rgb("243F5A")
SHELF = rgb("416680")
INK = rgb("0B1422")
BULB = rgb("FFF2BA")
GLOW = rgb("FFD479")
BUTTER = rgb("F4C84D")
CREAM = rgb("FFF1B8")
WRAPPER = rgb("F4F1DC")
FOIL = rgb("8BA6B9")
ICE = rgb("8EDDEB")
FROST = rgb("D4F7F9")


class Canvas:
    """Supersampled RGB surface with scanline primitives and clipped blending."""

    def __init__(self, color):
        self.width = WIDTH * SCALE
        self.height = HEIGHT * SCALE
        self.pixels = bytearray(bytes(color) * (self.width * self.height))
        self.clip = (0, 0, self.width, self.height)
        self.blend_tables = {}

    def set_clip(self, box=None):
        if box is None:
            self.clip = (0, 0, self.width, self.height)
        else:
            self.clip = tuple(round(v * SCALE) for v in box)

    def span(self, y, left, right, color, alpha=255):
        x0, y0, x1, y1 = self.clip
        if y < y0 or y >= y1 or alpha <= 0:
            return
        left = max(x0, left, 0)
        right = min(x1, right, self.width)
        if left >= right:
            return
        start = (y * self.width + left) * 3
        stop = (y * self.width + right) * 3
        if alpha == 255:
            self.pixels[start:stop] = bytes(color) * (right - left)
            return
        key = (color, alpha)
        tables = self.blend_tables.get(key)
        if tables is None:
            tables = tuple(
                bytes((i * (255 - alpha) + c * alpha + 127) // 255
                      for i in range(256))
                for c in color
            )
            self.blend_tables[key] = tables
        row = self.pixels[start:stop]
        for channel in range(3):
            row[channel::3] = row[channel::3].translate(tables[channel])
        self.pixels[start:stop] = row

    def rect(self, box, color, alpha=255):
        left, top, right, bottom = (round(v * SCALE) for v in box)
        for y in range(max(top, self.clip[1]), min(bottom, self.clip[3])):
            self.span(y, left, right, color, alpha)

    def ellipse(self, box, color, alpha=255):
        left, top, right, bottom = (v * SCALE for v in box)
        cx, cy = (left + right) / 2, (top + bottom) / 2
        rx, ry = (right - left) / 2, (bottom - top) / 2
        if rx <= 0 or ry <= 0:
            return
        for y in range(max(math.floor(top), self.clip[1]),
                       min(math.ceil(bottom), self.clip[3])):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) <= 1:
                half = rx * math.sqrt(max(0.0, 1 - dy * dy))
                self.span(y, math.ceil(cx - half - 0.5),
                          math.ceil(cx + half - 0.5), color, alpha)

    def circle(self, x, y, radius, color, alpha=255):
        self.ellipse((x - radius, y - radius, x + radius, y + radius),
                     color, alpha)

    def rounded_rect(self, box, radius, color, alpha=255):
        left, top, right, bottom = (v * SCALE for v in box)
        radius = min(radius * SCALE, (right - left) / 2, (bottom - top) / 2)
        for y in range(max(math.floor(top), self.clip[1]),
                       min(math.ceil(bottom), self.clip[3])):
            py = y + 0.5
            dy = max(top + radius - py, py - (bottom - radius), 0)
            inset = radius - math.sqrt(max(0.0, radius * radius - dy * dy))
            self.span(y, math.ceil(left + inset - 0.5),
                      math.ceil(right - inset - 0.5), color, alpha)

    def polygon(self, points, color, alpha=255):
        points = [(x * SCALE, y * SCALE) for x, y in points]
        low = max(math.floor(min(p[1] for p in points)), self.clip[1])
        high = min(math.ceil(max(p[1] for p in points)), self.clip[3])
        edges = list(zip(points, points[1:] + points[:1]))
        for y in range(low, high):
            py = y + 0.5
            intersections = []
            for (ax, ay), (bx, by) in edges:
                if (ay <= py < by) or (by <= py < ay):
                    intersections.append(ax + (py - ay) * (bx - ax) / (by - ay))
            intersections.sort()
            for i in range(0, len(intersections) - 1, 2):
                self.span(y, math.ceil(intersections[i] - 0.5),
                          math.ceil(intersections[i + 1] - 0.5), color, alpha)

    def line(self, points, color, width=10, closed=False):
        radius = width / 2
        segments = list(zip(points, points[1:]))
        if closed:
            segments.append((points[-1], points[0]))
        for (ax, ay), (bx, by) in segments:
            length = math.hypot(bx - ax, by - ay)
            if length:
                dx = -(by - ay) * radius / length
                dy = (bx - ax) * radius / length
                self.polygon([(ax + dx, ay + dy), (bx + dx, by + dy),
                              (bx - dx, by - dy), (ax - dx, ay - dy)], color)
        for x, y in points:
            self.circle(x, y, radius, color)

    def outlined_polygon(self, points, fill, width=10, outline=INK):
        self.polygon(points, fill)
        self.line(points, outline, width, closed=True)

    def outlined_round(self, box, radius, fill, width=10, outline=INK):
        self.rounded_rect(box, radius, outline)
        x0, y0, x1, y1 = box
        self.rounded_rect((x0 + width, y0 + width, x1 - width, y1 - width),
                          max(0, radius - width), fill)

    def outlined_ellipse(self, box, fill, width=8, outline=INK):
        self.ellipse(box, outline)
        x0, y0, x1, y1 = box
        self.ellipse((x0 + width, y0 + width, x1 - width, y1 - width), fill)

    def to_rgb(self):
        """A fixed 2x2 box filter smooths edges without any image dependency."""
        result = bytearray(WIDTH * HEIGHT * 3)
        source = self.pixels
        stride = self.width * 3
        for y in range(HEIGHT):
            first = 2 * y * stride
            dest = y * WIDTH * 3
            for x in range(WIDTH):
                start = first + x * 6
                target = dest + x * 3
                for ch in range(3):
                    result[target + ch] = (
                        source[start + ch] + source[start + ch + 3]
                        + source[start + stride + ch]
                        + source[start + stride + ch + 3] + 2
                    ) // 4
        return result


def cubic(a, b, c, d, steps=20):
    points = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        points.append((u ** 3 * a[0] + 3 * u * u * t * b[0]
                       + 3 * u * t * t * c[0] + t ** 3 * d[0],
                       u ** 3 * a[1] + 3 * u * u * t * b[1]
                       + 3 * u * t * t * c[1] + t ** 3 * d[1]))
    return points


def curve_shape(c, segments, fill, width=10, outline=INK):
    points = []
    for segment in segments:
        points.extend(cubic(*segment))
    c.outlined_polygon(points, fill, width, outline)


def round_points(box, radius):
    x0, y0, x1, y1 = box
    points = []
    for cx, cy, start in ((x1 - radius, y0 + radius, -90),
                          (x1 - radius, y1 - radius, 0),
                          (x0 + radius, y1 - radius, 90),
                          (x0 + radius, y0 + radius, 180)):
        for i in range(9):
            angle = math.radians(start + i * 90 / 8)
            points.append((cx + radius * math.cos(angle),
                           cy + radius * math.sin(angle)))
    return points


def draw_night_and_fridge(c):
    # A numberless clock and a moon occupy only the narrow kitchen margin.
    c.outlined_ellipse((133, 13, 215, 95), rgb("243447"), 6, rgb("101C2B"))
    c.circle(174, 54, 33, rgb("A7B8BC"))
    c.circle(174, 54, 28, rgb("8298A5"))
    for x, y in ((174, 30), (198, 54), (174, 78), (150, 54)):
        c.circle(x, y, 2, SIDE)
    c.line([(174, 54), (174, 33)], INK, 5)
    c.line([(174, 54), (192, 54)], INK, 6)
    c.circle(174, 54, 4, INK)
    c.outlined_round((744, 12, 838, 94), 15, rgb("0B182A"), 5,
                     rgb("1A2A3C"))
    c.circle(787, 50, 23, rgb("D3DCC3"))
    c.circle(797, 41, 22, rgb("0B182A"))
    c.circle(817, 73, 2, rgb("7B8FA0"))

    # Open appliance, gasket, inner lip, ceiling, and converging liner walls.
    c.rounded_rect((65, 110, 901, 940), 61, rgb("050C17"))
    c.outlined_round((62, 101, 898, 925), 61, FOIL, 12)
    c.rounded_rect((80, 118, 880, 909), 48, rgb("608298"))
    c.rounded_rect((97, 129, 863, 891), 39, rgb("152539"))
    c.rounded_rect((107, 137, 853, 882), 33, rgb("45647B"))
    c.rounded_rect((121, 146, 839, 868), 28, BACK)
    c.polygon([(127, 158), (172, 234), (172, 664), (127, 726)], SIDE)
    c.polygon([(833, 158), (790, 234), (790, 664), (833, 726)],
              rgb("1D354C"))
    c.polygon([(134, 151), (827, 151), (790, 234), (172, 234)],
              rgb("314A60"))
    c.rounded_rect((173, 231, 789, 683), 14, BACK)
    c.line([(175, 245), (175, 647)], rgb("29425A"), 5)
    c.line([(787, 245), (787, 647)], rgb("29425A"), 5)
    # Three quiet molded vents are appliance detail, not lettering.
    for y in (304, 320, 336):
        c.rounded_rect((722, y, 763, y + 5), 2, rgb("20364B"))

    # Draw the opaque drawer before its contents and translucent front.
    c.polygon([(128, 727), (832, 727), (806, 851), (151, 851)],
              rgb("102137"))
    c.outlined_round((154, 751, 807, 859), 19, rgb("253D53"), 5,
                     rgb("416078"))
    # Just two subdued, faceless food silhouettes behind the drawer front.
    c.outlined_round((195, 763, 336, 830), 17, rgb("284054"), 5,
                     rgb("203348"))
    c.rounded_rect((187, 759, 343, 773), 6, rgb("38546A"))
    for x, y, r in ((649, 794, 27), (679, 784, 29), (706, 802, 25)):
        c.circle(x, y, r, rgb("294747"))
    # Translucent drawer front retains the container/vegetable silhouettes.
    c.rounded_rect((160, 758, 802, 853), 12, rgb("42647C"), 60)
    c.line([(174, 763), (788, 763)], rgb("6A8799"), 4)
    c.outlined_round((378, 768, 584, 795), 12, rgb("142C43"), 4,
                     rgb("4E6E83"))
    c.line([(401, 779), (559, 779)], rgb("6B8999"), 5)


def draw_lighting_and_shelf(c):
    c.set_clip((132, 151, 829, 737))
    # Restrained layered light leaves the walls blue and the faces dominant.
    for i in range(8):
        c.ellipse((249 + i * 28, 139 + i * 4,
                   936 - i * 30, 743 - i * 57), GLOW, 5 + i)
    c.polygon([(578, 212), (643, 212), (812, 683), (299, 683)], GLOW, 14)
    c.set_clip()

    c.outlined_polygon([(138, 648), (823, 648), (848, 705), (112, 705)],
                       rgb("547183"), 7, rgb("20374E"))
    c.polygon([(165, 654), (799, 654), (818, 692), (143, 692)],
              rgb("789098"))
    c.ellipse((295, 640, 823, 713), GLOW, 36)
    c.outlined_round((109, 700, 852, 727), 9, SHELF, 6, INK)
    c.line([(125, 707), (836, 707)], rgb("91A8B1"), 5)
    c.line([(134, 725), (826, 725)], rgb("1C3047"), 4)

    # Bulb is visibly mounted in the ceiling rather than floating like a sun.
    c.outlined_ellipse((533, 148, 688, 192), rgb("9AA99F"), 7)
    c.outlined_round((580, 165, 641, 198), 11, rgb("668080"), 6)
    c.line([(589, 179), (632, 179)], rgb("AAB8A7"), 4)
    c.outlined_ellipse((573, 181, 648, 253), BULB, 6,
                       rgb("B99A58"))
    c.ellipse((584, 190, 636, 239), rgb("FFF9DB"))
    c.ellipse((590, 191, 604, 215), rgb("FFFFFF"))
    for a, b in (((555, 213), (541, 221)), ((661, 216), (677, 226)),
                 ((607, 266), (607, 281))):
        c.line([a, b], GLOW, 6)


def draw_wrapper(c):
    c.ellipse((285, 674, 650, 703), INK, 92)
    # Crossed supports and the open foil form a recognizable little recliner.
    c.line([(372, 644), (550, 695)], INK, 18)
    c.line([(372, 644), (550, 695)], FOIL, 8)
    c.line([(553, 644), (363, 695)], INK, 18)
    c.line([(553, 644), (363, 695)], rgb("B6C9CC"), 8)
    c.outlined_polygon([(266, 393), (311, 402), (386, 610),
                        (600, 615), (642, 652), (366, 666), (312, 616)],
                       WRAPPER, 11)
    c.outlined_polygon([(266, 393), (284, 372), (325, 390),
                        (400, 598), (386, 610), (311, 402)],
                       FOIL, 8)
    c.polygon([(284, 387), (306, 399), (373, 588), (356, 568)],
              rgb("D4E0DE"))
    c.outlined_polygon([(366, 666), (642, 652), (622, 680), (380, 685)],
                       FOIL, 8)
    c.outlined_polygon([(599, 615), (629, 608), (655, 645), (642, 652)],
                       rgb("DCE5DE"), 7)
    c.line([(382, 645), (594, 636)], rgb("A7BDC3"), 5)
    c.line([(398, 668), (439, 678), (466, 667)], rgb("637F92"), 4)
    c.line([(575, 668), (600, 660)], rgb("D8E4DE"), 4)


def draw_butter(c):
    angle = math.radians(16)
    cosine, sine = math.cos(angle), math.sin(angle)

    def point(x, y):
        return 316 + x * cosine - y * sine, 414 + x * sine + y * cosine

    def points(items):
        return [point(x, y) for x, y in items]

    def stroke(items, color, width):
        c.line(points(items), color, width)

    def local_round(box, radius, fill, width=10, outline=INK):
        c.outlined_polygon(points(round_points(box, radius)), fill, width, outline)

    # The arm behind the head establishes a sunbather's relaxed silhouette.
    rear_arm = cubic((22, 101), (-59, 116), (-73, -33), (13, -27))
    stroke(rear_arm, INK, 27)
    stroke(rear_arm, BUTTER, 15)
    c.outlined_ellipse((*point(0, -43), *point(33, -13)), BUTTER, 6)

    # Top and right facets preserve an unmistakably solid butter-block shape.
    local_round((18, -27, 304, 145), 20, rgb("D5A336"), 10)
    c.outlined_polygon(points([(23, -23), (283, -23), (300, -8),
                              (277, 16), (9, 16)]), CREAM, 9)
    stroke([(44, -13), (270, -13)], rgb("FFF7D1"), 5)
    local_round((0, 0, 286, 172), 22, BUTTER, 11)
    stroke([(25, 17), (257, 17)], CREAM, 7)
    stroke([(269, 39), (269, 136)], rgb("DFAE39"), 7)

    # Oversized sunglasses; neither holes nor mottling that could suggest cheese.
    stroke([(14, 37), (35, 49)], INK, 12)
    local_round((34, 34, 111, 91), 14, INK, 2)
    local_round((126, 34, 203, 91), 14, INK, 2)
    stroke([(109, 49), (127, 49)], INK, 13)
    stroke([(204, 45), (222, 36)], INK, 11)
    stroke([(53, 49), (71, 69)], rgb("668D9D"), 7)
    stroke([(145, 49), (163, 69)], rgb("668D9D"), 7)
    smile = cubic((87, 118), (103, 139), (133, 140), (149, 118))
    stroke(smile, INK, 8)
    stroke([(87, 116), (82, 120)], rgb("C79137"), 5)

    # A short lazy wave, with a mitten shape rather than fiddly fingers.
    arm = cubic((228, 119), (259, 132), (275, 95), (270, 60))
    stroke(arm, INK, 25)
    stroke(arm, BUTTER, 14)
    local_round((254, 30, 283, 66), 13, BUTTER, 7)
    stroke([(261, 41), (257, 23)], INK, 11)
    stroke([(261, 41), (257, 23)], BUTTER, 5)

    # Small crossed legs hang over the wrapper-chair's foot end.
    leg_back = [(276, 145), (316, 154), (328, 125)]
    stroke(leg_back, INK, 25)
    stroke(leg_back, BUTTER, 14)
    local_round((319, 112, 346, 136), 11, BUTTER, 7)
    leg_front = [(280, 119), (309, 136), (337, 111)]
    stroke(leg_front, INK, 25)
    stroke(leg_front, BUTTER, 14)
    local_round((331, 99, 359, 121), 10, BUTTER, 7)


def draw_ice(c):
    # A wide scalloped melt pool is visible even at a 192-pixel thumbnail.
    curve_shape(c, [
        ((652, 684), (645, 671), (681, 670), (704, 671)),
        ((704, 671), (728, 660), (763, 664), (779, 671)),
        ((779, 671), (807, 667), (835, 680), (825, 692)),
        ((825, 692), (814, 704), (786, 699), (770, 703)),
        ((770, 703), (751, 710), (730, 705), (716, 703)),
        ((716, 703), (690, 709), (650, 703), (652, 684)),
    ], rgb("65B9CF"), 7)
    c.ellipse((673, 678, 809, 699), ICE, 155)
    c.line([(674, 690), (699, 694), (716, 692)], FROST, 5)
    c.line([(781, 692), (805, 688)], FROST, 4)

    # The irregular lower edge droops into the puddle rather than a square base.
    curve_shape(c, [
        ((681, 574), (678, 549), (696, 539), (717, 544)),
        ((717, 544), (735, 548), (772, 547), (785, 559)),
        ((785, 559), (803, 571), (795, 604), (800, 631)),
        ((800, 631), (814, 646), (804, 662), (791, 659)),
        ((791, 659), (777, 654), (786, 682), (770, 684)),
        ((770, 684), (751, 687), (757, 668), (741, 670)),
        ((741, 670), (726, 672), (728, 688), (710, 680)),
        ((710, 680), (692, 688), (684, 672), (688, 659)),
        ((688, 659), (674, 647), (682, 601), (681, 574)),
    ], ICE, 10)
    c.polygon([(700, 558), (770, 566), (785, 580),
               (710, 574), (692, 587)], FROST)
    c.line([(696, 583), (696, 622)], FROST, 7)
    c.line([(785, 586), (784, 622)], rgb("53ADCB"), 7)

    # Drooping eyelids and an open overheated mouth contrast with the butter.
    c.line([(705, 596), (729, 600)], INK, 9)
    c.line([(749, 601), (773, 606)], INK, 9)
    c.line([(715, 599), (712, 613)], INK, 7)
    c.line([(760, 604), (757, 618)], INK, 7)
    c.outlined_ellipse((729, 632, 753, 655), rgb("C47B83"), 6)
    c.ellipse((737, 643, 748, 650), rgb("EEADAA"))
    c.line([(700, 626), (710, 629)], rgb("579DB7"), 4)
    c.line([(771, 633), (780, 635)], rgb("579DB7"), 4)
    # One prominent falling drop remains readable at thumbnail size.
    curve_shape(c, [
        ((809, 574), (805, 585), (795, 593), (799, 602)),
        ((799, 602), (803, 612), (819, 608), (820, 600)),
        ((820, 600), (821, 591), (815, 581), (809, 574)),
    ], FROST, 5)
    c.line(cubic((714, 529), (706, 516), (728, 511), (721, 495)),
           rgb("BCA56D"), 5)
    c.line(cubic((755, 533), (747, 520), (769, 513), (761, 500)),
           rgb("BCA56D"), 5)


def render():
    surface = Canvas(NIGHT)
    draw_night_and_fridge(surface)
    draw_lighting_and_shelf(surface)
    draw_wrapper(surface)
    draw_butter(surface)
    draw_ice(surface)
    return surface.to_rgb()


def png_chunk(kind, payload):
    checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", checksum))


def encode_png(pixels):
    # PNG Sub filtering keeps the broad, smooth color fields compact.
    stride = WIDTH * 3
    filtered = bytearray((stride + 1) * HEIGHT)
    for y in range(HEIGHT):
        source = y * stride
        target = y * (stride + 1)
        filtered[target] = 1
        for x in range(stride):
            previous = pixels[source + x - 3] if x >= 3 else 0
            filtered[target + x + 1] = (pixels[source + x] - previous) & 255
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header)
            + png_chunk(b"IDAT", zlib.compress(filtered, 9))
            + png_chunk(b"IEND", b""))


def main():
    output = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output.mkdir(parents=True, exist_ok=True)
    destination = output / "entry.png"
    destination.write_bytes(encode_png(render()))
    destination.chmod(0o644)


if __name__ == "__main__":
    main()
