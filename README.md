# Banco de Dados de CEPs de Cidades Brasileiras  


Este repositório contém um arquivo .xlsx que inclui informações detalhadas sobre os CEPs de todas as cidades do Brasil que estão cadastradas nos Correios.

# 📑 Descrição do Arquivo
O arquivo ceps.xlsx foi elaborado para fornecer uma ampla gama de informações relacionadas aos CEPs de municípios brasileiros, com base em dados dos Correios. 
Este banco de dados é útil para diversas aplicações, incluindo mapeamento geográfico, integração com sistemas de entrega e consultas baseadas em localizações.

# 📂 Estrutura dos Dados  
  O arquivo inclui as seguintes colunas:

* UF: Unidade Federativa (Estado) do município.

* Região: Região geográfica do Brasil à qual o município pertence.

* Localidade: Nome da cidade/município.

* Localidade Sem Acentos: Nome da cidade sem acentos, facilitando comparações em bases de dados que não utilizam caracteres especiais.

* Faixa de CEP: Intervalo de CEPs para a cidade.

* CEP Inicial: Primeiro CEP da faixa atribuída ao município.

* CEP Final: Último CEP da faixa atribuída ao município.

* Situação: Situação do código de CEP em relação à sua codificação por logradouros.

* Tipo de Faixa: Definição da faixa de CEP como "Total do município" ou "Exclusiva da sede urbana".

* Latitude: Coordenada geográfica (latitude) do município.

* Longitude: Coordenada geográfica (longitude) do município.

* Cod Geográfico Subdivisão: Código geográfico da subdivisão (IBGE).

* Cod Geográfico Distrito: Código geográfico do distrito (IBGE).

* Código IBGE: Código do IBGE que identifica a cidade.

* Microrregião: Microrregião onde o município está localizado.

* Mesorregião: Mesorregião onde o município está localizado.

* Categoria: Classificação da localidade (cidade, distrito, etc.).

* Altitude: Altitude da cidade, em metros.

* Localização: Localização completa com base nos dados geográficos.

* Localização Sem Acentos: Localização sem acentos para facilitar comparações e análises.

***
# 🚀 Como Usar
1. **Download do Arquivo:** Baixe o arquivo ceps.xlsx diretamente deste repositório.

2. **Manipulação de Dados:** O arquivo pode ser aberto em qualquer software de planilhas (Excel, Google Sheets, LibreOffice, etc.) ou processado em linguagens 
de programação como Python, R, ou SQL para integração com sistemas de consulta.

3. **Consultas Geográficas:** Utilize as informações de latitude e longitude para realizar mapeamentos geográficos ou análises espaciais.

4. **Integração com Sistemas:** As faixas de CEP podem ser usadas para integração com sistemas de logística e entrega que requerem informações detalhadas de CEP 
por município.

***
# 🧭 Validação de CEP e coordenadas

A pasta [cep-coordenadas](cep-coordenadas/README.md) guarda os scripts de validação de CEP e coordenadas geográficas: classificação por bbox e `within` em polígono, mediana de coordenadas por CEP a partir dos registros válidos da própria base, distância à coordenada esperada e fila externa lenta (BrasilAPI/Nominatim) só para CEP sem doador, com cache e regra de aceitação no município declarado. As bases públicas de apoio geradas nesse fluxo, `faixas_cep_municipios.csv`, `divergencias_faixas_cep.csv` e `bbox_municipios.csv`, ficam na raiz deste repositório. Os resultados acumulados de fonte pública (coordenadas de CEP de consulta externa aceitas dentro do município, cache das consultas e contagens agregadas de cada ação) ficam em [cep-coordenadas/resultados](cep-coordenadas/resultados/RESULTADOS_ACUMULADOS.md); saídas derivadas de base de trabalho ficam locais, fora daqui. Em 26/12/2026 entrou a conferência oficial pelo CNEFE do IBGE (microdados do Censo 2022 agrupados por CEP, mediana de latitude/longitude): 4.175 dos 5.026 CEPs da base existem no CNEFE, a semente dista mediana de 0,643 km da mediana do CNEFE e a coordenada de consulta externa aceita, 4,330 km — detalhe e arquivos em `cep-coordenadas/resultados/`. Em 01/01/2027, o `cod_ibge` foi preenchido nas 94 linhas de faixa que estavam sem código (80 localidades), pela chave nome+UF contra a malha municipal do IBGE: 89 linhas com nome idêntico após normalização e 5 com variante de grafia ou nome antigo conferida linha a linha (Amparo da Serra/MG, Lagoa do Itaenga/PE, Boa Saúde/RN, São Valério da Natividade/TO e Couto de Magalhães/TO). Com isso, `faixas_cep_municipios.csv` tem código nas 6.614 linhas, 5.570 códigos únicos, exatamente os da malha em `bbox_municipios.csv`, e `divergencias_faixas_cep.csv` ficou sem divergências. Nome, categoria e latitude/longitude dessas 94 linhas não foram alterados e seguem vazios onde estavam; o mapeamento nome+UF está embutido em `gerar_bases.py` para a regeneração não reverter a correção.

***
# 🔗 Referências
Os dados deste repositório foram obtidos com base nas informações públicas disponibilizadas pelos Correios e pesquisas em diversos outros meios.
***
# 🤝 Contribuições
Contribuições são bem-vindas! Se você deseja adicionar novas informações, melhorar o formato dos dados ou implementar novas funcionalidades, sinta-se à vontade 
para abrir uma issue ou enviar um pull request.
***
# 📜 Licença
Este projeto é de uso livre para qualquer finalidade. No entanto, a exatidão dos dados pode variar e é recomendado realizar uma verificação adicional caso sejam
 usados em sistemas críticos.
