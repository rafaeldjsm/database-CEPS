"""Roda a fila externa de CEPs em lote conservador, com cache append-only.

Fontes, nesta ordem:
1. BrasilAPI v2 (``/api/cep/v2/{cep}``), que devolve coordenadas para
   muitos CEPs.
2. Nominatim (OpenStreetMap), só como reserva quando a BrasilAPI não
   devolve coordenada, no máximo 1 requisição por segundo, com
   User-Agent identificável, conforme a política de uso do serviço.

Regra de aceitação (combinada em 25/12/2026): a coordenada
retornada só é gravada como aceita se cair no município declarado.
A conferência usa o polígono municipal da malha do IBGE (API de malhas
v3), baixado uma vez por município e guardado em cache local; o bbox
municipal entra como triagem e como reserva declarada se o polígono não
puder ser baixado. Fora do município: sinaliza e NÃO grava coordenada
aceita (o retorno bruto fica só no cache de consultas, para auditoria e
para nunca reconsultar o mesmo CEP).

Cache append-only: ``cache_consultas_cep_externa.csv`` guarda cada
consulta feita (uma linha por CEP, com fonte, data/hora e status) e é o
checkpoint da rotina: CEP já presente no cache nunca é reconsultado.
``coordenadas_cep_externa_aceitas.csv`` guarda só as coordenadas
aceitas. Ambos são apenas acrescentados, nunca reescritos.

Uso:
    python rodar_fila_externa_cep.py --limite 50
"""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
FILA = BASE / "fila_consulta_externa_cep.csv"
BBOX = BASE.parent / "bbox_municipios.csv"
CACHE = BASE / "cache_consultas_cep_externa.csv"
ACEITAS = BASE / "coordenadas_cep_externa_aceitas.csv"
CACHE_POLIGONOS = BASE / "cache_poligonos_municipios"
FUSO = ZoneInfo("America/Sao_Paulo")
USER_AGENT = "validacao-cep-pessoal/1.0 (uso pessoal, lote conservador)"


def agora() -> str:
    """Data/hora local em ISO, para fonte e auditoria de cada consulta."""
    return datetime.now(FUSO).isoformat(timespec="seconds")


