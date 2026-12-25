"""Consolida os resultados acumulados das ações de CEP e coordenadas.

Duas saídas, com fronteira de publicação declarada:

1. Índice local completo (``indice_resultados_acumulados.md`` na pasta
   ``cep-coordenadas``): inventário de todas as saídas de cada ação,
   inclusive as derivadas de base de trabalho, com contagem de linhas.
   Fica local; não é publicado.
2. Resultados públicos (``github/cep-coordenadas/resultados/``): só o que
   vem de fonte pública — faixas de CEP por município, divergências,
   bbox de municípios (malha IBGE), coordenadas de CEP obtidas em
   BrasilAPI/Nominatim com a regra de aceitação no município, cache de
   consultas externas (sem identificadores de registro) e um resumo
   agregado das ações. Nenhum identificador de empreendimento/registro,
   endereço ou dado derivado sensível de base de trabalho entra aqui.

Uso:
    python consolidar_resultados_acumulados.py
"""

from __future__ import annotations

import csv
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent          # .../cep-coordenadas/ogu
RAIZ = BASE.parent                              # .../cep-coordenadas
PUBLICO = RAIZ / "github" / "cep-coordenadas" / "resultados"
FUSO = ZoneInfo("America/Sao_Paulo")

# Saídas públicas: (origem, nome no repositório, descrição)
# Faixas, divergências e bbox já vivem na raiz do repositório; não
# duplicar aqui para não criar duas cópias que divergem. O resumo abaixo
# aponta para eles.
ARQUIVOS_PUBLICOS = [
    (BASE / "coordenadas_cep_externa_aceitas.csv",
     "coordenadas_cep_externa_aceitas.csv",
     "Coordenadas de CEP de fonte externa aceitas dentro do município"),
    (BASE / "cache_consultas_cep_externa.csv",
     "cache_consultas_cep_externa.csv",
     "Cache append-only das consultas externas, aceitas e sinalizadas"),
]

# Ações e suas saídas locais (para o índice completo, não publicado).
# (ação, [arquivos relativos a cep-coordenadas], destino)
ACOES = [
    ("Faixas de CEP por município e bbox (itens 1 e 2)",
     ["faixas_cep_municipios.csv", "divergencias_faixas_cep.csv",
      "bbox_municipios.csv", "bbox_municipios_excel.xlsx",
      "conferencia_faixas_municipio_x_uf.md"], "público + local"),
    ("Avaliação da relação CEP-coordenada enviada (27 linhas)",
     ["avaliacao_cep_coords_27.csv"], "local"),
    ("Inventário e histórico da base OGU pública",
     ["ogu/inventario_ogu_2026-12-25.md",
      "ogu/historico_latitude_longitude_v2_2026-12-25.md",
      "ogu/ceps_ogu_agregados.csv"], "local"),
    ("Semente de coordenadas por CEP (mediana da base detalhada)",
     ["ogu/semente_coordenadas_por_cep_far_202510.csv",
      "ogu/ceps_sinalizados_far_202510.csv",
      "ogu/registros_sinalizados_far_202510.csv",
      "ogu/resumo_semente_far_2026-12-25.md"], "local"),
    ("Comparação com a base geocorrigida (regras aprendidas)",
     ["ogu/comparacao_geocorrigido_por_apf.csv",
      "ogu/resumo_geocorrigido_2026-12-25.md"], "local"),
    ("Fase intermediária: coordenada esperada e discrepantes",
     ["ogu/coordenada_esperada_por_cep.csv",
      "ogu/distancia_coordenada_indicada_cep_ok.csv",
      "ogu/coordenada_pelo_cep_nao_ok.csv",
      "ogu/verificacao_fluxo_geocorrigido_por_apf.csv",
      "ogu/resumo_fluxo_e_coordenada_esperada_2026-12-25.md"], "local"),
    ("Coordenadas determinadas por CEP (todas as camadas)",
     ["ogu/coordenadas_determinadas_por_cep.csv",
      "ogu/comparacao_primeira_correcao_por_apf.csv",
      "ogu/resumo_coordenadas_ceps_e_comparacao_2026-12-25.md"], "local"),
    ("Resíduo CEP ok + coordenada errada e fila externa",
     ["ogu/pontos_cep_ok_coord_errada_pelo_cep.csv",
      "ogu/fila_consulta_externa_cep.csv",
      "ogu/resumo_coordenada_pelo_cep_residuo_2026-12-25.md"], "local"),
    ("Consulta externa lenta (BrasilAPI/Nominatim)",
     ["ogu/cache_consultas_cep_externa.csv",
      "ogu/coordenadas_cep_externa_aceitas.csv",
      "ogu/resumo_primeiro_lote_externo_2026-12-25.md",
      "ogu/resumo_fechamento_fila_externa_2026-12-25.md"],
     "público (sem identificadores) + local"),
]


