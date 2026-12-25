"""Confere faixas municipais contra faixas oficiais de UF e avalia CEPs com coordenadas.

Entradas (arquivos em 2026-12-25):
  - faixas_cep_uf.csv .......... faixas oficiais de CEP por UF (31 linhas;
                                 AM, DF, GO e RO têm duas faixas cada)
  - ceps.xlsx .................. faixas municipais (aba LOCALIDADES)
  - cep_coords_27_simples.csv .. relação curta de CEPs com coordenadas

Saídas (locais, nada é publicado):
  - divergencias_faixas_cep.csv ......... atualizado: mantém as divergências
    anteriores (localidades sem código IBGE) e acrescenta as de faixa
    municipal fora da faixa oficial da UF, se houver
  - conferencia_faixas_municipio_x_uf.md  resumo com contagens
  - avaliacao_cep_coords_27.csv ......... linha a linha: município pela faixa,
    coordenada dentro do bbox do município?, distância ao centroide,
    conflito de coordenadas para o mesmo CEP e veredito para a rotina

Material derivado de base de trabalho fica local; este script não publica nada.
"""
import csv
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl

BASE = Path(__file__).resolve().parent
DATA_REF = "2026-12-25"


def cep8(valor) -> str:
    """Normaliza um CEP para 8 dígitos com zeros à esquerda."""
    return re.sub(r"\D", "", str(valor or "")).zfill(8)


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    """Distância aproximada em km entre dois pontos (fórmula de haversine)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ler_faixas_uf(caminho: Path) -> dict[str, list[tuple[int, int]]]:
    """Lê a tabela oficial de faixas por UF (separador ';', com BOM)."""
    faixas: dict[str, list[tuple[int, int]]] = defaultdict(list)
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            faixas[linha["UF"].strip()].append(
                (int(cep8(linha["CEP_INI"])), int(cep8(linha["CEP_FIM"])))
            )
    for uf in faixas:
        faixas[uf].sort()
    return dict(faixas)


def contida(ini: int, fim: int, intervalos: list[tuple[int, int]]) -> bool:
    """True se [ini, fim] cabe inteiro na união dos intervalos da UF."""
    cursor = ini
    for a, b in intervalos:
        if b < cursor:
            continue
        if a > cursor:
            return False  # buraco antes de cobrir o restante
        cursor = max(cursor, b + 1)
        if cursor > fim:
            return True
    return cursor > fim


def uf_do_cep(cep: int, faixas_uf) -> str:
    """UF cuja faixa oficial contém o CEP ('' se nenhuma)."""
    for uf, intervalos in faixas_uf.items():
        if any(a <= cep <= b for a, b in intervalos):
            return uf
    return ""


def ler_municipais_xlsx(caminho: Path) -> list[dict]:
    """Lê a aba LOCALIDADES do ceps.xlsx enviado."""
    wb = openpyxl.load_workbook(caminho, read_only=True)
    ws = wb["LOCALIDADES"]
    linhas = list(ws.iter_rows(values_only=True))
    idx = {h: i for i, h in enumerate(linhas[0])}

    def num(v):
        try:
            return float(str(v).replace(",", "."))
        except (TypeError, ValueError):
            return None

    registros = []
    for r in linhas[1:]:
        registros.append(
            dict(
                cod_ibge=re.sub(r"\D", "", str(r[idx["COD_IBGE"]] or "")),
                uf=str(r[idx["UF"]] or "").strip(),
                municipio=str(r[idx["LOCALIDADE"]] or "").strip(),
                cep_inicial=cep8(r[idx["CEP_INICIAL"]]),
                cep_final=cep8(r[idx["CEP_FINAL"]]),
                tipo_faixa=str(r[idx["TIPO_DE_FAIXA"]] or "").strip(),
                latitude=num(r[idx["LATITUDE"]]),
                longitude=num(r[idx["LONGITUDE"]]),
            )
        )
    return registros


def main() -> None:
    faixas_uf_csv, ceps_xlsx, coords_csv = (Path(p) for p in sys.argv[1:4])
    faixas_uf = ler_faixas_uf(faixas_uf_csv)
    municipais = ler_municipais_xlsx(ceps_xlsx)

    # --- 1. Faixa municipal x faixa oficial da UF ---------------------------
    fora, parcial = [], []
    for m in municipais:
        ini, fim = int(m["cep_inicial"]), int(m["cep_final"])
        intervalos = faixas_uf.get(m["uf"], [])
        if contida(ini, fim, intervalos):
            continue
        sobrepoe = any(a <= fim and ini <= b for a, b in intervalos)
        registro = {
            **m,
            "uf_pelo_cep_inicial": uf_do_cep(ini, faixas_uf),
            "uf_pelo_cep_final": uf_do_cep(fim, faixas_uf),
        }
        (parcial if sobrepoe else fora).append(registro)

    # Cobertura: só "Total do município" (a sede urbana é subconjunto).
    totais = [m for m in municipais if m["tipo_faixa"] == "Total do município"]
    buracos = {}
    for uf, intervalos in sorted(faixas_uf.items()):
        faixas_mun = sorted(
            (int(m["cep_inicial"]), int(m["cep_final"]))
            for m in totais
            if m["uf"] == uf
        )
        nao_coberto = 0
        n_buracos = 0
        for a, b in intervalos:
            cursor = a
            for x, y in faixas_mun:
                if y < cursor or x > b:
                    continue
                if x > cursor:
                    nao_coberto += min(x, b + 1) - cursor
                    n_buracos += 1
                cursor = max(cursor, y + 1)
            if cursor <= b:
                nao_coberto += b + 1 - cursor
                n_buracos += 1
        buracos[uf] = (n_buracos, nao_coberto)

    # --- 2. Atualiza divergências (mantém as anteriores) --------------------
    caminho_div = BASE / "divergencias_faixas_cep.csv"
    anteriores = []
    if caminho_div.exists():
        with open(caminho_div, encoding="utf-8", newline="") as f:
            anteriores = [
                r
                for r in csv.DictReader(f)
                if "faixa oficial da UF" not in r["problema"]
            ]
    novas = []
    for rotulo, grupo in (
        ("faixa municipal fora da faixa oficial da UF", fora),
        ("faixa municipal parcialmente fora da faixa oficial da UF", parcial),
    ):
        for m in grupo:
            novas.append(
                dict(
                    uf=m["uf"],
                    municipio_a=m["municipio"],
                    faixa_a=f'{m["cep_inicial"]}-{m["cep_final"]}',
                    municipio_b="",
                    faixa_b="; ".join(
                        f"{a:08d}-{b:08d}" for a, b in faixas_uf.get(m["uf"], [])
                    ),
                    problema=(
                        f"{rotulo} (CEP inicial cai em "
                        f"{m['uf_pelo_cep_inicial'] or 'nenhuma UF'}, final em "
                        f"{m['uf_pelo_cep_final'] or 'nenhuma UF'})"
                    ),
                )
            )
    campos = ["uf", "municipio_a", "faixa_a", "municipio_b", "faixa_b", "problema"]
    with open(caminho_div, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(anteriores)
        w.writerows(novas)

    # --- 3. Avalia a relação de CEPs com coordenadas ------------------------
    with open(coords_csv, encoding="utf-8-sig", newline="") as f:
        coords = list(csv.DictReader(f))
    por_cep: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for c in coords:
        por_cep[cep8(c["CEP"])].append((float(c["Latitude"]), float(c["Longitude"])))

    bbox = {}
    caminho_bbox = BASE / "bbox_municipios.csv"
    if caminho_bbox.exists():
        with open(caminho_bbox, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                bbox[r["cod_ibge"]] = r

    avaliacao = []
    for c in coords:
        cep = cep8(c["CEP"])
        lat, lon = float(c["Latitude"]), float(c["Longitude"])
        donos = [
            m
            for m in totais
            if m["cep_inicial"] <= cep <= m["cep_final"]
        ]
        dono = donos[0] if donos else None
        pontos = por_cep[cep]
        dist_max = max(
            (haversine_km(a, b, d, e) for a, b in pontos for d, e in pontos),
            default=0.0,
        )
        dentro_bbox = ""
        dist_centroide = ""
        if dono and dono["cod_ibge"] in bbox:
            bb = bbox[dono["cod_ibge"]]
            dentro_bbox = (
                float(bb["lat_min"]) <= lat <= float(bb["lat_max"])
                and float(bb["lon_min"]) <= lon <= float(bb["lon_max"])
            )
        if dono and dono["latitude"] is not None:
            dist_centroide = round(
                haversine_km(lat, lon, dono["latitude"], dono["longitude"]), 1
            )
        if dono is None:
            veredito = "CEP fora de qualquer faixa municipal"
        elif dentro_bbox is False:
            veredito = "coordenada fora do bbox do município do CEP"
        elif dist_max > 30:
            veredito = "mesmo CEP com coordenadas conflitantes"
        else:
            veredito = "ok como centroide municipal (não é média do CEP)"
        avaliacao.append(
            dict(
                cep=cep,
                latitude=lat,
                longitude=lon,
                fonte=c.get("Fonte", ""),
                uf_faixa_oficial=uf_do_cep(int(cep), faixas_uf),
                municipio_pela_faixa=dono["municipio"] if dono else "",
                uf_municipio=dono["uf"] if dono else "",
                cod_ibge=dono["cod_ibge"] if dono else "",
                n_municipios_na_faixa=len(donos),
                dentro_bbox_municipio=dentro_bbox,
                distancia_centroide_municipio_km=dist_centroide,
                n_linhas_mesmo_cep=len(pontos),
                distancia_max_mesmo_cep_km=round(dist_max, 1),
                veredito=veredito,
            )
        )
    with open(BASE / "avaliacao_cep_coords_27.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(avaliacao[0]))
        w.writeheader()
        w.writerows(avaliacao)

    # --- Resumo --------------------------------------------------------------
    conflitos = {cep: pts for cep, pts in por_cep.items() if len(set(pts)) > 1}
    linhas = [
        "# Conferência faixas municipais x UF oficial e CEPs com coordenadas",
        "",
        f"Data: {DATA_REF}. Arquivos de entrada locais; nada publicado.",
        "",
        "## Faixas",
        f"- Tabela oficial de UF: {sum(len(v) for v in faixas_uf.values())} faixas, "
        f"{len(faixas_uf)} UFs (AM, DF, GO e RO com duas faixas cada).",
        f"- Faixas municipais no ceps.xlsx enviado: {len(municipais)} "
        f"({Counter(m['tipo_faixa'] for m in municipais)}).",
        f"- Fora da faixa oficial da UF: {len(fora)}; parcialmente fora: {len(parcial)}.",
        f"- Divergências anteriores mantidas: {len(anteriores)} "
        f"({Counter(r['problema'] for r in anteriores)}).",
        "- Buracos de cobertura da faixa oficial pelas faixas 'Total do município' "
        "(esperado: nem todo CEP da UF está alocado a município):",
    ]
    for uf, (n, total) in buracos.items():
        if n:
            linhas.append(f"  - {uf}: {n} intervalos, {total:,} CEPs não cobertos")
    linhas += [
        "",
        "## CEPs com coordenadas (cep_coords_27_simples.csv)",
        f"- Linhas: {len(coords)}; CEPs distintos: {len(por_cep)}; "
        f"CEPs repetidos: {sum(1 for p in por_cep.values() if len(p) > 1)}; "
        f"com coordenadas conflitantes: {len(conflitos)}.",
        f"- Vereditos: {Counter(a['veredito'] for a in avaliacao)}.",
        "- A fonte declarada é centroide do município, não média/mediana do CEP: "
        "serve como referência grosseira, não como coordenada média do CEP.",
    ]
    (BASE / "conferencia_faixas_municipio_x_uf.md").write_text(
        "\n".join(linhas) + "\n", encoding="utf-8"
    )
    print("\n".join(linhas))
    print("\nConflitos por CEP:")
    for cep, pts in sorted(conflitos.items()):
        print(cep, sorted(set(pts)))
    print("\nLinhas fora do bbox ou sem município:")
    for a in avaliacao:
        if a["veredito"] != "ok como centroide municipal (não é média do CEP)":
            print(a)


if __name__ == "__main__":
    main()
