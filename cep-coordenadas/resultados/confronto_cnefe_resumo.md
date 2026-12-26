# Confronto com o CNEFE (IBGE) — resumo agregado

Mediana dos endereços do CNEFE Censo 2022 por CEP contra a coordenada de cada conjunto da base. Detalhe por CEP fica local; aqui só contagens agregadas. CEP genérico de localidade (terminado em 000) rende distância maior por construção.

| conjunto | tipo_cep | ceps_no_conjunto | ceps_no_cnefe | cobertura_cnefe_pct | ceps_comparaveis | distancia_mediana_km | distancia_p90_km | faixa_0_a_0.1_km | faixa_0.1_a_0.5_km | faixa_0.5_a_1_km | faixa_1_a_2_km | faixa_2_a_5_km | faixa_5_a_10_km | faixa_acima_de_10_km |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| semente | todos | 1909 | 1512 | 79.2 | 1512 | 0.643 | 3.868 | 216 | 475 | 195 | 277 | 236 | 68 | 45 |
| semente | especifico | 1241 | 1052 | 84.8 | 1052 | 0.3 | 2.831 | 215 | 446 | 129 | 111 | 92 | 38 | 21 |
| semente | generico_localidade | 668 | 460 | 68.9 | 460 | 1.815 | 5.616 | 1 | 29 | 66 | 166 | 144 | 30 | 24 |
| determinadas | todos | 2325 | 1828 | 78.6 | 1828 | 0.661 | 4.939 | 284 | 533 | 239 | 316 | 276 | 85 | 95 |
| determinadas | especifico | 1495 | 1257 | 84.1 | 1257 | 0.3 | 4.007 | 282 | 493 | 150 | 121 | 108 | 45 | 58 |
| determinadas | generico_localidade | 830 | 571 | 68.8 | 571 | 1.794 | 6.455 | 2 | 40 | 89 | 195 | 168 | 40 | 37 |
| esperada_com_referencia | todos | 1915 | 1512 | 79.0 | 1512 | 0.643 | 3.868 | 216 | 475 | 195 | 277 | 236 | 68 | 45 |
| esperada_com_referencia | especifico | 1241 | 1052 | 84.8 | 1052 | 0.3 | 2.831 | 215 | 446 | 129 | 111 | 92 | 38 | 21 |
| esperada_com_referencia | generico_localidade | 674 | 460 | 68.2 | 460 | 1.815 | 5.616 | 1 | 29 | 66 | 166 | 144 | 30 | 24 |
| externa_aceitas | todos | 318 | 281 | 88.4 | 281 | 4.33 | 16.123 | 5 | 36 | 32 | 23 | 64 | 54 | 67 |
| externa_aceitas | especifico | 217 | 190 | 87.6 | 190 | 5.75 | 17.181 | 2 | 2 | 11 | 8 | 60 | 50 | 57 |
| externa_aceitas | generico_localidade | 101 | 91 | 90.1 | 91 | 0.632 | 10.646 | 3 | 34 | 21 | 15 | 4 | 4 | 10 |
| correcao_sinalizados | todos | 27 | 3 | 11.1 | 3 | 0.939 | 2.225 | 0 | 1 | 1 | 0 | 1 | 0 | 0 |
| correcao_sinalizados | especifico | 16 | 2 | 12.5 | 2 | 0.541 | 0.859 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| correcao_sinalizados | generico_localidade | 11 | 1 | 9.1 | 1 | 2.546 | 2.546 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ogu_agregados | todos | 4902 | 4063 | 82.9 | 0 |  |  | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ogu_agregados | especifico | 1827 | 1429 | 78.2 | 0 |  |  | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ogu_agregados | generico_localidade | 3075 | 2634 | 85.7 | 0 |  |  | 0 | 0 | 0 | 0 | 0 | 0 | 0 |


## Coordenadas determinadas, por camada

| camada_escolhida | ceps | ceps_no_cnefe | distancia_mediana_km | acima_de_5_km | acima_de_10_km |
|---|---|---|---|---|---|
| 1_mediana_referencias_originais | 1915 | 1512 | 0.643 | 113 | 45 |
| 2_mediana_doadores_ok_originais | 28 | 12 | 2.107 | 0 | 0 |
| 3_mediana_pontos_corrigidos_circular | 381 | 304 | 0.794 | 67 | 50 |
| 4_referencia_municipio | 1 | 0 |  | 0 | 0 |


## Semente: município declarado × município modal do CNEFE

- CEPs da semente encontrados no CNEFE: 1512
- Município modal do CNEFE igual ao declarado: 1512 (100.0%)
