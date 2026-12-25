"""Gera a semente de coordenadas por CEP a partir da base detalhada FAR.

Fonte: ``dados_abertos_ogu_202510.xlsx`` (FAR, Data de Movimento
31/10/2025), arquivo em 25/12/2026 e usado, a pedido
dele, como fonte dos CEPs no lugar da lista de trabalho com dados que
podem não ser seguros para compartilhar. Material local: os CSVs gerados
ficam nesta pasta e não são publicados.

Método (sem corrigir nada no escuro):

1. Normaliza o CEP para 8 dígitos (CEP numérico de 7 dígitos ganha o
   zero à esquerda, caso típico de SP). CEP ausente, zerado ou com
   outro comprimento é sinalizado.
2. Valida a coordenada do empreendimento em camadas:
   - presença (ausente ou 0,0 é placeholder, não coordenada);
   - intervalo global (latitude [-90, 90], longitude [-180, 180]);
   - retângulo do Brasil (latitude [-33,75, 5,27],
     longitude [-73,99, -28,5], folga para ilhas);
   - bbox do município declarado (malha IBGE, ``bbox_municipios.csv``).
     Fora do retângulo municipal, o ponto não está no município
     declarado: sinaliza e exclui da semente, sem margem de tolerância.
   - faixa de CEP: o CEP precisa cair na faixa "Total do município"
     do município declarado (``faixas_cep_municipios.csv``). CEP de
     outro município ou sem faixa é sinalizado e excluído, para não
     associar a coordenada a um CEP que não é daquele lugar.
3. Diagnóstico provável, apenas registrado, nunca aplicado: sinal de
   latitude/longitude trocado, coordenadas divididas por 100, troca
   latitude/longitude ou latitude multiplicada por 10 — sempre que a
   transformação diagnóstica colocaria o ponto dentro do bbox. A
   correção dessas regras é decisão separada, com aprovação.
4. Agrega por CEP os registros válidos: mediana (referência principal,
   robusta a outlier) e média de latitude/longitude, contagens,
   dispersão máxima em km a partir do ponto mediano (haversine) e
   amplitudes. CEP terminado em 000 é genérico de localidade: a
   referência é a mediana dos empreendimentos daquele CEP, útil para
   validação grosseira, não é centroide oficial nem localização fina.
5. CEP com dispersão máxima acima de 30 km sai da semente e vai para
   o arquivo de CEPs sinalizados (limiar já usado para
   CEPs dispersos na base de trabalho). CEP presente na base, com CEP
   válido, mas sem nenhum registro válido, também vai para esse
   arquivo: é a fila natural da rotina lenta de consulta externa.

Saídas (todas com fonte e datas em cada linha):
  - semente_coordenadas_por_cep_far_202510.csv
  - registros_sinalizados_far_202510.csv
  - ceps_sinalizados_far_202510.csv
  - resumo_semente_far_2026-12-25.md

Uso:
  python gerar_semente_coordenadas_far.py \
      --xlsx dados_abertos_ogu_202510.xlsx \
      --bbox ../bbox_municipios.csv \
      --faixas ../faixas_cep_municipios.csv \
      --saida-dir . --data-geracao 2026-12-25
"""

from __future__ import annotations

import argparse
import bisect
import csv
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl

FONTE = (
    "dados_abertos_ogu_202510.xlsx (FAR detalhado, "
    "em 2026-12-25); mediana dos empreendimentos válidos do CEP; "
    "validação por bbox municipal IBGE e faixa de CEP do município"
)
DATA_REFERENCIA_FONTE = "2025-10-31"  # Data de Movimento da planilha
LIMIAR_DISPERSAO_KM = 30.0
ALERTA_DISPERSAO_KM = 10.0


