#!/usr/bin/env python3
"""Mediana de coordenadas por CEP a partir dos microdados do CNEFE (IBGE).

O Cadastro Nacional de Endereços para Fins Estatísticos (CNEFE), produto da
coleta do Censo Demográfico 2022 e divulgado pelo IBGE em 21/05/2024, traz
CEP, latitude e longitude de cada endereço em CSV por UF. Agrupar esses
pontos por CEP e tirar a mediana monta uma relação ``CEP -> coordenada``
de fonte oficial, sem depender de API com limite de requisições: o custo é
baixar os arquivos uma vez (cerca de 3,7 GB compactados nas 27 UFs) e
varrê-los em fluxo.

Método
------
1. Download retomável dos ``<codigo>_<UF>.zip`` do FTP do IBGE, com
   verificação de integridade do zip antes de aceitar o arquivo.
2. Leitura em fluxo (``pandas.read_csv`` em blocos, só as colunas
   ``COD_MUNICIPIO``, ``CEP``, ``LATITUDE``, ``LONGITUDE`` e
   ``NV_GEO_COORD``), contando linhas lidas, CEPs válidos, coordenadas
   válidas e CEPs distintos no país.
3. Com uma lista de CEPs-alvo (``--ceps``, um ou mais CSVs com coluna
   ``cep``), só os endereços desses CEPs ficam em memória e a mediana é
   exata, com dispersão dos pontos em torno dela. Sem lista, os pontos
   válidos vão para um SQLite temporário em disco e a mediana de todos os
   CEPs é calculada em duas passadas ordenadas (latitude, depois
   longitude); é o modo pesado, para gerar a tabela nacional.
4. A coordenada principal (``lat_mediana``/``lon_mediana``) usa só pontos
   de nível de endereço (``NV_GEO_COORD`` 1 ou 2, ver abaixo) quando eles
   existem; sem nenhum, usa todos os pontos e declara isso em
   ``base_mediana``. A mediana com todos os pontos vai ao lado, para
   comparação.

``NV_GEO_COORD`` (dicionário oficial do CNEFE 2022): 1 = endereço,
coordenada original do Censo 2022; 2 = endereço, coordenada modificada
(apartamentos em um mesmo número); 3 = endereço, coordenada estimada;
4 = face de quadra; 5 = localidade; 6 = setor censitário. Ponto de
localidade ou de setor não localiza o CEP, só a região; por isso a
parcela de pontos 1-2 (``parcela_nv1_2``) é marca de qualidade da linha.

Ressalvas
---------
- Mediana dos endereços do CNEFE não é coordenada oficial do CEP: é o
  ponto central dos endereços cadastrados naquele CEP em 2022. CEP novo,
  alterado ou de grande recebedor pode não existir no CNEFE.
- CEP genérico de localidade (terminado em 000) cobre o município ou a
  localidade inteira: a mediana é referência grosseira, marcada em
  ``tipo_cep`` e ``qualidade``.
- Dispersão alta (``dist_p90_km``) indica CEP espalhado ou pontos
  discrepantes; confira antes de usar como referência fina.
- Os microdados têm endereço individual. Este script só grava agregados
  por CEP; não republique os microdados nem os pontos um a um.

Exemplos
--------
Confrontar uma lista de CEPs da base (modo usado em 25/12/2026)::

    python cnefe_mediana_por_cep.py --baixar \
        --dir-raw dados_cnefe/raw \
        --ceps semente.csv coordenadas_externas.csv \
        --saida cnefe_mediana_ceps_base.csv

Tabela nacional (modo pesado, SQLite temporário)::

    python cnefe_mediana_por_cep.py --baixar --dir-raw dados_cnefe/raw \
        --saida cnefe_mediana_todos_ceps.csv

Dependências: ``pandas`` e ``numpy``.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

URL_BASE = (
    "https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_"
    "Estatisticos/Censo_Demografico_2022/Arquivos_CNEFE/CSV/UF/"
)
FONTE = (
    "IBGE, CNEFE Censo Demográfico 2022, microdados CSV por UF "
    "(divulgados em 21/05/2024; Rondônia atualizado em 12/06/2024)"
)

# Código IBGE da UF -> nome do arquivo publicado.
ARQUIVOS_UF: dict[str, str] = {
    "11": "11_RO.zip", "12": "12_AC.zip", "13": "13_AM.zip",
    "14": "14_RR.zip", "15": "15_PA.zip", "16": "16_AP.zip",
    "17": "17_TO.zip", "21": "21_MA.zip", "22": "22_PI.zip",
    "23": "23_CE.zip", "24": "24_RN.zip", "25": "25_PB.zip",
    "26": "26_PE.zip", "27": "27_AL.zip", "28": "28_SE.zip",
    "29": "29_BA.zip", "31": "31_MG.zip", "32": "32_ES.zip",
    "33": "33_RJ.zip", "35": "35_SP.zip", "41": "41_PR.zip",
    "42": "42_SC.zip", "43": "43_RS.zip", "50": "50_MS.zip",
    "51": "51_MT.zip", "52": "52_GO.zip", "53": "53_DF.zip",
}

COLUNAS = ["COD_MUNICIPIO", "CEP", "LATITUDE", "LONGITUDE", "NV_GEO_COORD"]
# Retângulo do Brasil com folga: fora dele é erro grosseiro, não ponto fino.
LAT_MIN, LAT_MAX = -34.0, 6.0
LON_MIN, LON_MAX = -74.0, -28.0


def baixar_um(nome: str, dir_raw: Path, tentativas: int = 10) -> Path:
    """Baixa um zip do CNEFE com retomada e verificação de integridade.

    Se o arquivo final já existe e o zip abre íntegro, não baixa de novo.
    Transferência interrompida fica em ``<nome>.part`` e a próxima
    tentativa pede só o restante (``Range``); se o servidor ignorar o
    ``Range``, o parcial é descartado e o download recomeça.
    """
    destino = dir_raw / nome
    if destino.exists() and _zip_integro(destino):
        print(f"já existe e íntegro: {nome}")
        return destino
    parcial = dir_raw / f"{nome}.part"
    url = URL_BASE + nome
    for tentativa in range(1, tentativas + 1):
        try:
            inicio = parcial.stat().st_size if parcial.exists() else 0
            pedido = urllib.request.Request(url)
            if inicio:
                pedido.add_header("Range", f"bytes={inicio}-")
            with urllib.request.urlopen(pedido, timeout=120) as resposta:
                retomando = inicio and resposta.status == 206
                modo = "ab" if retomando else "wb"
                with open(parcial, modo) as arquivo:
                    while True:
                        bloco = resposta.read(1 << 20)
                        if not bloco:
                            break
                        arquivo.write(bloco)
            if _zip_integro(parcial):
                parcial.replace(destino)
                print(f"ok: {nome} ({destino.stat().st_size} bytes)")
                return destino
            print(f"zip incompleto, retomando: {nome} (tentativa {tentativa})")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as erro:
            print(f"falha em {nome} (tentativa {tentativa}): {erro}")
        time.sleep(min(5 * tentativa, 30))
    raise RuntimeError(f"não foi possível baixar {nome} íntegro")


def _zip_integro(caminho: Path) -> bool:
    """True se o arquivo é um zip legível até o fim (CRC de cada item)."""
    try:
        with zipfile.ZipFile(caminho) as arquivo_zip:
            return arquivo_zip.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


def baixar(dir_raw: Path, ufs: list[str], paralelo: int = 4) -> list[Path]:
    """Baixa os arquivos das UFs pedidas, poucos por vez.

    Transferências no servidor do IBGE caem no meio com alguma
    frequência; a retomada por ``Range`` é o que fecha a coleta sem
    perda, qualquer que seja o paralelismo.
    """
    dir_raw.mkdir(parents=True, exist_ok=True)
    nomes = [ARQUIVOS_UF[uf] for uf in ufs]
    caminhos: list[Path] = []
    with ThreadPoolExecutor(max_workers=paralelo) as executor:
        futuros = {executor.submit(baixar_um, nome, dir_raw): nome
                   for nome in nomes}
        for futuro in as_completed(futuros):
            caminhos.append(futuro.result())
    return sorted(caminhos)


def ler_ceps_alvo(caminhos: list[Path]) -> set[str]:
    """Lê a união dos CEPs de CSVs com coluna ``cep`` (8 dígitos)."""
    alvo: set[str] = set()
    for caminho in caminhos:
        tabela = pd.read_csv(caminho, dtype=str, usecols=["cep"])
        alvo.update(tabela["cep"].dropna().str.zfill(8))
    return alvo


def _blocos_validos(caminho_zip: Path, tamanho_bloco: int = 500_000):
    """Gera blocos só com CEP de 8 dígitos e coordenada no Brasil.

    Também devolve as contagens do bloco para o resumo da varredura.
    """
    leitor = pd.read_csv(
        caminho_zip, sep=";", usecols=COLUNAS, dtype={"CEP": str},
        chunksize=tamanho_bloco, low_memory=False,
    )
    for bloco in leitor:
        contagens = {"linhas_lidas": len(bloco)}
        bloco = bloco[bloco["CEP"].str.fullmatch(r"\d{8}", na=False)].copy()
        contagens["cep_valido"] = len(bloco)
        bloco = bloco[
            bloco["LATITUDE"].between(LAT_MIN, LAT_MAX)
            & bloco["LONGITUDE"].between(LON_MIN, LON_MAX)
        ]
        contagens["coord_valida"] = len(bloco)
        yield bloco, contagens


def _distancias_km(lat: np.ndarray, lon: np.ndarray,
                   lat0: float, lon0: float) -> np.ndarray:
    """Distância aproximada (km) de cada ponto a um ponto de referência."""
    raio = 6371.0088
    phi = np.radians(lat)
    phi0 = np.radians(lat0)
    delta_phi = phi - phi0
    delta_lambda = np.radians(lon - lon0)
    a = (np.sin(delta_phi / 2) ** 2
         + np.cos(phi0) * np.cos(phi) * np.sin(delta_lambda / 2) ** 2)
    return 2 * raio * np.arcsin(np.sqrt(a))


def _qualidade(tipo_cep: str, base: str, dist_p90: float) -> str:
    """Marca de qualidade declarada da coordenada mediana do CEP."""
    if tipo_cep == "generico_localidade":
        return "grosseira_cep_generico"
    if base != "nv1_2_endereco":
        return "grosseira_sem_ponto_de_endereco"
    if pd.notna(dist_p90) and dist_p90 <= 1.0:
        return "fina"
    if pd.notna(dist_p90) and dist_p90 <= 5.0:
        return "aproximada_bairro"
    return "dispersa_conferir"


def agregar_filtrado(pontos: pd.DataFrame) -> pd.DataFrame:
    """Mediana por CEP dos pontos filtrados, com dispersão e qualidade."""
    linhas: list[dict] = []
    for cep, grupo in pontos.groupby("CEP", sort=True):
        endereco = grupo[grupo["NV_GEO_COORD"].isin([1, 2])]
        base_grupo = endereco if len(endereco) else grupo
        base = "nv1_2_endereco" if len(endereco) else "todos_os_niveis"
        lat_med = float(base_grupo["LATITUDE"].median())
        lon_med = float(base_grupo["LONGITUDE"].median())
        distancias = _distancias_km(
            grupo["LATITUDE"].to_numpy(), grupo["LONGITUDE"].to_numpy(),
            lat_med, lon_med,
        )
        municipios = grupo["COD_MUNICIPIO"].value_counts()
        tipo = ("generico_localidade" if cep.endswith("000")
                else "especifico")
        dist_p90 = float(np.percentile(distancias, 90))
        linhas.append({
            "cep": cep,
            "tipo_cep": tipo,
            "lat_mediana": round(lat_med, 6),
            "lon_mediana": round(lon_med, 6),
            "base_mediana": base,
            "lat_mediana_todos": round(float(grupo["LATITUDE"].median()), 6),
            "lon_mediana_todos": round(float(grupo["LONGITUDE"].median()), 6),
            "n_enderecos": len(grupo),
            "n_enderecos_nv1_2": len(endereco),
            "parcela_nv1_2": round(len(endereco) / len(grupo), 4),
            "n_municipios": int(grupo["COD_MUNICIPIO"].nunique()),
            "cod_municipio_modal": int(municipios.index[0]),
            "parcela_municipio_modal": round(
                float(municipios.iloc[0]) / len(grupo), 4),
            "dist_mediana_km": round(float(np.median(distancias)), 3),
            "dist_p90_km": round(dist_p90, 3),
            "dist_max_km": round(float(distancias.max()), 3),
            "qualidade": _qualidade(tipo, base, dist_p90),
            "fonte": FONTE,
        })
    return pd.DataFrame(linhas)


def processar_filtrado(caminhos_zip: list[Path],
                       alvo: set[str]) -> tuple[pd.DataFrame, dict]:
    """Varre os zips guardando só os endereços dos CEPs-alvo."""
    resumo = {"linhas_lidas": 0, "cep_valido": 0, "coord_valida": 0}
    ceps_distintos: set[str] = set()
    filtrados: list[pd.DataFrame] = []
    for caminho in caminhos_zip:
        for bloco, contagens in _blocos_validos(caminho):
            for chave, valor in contagens.items():
                resumo[chave] += valor
            ceps_distintos.update(bloco["CEP"].unique())
            parte = bloco[bloco["CEP"].isin(alvo)]
            if len(parte):
                filtrados.append(parte)
        print(f"varrido: {caminho.name} "
              f"(linhas acumuladas: {resumo['linhas_lidas']})")
    resumo["ceps_distintos_cnefe"] = len(ceps_distintos)
    resumo["ceps_alvo"] = len(alvo)
    pontos = (pd.concat(filtrados, ignore_index=True)
              if filtrados else pd.DataFrame(columns=COLUNAS))
    resumo["enderecos_dos_ceps_alvo"] = len(pontos)
    tabela = agregar_filtrado(pontos) if len(pontos) else pd.DataFrame()
    resumo["ceps_alvo_encontrados"] = len(tabela)
    return tabela, resumo


def processar_todos(caminhos_zip: list[Path],
                    caminho_sqlite: Path) -> tuple[pd.DataFrame, dict]:
    """Mediana de todos os CEPs, com pontos válidos em SQLite temporário.

    Modo pesado: grava cada ponto válido em disco e calcula a mediana de
    latitude e de longitude em passadas ordenadas por CEP. Dispersão não
    é calculada neste modo (colunas vazias), para não reler os pontos.
    """
    resumo = {"linhas_lidas": 0, "cep_valido": 0, "coord_valida": 0}
    if caminho_sqlite.exists():
        caminho_sqlite.unlink()
    conexao = sqlite3.connect(caminho_sqlite)
    conexao.execute(
        "CREATE TABLE pontos (cep TEXT, lat REAL, lon REAL, "
        "nv INTEGER, cod_municipio INTEGER)"
    )
    for caminho in caminhos_zip:
        for bloco, contagens in _blocos_validos(caminho):
            for chave, valor in contagens.items():
                resumo[chave] += valor
            conexao.executemany(
                "INSERT INTO pontos VALUES (?, ?, ?, ?, ?)",
                bloco[["CEP", "LATITUDE", "LONGITUDE", "NV_GEO_COORD",
                       "COD_MUNICIPIO"]].itertuples(index=False, name=None),
            )
        conexao.commit()
        print(f"gravado: {caminho.name} "
              f"(linhas acumuladas: {resumo['linhas_lidas']})")
    conexao.execute("CREATE INDEX idx_cep_lat ON pontos (cep, lat)")
    conexao.execute("CREATE INDEX idx_cep_lon ON pontos (cep, lon)")

    def medianas(coluna: str, filtro_nv: bool) -> dict[str, float]:
        """Mediana de uma coordenada por CEP, em passada ordenada."""
        onde = "WHERE nv IN (1, 2)" if filtro_nv else ""
        cursor = conexao.execute(
            f"SELECT cep, {coluna} FROM pontos {onde} ORDER BY cep, {coluna}"
        )
        resultado: dict[str, float] = {}
        cep_atual, valores = None, []
        for cep, valor in cursor:
            if cep != cep_atual and valores:
                resultado[cep_atual] = float(np.median(valores))
                valores = []
            cep_atual = cep
            valores.append(valor)
        if valores:
            resultado[cep_atual] = float(np.median(valores))
        return resultado

    agregados = pd.read_sql_query(
        "SELECT cep, COUNT(*) AS n_enderecos, "
        "SUM(nv IN (1, 2)) AS n_enderecos_nv1_2, "
        "COUNT(DISTINCT cod_municipio) AS n_municipios "
        "FROM pontos GROUP BY cep",
        conexao, dtype={"cep": str},
    )
    lat_todos = medianas("lat", filtro_nv=False)
    lon_todos = medianas("lon", filtro_nv=False)
    lat_end = medianas("lat", filtro_nv=True)
    lon_end = medianas("lon", filtro_nv=True)
    conexao.close()

    linhas = []
    for registro in agregados.itertuples(index=False):
        cep = registro.cep
        tem_endereco = cep in lat_end
        tipo = ("generico_localidade" if cep.endswith("000")
                else "especifico")
        base = "nv1_2_endereco" if tem_endereco else "todos_os_niveis"
        linhas.append({
            "cep": cep,
            "tipo_cep": tipo,
            "lat_mediana": round(lat_end.get(cep, lat_todos[cep]), 6),
            "lon_mediana": round(lon_end.get(cep, lon_todos[cep]), 6),
            "base_mediana": base,
            "lat_mediana_todos": round(lat_todos[cep], 6),
            "lon_mediana_todos": round(lon_todos[cep], 6),
            "n_enderecos": int(registro.n_enderecos),
            "n_enderecos_nv1_2": int(registro.n_enderecos_nv1_2),
            "parcela_nv1_2": round(
                registro.n_enderecos_nv1_2 / registro.n_enderecos, 4),
            "n_municipios": int(registro.n_municipios),
            "cod_municipio_modal": "",
            "parcela_municipio_modal": "",
            "dist_mediana_km": "",
            "dist_p90_km": "",
            "dist_max_km": "",
            "qualidade": _qualidade(tipo, base, float("nan")),
            "fonte": FONTE,
        })
    tabela = pd.DataFrame(linhas).sort_values("cep").reset_index(drop=True)
    resumo["ceps_distintos_cnefe"] = len(tabela)
    resumo["ceps_alvo"] = ""
    resumo["ceps_alvo_encontrados"] = ""
    resumo["enderecos_dos_ceps_alvo"] = ""
    return tabela, resumo


def main() -> None:
    """Ponto de entrada: baixa (se pedido), varre e grava CSV + resumo."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir-raw", type=Path, required=True,
                        help="pasta dos zips do CNEFE por UF")
    parser.add_argument("--baixar", action="store_true",
                        help="baixa os zips que faltam, com retomada")
    parser.add_argument("--ufs", nargs="*", default=list(ARQUIVOS_UF),
                        help="códigos IBGE das UFs (padrão: todas)")
    parser.add_argument("--ceps", nargs="*", type=Path, default=[],
                        help="CSVs com coluna cep: filtra a varredura")
    parser.add_argument("--saida", type=Path, required=True,
                        help="CSV de saída, uma linha por CEP")
    parser.add_argument("--paralelo", type=int, default=4,
                        help="downloads simultâneos (padrão: 4)")
    args = parser.parse_args()

    if args.baixar:
        caminhos = baixar(args.dir_raw, args.ufs, args.paralelo)
    else:
        caminhos = sorted(args.dir_raw / ARQUIVOS_UF[uf] for uf in args.ufs)
        faltando = [c.name for c in caminhos if not c.exists()]
        if faltando:
            raise SystemExit(f"faltam arquivos em {args.dir_raw}: {faltando}")

    if args.ceps:
        alvo = ler_ceps_alvo(args.ceps)
        print(f"CEPs-alvo: {len(alvo)}")
        tabela, resumo = processar_filtrado(caminhos, alvo)
    else:
        tabela, resumo = processar_todos(
            caminhos, args.saida.with_suffix(".sqlite.tmp"))

    args.saida.parent.mkdir(parents=True, exist_ok=True)
    tabela.to_csv(args.saida, index=False)
    resumo["arquivos_varridos"] = [c.name for c in caminhos]
    resumo["fonte"] = FONTE
    resumo["data_geracao"] = time.strftime("%Y-%m-%d")
    caminho_resumo = args.saida.with_suffix(".resumo.json")
    caminho_resumo.write_text(
        json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    print(f"saída: {args.saida} ({len(tabela)} CEPs)")


if __name__ == "__main__":
    main()
