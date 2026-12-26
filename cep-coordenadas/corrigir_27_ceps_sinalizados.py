"""Corrige, em camadas declaradas, os 27 CEPs sinalizados da fila externa.

Contexto (25/12/2026): a fila externa de 345 CEPs fechou com 318 aceitos
e 27 sinalizados — 5 com ponto retornado fora do município declarado e
22 sem coordenada nas fontes. Rafael pediu executar cada passo sugerido:

Camada 0 — conferência de faixa: o CEP está na faixa do município
    declarado? Quem é o município dono da faixa? (diagnóstico, não
    correção: separa "CEP/município declarado errado" de "ponto errado")
Camada 1 — outra fonte / endereço completo: ViaCEP confirma logradouro,
    bairro e município do CEP (sem coordenada); Nominatim geocodifica o
    endereço completo do(s) registro(s) da base detalhada (logradouro,
    número, bairro, município/UF), no máximo 1 requisição por segundo.
Camada 2 — CEP vizinho / prefixo: mediana das coordenadas externas já
    aceitas no mesmo município e mesmo prefixo de 5 dígitos; sem
    prefixo, o CEP aceito numericamente mais próximo no município.
Camada 3 — centroide do município, só no fim e marcado como grosseiro:
    ponto de referência municipal da tabela de faixas, conferido no
    polígono; se fora, centro do bbox conferido; nunca sem marca.

Regra de aceitação (a mesma da fila): coordenada só entra como
resolvida fina se cair `within` no polígono municipal do IBGE do
município declarado. Camadas 2 e 3 entram sempre com marca de
qualidade declarada (prefixo/vizinho = aproximada; centroide =
grosseira), nunca disfarçadas de coordenada do CEP.

Saídas locais (auditoria completa, com endereço consultado):
    correcao_27_ceps_tentativas.csv  — uma linha por tentativa
    correcao_27_ceps.csv             — uma linha por CEP, resolução final
    resumo_correcao_27_ceps_2026-12-25.md

A versão pública (repositório) é gerada sem endereço, sem identificador
de registro e sem dado derivado da base de trabalho: só CEP, município
declarado, camada, fonte, coordenada, qualidade e conferência.

Uso:
    python corrigir_27_ceps_sinalizados.py [--base-detalhada CAMINHO.xlsx]

A base detalhada (endereço decomposto por CEP) é entrada local de
trabalho; sem ela, a camada de endereço usa só o ViaCEP.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
RAIZ = BASE.parent
CACHE = BASE / "cache_consultas_cep_externa.csv"
ACEITAS = BASE / "coordenadas_cep_externa_aceitas.csv"
FAIXAS = RAIZ / "faixas_cep_municipios.csv"
BBOX = RAIZ / "bbox_municipios.csv"
CACHE_POLIGONOS = BASE / "cache_poligonos_municipios"
# Base detalhada enviada por Rafael (endereço decomposto); uso local.
XLSX_DETALHADO = (
    Path.home()
    / "workspace/user/files"
    / "4444081F-0784-412A-8E1C-E4D9DBF0FAE2-dados_abertos_ogu_202510.xlsx"
)
FUSO = ZoneInfo("America/Sao_Paulo")
USER_AGENT = "validacao-cep-pessoal/1.0 (uso pessoal, lote conservador)"


def agora() -> str:
    return datetime.now(FUSO).isoformat(timespec="seconds")


def baixar_json(url: str, timeout: int = 25):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


# --- polígono municipal (mesma lógica de rodar_fila_externa_cep.py) ---

def aneis_do_geojson(geo: dict) -> list[list[tuple[float, float]]]:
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


def ponto_no_anel(lon: float, lat: float, anel) -> bool:
    dentro = False
    n = len(anel)
    for i in range(n):
        x1, y1 = anel[i]
        x2, y2 = anel[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            x_cruz = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if lon < x_cruz:
                dentro = not dentro
    return dentro


def poligono_municipio(cod_ibge: str):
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
        time.sleep(0.3)
    return aneis_do_geojson(geo) or None


def dentro_municipio(lat: float, lon: float, cod_ibge: str) -> str:
    aneis = poligono_municipio(cod_ibge)
    if not aneis:
        return "sem_poligono"
    return (
        "within_poligono_ibge"
        if any(ponto_no_anel(lon, lat, a) for a in aneis)
        else "fora_poligono_ibge"
    )


def distancia_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ler_csv(caminho: Path) -> list[dict]:
    with open(caminho, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def enderecos_da_base(ceps: set[str]) -> dict[str, list[dict]]:
    """Endereços distintos por CEP na base detalhada (uso local)."""
    import pandas as pd

    df = pd.read_excel(XLSX_DETALHADO, header=3, dtype=str).fillna("")
    df["cep_norm"] = (
        df["CEP do imóvel"].str.replace(r"\D", "", regex=True).str.zfill(8)
    )
    saida: dict[str, list[dict]] = {}
    for cep, grupo in df[df["cep_norm"].isin(ceps)].groupby("cep_norm"):
        vistos = set()
        lista = []
        for _, r in grupo.iterrows():
            chave = (
                r["Logradouro do imóvel"].strip(),
                r["Número do imóvel"].strip(),
                r["Bairro do imóvel"].strip(),
            )
            if chave in vistos or not chave[0]:
                continue
            vistos.add(chave)
            lista.append(
                {
                    "logradouro": chave[0],
                    "numero": chave[1],
                    "bairro": chave[2],
                    "municipio": r["Município"].strip(),
                    "uf": r["UF"].strip(),
                    "n_registros_cep": int(len(grupo)),
                }
            )
        saida[cep] = lista
    return saida


def consultar_viacep(cep: str) -> dict:
    try:
        dados = baixar_json(f"https://viacep.com.br/ws/{cep}/json/")
    except urllib.error.HTTPError as e:
        return {"status": f"viacep_http_{e.code}"}
    except Exception as e:
        return {"status": f"viacep_erro_{type(e).__name__}"}
    if dados.get("erro"):
        return {"status": "viacep_cep_inexistente"}
    return {
        "status": "viacep_ok",
        "logradouro": dados.get("logradouro", ""),
        "bairro": dados.get("bairro", ""),
        "cidade": dados.get("localidade", ""),
        "uf": dados.get("uf", ""),
        "ibge": dados.get("ibge", ""),
    }


CACHE_NOMINATIM = BASE / "cache_nominatim_endereco.json"


def consultar_nominatim_endereco(consulta: str) -> list[dict]:
    """Nominatim com cache local: consulta repetida nunca é refeita."""
    cache = {}
    if CACHE_NOMINATIM.exists():
        cache = json.loads(CACHE_NOMINATIM.read_text(encoding="utf-8"))
    if consulta in cache:
        return cache[consulta]
    resultados = _consultar_nominatim_sem_cache(consulta)
    cache[consulta] = resultados
    CACHE_NOMINATIM.write_text(
        json.dumps(cache, ensure_ascii=False), encoding="utf-8"
    )
    time.sleep(1.1)  # no máximo 1 req/s, só em consulta nova
    return resultados


def _consultar_nominatim_sem_cache(consulta: str) -> list[dict]:
    params = urllib.parse.urlencode(
        {
            "q": consulta,
            "countrycodes": "br",
            "format": "jsonv2",
            "limit": 5,
            "addressdetails": 1,
        }
    )
    dados = baixar_json(f"https://nominatim.openstreetmap.org/search?{params}")
    return dados if isinstance(dados, list) else []


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-detalhada", default=str(XLSX_DETALHADO),
                    help="xlsx local com endereço decomposto por CEP")
    args = ap.parse_args()
    globals()["XLSX_DETALHADO"] = Path(args.base_detalhada)
    cache = ler_csv(CACHE)
    sinalizados = [r for r in cache if r["decisao"].startswith("sinalizado")]
    assert len(sinalizados) == 27, len(sinalizados)
    aceitas = ler_csv(ACEITAS)
    faixas = ler_csv(FAIXAS)
    bbox = {r["cod_ibge"]: r for r in ler_csv(BBOX)}
    enderecos = enderecos_da_base({r["cep"] for r in sinalizados})

    tentativas: list[dict] = []
    finais: list[dict] = []

    def registrar(cep, camada, fonte, status, lat="", lon="",
                  conferencia="", detalhe=""):
        tentativas.append(
            {
                "cep": cep, "camada": camada, "fonte": fonte,
                "status": status,
                "latitude": f"{lat:.6f}" if isinstance(lat, float) else lat,
                "longitude": f"{lon:.6f}" if isinstance(lon, float) else lon,
                "conferencia_municipio": conferencia,
                "detalhe_local": detalhe, "data_hora": agora(),
            }
        )

    for r in sinalizados:
        cep = r["cep"]
        cod = r["codigos_ibge"].split(";")[0].strip()
        declarado = r["municipio_declarado"]
        motivo = r["decisao"]

        # Camada 0: dono da faixa x município declarado.
        donos = [
            f for f in faixas
            if f["cep_inicial"] <= cep <= f["cep_final"]
            and f["tipo_faixa"] == "Total do município"
        ]
        donos_txt = "; ".join(
            f"{d['municipio']}/{d['uf']} ({d['cod_ibge']})" for d in donos
        ) or "nenhum dono na tabela de faixas"
        faixa_ok = any(d["cod_ibge"] == cod for d in donos)
        registrar(
            cep, "0_faixa", "faixas_cep_municipios.csv",
            "cep_na_faixa_do_declarado" if faixa_ok else "cep_fora_faixa_do_declarado",
            detalhe=f"declarado={declarado} ({cod}); dono(s) da faixa: {donos_txt}",
        )

        resolvido = None

        # Camada 1a: ViaCEP (confirma endereço/município do CEP).
        via = consultar_viacep(cep)
        time.sleep(0.5)
        registrar(
            cep, "1_viacep", "ViaCEP", via["status"],
            detalhe=(
                f"{via.get('logradouro','')}, {via.get('bairro','')}, "
                f"{via.get('cidade','')}/{via.get('uf','')} "
                f"ibge={via.get('ibge','')}"
                if via["status"] == "viacep_ok" else ""
            ),
        )

        # Camada 1b: Nominatim com endereço completo da base (até 3
        # endereços distintos; depois, logradouro do ViaCEP se houver).
        consultas: list[tuple[str, str]] = []
        for e in enderecos.get(cep, [])[:3]:
            partes = [e["logradouro"]]
            if e["numero"] and e["numero"].upper() not in ("S/N", "SN", "0"):
                partes.append(e["numero"])
            if e["bairro"]:
                partes.append(e["bairro"])
            partes += [e["municipio"], e["uf"], cep, "Brasil"]
            consultas.append((", ".join(partes), "endereco_base_detalhada"))
        if via["status"] == "viacep_ok" and via.get("logradouro"):
            q = (
                f"{via['logradouro']}, {via.get('bairro','')}, "
                f"{via['cidade']}, {via['uf']}, {cep}, Brasil"
            )
            if q not in [c for c, _ in consultas]:
                consultas.append((q, "endereco_viacep"))

        for consulta, origem in consultas:
            if resolvido:
                break
            try:
                resultados = consultar_nominatim_endereco(consulta)
            except Exception as e:
                registrar(cep, "1_nominatim_endereco",
                          "Nominatim (OpenStreetMap)",
                          f"nominatim_erro_{type(e).__name__}",
                          detalhe=consulta)
                continue
            if not resultados:
                registrar(cep, "1_nominatim_endereco",
                          "Nominatim (OpenStreetMap)",
                          "nominatim_sem_retorno", detalhe=consulta)
                continue
            for item in resultados:
                lat, lon = float(item["lat"]), float(item["lon"])
                conf = dentro_municipio(lat, lon, cod)
                registrar(
                    cep, "1_nominatim_endereco",
                    "Nominatim (OpenStreetMap)",
                    "nominatim_ok" if conf == "within_poligono_ibge"
                    else "nominatim_fora_municipio",
                    lat, lon, conf,
                    detalhe=f"{origem}: {consulta} -> "
                            f"{item.get('display_name','')[:160]}",
                )
                if conf == "within_poligono_ibge":
                    resolvido = {
                        "camada": "1_endereco_completo",
                        "fonte": "Nominatim (OpenStreetMap), endereço completo",
                        "latitude": lat, "longitude": lon,
                        "qualidade": "endereco_geocodificado",
                        "conferencia_municipio": conf,
                    }
                    break

        # Camada 1c: bairro e logradouro sem número/CEP no Nominatim.
        # Rua interna de empreendimento raramente está no OSM; o bairro
        # costuma estar. Qualidade declarada: aproximada_bairro.
        if not resolvido:
            consultas_bairro: list[str] = []
            for e in enderecos.get(cep, [])[:3]:
                if e["bairro"]:
                    consultas_bairro.append(
                        f"{e['bairro']}, {e['municipio']}, {e['uf']}, Brasil"
                    )
                consultas_bairro.append(
                    f"{e['logradouro']}, {e['municipio']}, {e['uf']}, Brasil"
                )
            if via["status"] == "viacep_ok" and via.get("bairro"):
                consultas_bairro.append(
                    f"{via['bairro']}, {via['cidade']}, {via['uf']}, Brasil"
                )
            for consulta in dict.fromkeys(consultas_bairro):
                if resolvido:
                    break
                try:
                    resultados = consultar_nominatim_endereco(consulta)
                except Exception as e:
                    registrar(cep, "1_nominatim_bairro",
                              "Nominatim (OpenStreetMap)",
                              f"nominatim_erro_{type(e).__name__}",
                              detalhe=consulta)
                    continue
                if not resultados:
                    registrar(cep, "1_nominatim_bairro",
                              "Nominatim (OpenStreetMap)",
                              "nominatim_sem_retorno", detalhe=consulta)
                    continue
                for item in resultados:
                    lat, lon = float(item["lat"]), float(item["lon"])
                    conf = dentro_municipio(lat, lon, cod)
                    registrar(
                        cep, "1_nominatim_bairro",
                        "Nominatim (OpenStreetMap)",
                        "nominatim_ok" if conf == "within_poligono_ibge"
                        else "nominatim_fora_municipio",
                        lat, lon, conf,
                        detalhe=f"{consulta} -> "
                                f"{item.get('display_name','')[:160]}",
                    )
                    if conf == "within_poligono_ibge":
                        resolvido = {
                            "camada": "1_bairro_geocodificado",
                            "fonte": "Nominatim (OpenStreetMap), bairro/"
                                     "logradouro sem número",
                            "latitude": lat, "longitude": lon,
                            "qualidade": (
                                "grosseira_centroide_cidade"
                                if consulta.split(",")[0].strip().upper()
                                in declarado.upper()
                                else "aproximada_bairro"
                            ),
                            "conferencia_municipio": conf,
                        }
                        break

        # Camada 2: prefixo de 5 dígitos / CEP vizinho aceito no município.
        if not resolvido:
            mesmo_mun = [
                a for a in aceitas
                if cod in [c.strip() for c in a["codigos_ibge"].split(";")]
            ]
            prefixo = [a for a in mesmo_mun if a["cep"][:5] == cep[:5]]
            if prefixo:
                lat = statistics.median(float(a["latitude"]) for a in prefixo)
                lon = statistics.median(float(a["longitude"]) for a in prefixo)
                conf = dentro_municipio(lat, lon, cod)
                registrar(
                    cep, "2_prefixo5", "coordenadas_cep_externa_aceitas.csv",
                    f"mediana_{len(prefixo)}_ceps_prefixo_{cep[:5]}",
                    lat, lon, conf,
                    detalhe="CEPs doadores: "
                            + ", ".join(a["cep"] for a in prefixo[:20]),
                )
                if conf == "within_poligono_ibge":
                    resolvido = {
                        "camada": "2_prefixo5_mediana",
                        "fonte": "Mediana de CEPs aceitos, mesmo município "
                                 "e prefixo de 5 dígitos",
                        "latitude": lat, "longitude": lon,
                        "qualidade": "aproximada_prefixo5",
                        "conferencia_municipio": conf,
                    }
            if not resolvido and mesmo_mun:
                vizinho = min(
                    mesmo_mun, key=lambda a: abs(int(a["cep"]) - int(cep))
                )
                lat = float(vizinho["latitude"])
                lon = float(vizinho["longitude"])
                conf = dentro_municipio(lat, lon, cod)
                registrar(
                    cep, "2_cep_vizinho",
                    "coordenadas_cep_externa_aceitas.csv",
                    f"vizinho_{vizinho['cep']}_dif_{abs(int(vizinho['cep'])-int(cep))}",
                    lat, lon, conf,
                )
                if conf == "within_poligono_ibge":
                    resolvido = {
                        "camada": "2_cep_vizinho",
                        "fonte": f"CEP vizinho aceito {vizinho['cep']}, "
                                 "mesmo município",
                        "latitude": lat, "longitude": lon,
                        "qualidade": "aproximada_cep_vizinho",
                        "conferencia_municipio": conf,
                    }

        # Camada 3: centroide/referência do município, marcado grosseiro.
        if not resolvido:
            candidatos = []
            faixa_mun = [f for f in faixas if f["cod_ibge"] == cod]
            if faixa_mun and faixa_mun[0]["latitude"]:
                candidatos.append(
                    (float(faixa_mun[0]["latitude"]),
                     float(faixa_mun[0]["longitude"]),
                     "ponto de referência municipal da tabela de faixas")
                )
            if cod in bbox:
                candidatos.append(
                    (float(bbox[cod]["lat_centro"]),
                     float(bbox[cod]["lon_centro"]),
                     "centro do bbox municipal (malha IBGE)")
                )
            if cod in bbox and candidatos:
                # Ponto interior representativo: grade sobre o bbox,
                # within no polígono, o mais próximo da referência.
                # Resolve município em que referência e centro do bbox
                # caem fora do polígono simplificado.
                lat0, lon0 = candidatos[0][0], candidatos[0][1]
                bb = bbox[cod]
                melhor = None
                for i in range(101):
                    lat_g = float(bb["lat_min"]) + i / 100 * (
                        float(bb["lat_max"]) - float(bb["lat_min"])
                    )
                    for j in range(101):
                        lon_g = float(bb["lon_min"]) + j / 100 * (
                            float(bb["lon_max"]) - float(bb["lon_min"])
                        )
                        if dentro_municipio(lat_g, lon_g, cod) != "within_poligono_ibge":
                            continue
                        d = distancia_km(lat0, lon0, lat_g, lon_g)
                        if melhor is None or d < melhor[0]:
                            melhor = (d, lat_g, lon_g)
                if melhor:
                    candidatos.append(
                        (melhor[1], melhor[2],
                         "ponto interior representativo do município "
                         "(grade no bbox, within no polígono IBGE)")
                    )
            for lat, lon, origem in candidatos:
                conf = dentro_municipio(lat, lon, cod)
                registrar(cep, "3_centroide_municipio", origem,
                          "candidato_centroide", lat, lon, conf)
                if conf == "within_poligono_ibge":
                    resolvido = {
                        "camada": "3_centroide_municipio",
                        "fonte": origem,
                        "latitude": lat, "longitude": lon,
                        "qualidade": "grosseira_centroide_municipio",
                        "conferencia_municipio": conf,
                    }
                    break
            if not resolvido and candidatos:
                # Último recurso declarado: centroide mesmo fora do
                # polígono (município côncavo), com marca explícita.
                lat, lon, origem = candidatos[0]
                resolvido = {
                    "camada": "3_centroide_municipio",
                    "fonte": origem,
                    "latitude": lat, "longitude": lon,
                    "qualidade": "grosseira_centroide_fora_poligono",
                    "conferencia_municipio": "fora_poligono_ibge",
                }

        finais.append(
            {
                "cep": cep,
                "tipo_cep": r["tipo_cep"],
                "municipio_declarado": declarado,
                "codigos_ibge": cod,
                "motivo_sinalizacao": motivo,
                "cep_na_faixa_do_declarado": "sim" if faixa_ok else "nao",
                "dono_faixa": donos_txt,
                "latitude_original_retornada": r["latitude_retornada"],
                "longitude_original_retornada": r["longitude_retornada"],
                "cidade_original_retornada": r["cidade_retornada"],
                **{
                    k: (f"{v:.6f}" if k in ("latitude", "longitude") else v)
                    for k, v in resolvido.items()
                },
                "data_hora": agora(),
            }
        )
        print(cep, motivo, "->", resolvido["camada"], resolvido["qualidade"])

    campos_t = list(tentativas[0].keys())
    with open(BASE / "correcao_27_ceps_tentativas.csv", "w",
              newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos_t)
        w.writeheader()
        w.writerows(tentativas)
    campos_f = list(finais[0].keys())
    with open(BASE / "correcao_27_ceps.csv", "w",
              newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos_f)
        w.writeheader()
        w.writerows(finais)

    from collections import Counter

    por_camada = Counter(f["camada"] for f in finais)
    por_motivo_camada = Counter(
        (f["motivo_sinalizacao"], f["camada"]) for f in finais
    )
    linhas = [
        "# Correção dos 27 CEPs sinalizados (25/12/2026, noite)",
        "",
        "Pedido de Rafael: executar cada passo sugerido. Camadas: "
        "0 faixa, 1 endereço completo (ViaCEP + Nominatim, 1 req/s), "
        "2 prefixo de 5 dígitos / CEP vizinho aceito, "
        "3 centroide do município marcado como grosseiro. "
        "Resolução fina só `within` no polígono municipal do IBGE; "
        "camadas 2 e 3 sempre com marca de qualidade.",
        "",
        f"- Sinalizados tratados: {len(finais)} "
        "(5 fora do município, 22 sem coordenada).",
    ]
    for camada, n in sorted(por_camada.items()):
        linhas.append(f"- Resolvidos na camada `{camada}`: {n}.")
    linhas += ["", "Por motivo original x camada:"]
    for (motivo, camada), n in sorted(por_motivo_camada.items()):
        linhas.append(f"- `{motivo}` -> `{camada}`: {n}.")
    linhas += [
        "",
        "Detalhe por CEP em `correcao_27_ceps.csv`; auditoria de cada "
        "tentativa (com endereço consultado, uso local) em "
        "`correcao_27_ceps_tentativas.csv`. Versão pública sem endereço "
        "nem identificador de registro no repositório, em "
        "`cep-coordenadas/resultados/correcao_27_ceps.csv`.",
        "Coordenadas OpenStreetMap © contribuidores (ODbL).",
    ]
    (BASE / "resumo_correcao_27_ceps_2026-12-25.md").write_text(
        "\n".join(linhas) + "\n", encoding="utf-8"
    )
    print(por_camada)


if __name__ == "__main__":
    main()
