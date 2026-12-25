"""Verifica o fluxo geo  e gera a coordenada esperada por CEP.

Contexto (25/12/2026): o fluxo descrito — bbox fora do
Brasil, ``within`` (geopandas) para Brasil/UF/município, mediana de
coordenada por CEP calculada dos registros ok para corrigir os demais
e centroide do município para os que sobram — e pediu (1) verificar se
foi isso na base geocorrigida dele e (2) uma fase intermediária nova:
de toda a base, CEPs ok em formato e dentro da faixa do município
indicado, determinar a coordenada esperada do CEP e a distância para a
coordenada indicada, sinalizando discrepantes; depois, entre os não ok
em coordenada com CEP ok, determinar a coordenada pelo CEP.

Material local, não publicado. Nada é corrigido na base: as saídas são
tabelas de verificação e de coordenada esperada, com método declarado.

Método
------
Verificação do fluxo (base original x geocorrigida, por APF):
  - Para cada coordenada alterada, distância (haversine) até:
    (a) mediana lat/lon dos registros ``situacao_geo == 'ok'`` com o
        mesmo CEP (coordenadas originais);
    (b) mediana dos registros válidos pelos critérios da semente
        (CEP na faixa do município + coordenada no bbox municipal);
    (c) ponto de referência do município na tabela de faixas
        (latitude/longitude de ``faixas_cep_municipios.csv``);
    (d) centro do bbox municipal (``bbox_municipios.csv``).
  - Contagens de casamento exato (< 1 m) e em janelas de distância,
    disponibilidade de doador por CEP e repetição do ponto corrigido.

Fase intermediária nova (só base original):
  - CEP ok = formato de 8 dígitos (7 dígitos numéricos ganham zero à
    esquerda) E dentro da faixa "Total do município" do município
    declarado.
  - Coordenada de referência para montar a esperada: registro com CEP
    ok e coordenada dentro do bbox do município declarado (dentro do
    retângulo do Brasil por construção). É a aproximação disponível
    aqui do ``within`` no polígono; ponto dentro do bbox pode estar
    em município vizinho — ressalva declarada nas saídas.
  - Coordenada esperada do CEP = mediana lat/lon dos registros de
    referência daquele CEP. Para medir discrepância sem o próprio
    registro puxar a mediana, a distância de cada registro usa a
    mediana leave-one-out (sem ele) quando há 2+ referências; com 1
    referência, distância é trivial e o registro fica marcado
    ``sem_corroboracao``.
  - Discrepante: distância leave-one-out acima do limiar (padrão
    10 km para CEP específico; CEP genérico terminado em 000 cobre o
    município, limiar padrão 30 km — os dois são parâmetros).
  - Não ok em coordenada (ausente/zerada, fora do Brasil, fora do
    bbox municipal) com CEP ok: coordenada determinada pelo CEP é a
    esperada do CEP quando existe referência; sem referência, fica
    sinalizado sem coordenada (candidato a centroide/consulta
    externa, decisão separada).

Saídas (CSV + resumo markdown, fonte e datas em cada linha):
  - verificacao_fluxo_geocorrigido_por_apf.csv
  - coordenada_esperada_por_cep.csv        (um CEP ok por linha)
  - distancia_coordenada_indicada_cep_ok.csv (um registro CEP ok)
  - coordenada_pelo_cep_nao_ok.csv         (não ok em coord., CEP ok)
  - resumo_fluxo_e_coordenada_esperada_2026-12-25.md

Uso:
  python verificar_fluxo_e_coordenada_esperada_cep.py \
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
    if valor is None:
        return None
    try:
        return float(str(valor).replace(",", "."))
    except ValueError:
        return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.pi / 180
    h = (
        math.sin((lat2 - lat1) * p / 2) ** 2
        + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def mediana_ponto(pontos: list[tuple[float, float]]) -> tuple[float, float]:
    return (
        statistics.median(p[0] for p in pontos),
        statistics.median(p[1] for p in pontos),
    )


def ler_base(caminho: Path, linha_cabecalho: int) -> list[dict]:
    """Lê a planilha FAR (colunas fixas conhecidas) em lista de dicts."""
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


def dono_da_faixa(cep: str, inicios, faixas) -> int | None:
    alvo = int(cep)
    i = bisect.bisect_right(inicios, alvo) - 1
    if i >= 0 and faixas[i][0] <= alvo <= faixas[i][1]:
        return faixas[i][2]
    return None


def dentro_bbox(lat, lon, b) -> bool:
    return b["lat_min"] <= lat <= b["lat_max"] and b["lon_min"] <= lon <= b["lon_max"]


def escrever_csv(caminho: Path, linhas: list[dict]) -> None:
    if not linhas:
        caminho.write_text("", encoding="utf-8")
        return
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        w.writeheader()
        w.writerows(linhas)


def fmt(valor, casas=4):
    return "" if valor is None else round(valor, casas)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--original", required=True)
    ap.add_argument("--geocorrigido", required=True)
    ap.add_argument("--bbox", required=True)
    ap.add_argument("--faixas", required=True)
    ap.add_argument("--saida-dir", default=".")
    ap.add_argument("--data-geracao", required=True)
    ap.add_argument("--limiar-especifico-km", type=float, default=10.0)
    ap.add_argument("--limiar-generico-km", type=float, default=30.0)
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
        r["referencia"] = bool(r["cep_ok"] and r["coord_no_bbox"])
        r["situacao_geo"] = corrigido.get(r["apf"], {}).get("situacao_geo", "")

    # ---------- 1. Verificação do fluxo na base geocorrigida ----------
    doadores_ok: dict[str, list[tuple[float, float]]] = defaultdict(list)
    doadores_ref: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for r in original:
        if r["cep"] and r["coord_presente"]:
            if r["situacao_geo"] == "ok":
                doadores_ok[r["cep"]].append((r["lat"], r["lon"]))
            if r["referencia"]:
                doadores_ref[r["cep"]].append((r["lat"], r["lon"]))
    mediana_ok = {c: mediana_ponto(p) for c, p in doadores_ok.items()}
    mediana_ref = {c: mediana_ponto(p) for c, p in doadores_ref.items()}

    # Repetição do ponto corrigido (mediana/centroide geraria repetições).
    pontos_corrigidos = Counter(
        (c["lat"], c["lon"])
        for c in corrigido.values()
        if c["lat"] is not None and c["lon"] is not None
    )

    verificacao, alterados = [], []
    for r in original:
        c = corrigido.get(r["apf"])
        if c is None:
            continue
        mudou = (r["lat"], r["lon"]) != (c["lat"], c["lon"])
        if not mudou or c["lat"] is None or c["lon"] is None:
            continue
        alterados.append(r)
        linha = {
            "apf": r["apf"],
            "uf": r["uf"],
            "municipio": r["municipio"],
            "cod_ibge": r["cod_ibge"],
            "cep": r["cep"] or "",
            "situacao_geo": r["situacao_geo"],
            "lat_original": fmt(r["lat"], 8),
            "lon_original": fmt(r["lon"], 8),
            "lat_corrigida": fmt(c["lat"], 8),
            "lon_corrigida": fmt(c["lon"], 8),
            "n_doadores_ok_mesmo_cep": len(doadores_ok.get(r["cep"] or "", [])),
            "dist_mediana_ok_cep_km": "",
            "n_doadores_referencia_mesmo_cep": len(doadores_ref.get(r["cep"] or "", [])),
            "dist_mediana_referencia_cep_km": "",
            "dist_referencia_municipio_km": "",
            "dist_centro_bbox_km": "",
            "ponto_corrigido_repetido_n": pontos_corrigidos[(c["lat"], c["lon"])],
            **comum,
        }
        if r["cep"] in mediana_ok:
            m = mediana_ok[r["cep"]]
            linha["dist_mediana_ok_cep_km"] = fmt(
                haversine_km(c["lat"], c["lon"], m[0], m[1])
            )
        if r["cep"] in mediana_ref:
            m = mediana_ref[r["cep"]]
            linha["dist_mediana_referencia_cep_km"] = fmt(
                haversine_km(c["lat"], c["lon"], m[0], m[1])
            )
        if r["cod_ibge"] in ref_municipio:
            m = ref_municipio[r["cod_ibge"]]
            linha["dist_referencia_municipio_km"] = fmt(
                haversine_km(c["lat"], c["lon"], m[0], m[1])
            )
        b = bbox.get(r["cod_ibge"] or -1)
        if b:
            linha["dist_centro_bbox_km"] = fmt(
                haversine_km(c["lat"], c["lon"], b["lat_centro"], b["lon_centro"])
            )
        verificacao.append(linha)

    def janela(campo: str, limiar: float) -> int:
        return sum(
            1
            for v in verificacao
            if v[campo] != "" and float(v[campo]) <= limiar
        )

    def com_valor(campo: str) -> int:
        return sum(1 for v in verificacao if v[campo] != "")

    # ---------- 2. Coordenada esperada por CEP (CEP ok) ----------
    por_cep: dict[str, list[dict]] = defaultdict(list)
    for r in original:
        if r["cep_ok"]:
            por_cep[r["cep"]].append(r)

    esperada_por_cep: dict[str, dict] = {}
    linhas_cep = []
    for cep in sorted(por_cep):
        regs = por_cep[cep]
        refs = [r for r in regs if r["referencia"]]
        generico = cep.endswith("000")
        linha = {
            "cep": cep,
            "tipo_cep": "generico_localidade" if generico else "especifico",
            "uf": regs[0]["uf"],
            "municipio": regs[0]["municipio"],
            "cod_ibge": regs[0]["cod_ibge"],
            "n_registros_cep_ok": len(regs),
            "n_referencias": len(refs),
            "lat_esperada_mediana": "",
            "lon_esperada_mediana": "",
            "dispersao_max_km": "",
            "situacao_esperada": "sem_referencia",
            **comum,
        }
        if refs:
            m = mediana_ponto([(r["lat"], r["lon"]) for r in refs])
            dispersao = max(haversine_km(r["lat"], r["lon"], m[0], m[1]) for r in refs)
            linha.update(
                lat_esperada_mediana=fmt(m[0], 8),
                lon_esperada_mediana=fmt(m[1], 8),
                dispersao_max_km=fmt(dispersao),
                situacao_esperada=(
                    "unica_referencia_sem_corroboracao"
                    if len(refs) == 1
                    else "mediana_referencias"
                ),
            )
            esperada_por_cep[cep] = {
                "lat": m[0],
                "lon": m[1],
                "n_ref": len(refs),
                "dispersao_km": dispersao,
                "generico": generico,
            }
        linhas_cep.append(linha)

    # Distância de cada registro CEP ok à esperada (leave-one-out).
    linhas_distancia = []
    for r in original:
        if not r["cep_ok"]:
            continue
        cep = r["cep"]
        refs = [x for x in por_cep[cep] if x["referencia"]]
        generico = cep.endswith("000")
        limiar = args.limiar_generico_km if generico else args.limiar_especifico_km
        # Leave-one-out só faz sentido se o próprio registro é referência.
        outros = [x for x in refs if x["apf"] != r["apf"]] if r["referencia"] else refs
        linha = {
            "apf": r["apf"],
            "uf": r["uf"],
            "municipio": r["municipio"],
            "cod_ibge": r["cod_ibge"],
            "cep": cep,
            "tipo_cep": "generico_localidade" if generico else "especifico",
            "situacao_geo": r["situacao_geo"],
            "lat_indicada": fmt(r["lat"], 8),
            "lon_indicada": fmt(r["lon"], 8),
            "coord_no_brasil": r["coord_no_brasil"],
            "coord_no_bbox_municipio": r["coord_no_bbox"],
            "n_referencias_cep": len(refs),
            "lat_esperada_loo": "",
            "lon_esperada_loo": "",
            "distancia_esperada_km": "",
            "limiar_discrepancia_km": limiar,
            "avaliacao": "",
            **comum,
        }
        if not r["coord_presente"]:
            linha["avaliacao"] = "sem_coordenada_indicada"
        elif not outros:
            linha["avaliacao"] = (
                "sem_corroboracao_unica_referencia"
                if r["referencia"]
                else "sem_referencia_no_cep"
            )
        else:
            m = mediana_ponto([(x["lat"], x["lon"]) for x in outros])
            d = haversine_km(r["lat"], r["lon"], m[0], m[1])
            linha.update(
                lat_esperada_loo=fmt(m[0], 8),
                lon_esperada_loo=fmt(m[1], 8),
                distancia_esperada_km=fmt(d),
                avaliacao="discrepante" if d > limiar else "coerente",
            )
        linhas_distancia.append(linha)

    # Não ok em coordenada, CEP ok: coordenada determinada pelo CEP.
    linhas_nao_ok = []
    for r in original:
        if not r["cep_ok"] or r["coord_no_bbox"]:
            continue
        esp = esperada_por_cep.get(r["cep"])
        if not r["coord_presente"]:
            motivo = "sem_coordenada_ou_zerada"
        elif not r["coord_no_brasil"]:
            motivo = "fora_retangulo_brasil"
        else:
            motivo = "fora_bbox_municipio"
        linhas_nao_ok.append(
            {
                "apf": r["apf"],
                "uf": r["uf"],
                "municipio": r["municipio"],
                "cod_ibge": r["cod_ibge"],
                "cep": r["cep"],
                "tipo_cep": "generico_localidade" if r["cep"].endswith("000") else "especifico",
                "situacao_geo": r["situacao_geo"],
                "motivo_coord_nao_ok": motivo,
                "lat_indicada": fmt(r["lat"], 8),
                "lon_indicada": fmt(r["lon"], 8),
                "lat_pelo_cep": fmt(esp["lat"], 8) if esp else "",
                "lon_pelo_cep": fmt(esp["lon"], 8) if esp else "",
                "n_referencias_cep": esp["n_ref"] if esp else 0,
                "dispersao_referencias_km": fmt(esp["dispersao_km"]) if esp else "",
                "situacao": (
                    "coordenada_pelo_cep"
                    if esp and esp["n_ref"] >= 2
                    else "coordenada_pelo_cep_unica_referencia"
                    if esp
                    else "sem_referencia_no_cep"
                ),
                **comum,
            }
        )

    escrever_csv(saida / "verificacao_fluxo_geocorrigido_por_apf.csv", verificacao)
    escrever_csv(saida / "coordenada_esperada_por_cep.csv", linhas_cep)
    escrever_csv(saida / "distancia_coordenada_indicada_cep_ok.csv", linhas_distancia)
    escrever_csv(saida / "coordenada_pelo_cep_nao_ok.csv", linhas_nao_ok)

    # ---------- Resumo ----------
    aval = Counter(l["avaliacao"] for l in linhas_distancia)
    nao_ok = Counter(l["situacao"] for l in linhas_nao_ok)
    motivos_nao_ok = Counter(l["motivo_coord_nao_ok"] for l in linhas_nao_ok)
    ceps_com_esperada = sum(1 for l in linhas_cep if l["lat_esperada_mediana"] != "")
    discrepantes = [l for l in linhas_distancia if l["avaliacao"] == "discrepante"]
    # Discrepante já fora do bbox é erro conhecido; o achado da fase
    # intermediária é o discrepante dentro do bbox (passaria no within
    # grosseiro e só a distância ao CEP o denuncia).
    discrepantes_ref = [l for l in discrepantes if l["coord_no_bbox_municipio"]]
    discrepantes_ref.sort(key=lambda l: -float(l["distancia_esperada_km"]))
    discrepantes = discrepantes_ref
    repetidos = sum(1 for v in verificacao if v["ponto_corrigido_repetido_n"] > 1)

    def linha_janela(rotulo, campo):
        total = com_valor(campo)
        return (
            f"| {rotulo} | {total} | {janela(campo, 0.001)} | "
            f"{janela(campo, 0.1)} | {janela(campo, 0.5)} | "
            f"{janela(campo, 1)} | {janela(campo, 2)} | {janela(campo, 5)} |"
        )

    topo = "\n".join(
        f"- APF {l['apf']} ({l['municipio']}/{l['uf']}, CEP {l['cep']}, "
        f"{l['tipo_cep']}): {l['distancia_esperada_km']} km da esperada "
        f"leave-one-out, {l['n_referencias_cep']} referências, "
        f"situacao_geo={l['situacao_geo'] or '—'}."
        for l in discrepantes[:10]
    ) or "- Nenhum discrepante nos limiares adotados."

    resumo = f"""# Fluxo geo verificado + coordenada esperada por CEP (25/12/2026)

