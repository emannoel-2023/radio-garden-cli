#!/usr/bin/env python3
"""Catálogo mundial de rádios para terminal, usando a API Radio Browser."""
import curses
import json
import os
import random
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "state.json")
CACHE_DIR = os.path.join(BASE, ".cache")
IPRD_DIR = os.path.join(BASE, "iprd")
MIRRORS = ("de1", "de2", "fi1", "nl1", "at1", "at2")
UA = {"User-Agent": "terminal-radio-garden/1.0"}
IPC = "/tmp/terminal_radio_garden_mpv.sock"
LIMIT = 250

CATALOGS = (
    {
        "id": "validated",
        "title": "Validadas (Radio Browser)",
        "description": "Estações marcadas como funcionando pela verificação comunitária.",
    },
    {
        "id": "all",
        "title": "Todas (Radio Browser)",
        "description": "Inclui também estações sem validação ou marcadas como quebradas.",
    },
    {
        "id": "iprd",
        "title": "IPRD local (catálogo atual)",
        "description": "Usa os JSON em iprd/stations, inclusive sem conexão com a API.",
    },
)


def http_json(path, timeout=12):
    last_error = None
    for mirror in MIRRORS:
        try:
            request = urllib.request.Request(
                f"https://{mirror}.api.radio-browser.info{path}", headers=UA)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:
            last_error = error
    raise RuntimeError(f"nenhum servidor respondeu: {last_error}")


def cached(name, path, ttl):
    os.makedirs(CACHE_DIR, exist_ok=True)
    filename = os.path.join(CACHE_DIR, name)
    try:
        if time.time() - os.path.getmtime(filename) < ttl:
            with open(filename, encoding="utf-8") as source:
                return json.load(source)
    except (OSError, ValueError):
        pass
    data = http_json(path)
    with open(filename, "w", encoding="utf-8") as target:
        json.dump(data, target, ensure_ascii=False)
    return data


