# Validação de CEP e coordenadas geográficas

Scripts para validar CEP e coordenadas em bases de empreendimentos e para
determinar uma coordenada de referência por CEP, sem depender de varredura
em massa em API externa. O desenho nasceu de demandas recorrentes de
validação: bases com CEP e latitude/longitude de qualidade desigual, em que
parte dos pontos cai fora do Brasil, fora do estado ou fora do município
declarado, e parte dos CEPs não pertence à faixa do município indicado.

Aqui ficam código, documentação e, em `resultados/`, os resultados
acumulados de fonte pública: faixas de CEP por município, divergências
sinalizadas, bbox de municípios, coordenadas de CEP obtidas em fonte
externa com regra de aceitação, cache das consultas e contagens
agregadas de cada ação. Nenhum dado derivado sensível de base de
trabalho é publicado: relações CEP → coordenada por mediana da base,
detalhes por registro e identificadores ficam locais ou em repositório
privado; das ações locais, só contagens agregadas entram no resumo de
resultados.

## Ideia central

A própria base resolve a maioria dos casos, sem API:

1. **Classificar antes de corrigir.** Cada registro é rotulado pelo tipo de
   problema: coordenada fora do retângulo do Brasil, fora da UF, fora do
   município, zerada; CEP em faixa de outra UF ou de outro município, CEP
   genérico de localidade, CEP inválido. Problema só de CEP não mexe na
   coordenada, e vice-versa.
2. **Mediana por CEP como chave.** Dos registros classificados como `ok`
   (CEP em formato válido, dentro da faixa do município declarado, e
   coordenada dentro do município), calcula-se a mediana de latitude e de
   longitude por CEP. Essa relação `CEP → coordenada mediana` é a
   referência para corrigir ou conferir os demais registros do mesmo CEP.
   É um agrupamento em pandas: sai de uma vez só, sem consulta externa.
3. **Distância à coordenada esperada.** Com a mediana calculada em
   leave-one-out (o próprio registro fora do conjunto de doadores), mede-se
   a distância entre a coordenada indicada e a esperada pelo CEP. Isso pega
   discrepantes que passariam na validação grosseira por bbox: ponto dentro
   do retângulo do município, mas longe dos demais pontos do mesmo CEP.
4. **Resíduo sem doador vai para fila externa lenta.** CEP específico
   raramente tem doador na base. Para esses, e só para esses, consulta-se
   fonte externa em lote conservador, com cache append-only e regra de
   aceitação (abaixo). O centroide do município deixa de ser a correção
   padrão e vira último recurso declarado.

## Fluxo de validação

```text
base de entrada (CEP, município, UF, latitude, longitude)
  │
  ├─ 1. bbox do Brasil → fora do retângulo é erro grosseiro
  │     (sinal trocado, escala errada, lat/lon trocadas)
  ├─ 2. within no polígono (geopandas) → Brasil, UF, município
  │     (bbox municipal como triagem rápida; dentro do retângulo
  │      pode ser município vizinho, fora certamente não é o declarado)
  ├─ 3. CEP na faixa do município declarado?
  │     (faixas_cep_municipios.csv, na raiz do repositório)
  ├─ 4. registros ok → mediana lat/lon por CEP (doadores)
  ├─ 5. distância leave-one-out à mediana do CEP → discrepantes
  └─ 6. CEP ok + coordenada errada + sem doador → fila externa lenta
```

Diagnósticos prováveis de coordenada errada, registrados sem correção
automática: valor dividido por 100, sinal da latitude trocado,
latitude/longitude trocadas, latitude multiplicada por 10, coordenada
`0,0` de placeholder. O candidato determinístico (×100, troca de sinal)
serve como diagnóstico e janela de validação; o valor final gravado deve
vir de referência confiável dentro do município declarado. Sem referência
confiável, sinaliza-se em vez de chutar.

## Fila externa lenta

- **Fontes, nesta ordem:** BrasilAPI v2 (`/api/cep/v2/{cep}`), que devolve
  coordenadas para muitos CEPs sem chave; Nominatim (OpenStreetMap) só como
  reserva, no máximo 1 requisição por segundo, com User-Agent
  identificável, conforme a política de uso do serviço.
