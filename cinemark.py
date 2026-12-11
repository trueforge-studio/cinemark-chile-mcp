#!/usr/bin/env python3
"""Busca funciones de Cinemark Chile con N butacas contiguas, según tu preferencia de ubicación.

Uso de ejemplo:
  python3 cinemark.py --movie avengers-doomsday --theaters 570,514 \
      --from 2026-12-16 --to 2026-12-23 --days mon,tue,wed,thu,fri \
      --after 19:00 --before 23:30 --seats 4 --prefer middle --skip-front-rows 3

Sólo usa la librería estándar.

Cómo obtiene el mapa de asientos: la web sólo lo entrega después de abrir una
orden temporal (order-tickets). El script abre la orden, lee el mapa y la
cancela enseguida (order-cancel). No selecciona butacas ni paga nada.
"""
import argparse, http.cookiejar, json, secrets, sys, time, unicodedata
import urllib.parse, urllib.request, urllib.error
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

BFF = "https://bff.cinemark.cl/api"
TZ = ZoneInfo("America/Santiago")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAYS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


class Client:
    def __init__(self, delay=0.4):
        self.delay = delay
        self.member_session = ""
        self.member = None

    def _headers(self):
        trace = secrets.token_hex(16)
        span = secrets.token_hex(8)
        h = {
            "accept": "application/json",
            "content-type": "application/json",
            "country": "CL",
            "origin": "https://www.cinemark.cl",
            "referer": "https://www.cinemark.cl/",
            "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/140.0 Safari/537.36",
            "request-id": f"|{trace}.{span}",
            "traceparent": f"00-{trace}-{span}-01",
        }
        if self.member_session:
            h["member-session-id"] = self.member_session
        return h

    def call(self, method, path, params=None, body=None, retries=2):
        url = BFF + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, data=data, method=method, headers=self._headers())
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    time.sleep(self.delay)
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                if attempt == retries:
                    raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {e.read()[:300]!r}")
            except urllib.error.URLError:
                if attempt == retries:
                    raise
            time.sleep(1.5 * (attempt + 1))

    # --- catálogo ---
    def movie_by_slug(self, slug):
        return self.call("GET", f"/cinema/movies/slug/{slug}")

    def showtimes(self, movie_id, theaters):
        d = self.call("GET", "/cinema/showtimes",
                      {"movieCorporateId": movie_id, "theater": ",".join(theaters), "_t": int(time.time() * 1000)})
        return d["data"]

    def login_guest(self):
        # Igual que la web: sesión NextAuth como invitado en www.cinemark.cl.
        jar = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        ua = {"user-agent": self._headers()["user-agent"], "origin": "https://www.cinemark.cl",
              "referer": "https://www.cinemark.cl/"}
        def req(path, data=None):
            r = urllib.request.Request("https://www.cinemark.cl/api/auth" + path, headers=ua,
                                       data=urllib.parse.urlencode(data).encode() if data else None)
            with op.open(r, timeout=30) as resp:
                return json.loads(resp.read().decode() or "{}")
        csrf = req("/csrf")["csrfToken"]
        req("/callback/credentials", {"redirect": "false", "guest": "true", "csrfToken": csrf,
                                      "callbackUrl": "https://www.cinemark.cl/", "json": "true"})
        user = req("/session").get("user") or {}
        self.member_session = user.get("memberSessionId", "")
        if not self.member_session:
            raise RuntimeError("No se pudo abrir sesión de invitado en cinemark.cl")

    def theaters(self):
        return self.call("GET", "/cinema/theaters", {"limit": 9007199254740991})["data"]

    def movies(self, theater_ids):
        return self.call("GET", "/cinema/movies", {"theater": ",".join(theater_ids)})["data"]

    # --- mapa de asientos ---
    def seat_map(self, st, qty, theater=None, movie=None):
        cinema, sid = int(st["theaterId"]), int(st["sessionId"])
        prices = self.call("GET", "/get-prices", {
            "cinemaId": cinema, "sessionId": sid, "feature": 0,
            "salesChannelToken": "WWW", "memberId": "invited"})
        ticket = prices["data"][0]["tickets"][0]
        opt = ticket["buyOptions"][0]
        body = {
            "sessionId": sid,
            "ticketList": [{
                "areaCategoryCode": ticket["areaCategoryCode"], "hOCode": ticket["hoCode"],
                "recogId": 0, "promoId": 0, "voucher": ticket["hoCode"], "quantity": qty,
                "price": opt["value"], "ticketsQty": 1, "buyOptions": ticket["buyOptions"],
                "isVoucher": False, "isPaymentByCreditCardOnly": False, "partnershipName": "",
                "bookingFeeOverride": ticket.get("bookingFeeOverride", 0),
                "loyaltyRecognitionId": None, "priceInCents": opt["priceInCents"],
                "qtyAvailable": ticket["qtyAvailable"], "isThirdPartyMemberTicket": False,
                "isPremier": False, "isBinPromotion": False, "binList": None}],
            "cinemaId": cinema, "feature": 0, "salesChannelToken": "WWW",
            "movie": {"cinemaAddress": (theater or {}).get("address", ""),
                      "cinemaName": (theater or {}).get("name", ""),
                      "cinemaCity": (theater or {}).get("city", ""),
                      "corporateFilmId": st["corporateId"],
                      "rating": (movie or {}).get("rating", ""),
                      "ratingDescription": (movie or {}).get("ratingDescription", "")},
            "user": {"fullName": "Compra Invitado", "email": "invitado@invitado.com",
                     "phone": "123123123", "memberId": "invited",
                     "documentId": "8888888888", "customerType": 0},
            "isMobile": False}
        order = self.call("POST", "/order-tickets", body=body)
        trans = order["data"]["transIdTemp"]
        try:
            m = self.call("GET", "/order-get-map",
                          {"cinemaId": cinema, "transIdTemp": trans, "sessionId": sid})
            return m["Data"]
        finally:
            try:
                self.call("POST", "/order-cancel", body={"cinemaId": cinema, "transIdTemp": trans})
            except Exception as e:  # la orden expira sola igual
                print(f"  (aviso: no se pudo cancelar la orden {trans}: {e})", file=sys.stderr)


