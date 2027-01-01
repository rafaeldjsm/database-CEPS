# Resultados acumulados — CEP e coordenadas

Atualizado em 2027-01-01. Aqui ficam só resultados de fonte pública e
contagens agregadas das ações. Saídas derivadas de base de trabalho
(relações CEP → coordenada por mediana da base, detalhes por registro)
ficam locais ou em repositório privado, fora daqui. Nenhum identificador
de registro, endereço ou dado sensível é publicado nesta pasta.

## Bases públicas de apoio

| Arquivo | Linhas | Fonte |
|---|---:|---|
| [`faixas_cep_municipios.csv`](../../faixas_cep_municipios.csv) | 6614 | Faixas municipais limpas, código IBGE |
| [`divergencias_faixas_cep.csv`](../../divergencias_faixas_cep.csv) | 0 | Sem divergências após o preenchimento dos códigos IBGE em 2027-01-01 |
| [`bbox_municipios.csv`](../../bbox_municipios.csv) | 5570 | Malha municipal do IBGE (retângulo lat/lon) |

Esses três ficam na raiz do repositório, sem cópia nesta pasta.

Conferência cruzada: nenhuma faixa municipal fora da faixa oficial da
respectiva UF. Em 2027-01-01, as 94 linhas sem código IBGE (80
localidades) foram preenchidas pela chave nome+UF contra a malha
municipal do IBGE, com aprovação registrada: 89 linhas com nome idêntico
após normalização e 5 com variante de grafia ou nome antigo (Amparo da
Serra/MG, Lagoa do Itaenga/PE, Boa Saúde/RN, São Valério da
Natividade/TO e Couto de Magalhães/TO). Resultado conferido: código nas
6.614 linhas, 5.570 códigos únicos, exatamente o conjunto de
`bbox_municipios.csv`, nenhuma sobreposição de faixa entre municípios
diferentes e `divergencias_faixas_cep.csv` só com o cabeçalho. Nome,
categoria e latitude/longitude dessas linhas não foram alterados.

## Consulta externa de coordenadas por CEP

Fila montada só com o resíduo sem doador na base (CEP válido e dentro da
faixa do município, coordenada errada e sem mediana interna):
**345 CEPs**. Consultados até aqui: **345**;
restantes na fila: **0**.

| Decisão | CEPs |
|---|---:|
| aceito | 317 |
| aceito_triagem_bbox | 1 |
| sinalizado_fora_municipio | 5 |
| sinalizado_sem_coordenada | 22 |

Coordenadas aceitas por fonte:

| Fonte | CEPs aceitos |
|---|---:|
| BrasilAPI v2 | 308 |
| Nominatim (OpenStreetMap) | 10 |

Aceitos por tipo de CEP: específico 217,
genérico de localidade 101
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

## Correção dos 27 CEPs sinalizados

Os 27 sinalizados da fila (5 fora do município, 22 sem coordenada)
foram tratados em camadas declaradas, em 25/12/2026: conferência de
faixa (os 27 CEPs estão na faixa do município declarado; o problema
era o ponto retornado ou a ausência dele), endereço completo e bairro
no Nominatim (ViaCEP confirmou só 2 dos 27 CEPs; 25 constam
inexistentes lá), prefixo de 5 dígitos / CEP vizinho aceito e, só no
fim, centroide do município marcado como grosseiro.

| Camada de resolução | CEPs |
|---|---:|
| endereço completo geocodificado | 1 |
| bairro/logradouro geocodificado (aproximada; 2 são ponto da cidade) | 20 |
| prefixo de 5 dígitos / CEP vizinho (aproximada) | 3 |
| centroide do município (grosseira) | 3 |

Todos os 27 terminam `within` no polígono municipal do IBGE, cada um
com marca de qualidade em `correcao_27_ceps.csv` (sem endereço nem
identificador de registro). Script:
`../corrigir_27_ceps_sinalizados.py`.

## CNEFE (IBGE): mediana por CEP e confronto com a base

Varredura dos microdados do CNEFE, Censo Demográfico 2022 (CSV por UF,
divulgados em 21/05/2024), em 26/12/2026: 111.102.875 endereços,
931.499 CEPs distintos. Mediana de latitude/longitude por CEP, com
pontos de nível de endereço (`NV_GEO_COORD` 1-2) como base principal,
contagem de endereços, parcela de pontos de endereço e dispersão.

Cobertura do universo de confronto (união dos conjuntos da base):
4.175 de 5.026 CEPs no CNEFE (83,1%). Por conjunto:

| Conjunto | CEPs | No CNEFE | Cobertura | Distância mediana à mediana do CNEFE |
|---|---:|---:|---:|---:|
| Semente (mediana da base) | 1909 | 1512 | 79,2% | 0,643 km |
| Coordenadas determinadas | 2325 | 1828 | 78,6% | 0,661 km |
| Consulta externa aceita | 318 | 281 | 88,4% | 4,330 km |
| Correção dos 27 sinalizados | 27 | 3 | 11,1% | 0,939 km (3 CEPs) |
| View OGU agregada (só cobertura) | 4902 | 4063 | 82,9% | — |

CEP específico da semente: cobertura de 84,8% e distância mediana de
0,300 km; genérico de localidade: 68,9% e 1,815 km. Acima de 10 km da
mediana do CNEFE: 45 CEPs da semente, 95 das determinadas (50 na
camada circular de pontos já corrigidos) e 67 da consulta externa
aceita — a coordenada externa dentro do polígono municipal pode estar
longe do CEP, e o CNEFE, quando tem o CEP, é referência melhor que a
API. Detalhe por CEP fica local; aqui só agregados.

Arquivos: `cnefe_mediana_ceps_publicos.csv` (4.090 CEPs de fonte
pública: view OGU, consulta externa aceita e correção dos
sinalizados), `confronto_cnefe_resumo.csv` e `.md`,
`confronto_cnefe_por_camada.csv`, `cnefe_varredura_resumo.json`.
Scripts: `../cnefe_mediana_por_cep.py` e
`../confrontar_cnefe_semente.py`. Microdados do CNEFE não são
republicados aqui; o script baixa do IBGE quando precisar.

## Ações com saída local (só contagens agregadas)

| Ação | Resultado agregado |
|---|---|
| Semente por mediana da base detalhada | 1909 CEPs aproveitáveis |
| Coordenada esperada por CEP (fase intermediária) | 2260 CEPs |
| Coordenadas determinadas por todas as camadas | 2325 CEPs |
| Mediana do CNEFE dos CEPs da união da base | 4175 de 5026 CEPs |
| Confronto CNEFE × semente, detalhe por CEP | 1512 CEPs comparáveis |

Método, scripts e ressalvas no `README.md` da pasta `cep-coordenadas`.
