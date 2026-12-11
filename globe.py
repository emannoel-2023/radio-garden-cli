#!/usr/bin/env python3
"""Terra 3D em ASCII estilo Radio Garden."""
import json
import math
import os
import shutil
import sys
import time

STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")

WATER = "          ...."
LAND = "..::--==++**"
MAP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "natural-earth-countries-50m.geojson")

WORLD = [
    "........................................................................",
    "................####.......######......#...................................",
    "..........###########.....#########.....####................................",
    "....#################.....#######..##.....#####..................######################",
    "..#########.##...........#####...##...####...........###########################",
    "..#######....##########....#####......###..........##########################",
    "...#####.....##########....#####.........##.##..........##########################",
    "......############.....##.......##.##.#######..###########################",
    ".....###########.........................############..########################",
    "....#########.............................#############.#########################",
    "...#########...............................#########................########",
    "..#########............................############.####.....#########..##",
    "......####....................................################...######..#",
    "........######.....###...............###############...######..####....",
    "........#######.....#####..............###############.....#####.####....",
    ".........########..................##############...###..########...##...",
    "...........##############..................#####################.....#########.###..",
    "...............########...........####################.###.............#############",
    "..............#########............####################..........###########",
    "..............########....................####################..........###########",
    "...............#######..............##################.............########",
    "................#####............##############............#########",
    ".................###...##............#############..........###########",
    ".....................####..........##########..........##########",
    "......................####..........########...........##########",
    ".......................####....####..........##########",
    "........................####.........................................##",
    "........................#####.......................................##",
    ".........................####...........................................",
    "..........................##...........................................",
    "....................###...............................................",
    "...................###................................................",
    "...................##############################......................",
    "..........##################################################..........",
    "......###########################################################.....",
    ".....############################################################....",
]

W = max(len(r) for r in WORLD)
WORLD = [r.ljust(W, ".") for r in WORLD]
H = len(WORLD)


def build_land_mask(width=1440, height=720):
    """Rasteriza os polígonos Natural Earth sem dependências externas."""
    try:
        with open(MAP_FILE, encoding="utf-8") as source:
            features = json.load(source)["features"]
    except (OSError, ValueError, KeyError):
        # Compatibilidade: utiliza o mapa ASCII antigo se o arquivo faltar.
        return None, W, H

    mask = [bytearray(width) for _ in range(height)]

    def paint_ring(ring, value):
        points = [((lon + 180.0) / 360.0 * (width - 1),
                   (90.0 - lat) / 180.0 * (height - 1)) for lon, lat in ring]
        if not points:
            return
        first_y = max(0, int(min(p[1] for p in points)))
        last_y = min(height - 1, int(max(p[1] for p in points)) + 1)
        for y in range(first_y, last_y + 1):
            scan_y = y + 0.5
            crossings = []
            for index, (x1, y1) in enumerate(points):
                x2, y2 = points[(index + 1) % len(points)]
                if (y1 <= scan_y < y2) or (y2 <= scan_y < y1):
                    crossings.append(x1 + (scan_y - y1) * (x2 - x1) / (y2 - y1))
            crossings.sort()
            for index in range(0, len(crossings) - 1, 2):
                start = max(0, int(crossings[index]))
                end = min(width - 1, int(crossings[index + 1]) + 1)
                mask[y][start:end + 1] = bytes([value]) * (end - start + 1)

    for feature in features:
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates", [])
        polygons = [coordinates] if geometry.get("type") == "Polygon" else coordinates
        for polygon in polygons:
            if not polygon:
                continue
            paint_ring(polygon[0], 1)
            for hole in polygon[1:]:
                paint_ring(hole, 0)
    return mask, width, height


LAND_MASK, MAP_W, MAP_H = build_land_mask()


def land_at(lon, lat):
    if LAND_MASK is None:
        column = int((lon / (2 * math.pi)) % 1.0 * W) % W
        row = max(0, min(H - 1, int((math.pi / 2 - lat) / math.pi * H)))
        return WORLD[row][column] != "."
    column = int(((math.degrees(lon) + 180.0) % 360.0) / 360.0 * MAP_W) % MAP_W
    row = max(0, min(MAP_H - 1,
                     int((90.0 - math.degrees(lat)) / 180.0 * MAP_H)))
    return bool(LAND_MASK[row][column])

LIGHT = (-0.35, -0.45, 0.82)


def norm(v):
    l = math.sqrt(sum(c * c for c in v))
    return tuple(c / l for c in v)


LIGHT = norm(LIGHT)

MISSING_STATE = {"name": "", "url": "", "country": "", "state": "",
                 "geo_lat": "", "geo_long": ""}


def load_state():
    try:
        with open(STATE) as f:
            data = json.load(f)
            return {k: data.get(k, "") for k in MISSING_STATE}
    except (OSError, ValueError):
        return dict(MISSING_STATE)