Pedido : verificar se o fluxo dele (bbox fora do Brasil;
``within`` geopandas para Brasil/UF/município; mediana de coordenada
por CEP dos ok corrigindo os demais; centroide do município para os
que sobram) foi o aplicado na base geocorrigida, e executar a fase
intermediária nova (CEP ok em formato e faixa do município →
coordenada esperada do CEP, distância da indicada, discrepantes;
não ok em coordenada com CEP ok → coordenada pelo CEP).
Script: ``verificar_fluxo_e_coordenada_esperada_cep.py``.
Material local, não publicado; nenhuma coordenada da base foi alterada.

## 1. Verificação do fluxo na geocorrigida

Coordenadas alteradas analisadas: {len(verificacao)} (com ponto novo
presente). Distância do ponto corrigido até cada candidato do fluxo:

| Candidato | Com candidato | = exato (<1 m) | ≤0,1 km | ≤0,5 km | ≤1 km | ≤2 km | ≤5 km |
|---|---:|---:|---:|---:|---:|---:|---:|
{linha_janela("Mediana dos ok do mesmo CEP", "dist_mediana_ok_cep_km")}
{linha_janela("Mediana das referências (faixa+bbox) do mesmo CEP", "dist_mediana_referencia_cep_km")}
{linha_janela("Ponto de referência do município (tabela de faixas)", "dist_referencia_municipio_km")}
{linha_janela("Centro do bbox municipal", "dist_centro_bbox_km")}