- **Ritmo conservador:** lote de 50 para testar a via; até 250 consultas
  por dia como ritmo de rotina, com pausa entre consultas em cada fonte
  (Nominatim no máximo 1 por segundo). Lote maior só pontual e declarado
  no resumo de resultados. A fila típica é pequena porque a mediana
  interna resolve a maioria — é isso que destrava o uso de API gratuita
  com limite de solicitação: não varrer a base inteira pela API.
- **Cache append-only como checkpoint:** cada CEP consultado, aceito ou
  sinalizado, fica gravado com fonte e data/hora e nunca é reconsultado.
- **Regra de aceitação:** a coordenada retornada só é gravada como aceita
  se cair no município declarado, conferida com `within` no polígono
  municipal da malha do IBGE (bbox como triagem e reserva declarada).
  Fora do município: sinaliza e não grava como aceita. Sem retorno:
  sinaliza, nunca chuta.
- **Priorização:** CEP específico antes de genérico; dentro do tipo, mais
  registros primeiro.

## Scripts

| Script | O que faz |
|---|---|
| `gerar_bases.py` | Gera as bases públicas de apoio: faixas de CEP por município limpas a partir de `ceps.xlsx`, com conferência cruzada por UF, e bbox de municípios da malha do IBGE. |
| `conferir_faixas_uf_e_coords.py` | Confere faixa municipal contra faixa oficial da UF e avalia uma relação CEP → coordenada contra faixa e bbox do município. |
| `coordenadas_medias_por_cep.py` | Versão genérica em duas camadas: mediana por CEP dos registros válidos da própria base; consulta externa lenta só para faltantes, com cache e checkpoint. |
| `gerar_semente_coordenadas_far.py` | Semente de coordenadas por CEP a partir de base detalhada com latitude/longitude: mediana só de registros válidos, sinalizados fora, diagnósticos prováveis sem correção. |
| `verificar_fluxo_e_coordenada_esperada_cep.py` | Verifica o fluxo de classificação/correção e executa a fase intermediária: CEP ok, coordenada esperada do CEP, distância leave-one-out e discrepantes. |
| `determinar_coordenadas_ceps.py` | Determina coordenada para todos os CEPs do universo (CEP ok, CEP alterado e CEP doador mediano) por camadas declaradas, com comparação leave-one-out contra pontos corrigidos. |
| `calcular_coordenada_pelo_cep_residuo.py` | Para o resíduo CEP ok + coordenada errada: resolve pela mediana interna quando há doador e monta a fila externa priorizada dos sem doador, sem usar centroide. |
| `rodar_fila_externa_cep.py` | Roda a fila externa em lote conservador: BrasilAPI, Nominatim de reserva, cache append-only e regra de aceitação no município declarado. |
| `corrigir_27_ceps_sinalizados.py` | Corrige os CEPs sinalizados da fila externa em camadas: faixa, endereço completo/bairro no Nominatim, prefixo/vizinho e centroide grosseiro, sempre com marca de qualidade. |
| `consolidar_resultados_acumulados.py` | Consolida os resultados acumulados: índice local completo de todas as ações e pasta pública `resultados/` só com fonte pública e contagens agregadas. |

Os scripts de base detalhada esperam o layout de colunas documentado no
cabeçalho de cada arquivo; adapte a leitura à base da demanda. Dependências
típicas: `pandas`, `openpyxl` e, para `within` em polígono, `geopandas`
com a malha municipal do IBGE.

## Ressalvas

- **Bbox é retângulo.** Dentro pode ser município vizinho; fora certamente
  não é o município declarado. Bbox pega erro grosseiro, troca de sinal e
  coordenada de outra região; não substitui ponto no polígono.
- **Coordenada mediana do CEP não é coordenada oficial do CEP.** É a
  mediana dos pontos válidos da base para aquele CEP. Doador único não tem
  corroboração; dispersão alta entre doadores marca referência fraca.
- **CEP genérico de localidade (terminado em 000)** rende validação
  grosseira, não localização do empreendimento.
- **Faixa municipal não valida endereço a endereço.** CEP dentro da faixa
  do município é condição necessária, não suficiente.
- **Sinalizar é resultado válido.** Registro sem referência confiável fica
  marcado com o motivo, para conferência, em vez de receber coordenada
  inventada ou centroide silencioso.
- **Fronteira de publicação:** código e bases de fonte pública podem ir
  para repositório público; relações CEP → coordenada derivadas de base de
  trabalho ficam locais ou em repositório privado.