def normalizar_cep(valor: object) -> str | None:
    """CEP de 8 dígitos ou None. Numérico de 7 dígitos ganha zero à esquerda."""
    if valor is None:
        return None
    digitos = "".join(c for c in str(valor) if c.isdigit())
    if len(digitos) == 7:
        digitos = "0" + digitos
    if len(digitos) != 8 or digitos == "00000000":
        return None
    return digitos


def numero(valor: object) -> float | None:
    """Converte célula em float, aceitando vírgula decimal; None se falhar."""
    if valor is None:
        return None
    try:
        return float(str(valor).replace(",", "."))
    except ValueError:
        return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância aproximada em km entre dois pontos (esfera de 6.371 km)."""
    p = math.pi / 180
    h = (
        math.sin((lat2 - lat1) * p / 2) ** 2
        + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def carregar_bbox(caminho: Path) -> dict[int, dict]:
    """Bbox municipal por código IBGE de 7 dígitos."""
    bbox: dict[int, dict] = {}
    with open(caminho, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            bbox[int(r["cod_ibge"])] = {
                "uf": r["uf"],
                "municipio": r["municipio"],
                "lat_min": float(r["lat_min"]),
                "lat_max": float(r["lat_max"]),
                "lon_min": float(r["lon_min"]),
                "lon_max": float(r["lon_max"]),
            }
    return bbox


def carregar_faixas(caminho: Path) -> tuple[list[int], list[tuple[int, int, int]]]:
    """Faixas 'Total do município' ordenadas, para busca binária do dono do CEP."""
    faixas: list[tuple[int, int, int]] = []
    with open(caminho, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["tipo_faixa"] == "Total do município" and r["cod_ibge"]:
                faixas.append(
                    (int(r["cep_inicial"]), int(r["cep_final"]), int(r["cod_ibge"]))
                )
    faixas.sort()
    return [f[0] for f in faixas], faixas


def dono_da_faixa(
    cep: str, inicios: list[int], faixas: list[tuple[int, int, int]]
) -> int | None:
    """Código IBGE do município cuja faixa total contém o CEP, ou None."""
    alvo = int(cep)
    i = bisect.bisect_right(inicios, alvo) - 1
    if i >= 0 and faixas[i][0] <= alvo <= faixas[i][1]:
        return faixas[i][2]
    return None


def dentro_bbox(lat: float, lon: float, b: dict) -> bool:
    return b["lat_min"] <= lat <= b["lat_max"] and b["lon_min"] <= lon <= b["lon_max"]


def distancia_fora_bbox_km(lat: float, lon: float, b: dict) -> float:
    """Distância aproximada do ponto ao retângulo municipal, em km."""
    dlat = max(b["lat_min"] - lat, 0.0, lat - b["lat_max"])
    dlon = max(b["lon_min"] - lon, 0.0, lon - b["lon_max"])
    return math.hypot(dlat * 111, dlon * 111 * math.cos(math.radians(lat)))


def diagnostico_provavel(lat: float, lon: float, b: dict) -> str:
    """Transformação que colocaria o ponto no bbox. Só diagnóstico, não corrige."""
    testes = [
        ("sinal_latitude_trocado_provavel", -lat, lon),
        ("sinal_longitude_trocado_provavel", lat, -lon),
        ("coordenadas_divididas_por_100_provavel", lat * 100, lon * 100),
        ("latitude_longitude_trocadas_provavel", lon, lat),
        ("latitude_multiplicada_por_10_provavel", lat / 10, lon),
    ]
    return ";".join(nome for nome, la, lo in testes if dentro_bbox(la, lo, b))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--bbox", required=True)
    ap.add_argument("--faixas", required=True)
    ap.add_argument("--saida-dir", default=".")
    ap.add_argument("--data-geracao", required=True)
    args = ap.parse_args()

    bbox = carregar_bbox(Path(args.bbox))
    inicios, faixas = carregar_faixas(Path(args.faixas))
    saida = Path(args.saida_dir)
    saida.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.load_workbook(args.xlsx, read_only=True, data_only=True)
    ws = wb.active
    # Cabeçalho na linha 4; dados a partir da linha 5 (ver nota v2).
    linhas = list(ws.iter_rows(min_row=5, values_only=True))
    wb.close()

    contagem: Counter[str] = Counter()
    sinalizados: list[dict] = []
    validos_por_cep: dict[str, list[dict]] = defaultdict(list)
    total_por_cep: Counter[str] = Counter()
    declarados_por_cep: dict[str, set[tuple[str, str, int]]] = defaultdict(set)

    for r in linhas:
        apf, uf, municipio, cod = r[2], r[3], r[4], r[5]
        cep_bruto, lat_bruta, lon_bruta = r[21], r[22], r[23]
        cod_int = int(cod) if isinstance(cod, (int, float)) else None
        cep = normalizar_cep(cep_bruto)
        lat, lon = numero(lat_bruta), numero(lon_bruta)
        motivos: list[str] = []
        diagnostico = ""
        dist_fora = ""
        dono = None

        if cep is None:
            motivos.append("sem_cep_valido")
        else:
            total_por_cep[cep] += 1
            if cod_int is not None:
                declarados_por_cep[cep].add((str(uf), str(municipio), cod_int))
            dono = dono_da_faixa(cep, inicios, faixas)
            if dono is None:
                motivos.append("cep_sem_faixa_municipal")
            elif cod_int is not None and dono != cod_int:
                motivos.append("cep_faixa_de_outro_municipio")

        if lat is None or lon is None:
            motivos.append("sem_coordenada")
        elif lat == 0 and lon == 0:
            motivos.append("coordenada_zero_placeholder")
        else:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                motivos.append("coordenada_fora_intervalo_global")
            if not (-33.75 <= lat <= 5.27 and -73.99 <= lon <= -28.5):
                motivos.append("coordenada_fora_retangulo_brasil")
            b = bbox.get(cod_int) if cod_int is not None else None
            if b is None:
                motivos.append("municipio_sem_bbox")
            elif not dentro_bbox(lat, lon, b):
                motivos.append("coordenada_fora_bbox_municipio_declarado")
                dist_fora = round(distancia_fora_bbox_km(lat, lon, b), 2)
                diagnostico = diagnostico_provavel(lat, lon, b)

        if motivos:
            contagem["registros_sinalizados"] += 1
            for m in motivos:
                contagem[f"motivo:{m}"] += 1
            for d in diagnostico.split(";"):
                if d:
                    contagem[f"diagnostico:{d}"] += 1
            dono_info = bbox.get(dono) if dono is not None else None
            sinalizados.append(
                {
                    "apf": apf,
                    "uf_declarada": uf,
                    "municipio_declarado": municipio,
                    "cod_ibge_declarado": cod_int or "",
                    "cep_original": cep_bruto if cep_bruto is not None else "",
                    "cep_normalizado": cep or "",
                    "latitude_original": lat_bruta if lat_bruta is not None else "",
                    "longitude_original": lon_bruta if lon_bruta is not None else "",
                    "motivos": ";".join(motivos),
                    "diagnostico_provavel_sem_correcao": diagnostico,
                    "distancia_fora_bbox_km": dist_fora,
                    "cod_ibge_dono_faixa_cep": dono or "",
                    "uf_dono_faixa_cep": dono_info["uf"] if dono_info else "",
                    "municipio_dono_faixa_cep": (
                        dono_info["municipio"] if dono_info else ""
                    ),
                    "fonte": FONTE,
                    "data_referencia_fonte": DATA_REFERENCIA_FONTE,
                    "data_geracao": args.data_geracao,
                }
            )
        else:
            contagem["registros_validos"] += 1
            validos_por_cep[cep].append(  # type: ignore[index]
                {"lat": lat, "lon": lon, "uf": uf, "municipio": municipio, "cod": cod_int}
            )

    # Agregação por CEP.
    semente: list[dict] = []
    ceps_sinalizados: list[dict] = []
    for cep in sorted(total_por_cep):
        pts = validos_por_cep.get(cep, [])
        declarados = sorted(declarados_por_cep.get(cep, set()))
        base = {
            "cep": cep,
            "n_registros_total_cep": total_por_cep[cep],
            "n_registros_validos": len(pts),
            "uf_municipio_declarados": "; ".join(
                f"{u}/{m} ({c})" for u, m, c in declarados
            ),
            "fonte": FONTE,
            "data_referencia_fonte": DATA_REFERENCIA_FONTE,
            "data_geracao": args.data_geracao,
        }
        if not pts:
            ceps_sinalizados.append(
                {**base, "status": "sem_registro_valido", "dispersao_max_km": "",
                 "lat_mediana": "", "lon_mediana": ""}
            )
            continue
        lats = [p["lat"] for p in pts]
        lons = [p["lon"] for p in pts]
        lat_med, lon_med = statistics.median(lats), statistics.median(lons)
        dispersao = max(haversine_km(lat_med, lon_med, p["lat"], p["lon"]) for p in pts)
        if dispersao > LIMIAR_DISPERSAO_KM:
            ceps_sinalizados.append(
                {**base, "status": "disperso_acima_30km",
                 "dispersao_max_km": round(dispersao, 2),
                 "lat_mediana": round(lat_med, 6), "lon_mediana": round(lon_med, 6)}
            )
            continue
        generico = cep.endswith("000")
        semente.append(
            {
                "cep": cep,
                "lat_mediana": round(lat_med, 6),
                "lon_mediana": round(lon_med, 6),
                "lat_media": round(statistics.fmean(lats), 6),
                "lon_media": round(statistics.fmean(lons), 6),
                "n_registros_validos": len(pts),
                "n_registros_total_cep": total_por_cep[cep],
                "dispersao_max_km": round(dispersao, 2),
                "amplitude_lat_km": round((max(lats) - min(lats)) * 111, 2),
                "amplitude_lon_km": round(
                    (max(lons) - min(lons)) * 111 * math.cos(math.radians(lat_med)), 2
                ),
                "uf": pts[0]["uf"],
                "municipio": pts[0]["municipio"],
                "cod_ibge": pts[0]["cod"],
                "tipo_cep": "generico_localidade" if generico else "especifico",
                "uso_recomendado": (
                    "validacao_grosseira" if generico else "validacao_fina"
                ),
                "fonte_unica": "sim" if len(pts) == 1 else "nao",
                "alerta_dispersao_acima_10km": (
                    "sim" if dispersao > ALERTA_DISPERSAO_KM else "nao"
                ),
                "fonte": FONTE,
                "data_referencia_fonte": DATA_REFERENCIA_FONTE,
                "data_geracao": args.data_geracao,
            }
        )

    def gravar(nome: str, registros: list[dict]) -> None:
        if not registros:
            raise SystemExit(f"nenhum registro para {nome}")
        with open(saida / nome, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(registros[0]))
            w.writeheader()
            w.writerows(registros)

    gravar("semente_coordenadas_por_cep_far_202510.csv", semente)
    gravar("registros_sinalizados_far_202510.csv", sinalizados)
    gravar("ceps_sinalizados_far_202510.csv", ceps_sinalizados)

    # Potencial de recuperação se uma regra de correção for aprovada:
    # registros sinalizados só por coordenada, com diagnóstico e CEP íntegro.
    ceps_semente = {r["cep"] for r in semente}
    recuperaveis = [
        r for r in sinalizados
        if r["diagnostico_provavel_sem_correcao"]
        and r["cep_normalizado"]
        and "cep_" not in r["motivos"]
        and "sem_cep" not in r["motivos"]
    ]
    ceps_recuperaveis = {r["cep_normalizado"] for r in recuperaveis}
    novos = ceps_recuperaveis - ceps_semente

    finos = [r for r in semente if r["tipo_cep"] == "especifico"]
    genericos = [r for r in semente if r["tipo_cep"] != "especifico"]
    dispersos = [r for r in ceps_sinalizados if r["status"] == "disperso_acima_30km"]
    sem_validos = [r for r in ceps_sinalizados if r["status"] == "sem_registro_valido"]
    motivos = sorted(
        ((k[7:], v) for k, v in contagem.items() if k.startswith("motivo:")),
        key=lambda kv: -kv[1],
    )
    diagnosticos = sorted(
        ((k[12:], v) for k, v in contagem.items() if k.startswith("diagnostico:")),
        key=lambda kv: -kv[1],
    )

    resumo = f"""# Semente de coordenadas por CEP — base detalhada FAR (out/2025)