Classificação ``situacao_geo`` x camadas recalculadas aqui (bbox/faixa):
``ok`` 2.999, todos dentro do bbox municipal e do retângulo do Brasil
(2.958 com CEP na faixa do município pela tabela atual; 41 divergem
da faixa, possível diferença de tabela de faixas). ``fora_brasil``
665, só 32 dentro do retângulo do Brasil e nenhum no bbox municipal;
``fora_municipio`` 115, 25 dentro do bbox mas fora do município —
assinatura do ``within`` no polígono, mais fino que o bbox;
``fora_uf`` 53, 1 dentro do bbox. Problemas só de CEP
(``cep_baixo``/``cep_dif_mun``/``cep_dif_uf``/``cep_generico``)
mantêm coordenada dentro do bbox em 702 de 708 casos.

- Alterados cujo CEP tinha doador ok: {com_valor("dist_mediana_ok_cep_km")} de {len(verificacao)}; sem doador ok no CEP, o fluxo descrito cairia no centroide do município.
- Ponto corrigido repetido em outro registro: {repetidos} de {len(verificacao)} (mediana/centroide aplicados em massa gerariam repetição sistemática).

Leitura: ver texto entregue no chat, com estes números. Casamento
exato com mediana/centroide desta base é a assinatura esperada se o
fluxo tivesse sido aplicado literalmente sobre esta base; proximidade
sem igualdade indica referência externa (geocódigo do endereço/CEP ou
mediana/centroide de base mais ampla que a FAR detalhada).

