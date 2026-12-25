"""Coordenadas médias (medianas) por CEP em duas camadas. NÃO roda varredura sozinho.

Camada 1 (custo zero, sem API): mediana de lat/lon dos registros válidos da
própria base por CEP. Material derivado de base de trabalho: manter local ou
em repositório privado, nunca publicar.
Camada 2 (só faltantes/dispersos): consulta externa lenta com cache
append-only e checkpoint. BrasilAPI v2 devolve coordenadas para muitos CEPs;
Nominatim: no máximo 1 req/s e desaconselha varredura em massa.
Ritmo sugerido: 250 CEPs/dia; 2.500 CEPs fecham em ~10 dias.
Cada coordenada é gravada com fonte e data; CEP sem retorno fica sinalizado,
nunca chutado. Nunca reconsulta CEP já resolvido no cache.

Uso:
  python coordenadas_medias_por_cep.py --base registros.csv --cep-col cep \
      --lat-col latitude --lon-col longitude --saida coordenadas_por_cep.csv
  python coordenadas_medias_por_cep.py --externa --limite-dia 250 \
      --pendentes pendentes.csv --cache cache_coordenadas_cep.csv
"""
import argparse, csv, json, statistics, time, urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

def camada1(base, cep_col, lat_col, lon_col, saida):
    """Mediana por CEP dos registros com coordenada válida (Brasil)."""
    grupos = defaultdict(list)
    with open(base, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            cep = "".join(c for c in str(r[cep_col]) if c.isdigit()).zfill(8)
            try:
                lat, lon = float(str(r[lat_col]).replace(",", ".")), float(str(r[lon_col]).replace(",", "."))
            except (ValueError, TypeError):
                continue
            if -34 <= lat <= 6 and -74 <= lon <= -34:  # retângulo do Brasil
                grupos[cep].append((lat, lon))
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cep", "lat_mediana", "lon_mediana", "n_registros", "dispersao_km_aprox", "fonte", "data"])
        for cep, pts in sorted(grupos.items()):
            lats = [p[0] for p in pts]; lons = [p[1] for p in pts]
            disp = max(max(lats) - min(lats), max(lons) - min(lons)) * 111
            w.writerow([cep, round(statistics.median(lats), 6), round(statistics.median(lons), 6),
                        len(pts), round(disp, 1), "mediana da base local (privado)", date.today().isoformat()])
    print(f"{len(grupos)} CEPs com mediana -> {saida}")

def camada2(pendentes, cache, limite_dia):
    """Consulta externa lenta, append-only, com checkpoint pelo próprio cache."""
    resolvidos = set()
    if Path(cache).exists():
        with open(cache, encoding="utf-8") as f:
            resolvidos = {r["cep"] for r in csv.DictReader(f)}
    fila = []
    with open(pendentes, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            cep = "".join(c for c in str(r["cep"]) if c.isdigit()).zfill(8)
            if cep not in resolvidos:
                fila.append(cep)
    novo = not Path(cache).exists()
    feitos = 0
    with open(cache, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["cep", "latitude", "longitude", "fonte", "data", "status"])
        for cep in fila[:limite_dia]:
            lat = lon = ""; status = "sem_retorno"
            try:
                req = urllib.request.Request(f"https://brasilapi.com.br/api/cep/v2/{cep}",
                                             headers={"User-Agent": "validacao-cep-pessoal"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    dados = json.load(resp)
                coords = (dados.get("location") or {}).get("coordinates") or {}
                if coords.get("latitude"):
                    lat, lon, status = coords["latitude"], coords["longitude"], "ok"
            except Exception as e:  # sinaliza, não chuta
                status = f"erro:{type(e).__name__}"
            w.writerow([cep, lat, lon, "BrasilAPI v2", date.today().isoformat(), status])
            f.flush()  # checkpoint a cada CEP
            feitos += 1
            time.sleep(1.0)  # ritmo conservador
    print(f"{feitos} consultados; restam {max(len(fila)-feitos,0)} pendentes")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base"); ap.add_argument("--cep-col", default="cep")
    ap.add_argument("--lat-col", default="latitude"); ap.add_argument("--lon-col", default="longitude")
    ap.add_argument("--saida", default="coordenadas_por_cep.csv")
    ap.add_argument("--externa", action="store_true")
    ap.add_argument("--pendentes", default="pendentes.csv")
    ap.add_argument("--cache", default="cache_coordenadas_cep.csv")
    ap.add_argument("--limite-dia", type=int, default=250)
    a = ap.parse_args()
    if a.externa:
        camada2(a.pendentes, a.cache, a.limite_dia)
    elif a.base:
        camada1(a.base, a.cep_col, a.lat_col, a.lon_col, a.saida)
    else:
        ap.print_help()