def write_state(station=None):
    station = station or {}
    payload = {key: station.get(key, "") for key in
               ("name", "country", "state", "language", "tags", "codec",
                "bitrate", "homepage", "favicon", "geo_lat", "geo_long")}
    payload["url"] = station.get("url_resolved", "")
    fd, temporary = tempfile.mkstemp(prefix="state-", suffix=".json", dir=BASE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            json.dump(payload, target, ensure_ascii=False)
        os.replace(temporary, STATE)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Player:
    def __init__(self):
        self.proc = None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        write_state()

    def register_click(self, station):
        uuid = station.get("stationuuid")
        if not uuid:
            return
        try:
            urllib.request.urlopen(urllib.request.Request(
                f"https://de1.api.radio-browser.info/json/url/{uuid}",
                headers=UA), timeout=2).close()
        except Exception:
            pass

    def play(self, station, register_click=True):
        if not shutil.which("mpv"):
            return "mpv não encontrado — instale com: sudo apt install mpv"
        self.stop()
        try:
            self.proc = subprocess.Popen([
                "mpv", "--no-video", "--no-terminal", "--really-quiet",
                f"--input-ipc-server={IPC}", "--volume=85",
                station.get("url_resolved") or station.get("url", "")],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            write_state(station)
            if register_click:
                # A API solicita o registro do clique; falhas não impedem o áudio.
                self.register_click(station)
            return None
        except OSError as error:
            return f"não foi possível iniciar o áudio: {error}"

    def audio_ready(self):
        """Retorna True depois que o mpv reconhece um fluxo de áudio."""
        if not self.proc or self.proc.poll() is not None:
            return False
        try:
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(0.5)
                connection.connect(IPC)
                connection.sendall(
                    b'{"command":["get_property","audio-params"]}\n')
                response = connection.recv(8192).splitlines()[0]
            payload = json.loads(response.decode("utf-8"))
            return payload.get("error") == "success" and bool(payload.get("data"))
        except (OSError, ValueError, IndexError):
            return False

    def toggle_pause(self):
        try:
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(1)
                connection.connect(IPC)
                connection.sendall(b'{"command":["cycle","pause"]}\n')
            return True
        except OSError:
            return False


def put(win, y, x, text, width, attr=0):
    if width <= 0:
        return
    try:
        win.addnstr(y, x, str(text), width, attr)
    except curses.error:
        pass


def visible_slice(items, selected, height):
    if not items or height <= 0:
        return 0, []
    offset = max(0, min(selected - height // 2, len(items) - height))
    return offset, items[offset:offset + height]


def station_lines(station):
    if not station:
        return ["Selecione um país e uma estação."]
    place = ", ".join(x for x in (station.get("state"), station.get("country")) if x)
    tech = " · ".join(x for x in (
        station.get("codec"),
        f"{station.get('bitrate')} kbps" if station.get("bitrate") else "",
        station.get("language")) if x)
    return [
        f"Local: {place or 'não informado'}",
        f"Formato: {tech or 'não informado'}",
        f"Gêneros: {station.get('tags') or 'não informados'}",
        f"Site: {station.get('homepage') or 'não informado'}",
    ]


def app(screen):
    curses.curs_set(0)
    curses.use_default_colors()
    for number, foreground in enumerate((curses.COLOR_CYAN, curses.COLOR_GREEN,
                                          curses.COLOR_YELLOW, curses.COLOR_RED), 1):
        curses.init_pair(number, foreground, -1)
    player = Player()
    countries, stations = [], []
    playable_stations, failed_stations = set(), set()
    country_index = station_index = pane = 0
    playing_uuid = current_code = None
    query, searching = "", False
    catalog_index, catalog_id, catalog_title = 0, None, ""
    menu_active = True
    status = "Escolha a fonte das rádios"

    def load_catalog(catalog):
        nonlocal countries, stations, country_index, station_index, pane
        nonlocal current_code, query, catalog_id, catalog_title, status
        nonlocal playable_stations, failed_stations
        catalog_id, catalog_title = catalog["id"], catalog["title"]
        status = f"Carregando {catalog_title}…"
        screen.erase()
        height, width = screen.getmaxyx()
        put(screen, height - 1, 0, status.ljust(width), width, curses.A_REVERSE)
        screen.refresh()
        try:
            if catalog_id == "iprd":
                local = os.path.join(IPRD_DIR, "countries.json")
                with open(local, encoding="utf-8") as source:
                    countries = json.load(source)
            else:
                hidebroken = "&hidebroken=true" if catalog_id == "validated" else ""
                countries = cached(
                    f"countries_{catalog_id}.json",
                    f"/json/countries?order=name{hidebroken}", 86400)
            countries = sorted((c for c in countries if c.get("name") and
                                c.get("stationcount", 0) > 0),
                               key=lambda c: c["name"].casefold())
            stations = []
            playable_stations, failed_stations = set(), set()
            country_index = station_index = pane = 0
            current_code, query = None, ""
            status = (f"f acha rádio · v valida lista · / busca país · m fonte · "
                      f"{catalog_title}")
            return True
        except Exception as error:
            countries, stations = [], []
            status = f"Falha ao carregar {catalog_title}: {error}"
            return False

    def filtered_countries():
        needle = query.casefold()
        return [c for c in countries if needle in c["name"].casefold()]

    def load_stations(country):
        nonlocal stations, station_index, current_code, status
        nonlocal playable_stations, failed_stations
        code = country.get("iso_3166_1") or country["name"]
        encoded = urllib.parse.quote(code)
        source = f"{country['name']} · {catalog_title}"
        try:
            local = os.path.join(IPRD_DIR, "stations", f"stations_{code.lower()}.json")
            if catalog_id == "iprd":
                with open(local, encoding="utf-8") as target:
                    stations = json.load(target)
            else:
                hidebroken = "&hidebroken=true" if catalog_id == "validated" else ""
                stations = cached(f"stations_{catalog_id}_{encoded}.json",
                    f"/json/stations/bycountrycodeexact/{encoded}?order=clickcount&reverse=true"
                    f"{hidebroken}&limit={LIMIT}", 3600)
            station_index, current_code = 0, code
            playable_stations, failed_stations = set(), set()
            status = f"{len(stations)} estações em {source}"
        except Exception as error:
            stations, status = [], f"Falha ao carregar estações: {error}"

    def station_key(station):
        return (station.get("stationuuid") or station.get("url_resolved") or
                station.get("url") or station.get("name", ""))

    def station_color(station):
        key = station_key(station)
        if key in playable_stations:
            return curses.color_pair(2)
        if key in failed_stations:
            return curses.color_pair(4)
        return 0

    def play_random():
        nonlocal stations, station_index, pane, playing_uuid, status
        try:
            if catalog_id == "iprd":
                available = [c for c in countries if c.get("stationcount", 0) > 0]
                result = []
                for country in random.sample(available, min(20, len(available))):
                    code = country.get("iso_3166_1", "").lower()
                    local = os.path.join(IPRD_DIR, "stations", f"stations_{code}.json")
                    try:
                        with open(local, encoding="utf-8") as source:
                            choices = json.load(source)
                        if choices:
                            result = [random.choice(choices)]
                            break
                    except (OSError, ValueError):
                        continue
            else:
                hidebroken = "&hidebroken=true" if catalog_id == "validated" else ""
                result = http_json(f"/json/stations?order=random{hidebroken}&limit=1")
            if not result:
                status = "Nenhuma rádio aleatória encontrada"
                return
            stations, station_index, pane = result, 0, 1
            station = result[0]
            error = player.play(station, register_click=catalog_id != "iprd")
            if error:
                status = error
            else:
                playing_uuid = station.get("stationuuid")
                status = f"Aleatória: {station.get('name')}"
        except Exception as error:
            status = f"Falha na rádio aleatória: {error}"

    def find_first_playable(start=0):
        nonlocal station_index, playing_uuid, status
        nonlocal playable_stations, failed_stations
        if not stations:
            status = "Nenhuma estação para testar neste local"
            return
        total = len(stations)
        screen.nodelay(True)
        try:
            for index in range(max(0, start), total):
                station_index = index
                station = stations[index]
                name = station.get("name") or "sem nome"
                status = (f"Testando {index + 1}/{total}: {name} · "
                          "Esc cancela")
                height, width = screen.getmaxyx()
                put(screen, height - 1, 0, status.ljust(width), width,
                    curses.A_REVERSE | curses.color_pair(3))
                screen.refresh()
                error = player.play(station, register_click=False)
                if error:
                    failed_stations.add(station_key(station))
                    continue
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    key = screen.getch()
                    if key in (27, ord("q")):
                        player.stop()
                        playing_uuid = None
                        status = "Busca por rádio cancelada"
                        return
                    if player.audio_ready():
                        playable_stations.add(station_key(station))
                        failed_stations.discard(station_key(station))
                        playing_uuid = station.get("stationuuid")
                        if catalog_id != "iprd":
                            player.register_click(station)
                        status = f"Encontrada e tocando: {name}"
                        return
                    if player.proc and player.proc.poll() is not None:
                        break
                    time.sleep(0.1)
                failed_stations.add(station_key(station))
                playable_stations.discard(station_key(station))
            player.stop()
            playing_uuid = None
            status = f"Nenhuma das {total} estações respondeu com áudio"
        finally:
            screen.nodelay(False)

    def validate_stations():
        nonlocal station_index, playing_uuid, status
        nonlocal playable_stations, failed_stations
        if not stations:
            status = "Abra um país antes de validar as rádios"
            return
        total = len(stations)
        screen.nodelay(True)
        cancelled = False
        try:
            for index, station in enumerate(stations):
                station_index = index
                name = station.get("name") or "sem nome"
                key = station_key(station)
                if key in playable_stations or key in failed_stations:
                    continue
                status = (f"Validando {index + 1}/{total}: {name} · "
                          f"✓{len(playable_stations)} ✗{len(failed_stations)} · Esc cancela")
                height, width = screen.getmaxyx()
                put(screen, height - 1, 0, status.ljust(width), width,
                    curses.A_REVERSE | curses.color_pair(3))
                screen.refresh()
                error = player.play(station, register_click=False)
                success = False
                if not error:
                    deadline = time.monotonic() + 8
                    while time.monotonic() < deadline:
                        pressed = screen.getch()
                        if pressed in (27, ord("q")):
                            cancelled = True
                            break
                        if player.audio_ready():
                            success = True
                            break
                        if player.proc and player.proc.poll() is not None:
                            break
                        time.sleep(0.1)
                if cancelled:
                    break
                if success:
                    playable_stations.add(key)
                    failed_stations.discard(key)
                else:
                    failed_stations.add(key)
                    playable_stations.discard(key)
            player.stop()
            playing_uuid = None
            result = f"{len(playable_stations)} funcionam · {len(failed_stations)} falharam"
            status = (f"Validação interrompida: {result}" if cancelled else
                      f"Validação concluída: {result}")
        finally:
            screen.nodelay(False)

    try:
        while True:
            screen.erase()
            height, width = screen.getmaxyx()
            if height < 12 or width < 28:
                put(screen, 0, 0, "Mínimo 28×12. q sai.", width - 1)
                screen.refresh()
                if screen.getch() == ord("q"):
                    break
                continue

            if menu_active:
                title = "ESCOLHA O CATÁLOGO"
                put(screen, 1, max(1, (width - len(title)) // 2), title,
                    min(len(title), width - 2), curses.color_pair(1) | curses.A_BOLD)
                start_y = max(3, (height - len(CATALOGS) * 3) // 2)
                for index, catalog in enumerate(CATALOGS):
                    y = start_y + index * 3
                    attr = curses.A_REVERSE if index == catalog_index else curses.A_BOLD
                    put(screen, y, 2, f"{index + 1}. {catalog['title']}", width - 4, attr)
                    put(screen, y + 1, 5, catalog["description"], width - 7)
                footer = (status if status.startswith("Falha") else
                          "↑/↓ escolhe · Enter abre · 1/2/3 atalho · q sai")
                put(screen, height - 1, 0,
                    footer.ljust(width), width,
                    curses.A_REVERSE | (curses.color_pair(4)
                                        if status.startswith("Falha") else 0))
                screen.refresh()
                key = screen.getch()
                if key == ord("q"):
                    break
                if key in (curses.KEY_UP, ord("k")):
                    catalog_index = max(0, catalog_index - 1)
                elif key in (curses.KEY_DOWN, ord("j")):
                    catalog_index = min(len(CATALOGS) - 1, catalog_index + 1)
                elif key in (ord("1"), ord("2"), ord("3")):
                    catalog_index = key - ord("1")
                    menu_active = not load_catalog(CATALOGS[catalog_index])
                elif key == 10:
                    menu_active = not load_catalog(CATALOGS[catalog_index])
                continue

            shown_countries = filtered_countries()
            country_index = min(country_index, max(0, len(shown_countries) - 1))
            station_index = min(station_index, max(0, len(stations) - 1))
            selected_station = stations[station_index] if stations else None
            compact = width < 70
            if compact:
                list_height = height - 4
                title = "PAÍSES" if pane == 0 else "ESTAÇÕES  ← volta"
                put(screen, 0, 1, title, width - 2, curses.color_pair(1) | curses.A_BOLD)
                items = shown_countries if pane == 0 else stations
                selected = country_index if pane == 0 else station_index
                offset, page = visible_slice(items, selected, list_height)
                for row, item in enumerate(page, 1):
                    absolute = offset + row - 1
                    if pane == 0:
                        text = f"{item['name']} ({item.get('stationcount', 0)})"
                        attr = curses.color_pair(3)
                    else:
                        marker = "▶ " if item.get("stationuuid") == playing_uuid else "  "
                        text = marker + (item.get("name") or "sem nome")
                        attr = station_color(item)
                        if item.get("stationuuid") == playing_uuid:
                            attr = curses.color_pair(2) | curses.A_BOLD
                    if absolute == selected:
                        attr |= curses.A_REVERSE
                    put(screen, row, 1, text, width - 2, attr)
                if selected_station and pane == 1:
                    place = ", ".join(x for x in (selected_station.get("state"),
                                                  selected_station.get("country")) if x)
                    put(screen, height - 3, 1, place or "local não informado", width - 2)
                    put(screen, height - 2, 1,
                        f"{selected_station.get('codec', '')} {selected_station.get('bitrate') or ''}kbps",
                        width - 2)
            else:
                country_width = min(30, max(22, width // 4))
                detail_height = 6
                list_height = height - detail_height - 2
                put(screen, 0, 1, " PAÍSES ", country_width - 1, curses.color_pair(1) | curses.A_BOLD)
                put(screen, 0, country_width + 1, " ESTAÇÕES ", width - country_width - 2,
                    curses.color_pair(1) | curses.A_BOLD)
                country_offset, country_page = visible_slice(shown_countries, country_index, list_height)
                for row, country in enumerate(country_page, 1):
                    absolute = country_offset + row - 1
                    attr = curses.A_REVERSE if pane == 0 and absolute == country_index else curses.color_pair(3)
                    put(screen, row, 1, country["name"], country_width - 8, attr)
                    put(screen, row, country_width - 7, f"{country.get('stationcount', 0):6}", 6, curses.color_pair(2))
                station_offset, station_page = visible_slice(stations, station_index, list_height)
                for row, station in enumerate(station_page, 1):
                    absolute = station_offset + row - 1
                    attr = station_color(station)
                    if pane == 1 and absolute == station_index:
                        attr |= curses.A_REVERSE
                    if station.get("stationuuid") == playing_uuid:
                        attr |= curses.color_pair(2) | curses.A_BOLD
                    marker = "▶" if station.get("stationuuid") == playing_uuid else " "
                    put(screen, row, country_width + 1, f"{marker} {station.get('name') or 'sem nome'}", width - country_width - 2, attr)
                detail_y = height - detail_height - 1
                put(screen, detail_y, 0, "─" * width, width - 1, curses.color_pair(1))
                title = selected_station.get("name", "") if selected_station else "DETALHES"
                put(screen, detail_y, 2, f" {title} ", width - 4, curses.color_pair(1) | curses.A_BOLD)
                for row, line in enumerate(station_lines(selected_station), detail_y + 1):
                    put(screen, row, 2, line, width - 4)
            bottom = f"Busca: {query}_" if searching else status
            put(screen, height - 1, 0, bottom.ljust(width), width,
                curses.A_REVERSE | (curses.color_pair(4) if searching else 0))
            screen.refresh()

            key = screen.getch()
            if searching:
                if key in (10, 27):
                    searching = False
                elif key in (curses.KEY_BACKSPACE, 127, 8):
                    query = query[:-1]
                    country_index = 0
                elif 32 <= key <= 0x10ffff:
                    query += chr(key)
                    country_index = 0
                continue
            if key == ord("q"):
                break
            if key == ord("m"):
                menu_active = True
                searching = False
                continue
            if key in (ord("\t"), curses.KEY_LEFT, curses.KEY_RIGHT):
                pane = 1 - pane
            elif key in (curses.KEY_UP, ord("k")):
                if pane == 0: country_index = max(0, country_index - 1)
                else: station_index = max(0, station_index - 1)
            elif key in (curses.KEY_DOWN, ord("j")):
                if pane == 0: country_index = min(len(shown_countries) - 1, country_index + 1)
                else: station_index = min(len(stations) - 1, station_index + 1)
            elif key in (curses.KEY_PPAGE, curses.KEY_NPAGE):
                delta = list_height * (-1 if key == curses.KEY_PPAGE else 1)
                if pane == 0: country_index = max(0, min(len(shown_countries) - 1, country_index + delta))
                else: station_index = max(0, min(len(stations) - 1, station_index + delta))
            elif key == ord("/"):
                searching, query, country_index = True, "", 0
            elif key == ord("s"):
                player.stop(); playing_uuid = None; status = "Reprodução parada"
            elif key == ord("p"):
                status = "Pausa alternada" if player.toggle_pause() else "Nenhuma rádio ativa"
            elif key == ord("a"):
                status = "Buscando rádio aleatória…"
                screen.refresh()
                play_random()
            elif key == ord("f"):
                if pane == 0 and shown_countries:
                    load_stations(shown_countries[country_index])
                    pane = 1
                    find_first_playable(0)
                elif pane == 1 and stations:
                    find_first_playable(station_index)
                else:
                    status = "Escolha um país antes de procurar uma rádio"
            elif key == ord("v"):
                if pane == 0 and shown_countries:
                    load_stations(shown_countries[country_index])
                    pane = 1
                    validate_stations()
                elif pane == 1 and stations:
                    validate_stations()
                else:
                    status = "Escolha um país antes de validar as rádios"
            elif key == ord("r"):
                if current_code and catalog_id != "iprd":
                    try: os.unlink(os.path.join(
                        CACHE_DIR,
                        f"stations_{catalog_id}_{urllib.parse.quote(current_code)}.json"))
                    except OSError: pass
                    status = "Cache da lista atual removido; reabra o país"
                elif catalog_id == "iprd":
                    status = "IPRD é local e não usa cache"
            elif key == 10:
                if pane == 0 and shown_countries:
                    load_stations(shown_countries[country_index]); pane = 1
                elif pane == 1 and stations:
                    station = stations[station_index]
                    error = player.play(station, register_click=catalog_id != "iprd")
                    if error: status = error
                    else: playing_uuid, status = station.get("stationuuid"), f"Tocando: {station.get('name')}"
    finally:
        player.stop()


if __name__ == "__main__":
    try:
        curses.wrapper(app)
    except KeyboardInterrupt:
        pass
