"""Coordenada pelo CEP para o resíduo CEP ok + coordenada errada.

Pedido  (25/12/2026): sobram pontos com CEP ok e coordenada
errada que a mediana interna não corrige; nesses casos usava-se o
centroide do município e para evitar o centroide, calcular a
coordenada usando o CEP.

Definições (as mesmas da fase intermediária já executada):
  - CEP ok = formato de 8 dígitos e dentro da faixa "Total do
    município" do município declarado.
  - Coordenada errada = ausente/zerada, fora do retângulo do Brasil ou
    fora do bbox do município declarado (aproximação disponível aqui
    do ``within`` no polígono do fluxo original; fora do bbox certamente
    não é o município, dentro pode ser vizinho).
  - Doador = registro de referência da própria base com o mesmo CEP
    (CEP ok + coordenada dentro do bbox); coordenada pelo CEP =
    mediana lat/lon dos doadores. Nenhum centroide de município é
    usado em nenhuma linha.

Saídas:
  - pontos_cep_ok_coord_errada_pelo_cep.csv: um registro por linha,
    resolvido pela mediana interna ou marcado para a fila externa,
    com a situação na base geocorrigida  só como anotação
    (a base original não é alterada).
  - fila_consulta_externa_cep.csv: um CEP sem doador por linha,
    priorizado (específico antes de genérico; dentro do tipo, mais
    registros primeiro), com lote diário a 250 consultas/dia e a
    regra de aceitação da coordenada externa.
  - resumo_coordenada_pelo_cep_residuo_2026-12-25.md

Uso:
  python calcular_coordenada_pelo_cep_residuo.py --data-geracao 2026-12-25
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
CONSULTAS_POR_DIA = 250  # ritmo conservador já combinado para a rotina lenta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-geracao", required=True)
    ap.add_argument("--consultas-por-dia", type=int, default=CONSULTAS_POR_DIA)
    args = ap.parse_args()

    nao_ok = pd.read_csv(
        AQUI / "coordenada_pelo_cep_nao_ok.csv", dtype={"cep": str, "apf": str}
    )
    comp = pd.read_csv(
        AQUI / "comparacao_geocorrigido_por_apf.csv", dtype={"apf": str}
    )[["apf", "classe_transformacao"]]
    df = nao_ok.merge(comp, on="apf", how="left", validate="one_to_one")
    assert len(df) == len(nao_ok)

    # Resolvido pela mediana interna x resíduo sem doador (fila externa).
    df["resolucao"] = df["situacao"].map(
        {
            "coordenada_pelo_cep": "mediana_interna_2_ou_mais_doadores",
            "coordenada_pelo_cep_unica_referencia": "mediana_interna_doador_unico",
            "sem_referencia_no_cep": "sem_doador_fila_consulta_externa",
        }
    )
    assert df["resolucao"].notna().all()
    # Nenhuma linha resolvida pode estar sem coordenada, e vice-versa.
    resolvido = df["resolucao"] != "sem_doador_fila_consulta_externa"
    assert df.loc[resolvido, ["lat_pelo_cep", "lon_pelo_cep"]].notna().all().all()
    assert df.loc[~resolvido, ["lat_pelo_cep", "lon_pelo_cep"]].isna().all().all()

    pontos = df[
        [
            "apf", "uf", "municipio", "cod_ibge", "cep", "tipo_cep",
            "situacao_geo", "motivo_coord_nao_ok", "lat_indicada",
            "lon_indicada", "lat_pelo_cep", "lon_pelo_cep",
            "n_referencias_cep", "dispersao_referencias_km", "resolucao",
            "classe_transformacao", "fonte", "data_referencia_fonte",
        ]
    ].copy()
    pontos["data_geracao"] = args.data_geracao
    pontos = pontos.sort_values(["resolucao", "uf", "municipio", "cep", "apf"])
    pontos.to_csv(
        AQUI / "pontos_cep_ok_coord_errada_pelo_cep.csv", index=False
    )

    # Fila externa: um CEP sem doador por linha, priorizada.
    sem = df[~resolvido].copy()
    fila = (
        sem.groupby(["cep", "tipo_cep"], as_index=False)
        .agg(
            n_registros=("apf", "size"),
            apfs=("apf", lambda s: ";".join(sorted(s))),
            municipios_uf=(
                "municipio",
                lambda s: ";".join(
                    sorted(set(s + "/" + sem.loc[s.index, "uf"]))
                ),
            ),
            codigos_ibge=(
                "cod_ibge", lambda s: ";".join(map(str, sorted(set(s))))
            ),
            motivos_coord_errada=(
                "motivo_coord_nao_ok",
                lambda s: ";".join(sorted(set(s))),
            ),
        )
    )
    fila["prioridade_tipo"] = (fila["tipo_cep"] != "especifico").astype(int)
    fila = fila.sort_values(
        ["prioridade_tipo", "n_registros", "cep"],
        ascending=[True, False, True],
    ).drop(columns="prioridade_tipo").reset_index(drop=True)
    fila.insert(0, "ordem", range(1, len(fila) + 1))
    fila["lote_dia"] = (fila["ordem"] - 1) // args.consultas_por_dia + 1
    fila["status"] = "pendente_consulta_externa"
    fila["regra_aceitacao"] = (
        "aceitar só se a coordenada retornada cair no município "
        "declarado (within no polígono; bbox como triagem); fora, "
        "sinalizar e não gravar; CEP genérico terminado em 000 "
        "retorna ponto de localidade, validação grosseira"
    )
    fila["fonte"] = df["fonte"].iloc[0]
    fila["data_referencia_fonte"] = df["data_referencia_fonte"].iloc[0]
    fila["data_geracao"] = args.data_geracao
    fila.to_csv(AQUI / "fila_consulta_externa_cep.csv", index=False)

    # Resumo com contagens conferidas.
    n = len(df)
    n_res = int(resolvido.sum())
    n_sem = n - n_res
    cruz = pd.crosstab(df["tipo_cep"], df["resolucao"], margins=True)
    dias = math.ceil(len(fila) / args.consultas_por_dia)
    resumo = f"""# Coordenada pelo CEP no resíduo CEP ok + coordenada errada (25/12/2026)

