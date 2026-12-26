#!/usr/bin/env python3
"""Confronta a mediana do CNEFE com a semente e as demais coordenadas.

A semente de coordenadas por CEP montada a partir da própria base de
trabalho (mediana dos empreendimentos válidos) nunca teve uma fonte
oficial de conferência: doador que passa na triagem por faixa e bbox não
é ponto conferido. Os microdados do CNEFE (IBGE, Censo 2022), agrupados
por ``cnefe_mediana_por_cep.py``, são essa fonte: mediana dos endereços
cadastrados em cada CEP, com contagem, parcela de pontos de nível de
endereço (``NV_GEO_COORD`` 1-2) e dispersão.

Este script cruza a tabela do CNEFE com cada conjunto de CEPs da base:

- ``semente``: mediana da base detalhada (saída local);
- ``determinadas``: coordenada determinada por todas as camadas, com a
  camada declarada de cada CEP;
- ``esperada``: coordenada esperada da fase intermediária, só CEPs com
  referência;
- ``externa_aceitas`` e ``correcao27``: coordenadas de consulta externa
  já publicadas;
- ``ogu_agregados``: CEPs da view pública OGU, sem coordenada própria —
  aqui o confronto é só cobertura (quantos existem no CNEFE).

Para cada conjunto, responde quantos CEPs dá para confrontar (existem no
CNEFE), qual a distância entre a coordenada da base e a mediana do
CNEFE, em faixas, separando CEP específico de genérico de localidade
(terminado em 000, cuja mediana cobre a localidade inteira e rende
distância maior por construção).

Saídas
------
- ``confronto_cnefe_por_cep.csv``: detalhe por CEP, **local**. Contém
  coordenadas derivadas da base de trabalho; não publique.
- ``confronto_cnefe_resumo.csv`` e ``.md``: contagens agregadas por
  conjunto, tipo e faixa de distância. É a parte publicável.
- ``cnefe_mediana_ceps_publicos.csv``: mediana do CNEFE só dos CEPs de
  fonte pública (view OGU, consulta externa aceita e correção dos
  sinalizados). A seleção de CEPs da semente fica fora, para a lista da
  base de trabalho não vazar pela tabela pública.

Ressalvas
---------
- Distância grande não diz sozinha qual lado erra: pode ser coordenada
  da base errada, CEP genérico, CEP alterado depois de 2022, ou mediana
  do CNEFE fraca (poucos endereços, parcela baixa de pontos de nível de
  endereço, dispersão alta). O detalhe local traz essas marcas lado a
  lado para a conferência caso a caso.
- CEP ausente no CNEFE não é erro da base: CEP de grande recebedor, novo
  ou genérico de localidade pode simplesmente não ter endereço cadastrado
  com aquele CEP em 2022.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

FAIXAS_KM = [0.1, 0.5, 1.0, 2.0, 5.0, 10.0]


def distancia_km(lat1: pd.Series, lon1: pd.Series,
                 lat2: pd.Series, lon2: pd.Series) -> pd.Series:
    """Distância de haversine (km) entre pares de coordenadas."""
    raio = 6371.0088
    phi1, phi2 = np.radians(lat1), np.radians(lat2)
    delta_phi = phi2 - phi1
    delta_lambda = np.radians(lon2 - lon1)
    a = (np.sin(delta_phi / 2) ** 2
         + np.cos(phi1) * np.cos(phi2) * np.sin(delta_lambda / 2) ** 2)
    return 2 * raio * np.arcsin(np.sqrt(a))


def carregar(caminho: Path, lat: str | None, lon: str | None,
             extras: list[str]) -> pd.DataFrame:
    """Lê um conjunto de CEPs padronizando cep/lat_base/lon_base."""
    colunas = ["cep"] + ([lat, lon] if lat else []) + extras
    tabela = pd.read_csv(caminho, dtype={"cep": str}, usecols=colunas)
    tabela["cep"] = tabela["cep"].str.zfill(8)
    if lat:
        tabela = tabela.rename(columns={lat: "lat_base", lon: "lon_base"})
    else:
        tabela["lat_base"] = np.nan
        tabela["lon_base"] = np.nan
    return tabela.drop_duplicates("cep")


def faixa_distancia(distancia: float) -> str:
    """Rótulo da faixa de distância, para as contagens agregadas."""
    if pd.isna(distancia):
        return "sem_comparacao"
    anterior = 0.0
    for limite in FAIXAS_KM:
        if distancia <= limite:
            return f"{anterior:g}_a_{limite:g}_km"
        anterior = limite
    return "acima_de_10_km"


def resumir(nome: str, confronto: pd.DataFrame) -> list[dict]:
    """Contagens agregadas de um conjunto, por tipo de CEP."""
    linhas = []
    for tipo, grupo in [("todos", confronto)] + list(
            confronto.groupby("tipo_cep")):
        comparavel = grupo[grupo["distancia_km"].notna()]
        linha = {
            "conjunto": nome,
            "tipo_cep": tipo,
            "ceps_no_conjunto": len(grupo),
            "ceps_no_cnefe": int(grupo["lat_mediana"].notna().sum()),
            "cobertura_cnefe_pct": round(
                100 * grupo["lat_mediana"].notna().mean(), 1) if len(grupo)
            else "",
            "ceps_comparaveis": len(comparavel),
            "distancia_mediana_km": round(
                float(comparavel["distancia_km"].median()), 3)
            if len(comparavel) else "",
            "distancia_p90_km": round(
                float(comparavel["distancia_km"].quantile(0.9)), 3)
            if len(comparavel) else "",
        }
        for faixa in [faixa_distancia(limite) for limite in FAIXAS_KM] + [
                "acima_de_10_km"]:
            linha[f"faixa_{faixa}"] = int(
                (comparavel["faixa"] == faixa).sum())
        linhas.append(linha)
    return linhas


def tabela_markdown(tabela: pd.DataFrame) -> str:
    """Tabela Markdown simples, sem depender do pacote tabulate."""
    cabecalho = "| " + " | ".join(tabela.columns) + " |"
    separador = "|" + "|".join("---" for _ in tabela.columns) + "|"
    linhas = [cabecalho, separador]
    for registro in tabela.itertuples(index=False):
        linhas.append("| " + " | ".join(str(v) for v in registro) + " |")
    return "\n".join(linhas)


def main() -> None:
    """Ponto de entrada: cruza os conjuntos e grava detalhe e resumo."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cnefe", type=Path, required=True,
                        help="CSV de cnefe_mediana_por_cep.py")
    parser.add_argument("--semente", type=Path)
    parser.add_argument("--determinadas", type=Path)
    parser.add_argument("--esperada", type=Path)
    parser.add_argument("--externa", type=Path)
    parser.add_argument("--correcao", type=Path)
    parser.add_argument("--ogu", type=Path)
    parser.add_argument("--saida-dir", type=Path, required=True)
    args = parser.parse_args()

    cnefe = pd.read_csv(args.cnefe, dtype={"cep": str})
    cnefe["cep"] = cnefe["cep"].str.zfill(8)

    conjuntos: dict[str, pd.DataFrame] = {}
    if args.semente:
        conjuntos["semente"] = carregar(
            args.semente, "lat_mediana", "lon_mediana",
            ["cod_ibge", "n_registros_validos", "dispersao_max_km"])
    if args.determinadas:
        conjuntos["determinadas"] = carregar(
            args.determinadas, "lat_determinada", "lon_determinada",
            ["camada_escolhida", "corroboracao"])
    if args.esperada:
        esperada = carregar(args.esperada, "lat_esperada_mediana",
                            "lon_esperada_mediana", ["n_referencias"])
        conjuntos["esperada_com_referencia"] = esperada[
            esperada["lat_base"].notna()].copy()
    if args.externa:
        conjuntos["externa_aceitas"] = carregar(
            args.externa, "latitude", "longitude", ["fonte"])
    if args.correcao:
        conjuntos["correcao_sinalizados"] = carregar(
            args.correcao, "latitude", "longitude", ["camada", "qualidade"])
    if args.ogu:
        conjuntos["ogu_agregados"] = carregar(args.ogu, None, None, [])

    args.saida_dir.mkdir(parents=True, exist_ok=True)
    resumos: list[dict] = []
    detalhes: list[pd.DataFrame] = []
    for nome, conjunto in conjuntos.items():
        confronto = conjunto.merge(
            cnefe, on="cep", how="left", suffixes=("", "_cnefe"))
        confronto["tipo_cep"] = np.where(
            confronto["cep"].str.endswith("000"),
            "generico_localidade", "especifico")
        confronto["distancia_km"] = distancia_km(
            confronto["lat_base"], confronto["lon_base"],
            confronto["lat_mediana"], confronto["lon_mediana"])
        confronto["faixa"] = confronto["distancia_km"].map(faixa_distancia)
        confronto.insert(0, "conjunto", nome)
        detalhes.append(confronto)
        resumos.extend(resumir(nome, confronto))
        print(f"{nome}: {len(confronto)} CEPs, "
              f"{confronto['lat_mediana'].notna().sum()} no CNEFE, "
              f"{confronto['distancia_km'].notna().sum()} comparáveis")

    detalhe = pd.concat(detalhes, ignore_index=True)
    detalhe.to_csv(args.saida_dir / "confronto_cnefe_por_cep.csv",
                   index=False)

    resumo = pd.DataFrame(resumos)
    resumo.to_csv(args.saida_dir / "confronto_cnefe_resumo.csv", index=False)

    # Quebras agregadas extras, também publicáveis (só contagens).
    extras_md: list[str] = []
    por_conjunto = {d["conjunto"].iloc[0]: d for d in detalhes if len(d)}
    if "determinadas" in por_conjunto:
        det = por_conjunto["determinadas"]
        linhas_camada = []
        for camada, grupo in det.groupby("camada_escolhida"):
            comparavel = grupo[grupo["distancia_km"].notna()]
            linhas_camada.append({
                "camada_escolhida": camada,
                "ceps": len(grupo),
                "ceps_no_cnefe": int(grupo["lat_mediana"].notna().sum()),
                "distancia_mediana_km": round(
                    float(comparavel["distancia_km"].median()), 3)
                if len(comparavel) else "",
                "acima_de_5_km": int(
                    (comparavel["distancia_km"] > 5).sum()),
                "acima_de_10_km": int(
                    (comparavel["distancia_km"] > 10).sum()),
            })
        por_camada = pd.DataFrame(linhas_camada)
        por_camada.to_csv(
            args.saida_dir / "confronto_cnefe_por_camada.csv", index=False)
        extras_md += ["", "## Coordenadas determinadas, por camada", "",
                      tabela_markdown(por_camada), ""]
    if "semente" in por_conjunto:
        sem = por_conjunto["semente"]
        achados = sem[sem["lat_mediana"].notna()].copy()
        achados["municipio_confere"] = (
            pd.to_numeric(achados["cod_ibge"], errors="coerce")
            == pd.to_numeric(achados["cod_municipio_modal"],
                             errors="coerce"))
        extras_md += [
            "", "## Semente: município declarado × município modal do CNEFE",
            "",
            f"- CEPs da semente encontrados no CNEFE: {len(achados)}",
            f"- Município modal do CNEFE igual ao declarado: "
            f"{int(achados['municipio_confere'].sum())} "
            f"({100 * achados['municipio_confere'].mean():.1f}%)",
            "",
        ]
    linhas_md = [
        "# Confronto com o CNEFE (IBGE) — resumo agregado",
        "",
        "Mediana dos endereços do CNEFE Censo 2022 por CEP contra a "
        "coordenada de cada conjunto da base. Detalhe por CEP fica local; "
        "aqui só contagens agregadas. CEP genérico de localidade "
        "(terminado em 000) rende distância maior por construção.",
        "",
        tabela_markdown(resumo),
        "",
    ] + extras_md
    (args.saida_dir / "confronto_cnefe_resumo.md").write_text(
        "\n".join(linhas_md), encoding="utf-8")

    # Tabela pública: mediana do CNEFE só de CEPs de fonte pública.
    publicos: set[str] = set()
    for nome in ["ogu_agregados", "externa_aceitas", "correcao_sinalizados"]:
        if nome in conjuntos:
            publicos.update(conjuntos[nome]["cep"])
    if publicos:
        tabela_publica = cnefe[cnefe["cep"].isin(publicos)].copy()
        tabela_publica.to_csv(
            args.saida_dir / "cnefe_mediana_ceps_publicos.csv", index=False)
        print(f"tabela pública: {len(tabela_publica)} CEPs de fonte pública")
    print(resumo.to_string(index=False))


if __name__ == "__main__":
    main()