def render_frame(width, height, t, center_lon=None, marker_lat=None, colors=False):
    cx = width / 2.0
    cy = height / 2.0

    # Uma célula de terminal é aproximadamente duas vezes mais alta que larga.
    # Por isso o raio horizontal precisa ser maior para o círculo parecer redondo.
    cell_aspect = 2.05
    ry = max(2.0, min(height / 2.0 - 1, (width / 2.0 - 2) / cell_aspect))
    rx = ry * cell_aspect
    speed = 0.22
    # O globo é apenas um adorno: permanece inteiro e gira continuamente,
    # independentemente da estação escolhida.
    target_lon = t * speed
    target_lat = 0.0
    sin_lon, cos_lon = math.sin(target_lon), math.cos(target_lon)
    sin_lat, cos_lat = math.sin(target_lat), math.cos(target_lat)

    # Braille oferece 2×4 subpixels: a maior definição disponível em uma célula
    # comum de terminal, sem engrossar costas ou ilhas.
    braille_bits = ((0x01, 0x08), (0x02, 0x10),
                    (0x04, 0x20), (0x40, 0x80))

    def sample(sample_x, sample_y):
        """Retorna terra e luz para um subpixel 2×4."""
        dx = (sample_x - cx) / rx
        dy = (sample_y - cy) / ry
        d2 = dx * dx + dy * dy
        if d2 > 1.0:
            return None
        z = math.sqrt(max(0.0, 1.0 - d2))
        world_x = dx * cos_lon + dy * sin_lat * sin_lon + z * cos_lat * sin_lon
        world_y = -dy * cos_lat + z * sin_lat
        world_z = -dx * sin_lon + dy * sin_lat * cos_lon + z * cos_lat * cos_lon
        lon = math.atan2(world_x, world_z)
        lat = math.asin(max(-1.0, min(1.0, world_y)))
        light = 0.22 + 0.78 * max(0.0,
            LIGHT[0] * dx + LIGHT[1] * dy + LIGHT[2] * z)
        return land_at(lon, lat), light

    out = []
    for y in range(height):
        row = []
        for x in range(width):
            land_bits = 0
            inside = 0
            light_total = 0.0
            # Oito amostras geográficas por caractere, dispostas em 2×4.
            for sub_y in range(4):
                for sub_x in range(2):
                    value = sample(x + (sub_x + 0.5) / 2.0 - 0.5,
                                   y + (sub_y + 0.5) / 4.0 - 0.5)
                    if value is None:
                        continue
                    is_land, light = value
                    inside += 1
                    light_total += light
                    if is_land:
                        land_bits |= braille_bits[sub_y][sub_x]

            if not inside:
                h = ((x * 73856093) ^ (y * 19349663)) % 97
                row.append("*" if h < 2 else ("." if h < 6 else " "))
                continue
            intensity = light_total / inside
            if land_bits == 0:
                # Quando só parte dos oito subpixels está dentro da esfera,
                # desenhamos a borda externa mesmo que ali só exista oceano.
                char = "·" if inside < 8 else " "
                row.append(f"\033[36m{char}\033[0m" if colors and char != " " else char)
            elif land_bits == 0xFF:
                # Interior leve, monocromático e sem blocos sólidos.
                char = ":" if intensity > 0.64 else "·"
                row.append(f"\033[32m{char}\033[0m" if colors else char)
            else:
                # Costa fina preservando exatamente quais subpixels são terra.
                char = chr(0x2800 + land_bits)
                row.append(f"\033[1;92m{char}\033[0m" if colors else char)
        out.append("".join(row))
    return "\n".join(out)


def main():
    state = MISSING_STATE
    try:
        print("\033[?25l\033[2J", end="")
        sys.stdout.flush()
        t0 = time.time()
        while True:
            try:
                w, h = shutil.get_terminal_size()
            except OSError:
                w, h = 80, 24
            if t0 - time.time() < -0.5:
                state = load_state()
                t0 = time.time()
            try:
                longitude = float(state["geo_long"])
                latitude = float(state["geo_lat"])
            except (TypeError, ValueError):
                longitude = latitude = None
            body_height = max(4, h - 4)
            body = render_frame(w, body_height, time.time(), colors=True)
            title = "  JARDIM DE RÁDIOS  ·  GLOBO AO VIVO"
            now = state["name"]
            place = ", ".join(x for x in (state.get("state"), state.get("country")) if x)
            if now:
                now_line = f"  ▶ TOCANDO AGORA: {now}"
                place_line = f"  LOCAL: {place or 'localização não informada'}"
            else:
                now_line = "  ▶ TOCANDO AGORA: nenhuma rádio"
                place_line = "  Selecione uma estação na janela ao lado"
            frame = ("\033[H" + title[:w].ljust(w) + "\n" + body + "\n" +
                     now_line[:w].ljust(w) + "\n" + place_line[:w].ljust(w) + "\033[J")
            print(frame, end="")
            sys.stdout.flush()
            time.sleep(0.04)
    except KeyboardInterrupt:
        pass
    finally:
        print("\033[?25h\033[2J\033[H", end="")


if __name__ == "__main__":
    if "--preview" in sys.argv:
        for r in WORLD:
            print(r)
        print("\n", W, "x", H)
    else:
        main()