Gerada em {args.data_geracao}, a pedido , da base
`dados_abertos_ogu_202510.xlsx` (FAR, Data de Movimento 31/10/2025),
como fonte dos CEPs. Material local, não publicado. Script:
`gerar_semente_coordenadas_far.py`, com método e limiares documentados.

## Resultado

- Registros na base: {len(linhas)}.
- Registros válidos (CEP íntegro, coordenada dentro do bbox do
  município declarado e CEP na faixa desse município):
  {contagem['registros_validos']}.
- Registros sinalizados e excluídos da semente:
  {contagem['registros_sinalizados']} (um registro pode ter vários
  motivos; ver `registros_sinalizados_far_202510.csv`).
- **CEPs aproveitáveis na semente: {len(semente)}**
  ({len(finos)} específicos, uso em validação fina;
  {len(genericos)} genéricos de localidade, terminados em 000, uso só
  em validação grosseira; {sum(1 for r in semente if r['fonte_unica'] == 'sim')}
  com um único empreendimento válido, sem corroboração;
  {sum(1 for r in semente if r['alerta_dispersao_acima_10km'] == 'sim')}
  com dispersão acima de 10 km, sinalizados na própria linha).
- CEPs sinalizados fora da semente: {len(ceps_sinalizados)}
  ({len(dispersos)} dispersos acima de 30 km, com mediana registrada
  no arquivo para revisão; {len(sem_validos)} presentes na base sem
  nenhum registro válido, fila natural da rotina lenta externa).