def find_blocks(map_data, qty, skip_front, skip_back):
    """Devuelve bloques de `qty` butacas contiguas libres.

    Fila A está pegada a la pantalla; seatGridRowId mayor = más cerca de la pantalla.
    Contiguas = números de grilla consecutivos (los saltos son pasillos) y estado 0 (libre).
    """
    rows = []
    for area in map_data["areas"]:
        for r in area["rows"]:
            rows.append(r)
    rows.sort(key=lambda r: -r["seatGridRowId"])  # frente -> fondo
    n = len(rows)
    out = []
    for idx, r in enumerate(rows):
        if idx < skip_front or idx >= n - skip_back:
            continue
        seats = sorted(r["seats"], key=lambda s: s["gridSeatNumber"])
        cols = [s["gridSeatNumber"] for s in seats if s["seatNumber"] != "0"]
        lo, hi = (min(cols), max(cols)) if cols else (0, 0)
        mid = (lo + hi) / 2
        run = []
        def flush():
            for i in range(len(run) - qty + 1):
                blk = run[i:i + qty]
                center = sum(s["gridSeatNumber"] for s in blk) / qty
                out.append({"row": r["rowPhysicalId"], "row_idx": idx, "rows_total": n,
                            "seats": [s["seatNumber"] for s in blk],
                            "off_center": abs(center - mid)})
        for s in seats:
            ok = s["seatStatus"] == 0 and s["seatNumber"] != "0"
            if ok and run and s["gridSeatNumber"] == run[-1]["gridSeatNumber"] + 1:
                run.append(s)
            elif ok:
                flush(); run = [s]
            else:
                flush(); run = []
        flush()
    return out


PREFER = {"front": 0.0, "middle": 0.6, "back": 1.0}  # posición objetivo: 0 = pantalla, 1 = fondo


def best_block(blocks, n_rows, prefer="middle"):
    # Elige la fila más cercana a la zona preferida y, dentro de ella, butacas centradas.
    target = PREFER[prefer] * (n_rows - 1)
    return min(blocks, key=lambda b: (abs(b["row_idx"] - target) + b["off_center"] * 0.5))


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def resolve_theaters(all_theaters, spec):
    """spec: ids o fragmentos de nombre/ciudad, separados por coma ('marina,urbano,calera')."""
    ids = []
    for part in [p.strip() for p in spec.split(",") if p.strip()]:
        if part.isdigit():
            ids.append(part)
            continue
        hits = [t for t in all_theaters if norm(part) in norm(t["name"] + " " + t["slug"] + " " + t["city"])]
        if not hits:
            raise ValueError(f"No encontré cine que calce con '{part}'. Usa --list-theaters.")
        ids += [str(t["id"]) for t in hits]
    return list(dict.fromkeys(ids))


def resolve_movie(movies, spec):
    if spec.isdigit():
        return spec, spec
    hits = [m for m in movies if norm(spec) in norm(m["title"] + " " + m["slug"])]
    if not hits:
        raise ValueError(f"No encontré película '{spec}' en esos cines (revisa la cartelera).")
    if len(hits) > 1:
        exact = [m for m in hits if norm(m["slug"]) == norm(spec)]
        if len(exact) == 1:
            hits = exact
        else:
            raise ValueError("Varias películas calzan, sé más específico:\n  " +
                             "\n  ".join(f"{m['slug']}  ({m['title']})" for m in hits))
    return str(hits[0]["corporateId"]), hits[0]["title"]