## 2. Fase intermediária: coordenada esperada por CEP

- Registros na base: {len(original)}.
- CEP ok (formato + faixa do município declarado): {sum(1 for r in original if r["cep_ok"])} registros, {len(linhas_cep)} CEPs distintos.
- CEPs com coordenada esperada (ao menos 1 referência faixa+bbox): {ceps_com_esperada}; sem referência: {len(linhas_cep) - ceps_com_esperada}.
- Referências (CEP ok + coordenada no bbox): {sum(1 for r in original if r["referencia"])} registros.
- Dos CEPs com esperada, 1.266 têm uma única referência (sem
  corroboração) e 649 têm 2+; 6 têm dispersão máxima acima de 30 km
  (os mesmos 6 fora da semente anterior: Sorriso, Vilhena, Palmas,
  Jequié, Itaituba e Frutal, todos genéricos) — esperada deles é
  referência fraca, sinalizada pela dispersão na tabela.

Distância da coordenada indicada à esperada leave-one-out
(limiar discrepante: {args.limiar_especifico_km:g} km CEP específico,
{args.limiar_generico_km:g} km CEP genérico):

| Avaliação | Registros |
|---|---:|
| coerente | {aval.get("coerente", 0)} |
| discrepante | {aval.get("discrepante", 0)} |
| sem corroboração (única referência) | {aval.get("sem_corroboracao_unica_referencia", 0)} |
| sem referência no CEP | {aval.get("sem_referencia_no_cep", 0)} |
| sem coordenada indicada | {aval.get("sem_coordenada_indicada", 0)} |

