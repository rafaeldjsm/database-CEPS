"""Determina a coordenada de cada CEP e compara com a primeira correção.

Pedido  (25/12/2026): "um script que determine as coordenadas
destes CEPs, inclusive dos CEPs medianos usados na primeira correção
para uma comparação adequada".

Contexto: na base detalhada FAR (``dados_abertos_ogu_202510.xlsx``,
referência 31/10/2025)classificaram-se os registros
(``situacao_geo`` na base geocorrigida dele), descreveu o fluxo de
correção como mediana de coordenada por CEP calculada dos registros
``ok`` e centroide do município para os que sobram, e pediu a fase
intermediária de coordenada esperada por CEP. A rodada anterior
(``verificar_fluxo_e_coordenada_esperada_cep.py``) mostrou que o ponto
corrigido raramente é exatamente a mediana/centroide desta base. Este
script fecha o desenho em duas entregas:

1. **Coordenada determinada de cada CEP** (tabela por CEP), cobrindo a
   união de três universos, para nenhum CEP relevante ficar fora:
   (a) CEP ok — formato de 8 dígitos e dentro da faixa "Total do
       município" do município declarado;
   (b) CEP de registro cuja coordenada foi alterada na primeira
       correção (destinatário), mesmo se o CEP não é ok;
   (c) CEP com doador ``ok`` na base original — os "CEPs medianos"
       cuja mediana, pelo fluxo descrito, teria corrigido os demais.
   A coordenada escolhida segue camadas declaradas, sem misturar
   fontes em silêncio:
   - camada 1: mediana das referências originais do CEP (CEP ok +
     coordenada dentro do bbox do município declarado);
   - camada 2: mediana dos doadores ``ok`` originais do CEP (quando
     não há referência da camada 1; o doador ok pode ter CEP fora da
     faixa pela tabela atual — a linha sinaliza);
   - camada 3: mediana dos pontos **já corrigidos** do CEP que caem
     no bbox do município declarado. Serve para determinar a
     coordenada onde a base original não tinha doador, mas é
     circular para validar a correção: nunca entra na comparação
     da entrega 2;
   - camada 4: ponto de referência do município (tabela de faixas),
     só quando o CEP aparece num único município declarado;
   - sem camada aplicável: linha sem coordenada, sinalizada.
   Cada linha traz também as coordenadas candidatas de cada camada,
   contagens de doadores/referências, dispersão máxima dos doadores
   em torno da mediana, se o CEP foi doador na primeira correção e
   quantos registros alterados ele teria atendido.

2. **Comparação adequada, registro a registro**, entre o ponto
   corrigido e o candidato que o fluxo descrito produziria:
   - mediana dos doadores ``ok`` do mesmo CEP **leave-one-out** (sem o
     próprio registro no conjunto de doadores — a rodada anterior
     incluía o alvo quando ele mesmo era ok, o que encurta a
     distância artificialmente);
   - mediana das referências (faixa + bbox) do mesmo CEP, também
     leave-one-out;
   - centroide de reserva: ponto de referência do município e centro
     do bbox municipal;
   - candidato do fluxo: mediana ok leave-one-out quando há doador,
     centroide de reserva quando não há — é contra ele que o ponto
     corrigido é julgado;
   - estratificação por ``situacao_geo``, tipo de CEP (específico x
     genérico terminado em 000) e número de doadores (1 x 2+), porque
     mediana de doador único e CEP genérico não sustentam a mesma
     leitura que mediana corroborada de CEP específico.
   Distâncias por haversine; casamento exato é distância < 1 m.

Material local, não publicado. Nenhuma coordenada da base é alterada:
as saídas são tabelas de determinação e de comparação, com método,
fonte e datas em cada linha.

Ressalvas que valem para as duas entregas:
  - "dentro do município" aqui é bbox (retângulo da malha IBGE), não
    ``within`` no polígono: ponto dentro do bbox pode ser do vizinho;
    fora do bbox, certamente não é do município declarado.
  - Mediana por CEP é mediana dos empreendimentos doadores, não
    coordenada oficial do CEP; CEP genérico cobre o município e a
    coordenada dele é só validação grosseira.
  - A camada 3 usa o resultado da correção para determinar CEP sem
    doador original; ela descreve onde os pontos corrigidos caíram,
    não prova que caíram no lugar certo.

Uso:
  python determinar_coordenadas_ceps.py \
      --original dados_abertos_ogu_202510.xlsx \
      --geocorrigido "dados_abertos_ogu_202510_geocorrigido 2.xlsx" \
      --bbox ../bbox_municipios.csv --faixas ../faixas_cep_municipios.csv \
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
    "dados_abertos_ogu_202510.xlsx (FAR detalhado, ref. 2025-10-31) e "
    "geocorrigido ; bbox/faixas municipais gerados em "
    "2026-12-25 (malha IBGE e ceps.xlsx)"
)
DATA_REFERENCIA_FONTE = "2025-10-31"
RETANGULO_BRASIL = (-33.75, 5.27, -73.99, -28.5)  # lat_min, lat_max, lon_min, lon_max
JANELAS_KM = (0.001, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0)


# ----------------------------------------------------------------------
# Leitura e utilidades
# ----------------------------------------------------------------------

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
    """Converte célula numérica/texto com vírgula decimal em float ou None."""
    if valor is None:
        return None
    try:
        return float(str(valor).replace(",", "."))
    except ValueError:
        return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância em km entre dois pontos (esfera de raio 6.371 km)."""
    p = math.pi / 180
    h = (
        math.sin((lat2 - lat1) * p / 2) ** 2
        + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def mediana_ponto(pontos: list[tuple[float, float]]) -> tuple[float, float]:
    """Mediana componente a componente (latitude e longitude separadas)."""
    return (
        statistics.median(p[0] for p in pontos),
        statistics.median(p[1] for p in pontos),
    )


def dispersao_max_km(pontos: list[tuple[float, float]], centro: tuple[float, float]) -> float:
    """Maior distância de um doador à mediana: mede o quanto ela resume."""
    return max(haversine_km(lat, lon, centro[0], centro[1]) for lat, lon in pontos)


def ler_base(caminho: Path, linha_cabecalho: int) -> list[dict]:
    """Lê a planilha FAR detalhada (colunas fixas conhecidas) em dicts.

    Colunas usadas (índice zero): 2 APF, 3 UF, 4 município, 5 código
    IBGE, 21 CEP, 22 latitude, 23 longitude, 24 ``situacao_geo``
    (só existe na geocorrigida, cujo cabeçalho está na linha 1; na
    original o cabeçalho está na linha 4).
    """
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    ws = wb.active
    registros = []
    for r in ws.iter_rows(min_row=linha_cabecalho + 1, values_only=True):
        if r[2] is None:
            continue
        cod = r[5]
        registros.append(
            {
                "apf": int(r[2]),
                "uf": str(r[3]),
                "municipio": str(r[4]),
                "cod_ibge": int(cod) if isinstance(cod, (int, float)) else None,
                "cep": normalizar_cep(r[21]),
                "lat": numero(r[22]),
                "lon": numero(r[23]),
                "situacao_geo": str(r[24]) if len(r) > 24 and r[24] else "",
            }
        )
    wb.close()
    return registros


def carregar_bbox(caminho: Path) -> dict[int, dict]:
    """Bbox municipal por código IBGE, com o centro do retângulo."""
    bbox = {}
    with open(caminho, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            bbox[int(r["cod_ibge"])] = {
                "lat_min": float(r["lat_min"]),
                "lat_max": float(r["lat_max"]),
                "lon_min": float(r["lon_min"]),
                "lon_max": float(r["lon_max"]),
                "lat_centro": float(r["lat_centro"]),
                "lon_centro": float(r["lon_centro"]),
            }
    return bbox


def carregar_faixas(caminho: Path):
    """Faixas totais ordenadas + ponto de referência municipal da tabela."""
    faixas, referencia = [], {}
    with open(caminho, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["tipo_faixa"] == "Total do município" and r["cod_ibge"]:
                cod = int(r["cod_ibge"])
                faixas.append((int(r["cep_inicial"]), int(r["cep_final"]), cod))
                if r["latitude"] and r["longitude"]:
                    referencia[cod] = (float(r["latitude"]), float(r["longitude"]))
    faixas.sort()
    return [f[0] for f in faixas], faixas, referencia


def dono_da_faixa(cep: str, inicios: list[int], faixas: list[tuple]) -> int | None:
    """Código IBGE do município cuja faixa total contém o CEP, ou None."""
    alvo = int(cep)
    i = bisect.bisect_right(inicios, alvo) - 1
    if i >= 0 and faixas[i][0] <= alvo <= faixas[i][1]:
        return faixas[i][2]
    return None


def dentro_bbox(lat: float, lon: float, b: dict) -> bool:
    return b["lat_min"] <= lat <= b["lat_max"] and b["lon_min"] <= lon <= b["lon_max"]


def escrever_csv(caminho: Path, linhas: list[dict]) -> None:
    if not linhas:
        caminho.write_text("", encoding="utf-8")
        return
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        w.writeheader()
        w.writerows(linhas)


def fmt(valor: float | None, casas: int = 4):
    """Arredonda para gravar; None vira célula vazia (nunca zero falso)."""
    return "" if valor is None else round(valor, casas)


def percentil(valores: list[float], q: float) -> float | None:
    """Percentil por interpolação linear simples (q entre 0 e 1)."""
    if not valores:
        return None
    ordenados = sorted(valores)
    pos = q * (len(ordenados) - 1)
    base = math.floor(pos)
    if base + 1 >= len(ordenados):
        return ordenados[-1]
    return ordenados[base] + (pos - base) * (ordenados[base + 1] - ordenados[base])


# ----------------------------------------------------------------------
# Programa principal
# ----------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--original", required=True, help="xlsx detalhado FAR original")
    ap.add_argument("--geocorrigido", required=True, help="xlsx geocorrigido ")
    ap.add_argument("--bbox", required=True, help="bbox_municipios.csv")
    ap.add_argument("--faixas", required=True, help="faixas_cep_municipios.csv")
    ap.add_argument("--saida-dir", default=".")
    ap.add_argument("--data-geracao", required=True)
    args = ap.parse_args()

    bbox = carregar_bbox(Path(args.bbox))
    inicios, faixas, ref_municipio = carregar_faixas(Path(args.faixas))
    original = ler_base(Path(args.original), linha_cabecalho=4)
    corrigido = {r["apf"]: r for r in ler_base(Path(args.geocorrigido), linha_cabecalho=1)}
    saida = Path(args.saida_dir)
    saida.mkdir(parents=True, exist_ok=True)
    comum = {
        "fonte": FONTE,
        "data_referencia_fonte": DATA_REFERENCIA_FONTE,
        "data_geracao": args.data_geracao,
    }

    # Classificação de cada registro original (camadas do fluxo).
    for r in original:
        dono = dono_da_faixa(r["cep"], inicios, faixas) if r["cep"] else None
        r["dono_faixa"] = dono
        r["cep_ok"] = bool(r["cep"] and dono is not None and dono == r["cod_ibge"])
        lat, lon, b = r["lat"], r["lon"], bbox.get(r["cod_ibge"] or -1)
        r["coord_presente"] = lat is not None and lon is not None and (lat, lon) != (0.0, 0.0)
        la0, la1, lo0, lo1 = RETANGULO_BRASIL
        r["coord_no_brasil"] = bool(
            r["coord_presente"] and la0 <= lat <= la1 and lo0 <= lon <= lo1
        )
        r["coord_no_bbox"] = bool(r["coord_presente"] and b and dentro_bbox(lat, lon, b))
        # Referência: doador da camada 1 (CEP ok + coordenada no bbox).
        r["referencia"] = bool(r["cep_ok"] and r["coord_no_bbox"])
        # Doador ok: conjunto da primeira correção descrita.
        r["situacao_geo"] = corrigido.get(r["apf"], {}).get("situacao_geo", "")
        r["doador_ok"] = bool(
            r["cep"] and r["coord_presente"] and r["situacao_geo"] == "ok"
        )
        c = corrigido.get(r["apf"])
        r["alterado"] = bool(c and (r["lat"], r["lon"]) != (c["lat"], c["lon"]))
        r["lat_corrigida"] = c["lat"] if c else None
        r["lon_corrigida"] = c["lon"] if c else None
        # Ponto corrigido dentro do bbox: doador da camada 3 (circular).
        r["corrigido_no_bbox"] = bool(
            r["cep"]
            and c
            and c["lat"] is not None
            and c["lon"] is not None
            and (c["lat"], c["lon"]) != (0.0, 0.0)
            and b
            and dentro_bbox(c["lat"], c["lon"], b)
        )

    # Conjuntos de doadores por CEP, guardando o APF para o leave-one-out.
    doadores: dict[str, dict[str, list[tuple[int, float, float]]]] = defaultdict(
        lambda: {"referencia": [], "ok": [], "corrigido": []}
    )
    registros_por_cep: dict[str, list[dict]] = defaultdict(list)
    for r in original:
        if not r["cep"]:
            continue
        registros_por_cep[r["cep"]].append(r)
        if r["referencia"]:
            doadores[r["cep"]]["referencia"].append((r["apf"], r["lat"], r["lon"]))
        if r["doador_ok"]:
            doadores[r["cep"]]["ok"].append((r["apf"], r["lat"], r["lon"]))
        if r["corrigido_no_bbox"]:
            doadores[r["cep"]]["corrigido"].append(
                (r["apf"], r["lat_corrigida"], r["lon_corrigida"])
            )

    def mediana_loo(
        conjunto: list[tuple[int, float, float]], apf_excluir: int | None
    ) -> tuple[tuple[float, float], int, float] | None:
        """Mediana sem o registro alvo; devolve (ponto, n_doadores, dispersão)."""
        pontos = [(lat, lon) for apf, lat, lon in conjunto if apf != apf_excluir]
        if not pontos:
            return None
        m = mediana_ponto(pontos)
        return m, len(pontos), dispersao_max_km(pontos, m)

    # ------------------------------------------------------------------
    # Entrega 1: coordenada determinada de cada CEP (união dos universos)
    # ------------------------------------------------------------------
    ceps_universo = {
        r["cep"]
        for r in original
        if r["cep"] and (r["cep_ok"] or r["alterado"] or r["doador_ok"])
    }
    # Destinatários alterados por CEP: quantos a mediana daquele CEP
    # teria atendido na primeira correção.
    destinatarios_por_cep = Counter(
        r["cep"] for r in original if r["cep"] and r["alterado"]
    )

    linhas_cep = []
    for cep in sorted(ceps_universo):
        regs = registros_por_cep[cep]
        conjuntos = doadores[cep]
        generico = cep.endswith("000")
        municipios = sorted({(r["cod_ibge"], r["uf"], r["municipio"]) for r in regs})
        # Candidata de cada camada (mediana completa, sem leave-one-out:
        # aqui o objeto é o CEP, não um registro alvo).
        candidatas: dict[str, tuple[tuple[float, float], int, float] | None] = {
            nome: mediana_loo(conjuntos[nome], apf_excluir=None)
            for nome in ("referencia", "ok", "corrigido")
        }
        # Camada 4: referência do município, só com município único.
        ref_mun = None
        if len(municipios) == 1 and municipios[0][0] in ref_municipio:
            ref_mun = ref_municipio[municipios[0][0]]

        if candidatas["referencia"]:
            camada, escolhida = "1_mediana_referencias_originais", candidatas["referencia"]
        elif candidatas["ok"]:
            camada, escolhida = "2_mediana_doadores_ok_originais", candidatas["ok"]
        elif candidatas["corrigido"]:
            camada = "3_mediana_pontos_corrigidos_circular"
            escolhida = candidatas["corrigido"]
        elif ref_mun:
            camada, escolhida = "4_referencia_municipio", (ref_mun, 0, None)
        else:
            camada, escolhida = "sem_coordenada_determinada", None

        def latlon(cand):
            return (fmt(cand[0][0], 8), fmt(cand[0][1], 8)) if cand else ("", "")

        lat_ref, lon_ref = latlon(candidatas["referencia"])
        lat_ok, lon_ok = latlon(candidatas["ok"])
        lat_cor, lon_cor = latlon(candidatas["corrigido"])
        linhas_cep.append(
            {
                "cep": cep,
                "tipo_cep": "generico_localidade" if generico else "especifico",
                "cep_ok_em_algum_registro": any(r["cep_ok"] for r in regs),
                "municipios_declarados": "; ".join(
                    f"{nome}/{uf} ({cod})" for cod, uf, nome in municipios
                ),
                "n_municipios_declarados": len(municipios),
                "n_registros": len(regs),
                "n_destinatarios_alterados": destinatarios_por_cep.get(cep, 0),
                "foi_doador_mediano_primeira_correcao": bool(conjuntos["ok"]),
                "n_doadores_ok": len(conjuntos["ok"]),
                "n_referencias": len(conjuntos["referencia"]),
                "n_pontos_corrigidos_no_bbox": len(conjuntos["corrigido"]),
                "lat_camada1_mediana_referencias": lat_ref,
                "lon_camada1_mediana_referencias": lon_ref,
                "dispersao_camada1_km": fmt(
                    candidatas["referencia"][2] if candidatas["referencia"] else None
                ),
                "lat_camada2_mediana_ok": lat_ok,
                "lon_camada2_mediana_ok": lon_ok,
                "dispersao_camada2_km": fmt(
                    candidatas["ok"][2] if candidatas["ok"] else None
                ),
                "lat_camada3_mediana_corrigidos": lat_cor,
                "lon_camada3_mediana_corrigidos": lon_cor,
                "dispersao_camada3_km": fmt(
                    candidatas["corrigido"][2] if candidatas["corrigido"] else None
                ),
                "lat_camada4_referencia_municipio": fmt(ref_mun[0], 8) if ref_mun else "",
                "lon_camada4_referencia_municipio": fmt(ref_mun[1], 8) if ref_mun else "",
                "lat_determinada": fmt(escolhida[0][0], 8) if escolhida else "",
                "lon_determinada": fmt(escolhida[0][1], 8) if escolhida else "",
                "camada_escolhida": camada,
                "n_doadores_camada_escolhida": escolhida[1] if escolhida else 0,
                "corroboracao": (
                    "sem_coordenada"
                    if not escolhida
                    else "referencia_municipio"
                    if camada.startswith("4")
                    else "unico_doador_sem_corroboracao"
                    if escolhida[1] == 1
                    else "2_ou_mais_doadores"
                ),
                **comum,
            }
        )

    # ------------------------------------------------------------------
    # Entrega 2: comparação adequada por registro alterado
    # ------------------------------------------------------------------
    pontos_corrigidos = Counter(
        (r["lat_corrigida"], r["lon_corrigida"])
        for r in original
        if r["lat_corrigida"] is not None and r["lon_corrigida"] is not None
    )
    linhas_comparacao = []
    for r in original:
        if not r["alterado"] or r["lat_corrigida"] is None or r["lon_corrigida"] is None:
            continue
        cep = r["cep"] or ""
        conjuntos = doadores.get(cep, {"referencia": [], "ok": [], "corrigido": []})
        med_ok = mediana_loo(conjuntos["ok"], apf_excluir=r["apf"])
        med_ref = mediana_loo(conjuntos["referencia"], apf_excluir=r["apf"])
        b = bbox.get(r["cod_ibge"] or -1)
        centro_bbox = (b["lat_centro"], b["lon_centro"]) if b else None
        ref_mun = ref_municipio.get(r["cod_ibge"] or -1)
        # Candidato do fluxo descrito: mediana ok; sem doador, centroide.
        if med_ok:
            candidato_fluxo, origem_fluxo = med_ok[0], "mediana_ok_loo"
        elif ref_mun:
            candidato_fluxo, origem_fluxo = ref_mun, "referencia_municipio"
        elif centro_bbox:
            candidato_fluxo, origem_fluxo = centro_bbox, "centro_bbox"
        else:
            candidato_fluxo, origem_fluxo = None, "sem_candidato"

        def dist(ponto):
            if ponto is None:
                return ""
            return fmt(
                haversine_km(r["lat_corrigida"], r["lon_corrigida"], ponto[0], ponto[1])
            )

        linhas_comparacao.append(
            {
                "apf": r["apf"],
                "uf": r["uf"],
                "municipio": r["municipio"],
                "cod_ibge": r["cod_ibge"],
                "cep": cep,
                "tipo_cep": (
                    "generico_localidade" if cep.endswith("000") else "especifico"
                )
                if cep
                else "sem_cep_valido",
                "cep_ok": r["cep_ok"],
                "situacao_geo": r["situacao_geo"],
                "lat_original": fmt(r["lat"], 8),
                "lon_original": fmt(r["lon"], 8),
                "lat_corrigida": fmt(r["lat_corrigida"], 8),
                "lon_corrigida": fmt(r["lon_corrigida"], 8),
                "n_doadores_ok_loo": med_ok[1] if med_ok else 0,
                "lat_mediana_ok_loo": fmt(med_ok[0][0], 8) if med_ok else "",
                "lon_mediana_ok_loo": fmt(med_ok[0][1], 8) if med_ok else "",
                "dispersao_doadores_ok_km": fmt(med_ok[2]) if med_ok else "",
                "dist_corrigida_mediana_ok_km": dist(med_ok[0] if med_ok else None),
                "n_referencias_loo": med_ref[1] if med_ref else 0,
                "dist_corrigida_mediana_referencias_km": dist(
                    med_ref[0] if med_ref else None
                ),
                "dist_corrigida_referencia_municipio_km": dist(ref_mun),
                "dist_corrigida_centro_bbox_km": dist(centro_bbox),
                "origem_candidato_fluxo": origem_fluxo,
                "dist_corrigida_candidato_fluxo_km": dist(candidato_fluxo),
                "ponto_corrigido_repetido_n": pontos_corrigidos[
                    (r["lat_corrigida"], r["lon_corrigida"])
                ],
                **comum,
            }
        )

    escrever_csv(saida / "coordenadas_determinadas_por_cep.csv", linhas_cep)
    escrever_csv(
        saida / "comparacao_primeira_correcao_por_apf.csv", linhas_comparacao
    )

    # ------------------------------------------------------------------
    # Resumo
    # ------------------------------------------------------------------
    camadas = Counter(l["camada_escolhida"] for l in linhas_cep)
    corroboracao = Counter(l["corroboracao"] for l in linhas_cep)
    doadores_medianos = [l for l in linhas_cep if l["foi_doador_mediano_primeira_correcao"]]
    ceps_ok = [l for l in linhas_cep if l["cep_ok_em_algum_registro"]]

    def distancias(linhas: list[dict], campo: str) -> list[float]:
        return [float(l[campo]) for l in linhas if l[campo] != ""]

    def linha_janelas(rotulo: str, linhas: list[dict], campo: str) -> str:
        ds = distancias(linhas, campo)
        celulas = " | ".join(
            str(sum(1 for d in ds if d <= janela)) for janela in JANELAS_KM
        )
        mediana = percentil(ds, 0.5)
        p90 = percentil(ds, 0.9)
        return (
            f"| {rotulo} | {len(ds)} | {celulas} | "
            f"{fmt(mediana)} | {fmt(p90)} |"
        )

    cabecalho_janelas = " | ".join(
        "exato (<1 m)" if j == 0.001 else f"≤{j:g} km" for j in JANELAS_KM
    )

    def tabela_estrato(titulo: str, chave) -> str:
        grupos: dict[str, list[dict]] = defaultdict(list)
        for l in linhas_comparacao:
            grupos[chave(l)].append(l)
        linhas = [
            linha_janelas(
                nome, grupos[nome], "dist_corrigida_candidato_fluxo_km"
            )
            for nome in sorted(grupos)
        ]
        return (
            f"### {titulo}\n\n"
            f"| Grupo | Com candidato | {cabecalho_janelas} | Mediana (km) | p90 (km) |\n"
            "|---|---:|" + "---:|" * (len(JANELAS_KM) + 2) + "\n"
            + "\n".join(linhas)
            + "\n"
        )

    resumo = f"""# Coordenadas determinadas por CEP + comparação com a primeira correção (25/12/2026)

Pedido : script que determine as coordenadas dos CEPs,
inclusive dos CEPs medianos usados na primeira correção, para uma
comparação adequada. Script: ``determinar_coordenadas_ceps.py``.
Material local, não publicado; nenhuma coordenada da base foi alterada.

## 1. Coordenada determinada de cada CEP

Universo: união de CEP ok (formato + faixa do município declarado),
CEP de registro alterado na primeira correção e CEP com doador ``ok``
(os CEPs medianos). Total: {len(linhas_cep)} CEPs, dos quais
{len(ceps_ok)} têm ao menos um registro com CEP ok e
{len(doadores_medianos)} foram doadores medianos
({sum(l["n_destinatarios_alterados"] for l in doadores_medianos)}
destinatários alterados nesses CEPs).

Camada escolhida (método declarado no cabeçalho do script):

| Camada | CEPs |
|---|---:|
| 1 — mediana das referências originais (CEP ok + bbox) | {camadas.get("1_mediana_referencias_originais", 0)} |
| 2 — mediana dos doadores ok originais | {camadas.get("2_mediana_doadores_ok_originais", 0)} |
| 3 — mediana dos pontos já corrigidos (circular, só determina) | {camadas.get("3_mediana_pontos_corrigidos_circular", 0)} |
| 4 — referência do município | {camadas.get("4_referencia_municipio", 0)} |
| sem coordenada determinada | {camadas.get("sem_coordenada_determinada", 0)} |

Corroboração: 2+ doadores em {corroboracao.get("2_ou_mais_doadores", 0)}
CEPs; doador único, sem corroboração, em
{corroboracao.get("unico_doador_sem_corroboracao", 0)};
referência do município em {corroboracao.get("referencia_municipio", 0)};
sem coordenada em {corroboracao.get("sem_coordenada", 0)}.
A tabela traz as candidatas das quatro camadas lado a lado, para a
escolha poder ser refeita com outro critério sem rodar de novo.

## 2. Comparação adequada com a primeira correção

Registros alterados com ponto corrigido presente:
{len(linhas_comparacao)}. Distância do ponto corrigido a cada
candidato, com mediana **leave-one-out** (o próprio registro fora do
conjunto de doadores):

| Candidato | Com candidato | {cabecalho_janelas} | Mediana (km) | p90 (km) |
|---|---:|{"---:|" * (len(JANELAS_KM) + 2)}
{linha_janelas("Mediana ok do mesmo CEP (loo)", linhas_comparacao, "dist_corrigida_mediana_ok_km")}
{linha_janelas("Mediana das referências do mesmo CEP (loo)", linhas_comparacao, "dist_corrigida_mediana_referencias_km")}
{linha_janelas("Referência do município", linhas_comparacao, "dist_corrigida_referencia_municipio_km")}
{linha_janelas("Centro do bbox municipal", linhas_comparacao, "dist_corrigida_centro_bbox_km")}
{linha_janelas("Candidato do fluxo (mediana ok ou centroide)", linhas_comparacao, "dist_corrigida_candidato_fluxo_km")}

Origem do candidato do fluxo:
{", ".join(f"{k}: {v}" for k, v in sorted(Counter(l["origem_candidato_fluxo"] for l in linhas_comparacao).items()))}.

{tabela_estrato("Candidato do fluxo por situacao_geo", lambda l: l["situacao_geo"] or "(sem situacao)")}
{tabela_estrato("Candidato do fluxo por tipo de CEP", lambda l: l["tipo_cep"])}
{tabela_estrato("Candidato do fluxo por doadores ok (loo)", lambda l: "0 doadores (centroide)" if l["n_doadores_ok_loo"] == 0 else "1 doador" if l["n_doadores_ok_loo"] == 1 else "2+ doadores")}
## Leitura e ressalvas

- A comparação é adequada no sentido de isolar o mecanismo: doador
  só da base original, alvo fora da mediana, candidato do fluxo
  explícito e estratos separados. Casamento exato continua sendo a
  assinatura de aplicação literal da mediana/centroide desta base;
  proximidade sem igualdade indica referência mais fina (geocódigo
  do endereço/CEP ou mediana de base mais ampla).
- A camada 3 determina coordenada para CEP sem doador original a
  partir dos pontos corrigidos; ela não entra na comparação e não
  valida a correção, só registra onde os pontos caíram.
- "Dentro do município" é bbox, não ``within`` no polígono; mediana
  por CEP é mediana dos empreendimentos doadores, não coordenada
  oficial; CEP genérico é validação grosseira.
- Doador único não corrobora: a coordenada determinada dele é o
  próprio empreendimento doador, e a dispersão gravada é zero por
  construção, não por concordância.
"""
    (saida / "resumo_coordenadas_ceps_e_comparacao_2026-12-25.md").write_text(
        resumo, encoding="utf-8"
    )
    print(resumo)


if __name__ == "__main__":
    main()