FORMAT_ALIASES = {"infinity": "IV", "infinity vision": "IV", "infinityvision": "IV", "iv": "IV"}


def format_tokens(text):
    """'3D IV' / 'Infinity Vision 2D' -> {'3D','IV'} (alias normalizados, mayúsculas)."""
    t = " ".join(text.upper().split())
    for k, v in sorted(FORMAT_ALIASES.items(), key=lambda kv: -len(kv[0])):
        t = t.replace(k.upper(), v)
    return {x for x in t.replace(",", " ").split() if x}


def format_matches(session_format, want="", exclude=""):
    """want: todos los tokens deben estar en el formato ('IV', '3D IV'). exclude: ninguno debe estar."""
    have = format_tokens(session_format)
    return format_tokens(want) <= have and not (format_tokens(exclude) & have)


def available_formats(c, theaters, movie_id, all_th):
    """Resumen de formato+idioma por cine para una película: {(cine, formato, idioma): n_funciones}."""
    names = {str(t["id"]): t["name"].replace("Cinemark ", "") for t in all_th}
    out = {}
    for s in c.showtimes(movie_id, theaters):
        k = (names.get(s["theaterId"], s["theaterId"]), s["sessionFormat"], s["language"]["shortName"])
        out[k] = out.get(k, 0) + 1
    return [{"cine": k[0], "formato": k[1], "idioma": k[2], "funciones": n} for k, n in sorted(out.items())]