Referência por CEP: mediana de latitude/longitude dos empreendimentos
válidos (média também gravada), com contagens, dispersão máxima em km
a partir do ponto mediano, fonte e datas em cada linha.

## Motivos de sinalização (registros; motivos se acumulam)

""" + "\n".join(f"- `{m}`: {v}" for m, v in motivos) + """

## Diagnósticos prováveis (registrados, nenhuma correção aplicada)

""" + (
        "\n".join(f"- `{d}`: {v}" for d, v in diagnosticos)
        or "- nenhum"
    ) + f"""

Se uma regra de correção for aprovada depois, os registros com
diagnóstico e CEP íntegro são {len(recuperaveis)}, cobrindo
{len(ceps_recuperaveis)} CEPs, dos quais {len(novos)} ainda não estão
na semente. Sem aprovação, eles continuam fora: sinalizar não é
corrigir no escuro.

## Ressalvas

- Bbox é retângulo: ponto dentro dele pode estar em município vizinho;
  ponto fora dele, não está no município declarado. A validação pega
  erro grosseiro, sinal trocado e escala errada, não substitui
  ponto-no-polígono.
- A coordenada é do empreendimento, não do CEP: a mediana por CEP é
  referência de validação, com a dispersão declarada ao lado.
- CEP genérico de localidade cobre o município inteiro; a mediana dos
  empreendimentos FAR não é centroide oficial.
- A base é só FAR e de out/2025: CEP sem empreendimento FAR não entra,
  e empreendimento novo ou distratado depois da referência não aparece.
"""
    (saida / "resumo_semente_far_2026-12-25.md").write_text(resumo, encoding="utf-8")
    print(resumo)


if __name__ == "__main__":
    main()
