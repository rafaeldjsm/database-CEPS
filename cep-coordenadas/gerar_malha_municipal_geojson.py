"""Gera um GeoJSON único da Malha Municipal Digital 2025 do IBGE.

Fonte oficial (arquivo unificado do Brasil, shapefile):
    https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/
    malhas_municipais/municipio_2025/Brasil/BR_Municipios_2025.zip

A edição 2025 retrata a estrutura político-administrativa vigente em
30/04/2025 e traz 5.573 geocódigos: 5.569 municípios, o Distrito Federal,
o Distrito Estadual de Fernando de Noronha (PE) e duas áreas estaduais
operacionais do Rio Grande do Sul (Lagoa dos Patos e Lagoa Mirim).
Coordenadas geográficas (longitude, latitude) em SIRGAS 2000, sem
reprojeção: é a ordem e o referencial do shapefile original.

Por que simplificar: o shapefile integral tem cerca de 20 milhões de
vértices; em GeoJSON (texto) passaria de 400 MB, impraticável para
versionar e pesado para o teste ponto-no-município. A simplificação
padrão usa Douglas-Peucker (shapely, ``preserve_topology=True``) com
tolerância de 0,0002 grau, cerca de 22 m: nenhum vértice removido se
afasta da linha simplificada mais que isso. Para validação de CEP e
coordenada, ponto a menos de ~22 m da divisa já é limítrofe por outras
razões (precisão do geocodificador), e deve ser sinalizado, não decidido
pelo polígono. Para comparação geométrica exata, rode com
``--tolerancia 0`` e aceite o arquivo integral.

Uso:
    pip install shapely pyshp
    python gerar_malha_municipal_geojson.py \
        --zip BR_Municipios_2025.zip \
        --saida malha_municipal_2025_ibge.geojson

O script grava também um JSON de proveniência ao lado da saída, com
fonte, hash do zip, tolerância, contagens e tamanho final.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import shapefile  # pyshp
from shapely.geometry import mapping, shape
from shapely import get_coordinates

FONTE_URL = (
    "https://geoftp.ibge.gov.br/organizacao_do_territorio/"
    "malhas_territoriais/malhas_municipais/municipio_2025/Brasil/"
    "BR_Municipios_2025.zip"
)
EDICAO = "Malha Municipal Digital 2025 (IBGE)"
VIGENCIA = "2025-04-30"


def sha256_arquivo(caminho: Path) -> str:
    """Calcula o SHA-256 de um arquivo em blocos, sem carregá-lo inteiro."""
    digest = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1 << 20), b""):
            digest.update(bloco)
    return digest.hexdigest()


def arredondar(valor: Any, casas: int) -> Any:
    """Arredonda coordenadas recursivamente (listas/tuplas de números)."""
    if isinstance(valor, (list, tuple)):
        return [arredondar(item, casas) for item in valor]
    return round(float(valor), casas)


def propriedades(registro: Any, campos: list[str]) -> dict[str, Any]:
    """Converte o registro do DBF em propriedades, vazio virando None."""
    props: dict[str, Any] = {}
    for campo, valor in zip(campos, registro):
        if isinstance(valor, str):
            valor = valor.strip() or None
        props[campo] = valor
    return props


def gerar(zip_path: Path, saida: Path, tolerancia: float,
          casas: int) -> dict[str, Any]:
    """Converte o shapefile do zip em um GeoJSON único e devolve o resumo."""
    resumo: dict[str, Any] = {
        "fonte": FONTE_URL,
        "edicao": EDICAO,
        "vigencia_estrutura_politico_administrativa": VIGENCIA,
        "arquivo_fonte": zip_path.name,
        "sha256_fonte": sha256_arquivo(zip_path),
        "data_geracao": date.today().isoformat(),
        "sistema_coordenadas": "SIRGAS 2000, geográficas (longitude, latitude)",
        "simplificacao": (
            "nenhuma (geometria integral)" if tolerancia == 0 else
            f"Douglas-Peucker (shapely simplify, preserve_topology=True), "
            f"tolerância de {tolerancia} grau (~{tolerancia * 111_320:.0f} m)"
        ),
        "casas_decimais_coordenadas": casas,
    }

    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(zip_path) as pacote:
            pacote.extractall(tmp)
        shp = next(Path(tmp).glob("BR_Municipios_2025.shp"))
        leitor = shapefile.Reader(str(shp), encoding="utf-8")
        campos = [campo.name for campo in leitor.fields[1:]]

        feicoes = 0
        vertices_antes = 0
        vertices_depois = 0
        invalidas = 0
        vazias = 0
        codigos: set[str] = set()
        tipos: dict[str, int] = {}
        area_total = 0.0
        bbox = [float("inf"), float("inf"), float("-inf"), float("-inf")]

        cabecalho = {
            "type": "FeatureCollection",
            "name": "malha_municipal_2025_ibge",
            "fonte": FONTE_URL,
            "edicao": EDICAO,
            "vigencia": VIGENCIA,
            "simplificacao": resumo["simplificacao"],
        }

        with saida.open("w", encoding="utf-8") as destino:
            destino.write(json.dumps(cabecalho, ensure_ascii=False)[:-1])
            destino.write(', "features": [')
            primeiro = True
            for registro, forma in zip(leitor.iterRecords(),
                                       leitor.iterShapes()):
                geometria = shape(forma.__geo_interface__)
                vertices_antes += len(get_coordinates(geometria))
                if tolerancia > 0:
                    geometria = geometria.simplify(
                        tolerancia, preserve_topology=True)
                vertices_depois += len(get_coordinates(geometria))
                invalidas += 0 if geometria.is_valid else 1
                vazias += 1 if geometria.is_empty else 0
                tipos[geometria.geom_type] = (
                    tipos.get(geometria.geom_type, 0) + 1)

                props = propriedades(registro, campos)
                codigos.add(str(props["CD_MUN"]))
                if props.get("AREA_KM2"):
                    area_total += float(props["AREA_KM2"])
                minx, miny, maxx, maxy = geometria.bounds
                bbox = [min(bbox[0], minx), min(bbox[1], miny),
                        max(bbox[2], maxx), max(bbox[3], maxy)]

                geo = mapping(geometria)
                feicao = {
                    "type": "Feature",
                    "properties": props,
                    "geometry": {
                        "type": geo["type"],
                        "coordinates": arredondar(geo["coordinates"], casas),
                    },
                }
                if not primeiro:
                    destino.write(",")
                primeiro = False
                destino.write(json.dumps(feicao, ensure_ascii=False,
                                         separators=(",", ":")))
                feicoes += 1
            destino.write("]}")

    resumo.update({
        "feicoes": feicoes,
        "codigos_unicos_CD_MUN": len(codigos),
        "tipos_geometria": tipos,
        "geometrias_invalidas_apos_simplificacao": invalidas,
        "geometrias_vazias": vazias,
        "vertices_antes": vertices_antes,
        "vertices_depois": vertices_depois,
        "bbox": [round(valor, casas) for valor in bbox],
        "soma_AREA_KM2": round(area_total, 3),
        "arquivo_saida": saida.name,
        "tamanho_bytes": saida.stat().st_size,
        "sha256_saida": sha256_arquivo(saida),
    })
    return resumo


def main() -> None:
    """Ponto de entrada: lê argumentos, gera o GeoJSON e a proveniência."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zip", type=Path, required=True,
                        help="BR_Municipios_2025.zip baixado do IBGE")
    parser.add_argument("--saida", type=Path,
                        default=Path("malha_municipal_2025_ibge.geojson"))
    parser.add_argument("--tolerancia", type=float, default=0.0002,
                        help="graus; 0 gera a geometria integral")
    parser.add_argument("--casas", type=int, default=6,
                        help="casas decimais das coordenadas")
    args = parser.parse_args()

    resumo = gerar(args.zip, args.saida, args.tolerancia, args.casas)
    proveniencia = args.saida.with_suffix(".proveniencia.json")
    proveniencia.write_text(
        json.dumps(resumo, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(resumo, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