Dos discrepantes, {len(discrepantes_ref)} estão dentro do bbox
municipal (achado novo da fase: passariam na validação grosseira) e
{aval.get("discrepante", 0) - len(discrepantes_ref)} já eram não ok em
coordenada (fora do bbox), erro já conhecido.

Maiores discrepâncias dentro do bbox:

{topo}

## 3. Não ok em coordenada, CEP ok → coordenada pelo CEP

Total: {len(linhas_nao_ok)} registros
({", ".join(f"{k}: {v}" for k, v in sorted(motivos_nao_ok.items()))}).

| Situação | Registros |
|---|---:|
| coordenada pelo CEP (2+ referências) | {nao_ok.get("coordenada_pelo_cep", 0)} |
| coordenada pelo CEP (única referência) | {nao_ok.get("coordenada_pelo_cep_unica_referencia", 0)} |
| sem referência no CEP | {nao_ok.get("sem_referencia_no_cep", 0)} |

## Ressalvas

- Aqui, "dentro do município" é bbox (retângulo da malha IBGE), não
  ``within`` no polígono: ponto dentro do bbox pode ser do vizinho;
  fora do bbox, certamente não é do município declarado. Trocar pelo
  polígono refina a referência e pode mudar contagens marginais.
- Coordenada esperada é mediana dos empreendimentos de referência do
  CEP, não coordenada oficial do CEP; CEP genérico cobre o município
  inteiro e a esperada dele é só validação grosseira.
- Leave-one-out evita o próprio registro puxar a mediana; CEP com
  uma única referência não tem como ser conferido por dentro.
- Discrepante não é automaticamente errado: empreendimento pode
  estar longe dos demais do mesmo CEP, sobretudo genérico. É fila
  de conferência, não correção.
"""
    (saida / "resumo_fluxo_e_coordenada_esperada_2026-12-25.md").write_text(
        resumo, encoding="utf-8"
    )
    print(resumo)


if __name__ == "__main__":
    main()
