# Resultados acumulados — CEP e coordenadas

Atualizado em 2026-12-25. Aqui ficam só resultados de fonte pública e
contagens agregadas das ações. Saídas derivadas de base de trabalho
(relações CEP → coordenada por mediana da base, detalhes por registro)
ficam locais ou em repositório privado, fora daqui. Nenhum identificador
de registro, endereço ou dado sensível é publicado nesta pasta.

## Bases públicas de apoio

| Arquivo | Linhas | Fonte |
|---|---:|---|
| [`faixas_cep_municipios.csv`](../../faixas_cep_municipios.csv) | 6614 | Faixas municipais limpas, código IBGE |
| [`divergencias_faixas_cep.csv`](../../divergencias_faixas_cep.csv) | 94 | Sinalizadas na limpeza, sem correção no escuro |
| [`bbox_municipios.csv`](../../bbox_municipios.csv) | 5570 | Malha municipal do IBGE (retângulo lat/lon) |

Esses três ficam na raiz do repositório, sem cópia nesta pasta.

Conferência cruzada: nenhuma faixa municipal fora da faixa oficial da
respectiva UF; as divergências restantes são localidades sem código
IBGE na base de origem.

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

## Ações com saída local (só contagens agregadas)

| Ação | Resultado agregado |
|---|---|
| Semente por mediana da base detalhada | 1909 CEPs aproveitáveis |
| Coordenada esperada por CEP (fase intermediária) | 2260 CEPs |
| Coordenadas determinadas por todas as camadas | 2325 CEPs |

Método, scripts e ressalvas no `README.md` da pasta `cep-coordenadas`.