Pedido : pontos com CEP ok e coordenada errada que a mediana
interna não corrige iam para o centroide do município; para evitar o
centroide, calcular a coordenada usando o CEP. Script:
``calcular_coordenada_pelo_cep_residuo.py``. Material local, não
publicado; base original não alterada; nenhum centroide usado.

## Conjunto identificado

Base detalhada FAR (ref. 2025-10-31), CEP ok (formato + faixa do
município declarado) e coordenada errada (ausente/zerada, fora do
retângulo do Brasil ou fora do bbox municipal): **{n} registros**,
{df['cep'].nunique()} CEPs distintos.

| Resolução | Registros |
|---|---:|
| Mediana interna, 2+ doadores | {(df['resolucao'] == 'mediana_interna_2_ou_mais_doadores').sum()} |
| Mediana interna, doador único (sem corroboração) | {(df['resolucao'] == 'mediana_interna_doador_unico').sum()} |
| Sem doador na própria base → fila externa | {n_sem} |

Resolvidos pela relação CEP → coordenada mediana da própria base:
**{n_res} de {n}**. O resíduo sem doador é **{n_sem} registros em
{len(fila)} CEPs** ({(fila['tipo_cep'] == 'especifico').sum()} específicos,
{(fila['tipo_cep'] == 'generico_localidade').sum()} genéricos de
localidade): nesses, a própria base não tem de onde tirar a
coordenada do CEP — falta a consulta externa ao CEP.

Por tipo de CEP x resolução:

```
{cruz.to_string()}
```

## Fila de consulta externa lenta

``fila_consulta_externa_cep.csv``: {len(fila)} CEPs, específicos
primeiro ({(fila['tipo_cep'] == 'especifico').sum()} CEPs,
{int(fila.loc[fila['tipo_cep'] == 'especifico', 'n_registros'].sum())}
registros), genéricos depois
({(fila['tipo_cep'] == 'generico_localidade').sum()} CEPs,
{int(fila.loc[fila['tipo_cep'] == 'generico_localidade', 'n_registros'].sum())}
registros). A {args.consultas_por_dia} consultas/dia, fecha em
**{dias} dias** de lote. Cada CEP consultado uma vez, cache
append-only com fonte e data; coordenada retornada só é aceita se
cair no município declarado (``within`` no polígono, bbox como
triagem) — fora, sinaliza e não grava. CEP genérico retorna ponto
de localidade: resolve a validação grosseira, não localiza o
empreendimento, e fica marcado como tal.

## Ressalvas

- "Não corrigidos" aqui é pela mediana interna sobre a base
  original. Na base geocorrigida , os {n} registros já têm
  ponto substituído por referência mais fina; a anotação
  ``classe_transformacao`` na tabela de pontos registra isso sem
  misturar as duas bases.
- Doador único não corrobora: a coordenada é a do próprio
  empreendimento doador. Dispersão dos doadores vai gravada por
  linha; CEP genérico com dispersão alta (Palmas, Vilhena) é
  referência fraca mesmo com vários doadores.
- Coordenada pelo CEP é mediana dos empreendimentos doadores do
  CEP, não coordenada oficial do CEP; bbox é retângulo, não
  polígono.
"""
    (AQUI / "resumo_coordenada_pelo_cep_residuo_2026-12-25.md").write_text(
        resumo, encoding="utf-8"
    )
    print(f"registros={n} resolvidos_mediana={n_res} sem_doador={n_sem} "
          f"ceps_fila={len(fila)} dias={dias}")


if __name__ == "__main__":
    main()
