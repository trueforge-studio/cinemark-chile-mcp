# Buscador de butacas Cinemark Chile

Solo librería estándar de Python 3.9+.

```bash
python3 cinemark.py --list-theaters
python3 cinemark.py --theaters marina,urbano --list-movies
python3 cinemark.py --movie avengers --theaters marina,urbano,calera \
    --from 2026-12-16 --to 2026-12-23 --days mon,tue,wed,thu,fri \
    --after 19:00 --before 23:00 --seats 4 --skip-front-rows 3
```

Filtros: `--lang SUB|DOB`, `--format 2D|3D|IV`, `--exclude-dates`, `--skip-back-rows`, `--json`.
Fila A = pegada a la pantalla. `--skip-front-rows 3` descarta A, B y C.
El script abre una orden temporal por función para leer el mapa y la cancela de inmediato; no elige butacas ni paga.