def parse_time(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def search(c, all_th, movies, theaters, movie_id, mv_obj, d_from=None, d_to=None, days="", after="00:00",
           before="23:59", exclude_dates="", lang="", fmt="", exclude_fmt="", seats=4, skip_front=0, skip_back=0, prefer="middle",
           max_checks=None, log=lambda m: None):
    """Devuelve (resultados, info). Reutilizable desde CLI y MCP."""
    names = {str(t["id"]): t["name"] for t in all_th}
    th_by_id = {str(t["id"]): t for t in all_th}
    sts = c.showtimes(movie_id, theaters)
    today = datetime.now(TZ).date()
    d_from = date.fromisoformat(d_from) if d_from else today
    d_to = date.fromisoformat(d_to) if d_to else d_from + timedelta(days=30)
    days = [d.strip().lower()[:3] for d in days.split(",") if d.strip()] or DAYS
    excl = {x.strip() for x in exclude_dates.split(",") if x.strip()}
    t_min, t_max = parse_time(after), parse_time(before)

    cand = []
    for s in sts:
        local = datetime.fromisoformat(s["sessionDateTime"].replace("Z", "+00:00")).astimezone(TZ)
        s["_local"] = local
        if not (d_from <= local.date() <= d_to) or local.date().isoformat() in excl:
            continue
        if DAYS[local.weekday()] not in days:
            continue
        mins = local.hour * 60 + local.minute
        if not (t_min <= mins <= t_max):
            continue
        if lang and s["language"]["shortName"].upper() != lang.upper():
            continue
        if (fmt or exclude_fmt) and not format_matches(s["sessionFormat"], fmt, exclude_fmt):
            continue
        if s["occupation"]["availableSeats"] < seats:
            continue
        cand.append(s)
    cand.sort(key=lambda s: s["_local"])
    total_cand = len(cand)
    if max_checks and len(cand) > max_checks:
        cand = cand[:max_checks]
    log(f"{len(sts)} funciones en total, {total_cand} pasan los filtros de fecha/hora/cupos. Revisando mapas de asientos…")

    results = []
    errors = 0
    for i, s in enumerate(cand, 1):
        try:
            m = c.seat_map(s, seats, th_by_id.get(s["theaterId"]), mv_obj)
        except Exception as e:
            log(f"  [{i}/{len(cand)}] sesión {s['sessionId']}: error {e}"); errors += 1
            continue
        blocks = find_blocks(m, seats, skip_front, skip_back)
        mark = f"{len(blocks)} bloques" if blocks else "sin bloque"
        log(f"  [{i}/{len(cand)}] {s['_local']:%a %d-%m %H:%M} sala {s['theaterRoom']} "
            f"({s['theaterId']}): {mark}")
        if blocks:
            n_rows = blocks[0]["rows_total"]
            b = best_block(blocks, n_rows, prefer)
            results.append({
                "fecha": s["_local"].strftime("%Y-%m-%d"),
                "dia": DAYS_ES[s["_local"].weekday()],
                "hora": s["_local"].strftime("%H:%M"),
                "cine": names.get(s["theaterId"], s["theaterId"]).replace("Cinemark ", ""), "sala": s["theaterRoom"],
                "idioma": s["language"]["shortName"], "formato": s["sessionFormat"],
                "libres": s["occupation"]["availableSeats"], "capacidad": s["occupation"]["capacity"],
                "mejor_bloque": b["seats"], "fila": b["row"],
                "bloques_posibles": len(blocks), "sessionId": s["sessionId"]})

    info = {"funciones_totales": len(sts), "pasan_filtros": total_cand, "revisadas": len(cand),
            "errores": errors, "truncado": total_cand > len(cand)}
    return results, info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--movie", help="título o parte del título/slug (ej: 'avengers'), o corporateId")
    ap.add_argument("--theaters", default="marina,urbano",
                    help="cines separados por coma: ids o parte del nombre/ciudad (ej: 'marina,urbano,calera')")
    ap.add_argument("--list-theaters", action="store_true", help="lista los cines y sale")
    ap.add_argument("--list-movies", action="store_true", help="lista la cartelera de esos cines y sale")
    ap.add_argument("--from", dest="d_from", help="fecha inicial YYYY-MM-DD (default: hoy)")
    ap.add_argument("--to", dest="d_to", help="fecha final YYYY-MM-DD")
    ap.add_argument("--days", default="", help="días de la semana permitidos, ej: mon,tue,fri,sat (default: todos)")
    ap.add_argument("--after", default="00:00", help="hora de inicio mínima HH:MM")
    ap.add_argument("--before", default="23:59", help="hora de inicio máxima HH:MM")
    ap.add_argument("--exclude-dates", default="", help="fechas a excluir, separadas por coma")
    ap.add_argument("--lang", default="", help="SUB o DOB (default: ambos)")
    ap.add_argument("--format", default="",
                    help="formato requerido: 2D, 3D, IV (o 'infinity vision'), '3D IV'... todos los términos deben estar")
    ap.add_argument("--exclude-format", default="", help="formato a excluir, ej: IV")
    ap.add_argument("--list-formats", action="store_true",
                    help="con --movie: muestra qué formatos/idiomas hay por cine y sale")
    ap.add_argument("--seats", type=int, default=4)
    ap.add_argument("--prefer", choices=list(PREFER), default="middle",
                    help="dónde prefieres sentarte: front (cerca de la pantalla), middle (default) o back")
    ap.add_argument("--skip-front-rows", type=int, default=0, help="filas cercanas a la pantalla a descartar (A,B,C...), default 0")
    ap.add_argument("--skip-back-rows", type=int, default=0)
    ap.add_argument("--delay", type=float, default=0.4, help="segundos entre requests")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    a = ap.parse_args()

    c = Client(a.delay)
    c.login_guest()
    all_th = c.theaters()
    if a.list_theaters:
        for t in sorted(all_th, key=lambda t: (t["city"], t["name"])):
            print(f"{t['id']:<5} {t['name']:<45} {t['city']}")
        return
    try:
        theaters = resolve_theaters(all_th, a.theaters)
    except ValueError as e:
        sys.exit(str(e))
    names = {str(t["id"]): t["name"] for t in all_th}
    print("Cines: " + ", ".join(names.get(t, t) for t in theaters), file=sys.stderr)
    movies = c.movies(theaters)
    if a.list_movies or not a.movie:
        for m in movies:
            print(f"{m['slug']:<55} {m['title']}  [{m.get('status','')}]")
        return
    try:
        movie_id, title = resolve_movie(movies, a.movie)
    except ValueError as e:
        sys.exit(str(e))
    mv_obj = next((m for m in movies if str(m["corporateId"]) == movie_id), {})
    print(f"Película: {title}", file=sys.stderr)
    if a.list_formats:
        for f in available_formats(c, theaters, movie_id, all_th):
            print(f"{f['cine']:<30} {f['formato']:<8} {f['idioma']:<4} {f['funciones']} funciones")
        return

    results, info = search(c, all_th, movies, theaters, movie_id, mv_obj, a.d_from, a.d_to, a.days, a.after,
                           a.before, a.exclude_dates, a.lang, a.format, a.exclude_format, a.seats, a.skip_front_rows,
                           a.skip_back_rows, a.prefer, log=lambda m: print(m, file=sys.stderr))

    if a.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return
    print()
    if not results:
        print("No hay funciones con esas condiciones.")
        return
    print(f"{'Día':<4} {'Fecha':<11} {'Hora':<6} {'Cine':<30} {'Sala':<5} {'Idi':<4} {'Formato':<8} "
          f"{'Libres':<9} Mejor bloque")
    for r in results:
        print(f"{r['dia']:<4} {r['fecha']:<11} {r['hora']:<6} {r['cine']:<30} {r['sala']:<5} {r['idioma']:<4} "
              f"{r['formato']:<8} {r['libres']}/{r['capacidad']:<5} {', '.join(r['mejor_bloque'])} "
              f"(+{r['bloques_posibles']-1} alt.)")


if __name__ == "__main__":
    main()
