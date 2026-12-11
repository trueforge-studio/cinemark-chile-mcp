#!/usr/bin/env python3
"""Servidor MCP (stdio) para buscar butacas contiguas en Cinemark Chile.

Protocolo JSON-RPC por líneas, sin dependencias externas.
Herramientas: list_theaters, list_movies, find_seats.
"""
import json, os, sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cinemark as cm  # noqa: E402

_client = None


def client():
    """Sesión de invitado reutilizada; se renueva si falla."""
    global _client
    if _client is None:
        _client = cm.Client(0.3)
        _client.login_guest()
    return _client


def _with_retry(fn):
    global _client
    try:
        return fn(client())
    except Exception as e:
        if "401" in str(e) or "expirado" in str(e):
            _client = None
            return fn(client())
        raise


def tool_list_theaters(args):
    def go(c):
        q = cm.norm(args.get("query", ""))
        th = [t for t in c.theaters() if q in cm.norm(t["name"] + " " + t["city"])]
        return [{"id": t["id"], "nombre": t["name"], "ciudad": t["city"]} for t in th]
    return _with_retry(go)


def tool_list_movies(args):
    def go(c):
        th = cm.resolve_theaters(c.theaters(), args.get("theaters", "marina,urbano"))
        return [{"slug": m["slug"], "titulo": m["title"], "estado": m.get("status")} for m in c.movies(th)]
    return _with_retry(go)


def tool_find_seats(args):
    def go(c):
        all_th = c.theaters()
        theaters = cm.resolve_theaters(all_th, args.get("theaters", "marina,urbano"))
        movies = c.movies(theaters)
        movie_id, title = cm.resolve_movie(movies, args["movie"])
        mv = next((m for m in movies if str(m["corporateId"]) == movie_id), {})
        logs = []
        results, info = cm.search(
            c, all_th, movies, theaters, movie_id, mv,
            d_from=args.get("date_from"), d_to=args.get("date_to"),
            days=args.get("days", ""), after=args.get("after", "00:00"),
            before=args.get("before", "23:59"), exclude_dates=args.get("exclude_dates", ""),
            lang=args.get("language", ""), fmt=args.get("format", ""), exclude_fmt=args.get("exclude_format", ""),
            seats=int(args.get("seats", 4)), skip_front=int(args.get("skip_front_rows", 0)),
            skip_back=int(args.get("skip_back_rows", 0)), prefer=args.get("prefer", "middle"),
            max_checks=int(args.get("max_functions", 40)), log=logs.append)
        return {"pelicula": title, "resumen": info, "resultados": results,
                "nota": "fila A = pegada a la pantalla. 'mejor_bloque' = butacas contiguas más centradas."}
    return _with_retry(go)


def tool_list_formats(args):
    def go(c):
        all_th = c.theaters()
        theaters = cm.resolve_theaters(all_th, args.get("theaters", "marina,urbano"))
        movies = c.movies(theaters)
        movie_id, title = cm.resolve_movie(movies, args["movie"])
        return {"pelicula": title, "formatos": cm.available_formats(c, theaters, movie_id, all_th)}
    return _with_retry(go)


TOOLS = {
    "list_theaters": (tool_list_theaters, "Lista los cines de Cinemark Chile (id, nombre, ciudad). 'query' filtra por nombre/ciudad.",
                      {"query": {"type": "string", "description": "ej: 'viña', 'calera'"}}, []),
    "list_movies": (tool_list_movies, "Cartelera (slug, título, estado) de uno o más cines.",
                    {"theaters": {"type": "string", "description": "cines separados por coma: ids o parte del nombre. Default 'marina,urbano'"}}, []),
    "list_formats": (tool_list_formats,
                     "Qué formatos (2D, 3D, 2D IV, 3D IV...) e idiomas tiene una película en cada cine, con nº de funciones. "
                     "Úsalo para saber si hay Infinity Vision antes de buscar.",
                     {"movie": {"type": "string", "description": "título o parte del título"},
                      "theaters": {"type": "string", "description": "cines separados por coma. Default 'marina,urbano'"}},
                     ["movie"]),
    "find_seats": (tool_find_seats,
                   "Busca funciones de una película con N butacas contiguas libres, según la preferencia de ubicación (front/middle/back). "
                   "Revisa el mapa real de cada función que cumple los filtros (tarda ~1-2 s por función). "
                   "Acota fechas/horarios para que sea rápido.",
                   {"movie": {"type": "string", "description": "título o parte del título/slug, ej 'avengers'"},
                    "theaters": {"type": "string", "description": "cines separados por coma (ids o nombre parcial). Default 'marina,urbano'"},
                    "date_from": {"type": "string", "description": "YYYY-MM-DD, default hoy"},
                    "date_to": {"type": "string", "description": "YYYY-MM-DD, default +30 días"},
                    "days": {"type": "string", "description": "días permitidos: mon,tue,wed,thu,fri,sat,sun. Vacío = todos"},
                    "after": {"type": "string", "description": "hora de inicio mínima HH:MM"},
                    "before": {"type": "string", "description": "hora de inicio máxima HH:MM"},
                    "exclude_dates": {"type": "string", "description": "fechas a excluir YYYY-MM-DD separadas por coma"},
                    "language": {"type": "string", "description": "SUB o DOB"},
                    "format": {"type": "string", "description": "formato requerido: 2D, 3D, IV o 'infinity vision', '3D IV'. Todos los términos deben estar"},
                    "exclude_format": {"type": "string", "description": "formato a excluir, ej: IV"},
                    "seats": {"type": "integer", "description": "butacas juntas, default 4"},
                    "prefer": {"type": "string", "enum": ["front", "middle", "back"], "description": "dónde prefiere sentarse: front=cerca de la pantalla, middle (default), back=fondo"},
                    "skip_front_rows": {"type": "integer", "description": "filas cercanas a la pantalla a descartar (A,B,C...), default 0"},
                    "skip_back_rows": {"type": "integer", "description": "filas del fondo a descartar, default 0"},
                    "max_functions": {"type": "integer", "description": "máximo de funciones a revisar, default 40"}},
                   ["movie"]),
}


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        return {"protocolVersion": msg["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "cinemark-chile", "version": "1.0.0"},
                "instructions": f"Hoy es {datetime.now(cm.TZ):%Y-%m-%d}. Zona horaria America/Santiago."}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d,
                           "inputSchema": {"type": "object", "properties": p, "required": req}}
                          for n, (_, d, p, req) in TOOLS.items()]}
    if method == "tools/call":
        name, args = msg["params"]["name"], msg["params"].get("arguments") or {}
        if name not in TOOLS:
            return {"isError": True, "content": [{"type": "text", "text": f"herramienta desconocida: {name}"}]}
        try:
            out = TOOLS[name][0](args)
            return {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=1)}]}
        except Exception as e:
            return {"isError": True, "content": [{"type": "text", "text": f"Error: {e}"}]}
    if method == "ping":
        return {}
    if mid is None:
        return None  # notificación
    raise KeyError(method)


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            res = handle(msg)
        except KeyError as e:
            print(json.dumps({"jsonrpc": "2.0", "id": msg.get("id"),
                              "error": {"code": -32601, "message": f"método no soportado: {e}"}}), flush=True)
            continue
        except Exception as e:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(e)}}), flush=True)
            continue
        if res is not None and msg.get("id") is not None:
            print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