def baixar_json(url: str, timeout: int = 25) -> dict | list:
    """GET JSON com User-Agent identificável."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def consultar_brasilapi(cep: str) -> dict:
    """Consulta a BrasilAPI v2; devolve dict com coordenada ou status."""
    url = f"https://brasilapi.com.br/api/cep/v2/{cep}"
    try:
        dados = baixar_json(url)
    except urllib.error.HTTPError as e:
        return {"status": f"brasilapi_http_{e.code}"}
    except Exception as e:  # rede/timeout: sinaliza, não chuta
        return {"status": f"brasilapi_erro_{type(e).__name__}"}
    coords = ((dados.get("location") or {}).get("coordinates") or {})
    lat, lon = coords.get("latitude"), coords.get("longitude")
    if lat in (None, "") or lon in (None, ""):
        return {
            "status": "brasilapi_sem_coordenada",
            "cidade_retornada": dados.get("city", ""),
            "uf_retornada": dados.get("state", ""),
        }
    return {
        "status": "brasilapi_ok",
        "latitude": float(lat),
        "longitude": float(lon),
        "cidade_retornada": dados.get("city", ""),
        "uf_retornada": dados.get("state", ""),
    }


def consultar_nominatim(cep: str) -> dict:
    """Reserva no Nominatim, 1 req/s no máximo (quem chama dorme)."""
    params = urllib.parse.urlencode(
        {
            "postalcode": cep,
            "country": "Brazil",
            "format": "jsonv2",
            "limit": 1,
            "addressdetails": 1,
        }
    )
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    try:
        dados = baixar_json(url)
    except urllib.error.HTTPError as e:
        return {"status": f"nominatim_http_{e.code}"}
    except Exception as e:
        return {"status": f"nominatim_erro_{type(e).__name__}"}
    if not dados:
        return {"status": "nominatim_sem_retorno"}
    item = dados[0]
    endereco = item.get("address") or {}
    return {
        "status": "nominatim_ok",
        "latitude": float(item["lat"]),
        "longitude": float(item["lon"]),
        "cidade_retornada": endereco.get("city")
        or endereco.get("town")
        or endereco.get("municipality", ""),
        "uf_retornada": endereco.get("state", ""),
    }


def aneis_do_geojson(geo: dict) -> list[list[tuple[float, float]]]:
    """Extrai os anéis externos (lon, lat) de Polygon/MultiPolygon."""
    aneis: list[list[tuple[float, float]]] = []

    def coletar(geometria: dict) -> None:
        tipo = geometria.get("type")
        coords = geometria.get("coordinates") or []
        if tipo == "Polygon" and coords:
            aneis.append([(float(x), float(y)) for x, y in coords[0]])
        elif tipo == "MultiPolygon":
            for poligono in coords:
                if poligono:
                    aneis.append([(float(x), float(y)) for x, y in poligono[0]])

    if geo.get("type") == "FeatureCollection":
        for feature in geo.get("features", []):
            coletar(feature.get("geometry") or {})
    elif geo.get("type") == "Feature":
        coletar(geo.get("geometry") or {})
    else:
        coletar(geo)
    return aneis


def ponto_no_anel(lon: float, lat: float, anel: list[tuple[float, float]]) -> bool:
    """Ray casting clássico: True se (lon, lat) está dentro do anel."""
    dentro = False
    n = len(anel)
    for i in range(n):
        x1, y1 = anel[i]
        x2, y2 = anel[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            x_cruzamento = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if lon < x_cruzamento:
                dentro = not dentro
    return dentro


def poligono_municipio(cod_ibge: str) -> list[list[tuple[float, float]]] | None:
    """Polígono municipal do IBGE, com cache local por município."""
    CACHE_POLIGONOS.mkdir(exist_ok=True)
    arquivo = CACHE_POLIGONOS / f"{cod_ibge}.geojson"
    if arquivo.exists():
        geo = json.loads(arquivo.read_text(encoding="utf-8"))
    else:
        url = (
            "https://servicodados.ibge.gov.br/api/v3/malhas/municipios/"
            f"{cod_ibge}?formato=application/vnd.geo+json&qualidade=minima"
        )
        try:
            geo = baixar_json(url)
        except Exception:
            return None
        arquivo.write_text(json.dumps(geo), encoding="utf-8")
        time.sleep(0.3)  # ritmo educado também com o IBGE
    aneis = aneis_do_geojson(geo)
    return aneis or None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limite", type=int, default=50,
                    help="CEPs neste lote (conservador; padrão 50)")
    args = ap.parse_args()

    # Bbox municipal para triagem/reserva declarada.
    bbox: dict[str, dict] = {}
    with open(BBOX, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            bbox[str(r["cod_ibge"]).strip()] = r

    # Checkpoint: CEP já consultado nunca é reconsultado.
    ja_consultados: set[str] = set()
    if CACHE.exists():
        with open(CACHE, encoding="utf-8") as f:
            ja_consultados = {r["cep"] for r in csv.DictReader(f)}

    with open(FILA, encoding="utf-8-sig") as f:
        fila = [r for r in csv.DictReader(f)
                if str(r["cep"]).zfill(8) not in ja_consultados]

    lote = fila[: args.limite]
    print(f"Fila pendente: {len(fila)} CEPs; lote de hoje: {len(lote)}")

    campos_cache = [
        "cep", "tipo_cep", "municipio_declarado", "codigos_ibge",
        "fonte_consulta", "status_consulta", "latitude_retornada",
        "longitude_retornada", "cidade_retornada", "uf_retornada",
        "conferencia_municipio", "decisao", "data_hora_consulta",
    ]
    campos_aceitas = [
        "cep", "tipo_cep", "latitude", "longitude", "municipio_declarado",
        "codigos_ibge", "fonte", "conferencia_municipio",
        "data_hora_consulta", "observacao",
    ]
    novo_cache = not CACHE.exists()
    novas_aceitas = not ACEITAS.exists()

    contagem = {"consultados": 0, "aceitos": 0, "sinalizados": 0,
                "sem_coordenada": 0, "brasilapi": 0, "nominatim": 0}

    with open(CACHE, "a", newline="", encoding="utf-8") as fc, \
            open(ACEITAS, "a", newline="", encoding="utf-8") as fa:
        wc = csv.DictWriter(fc, fieldnames=campos_cache)
        wa = csv.DictWriter(fa, fieldnames=campos_aceitas)
        if novo_cache:
            wc.writeheader()
        if novas_aceitas:
            wa.writeheader()

        for item in lote:
            cep = str(item["cep"]).zfill(8)
            resultado = consultar_brasilapi(cep)
            fonte = "BrasilAPI v2"
            contagem["brasilapi"] += 1
            time.sleep(0.5)  # ritmo conservador também na BrasilAPI

            if "latitude" not in resultado:
                # Reserva no Nominatim, respeitando 1 req/s.
                reserva = consultar_nominatim(cep)
                contagem["nominatim"] += 1
                time.sleep(1.1)
                if "latitude" in reserva:
                    resultado, fonte = reserva, "Nominatim (OpenStreetMap)"
                else:
                    resultado = {
                        "status": f"{resultado['status']};{reserva['status']}",
                        "cidade_retornada": resultado.get("cidade_retornada", ""),
                        "uf_retornada": resultado.get("uf_retornada", ""),
                    }

            contagem["consultados"] += 1
            lat = resultado.get("latitude")
            lon = resultado.get("longitude")
            conferencia = ""
            decisao = ""

            if lat is None:
                decisao = "sinalizado_sem_coordenada"
                contagem["sem_coordenada"] += 1
                contagem["sinalizados"] += 1
            else:
                # Aceitação: dentro do município declarado. Polígono do
                # IBGE quando disponível; bbox como reserva declarada.
                codigos = [c.strip() for c in
                           str(item["codigos_ibge"]).split(";") if c.strip()]
                dentro_poligono = None
                dentro_bbox = False
                for cod in codigos:
                    aneis = poligono_municipio(cod)
                    if aneis is not None:
                        dentro_poligono = any(
                            ponto_no_anel(lon, lat, anel) for anel in aneis
                        )
                        if dentro_poligono:
                            break
                    b = bbox.get(cod)
                    if b and (float(b["lat_min"]) <= lat <= float(b["lat_max"])
                              and float(b["lon_min"]) <= lon <= float(b["lon_max"])):
                        dentro_bbox = True

                if dentro_poligono is True:
                    conferencia = "within_poligono_ibge"
                    decisao = "aceito"
                elif dentro_poligono is False:
                    conferencia = "fora_poligono_ibge"
                    decisao = "sinalizado_fora_municipio"
                elif dentro_bbox:
                    conferencia = "dentro_bbox_sem_poligono"
                    decisao = "aceito_triagem_bbox"
                else:
                    conferencia = "fora_bbox_sem_poligono"
                    decisao = "sinalizado_fora_municipio"

                if decisao.startswith("aceito"):
                    contagem["aceitos"] += 1
                    wa.writerow({
                        "cep": cep,
                        "tipo_cep": item["tipo_cep"],
                        "latitude": f"{lat:.6f}",
                        "longitude": f"{lon:.6f}",
                        "municipio_declarado": item["municipios_uf"],
                        "codigos_ibge": item["codigos_ibge"],
                        "fonte": fonte,
                        "conferencia_municipio": conferencia,
                        "data_hora_consulta": agora(),
                        "observacao": (
                            "CEP genérico de localidade: ponto de localidade, "
                            "validação grosseira"
                            if item["tipo_cep"] != "especifico" else ""
                        ),
                    })
                    fa.flush()
                else:
                    contagem["sinalizados"] += 1

            wc.writerow({
                "cep": cep,
                "tipo_cep": item["tipo_cep"],
                "municipio_declarado": item["municipios_uf"],
                "codigos_ibge": item["codigos_ibge"],
                "fonte_consulta": fonte,
                "status_consulta": resultado["status"],
                "latitude_retornada": "" if lat is None else f"{lat:.6f}",
                "longitude_retornada": "" if lon is None else f"{lon:.6f}",
                "cidade_retornada": resultado.get("cidade_retornada", ""),
                "uf_retornada": resultado.get("uf_retornada", ""),
                "conferencia_municipio": conferencia,
                "decisao": decisao,
                "data_hora_consulta": agora(),
            })
            fc.flush()  # checkpoint a cada CEP
            print(f"{contagem['consultados']:>3} {cep} {item['municipios_uf']}"
                  f" -> {decisao} ({resultado['status']})")

    restantes = len(fila) - contagem["consultados"]
    print(json.dumps({**contagem, "restantes_na_fila": restantes},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
