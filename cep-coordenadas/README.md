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
4. **Resíduo sem doador consulta o CNEFE, depois a fila externa lenta.**
   CEP específico raramente tem doador na base. A mediana dos endereços
   do CNEFE (IBGE) por CEP resolve a maior parte desse resíduo localmente,
   sem API. Só o que o CNEFE não tem vai para fonte externa em lote
   conservador, com cache append-only e regra de aceitação (abaixo). O
   centroide do município deixa de ser a correção padrão e vira último
   recurso declarado.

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
  └─ 6. CEP ok + coordenada errada + sem doador → mediana do CNEFE;
        sem CNEFE → fila externa lenta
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

## Conferência oficial: CNEFE (IBGE)

A mediana interna não tem conferência externa: doador que passa na
triagem por faixa e bbox não é ponto conferido. A fonte oficial de
conferência é o Cadastro Nacional de Endereços para Fins Estatísticos
(CNEFE), microdados do Censo Demográfico 2022 divulgados pelo IBGE em
21/05/2024: CEP, latitude e longitude de cada endereço, CSV por UF,
111.102.875 endereços e 931.499 CEPs distintos na varredura de
26/12/2026. Agrupar os pontos por CEP e tirar a mediana monta a
relação `CEP -> coordenada` sem limite de requisições; o custo é baixar
cerca de 3,7 GB uma vez e varrer em fluxo.

- A mediana principal usa só pontos de nível de endereço
  (`NV_GEO_COORD` 1 = coordenada original, 2 = modificada para
  apartamentos); 3 = estimada, 4 = face de quadra, 5 = localidade e
  6 = setor censitário entram só na mediana de comparação e na marca
  de qualidade (`parcela_nv1_2`, dispersão dos pontos).
- No confronto de 26/12/2026, 4.175 dos 5.026 CEPs da base (83,1%)
  existiam no CNEFE. Semente: 1.512 de 1.909 (79,2%), distância
  mediana de 0,643 km à mediana do CNEFE (CEP específico 0,300 km;
  genérico 1,815 km). Coordenada de consulta externa aceita divergiu
  muito mais: mediana de 4,330 km, 121 de 281 acima de 5 km, mesmo
  dentro do polígono municipal — a regra de aceitação por município
  não garante ponto perto do CEP.
- Daqui para frente, a ordem das camadas muda: mediana interna,
  depois mediana do CNEFE (local, sem API), e só o resíduo que o
  CNEFE não tem vai para a fila externa lenta. Na fila de 345 CEPs,
  284 estavam no CNEFE.
- CEP ausente no CNEFE não é erro da base: CEP novo, de grande
  recebedor ou genérico de localidade pode não ter endereço cadastrado
  com aquele CEP em 2022. Os 27 CEPs sinalizados da fila externa são o
  exemplo: só 3 existem no CNEFE.

## Scripts

| Script | O que faz |
|---|---|
| `gerar_bases.py` | Gera as bases públicas de apoio: faixas de CEP por município limpas a partir de `ceps.xlsx`, com conferência cruzada por UF, e bbox de municípios da malha do IBGE. Inclui o mapeamento nome+UF aprovado em 2027-01-01 que preenche o `cod_ibge` das 94 linhas sem código na origem (89 por nome idêntico normalizado, 5 por variante de grafia/nome antigo). |
| `conferir_faixas_uf_e_coords.py` | Confere faixa municipal contra faixa oficial da UF e avalia uma relação CEP → coordenada contra faixa e bbox do município. |
| `coordenadas_medias_por_cep.py` | Versão genérica em duas camadas: mediana por CEP dos registros válidos da própria base; consulta externa lenta só para faltantes, com cache e checkpoint. |
| `gerar_semente_coordenadas_far.py` | Semente de coordenadas por CEP a partir de base detalhada com latitude/longitude: mediana só de registros válidos, sinalizados fora, diagnósticos prováveis sem correção. |
| `verificar_fluxo_e_coordenada_esperada_cep.py` | Verifica o fluxo de classificação/correção e executa a fase intermediária: CEP ok, coordenada esperada do CEP, distância leave-one-out e discrepantes. |
| `determinar_coordenadas_ceps.py` | Determina coordenada para todos os CEPs do universo (CEP ok, CEP alterado e CEP doador mediano) por camadas declaradas, com comparação leave-one-out contra pontos corrigidos. |
| `calcular_coordenada_pelo_cep_residuo.py` | Para o resíduo CEP ok + coordenada errada: resolve pela mediana interna quando há doador e monta a fila externa priorizada dos sem doador, sem usar centroide. |
| `rodar_fila_externa_cep.py` | Roda a fila externa em lote conservador: BrasilAPI, Nominatim de reserva, cache append-only e regra de aceitação no município declarado. |
| `corrigir_27_ceps_sinalizados.py` | Corrige os CEPs sinalizados da fila externa em camadas: faixa, endereço completo/bairro no Nominatim, prefixo/vizinho e centroide grosseiro, sempre com marca de qualidade. |
| `cnefe_mediana_por_cep.py` | Baixa os microdados do CNEFE (IBGE) com retomada e agrupa por CEP: mediana de latitude/longitude, contagem de endereços, parcela de pontos de nível de endereço e dispersão. Com lista de CEPs-alvo, varre filtrando; sem lista, gera a tabela nacional via SQLite temporário. |
| `confrontar_cnefe_semente.py` | Confronta a mediana do CNEFE com semente, coordenadas determinadas, esperada, consulta externa e view OGU: cobertura por conjunto e distância em faixas. Detalhe por CEP local; resumo agregado publicável. |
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
- **Mediana do CNEFE não é coordenada oficial do CEP.** É o ponto
  central dos endereços cadastrados naquele CEP em 2022. CEP alterado
  depois da coleta, com poucos endereços ou com dispersão alta rende
  referência fraca; as marcas de qualidade vão na própria tabela.
- **Fronteira de publicação:** código e bases de fonte pública podem ir
  para repositório público; relações CEP → coordenada derivadas de base de
  trabalho ficam locais ou em repositório privado. Da mediana do CNEFE,
  publica-se só a seleção de CEPs de fonte pública, para a lista da base
  de trabalho não vazar pela tabela.
