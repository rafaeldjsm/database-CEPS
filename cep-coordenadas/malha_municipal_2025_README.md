# Malha municipal 2025 do IBGE em GeoJSON único

Arquivo gerado em 26/12/2026 para comparação com o GeoJSON corrigido de
repositório do GitHub testado anteriormente e para o teste
ponto-no-município da validação de CEP e coordenadas.

## Arquivo

- `malha_municipal_2025_ibge.geojson` — 83.417.232 bytes (79,6 MiB),
  um único `FeatureCollection` com 5.573 feições.
- `malha_municipal_2025_ibge.geojson.gz` — o mesmo arquivo comprimido,
  para transferência.
- `malha_municipal_2025_ibge.proveniencia.json` — fonte, hashes,
  tolerância, contagens e tamanho, gravados pelo próprio script.
- `gerar_malha_municipal_geojson.py` — script de geração, documentado.

## Fonte e edição

- IBGE, **Malha Municipal Digital 2025**, estrutura político-administrativa
  vigente em **30/04/2025**.
- Arquivo unificado do Brasil em shapefile:
  <https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2025/Brasil/BR_Municipios_2025.zip>
- SHA-256 do zip baixado:
  `840bbe6f73726ef9d1460ce49fdfe01a278935c41180d3c893e25ca21db083bd`
- Coordenadas geográficas (longitude, latitude) em SIRGAS 2000, sem
  reprojeção, na ordem do shapefile original. Propriedades são os campos
  do DBF original (`CD_MUN`, `NM_MUN`, `CD_UF`, `SIGLA_UF`, regiões
  imediata e intermediária, `AREA_KM2` etc.), com texto vazio virando
  `null`.

## Conteúdo: 5.573 geocódigos, não 5.570

A edição 2025 traz 5.569 municípios, o Distrito Federal (Brasília,
`5300108`), o Distrito Estadual de Fernando de Noronha (`2605459`) e duas
áreas estaduais operacionais do Rio Grande do Sul, Lagoa Mirim
(`4300001`) e Lagoa dos Patos (`4300002`). Quem cruzar com uma base de
5.570 municípios deve tratar essas três feições extras explicitamente,
não descartá-las em silêncio: ponto na Lagoa dos Patos, por exemplo, cai
na área operacional, não num município.

Conferências da geração: 5.573 códigos `CD_MUN` únicos, 5.465 `Polygon` e
108 `MultiPolygon`, nenhuma geometria vazia ou inválida após a
simplificação, e a soma de `AREA_KM2` fecha em 8.509.360,863 km², contra
8.509.360,850 km² publicados pelo IBGE para o Brasil em 2025 (diferença
de arredondamento dos valores por feição).

## Simplificação declarada

O shapefile integral tem 20.015.633 vértices; em GeoJSON passaria de
400 MB. Este arquivo usa Douglas-Peucker (`shapely simplify`,
`preserve_topology=True`) com tolerância de **0,0002 grau, cerca de
22 m**, e coordenadas com 6 casas decimais: restam 3.463.820 vértices.
Nenhum vértice removido se afasta da linha simplificada mais que a
tolerância, mas a divisa simplificada pode deslocar-se até essa ordem em
trechos curvos, e municípios vizinhos são simplificados de forma
independente, podendo abrir microvazios ou micro-sobreposições na divisa
compartilhada.

Uso adequado: teste ponto-no-município para validação de CEP e
coordenada, sinalizando como limítrofe o ponto a menos de ~22 m da
divisa. Não serve para medir área ou perímetro (use `AREA_KM2` da fonte)
nem para comparação geométrica exata com outro GeoJSON: diferenças
abaixo de ~22 m podem ser só a simplificação. Para o integral, rode o
script com `--tolerancia 0`.

## Reproduzir

```bash
pip install shapely pyshp
python gerar_malha_municipal_geojson.py \
    --zip BR_Municipios_2025.zip \
    --saida malha_municipal_2025_ibge.geojson
```

## Publicação no GitHub

O GeoJSON de 79,6 MiB não foi publicado no `database-CEPS`: excede o
limite de 16 MiB por envio do conector e pesaria o repositório. No
repositório entram o script, este README e a proveniência, que bastam
para reproduzir o arquivo byte a byte a partir da fonte oficial. O dado
é público e sem nada sensível; a limitação é só de tamanho.