def contar_linhas_csv(caminho: Path) -> int | None:
    """Linhas de dados de um CSV (sem cabeçalho); None se não for CSV."""
    if caminho.suffix.lower() != ".csv" or not caminho.exists():
        return None
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        return max(sum(1 for _ in f) - 1, 0)


def ler_csv(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    hoje = datetime.now(FUSO).date().isoformat()
    PUBLICO.mkdir(parents=True, exist_ok=True)

    # --- cópia dos resultados públicos -------------------------------------
    for origem, nome, _ in ARQUIVOS_PUBLICOS:
        if origem.exists():
            shutil.copyfile(origem, PUBLICO / nome)

    # --- contagens da consulta externa --------------------------------------
    cache = ler_csv(BASE / "cache_consultas_cep_externa.csv")
    aceitas = ler_csv(BASE / "coordenadas_cep_externa_aceitas.csv")
    fila = ler_csv(BASE / "fila_consulta_externa_cep.csv")
    consultados = {r["cep"] for r in cache}
    decisoes = Counter(r["decisao"] for r in cache)
    fontes = Counter(r["fonte"] for r in aceitas)
    tipos_aceitos = Counter(r["tipo_cep"] for r in aceitas)
    restantes = [r for r in fila if str(r["cep"]).zfill(8) not in consultados]

    faixas = contar_linhas_csv(RAIZ / "faixas_cep_municipios.csv")
    divergencias = contar_linhas_csv(RAIZ / "divergencias_faixas_cep.csv")
    bbox = contar_linhas_csv(RAIZ / "bbox_municipios.csv")
    semente = contar_linhas_csv(
        BASE / "semente_coordenadas_por_cep_far_202510.csv")
    determinadas = contar_linhas_csv(
        BASE / "coordenadas_determinadas_por_cep.csv")
    esperada = contar_linhas_csv(BASE / "coordenada_esperada_por_cep.csv")

    # --- resumo público agregado -------------------------------------------
    linhas_decisao = "\n".join(
        f"| {d} | {n} |" for d, n in sorted(decisoes.items()))
    linhas_fonte = "\n".join(
        f"| {d} | {n} |" for d, n in sorted(fontes.items()))
    resumo_publico = f"""# Resultados acumulados — CEP e coordenadas

Atualizado em {hoje}. Aqui ficam só resultados de fonte pública e
contagens agregadas das ações. Saídas derivadas de base de trabalho
(relações CEP → coordenada por mediana da base, detalhes por registro)
ficam locais ou em repositório privado, fora daqui. Nenhum identificador
de registro, endereço ou dado sensível é publicado nesta pasta.

## Bases públicas de apoio

| Arquivo | Linhas | Fonte |
|---|---:|---|
| [`faixas_cep_municipios.csv`](../../faixas_cep_municipios.csv) | {faixas} | Faixas municipais limpas, código IBGE |
| [`divergencias_faixas_cep.csv`](../../divergencias_faixas_cep.csv) | {divergencias} | Sinalizadas na limpeza, sem correção no escuro |
| [`bbox_municipios.csv`](../../bbox_municipios.csv) | {bbox} | Malha municipal do IBGE (retângulo lat/lon) |

Esses três ficam na raiz do repositório, sem cópia nesta pasta.

Conferência cruzada: nenhuma faixa municipal fora da faixa oficial da
respectiva UF; as divergências restantes são localidades sem código
IBGE na base de origem.

## Consulta externa de coordenadas por CEP

Fila montada só com o resíduo sem doador na base (CEP válido e dentro da
faixa do município, coordenada errada e sem mediana interna):
**{len(fila)} CEPs**. Consultados até aqui: **{len(cache)}**;
restantes na fila: **{len(restantes)}**.

| Decisão | CEPs |
|---|---:|
{linhas_decisao}

Coordenadas aceitas por fonte:

| Fonte | CEPs aceitos |
|---|---:|
{linhas_fonte}

Aceitos por tipo de CEP: específico {tipos_aceitos.get('especifico', 0)},
genérico de localidade {tipos_aceitos.get('generico_localidade', 0)}
(genérico é ponto de localidade, validação grosseira).

Regra de aceitação: coordenada só gravada como aceita se cair no
município de conferência, `within` no polígono municipal do IBGE
(bbox como triagem/reserva declarada). Fora do município ou sem
retorno: sinalizado no cache e não gravado como aceito. Cache
append-only: CEP consultado nunca é reconsultado. Fontes nesta ordem:
BrasilAPI v2 com pausa entre consultas; Nominatim (OpenStreetMap) só
como reserva, no máximo 1 requisição por segundo. Coordenadas de
OpenStreetMap são © contribuidores do OpenStreetMap (ODbL).

Arquivos: `coordenadas_cep_externa_aceitas.csv` (só aceitas) e
`cache_consultas_cep_externa.csv` (todas as consultas, com decisão).

## Ações com saída local (só contagens agregadas)

| Ação | Resultado agregado |
|---|---|
| Semente por mediana da base detalhada | {semente} CEPs aproveitáveis |
| Coordenada esperada por CEP (fase intermediária) | {esperada} CEPs |
| Coordenadas determinadas por todas as camadas | {determinadas} CEPs |

Método, scripts e ressalvas no `README.md` da pasta `cep-coordenadas`.
"""
    (PUBLICO / "RESULTADOS_ACUMULADOS.md").write_text(
        resumo_publico, encoding="utf-8")

    # --- índice local completo ----------------------------------------------
    partes = [
        "# Índice de resultados acumulados — CEP e coordenadas (local)",
        "",
        f"Atualizado em {hoje} por `consolidar_resultados_acumulados.py`.",
        "Inventário de todas as saídas de cada ação. Este índice e as",
        "saídas marcadas como locais não são publicados; o repositório",
        "recebe só `github/cep-coordenadas/resultados/` (fonte pública e",
        "contagens agregadas, sem identificadores de registro).",
        "",
    ]
    for acao, arquivos, destino in ACOES:
        partes.append(f"## {acao}")
        partes.append("")
        partes.append(f"Destino: {destino}.")
        partes.append("")
        partes.append("| Arquivo | Linhas de dados |")
        partes.append("|---|---:|")
        for rel in arquivos:
            caminho = RAIZ / rel
            n = contar_linhas_csv(caminho)
            existe = "sim" if caminho.exists() else "FALTANDO"
            partes.append(
                f"| `{rel}` | {n if n is not None else '—'} ({existe}) |")
        partes.append("")
    partes.append("## Fila externa")
    partes.append("")
    partes.append(
        f"Fila de {len(fila)} CEPs; consultados {len(cache)}; "
        f"aceitos {len(aceitas)}; restantes {len(restantes)}.")
    partes.append("")
    (RAIZ / "indice_resultados_acumulados.md").write_text(
        "\n".join(partes), encoding="utf-8")

    print(f"público: {PUBLICO}")
    print(f"fila {len(fila)} consultados {len(cache)} "
          f"aceitos {len(aceitas)} restantes {len(restantes)}")
    print(f"decisões: {dict(decisoes)}")


if __name__ == "__main__":
    main()
