# Buscador de butacas Cinemark Chile

Solo librería estándar de Python 3.9+.

```bash
python3 cinemark.py --list-theaters
python3 cinemark.py --theaters marina,urbano --list-movies
python3 cinemark.py --movie avengers --theaters marina,urbano,calera \
    --from 2026-12-16 --to 2026-12-23 --days mon,tue,wed,thu,fri \
    --after 19:00 --before 23:00 --seats 4 --prefer middle --skip-front-rows 3
```

Formatos: `--format IV` (también `infinity vision`) filtra Infinity Vision; `--format "3D IV"` exige ambos términos;
`--exclude-format IV` deja fuera IV; `--movie X --list-formats` muestra qué formatos e idiomas hay en cada cine.

Otros filtros: `--lang SUB|DOB`, `--exclude-dates`, `--skip-back-rows`, `--json`.
Fila A = pegada a la pantalla. `--prefer front|middle|back` elige la zona que prefieres
(por defecto `middle`, centro hacia el fondo). `--skip-front-rows 3` descarta A, B y C
y `--skip-back-rows` descarta filas del fondo; por defecto no se descarta ninguna.
El script abre una orden temporal por función para leer el mapa y la cancela de inmediato; no elige butacas ni paga.

## Servidor MCP (preguntas en lenguaje natural)

`mcp_server.py` expone la misma búsqueda como servidor MCP por stdio, sin dependencias.
Herramientas: `list_theaters`, `list_movies`, `list_formats`, `find_seats`.

Registrarlo en Claude Code (ajusta la ruta):

```bash
claude mcp add --scope user cinemark -- python3 -I /ruta/a/mcp_server.py
```

Luego pregunta, por ejemplo: "¿qué día de la próxima semana hay 4 asientos juntos para Duna 3
en Marina o Espacio Urbano, después de las 19:00 entre semana?".

Por defecto revisa como máximo 40 funciones por consulta (`max_functions`).

## Aviso

Usa endpoints internos de cinemark.cl, que pueden cambiar sin aviso. Proyecto no oficial y sin
relación con Cinemark; úsalo con pausas razonables entre consultas.
