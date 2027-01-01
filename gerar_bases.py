"""Gera bases públicas de CEP/coordenadas (fontes públicas apenas).

Item 2: faixas de CEP por município limpas a partir de ceps.xlsx
(repo rafaeldjsm/database-CEPS), com conferência cruzada por UF.
Item 1: bbox de municípios a partir da malha municipal do IBGE.
"""
import csv, json, re, unicodedata
from collections import defaultdict
import openpyxl

DATA_REF = "2026-12-25"
FONTE_CEP = "ceps.xlsx do repositório rafaeldjsm/database-CEPS (origem não declarada no arquivo; limpeza e conferência em 2026-12-25)"

# Correções de cod_ibge aprovadas em 2027-01-01 (planilha de decisão de
# 2026-12-31): 94 linhas de faixa / 80 localidades vinham sem código no
# ceps.xlsx. A chave é nome normalizado + UF, única por município: em 89
# linhas o nome é idêntico ao da malha municipal IBGE após normalizar
# caixa, acentos, apóstrofo, hífen e trema; nas 5 restantes há variante
# de grafia ou nome antigo, conferida linha a linha (ver
# CHAVES_VARIANTE_GRAFIA). Só o código é preenchido: nome, categoria e
# latitude/longitude da linha não são alterados.
CORRECOES_COD_IBGE = {
    ("olhodaguadasflores", "AL"): "2705705",  # Olho D'Água das Flores
    ("olhodaguadocasado", "AL"): "2705804",  # Olho D'Água do Casado
    ("olhodaguagrande", "AL"): "2705903",  # Olho D'Água Grande
    ("tanquedarca", "AL"): "2709004",  # Tanque D'Arca
    ("diasdavila", "BA"): "2910057",  # Dias D'Ávila
    ("itapaje", "CE"): "2306306",  # Itapajé
    ("anhanguera", "GO"): "5201207",  # Anhangüera
    ("saojoaodalianca", "GO"): "5220009",  # São João D'Aliança
    ("sitiodabadia", "GO"): "5220702",  # Sítio D'Abadia
    ("olhodaguadascunhas", "MA"): "2107407",  # Olho D'Água das Cunhãs
    ("pindaremirim", "MA"): "2108504",  # Pindaré Mirim
    ("amparodaserra", "MG"): "3102506",  # Amparo da Serra -> Amparo do Serra na malha (variante de preposição)
    ("brazopolis", "MG"): "3108909",  # Brazópolis
    ("donaeuzebia", "MG"): "3122900",  # Dona Euzébia
    ("olhosdagua", "MG"): "3145455",  # Olhos D'Água
    ("passavinte", "MG"): "3147808",  # Passa Vinte
    ("pingodagua", "MG"): "3150539",  # Pingo-D'Água
    ("paraisodasaguas", "MS"): "5006275",  # Paraíso das Águas
    ("conquistadoeste", "MT"): "5103361",  # Conquista D'Oeste
    ("figueiropolisdoeste", "MT"): "5103809",  # Figueirópolis D'Oeste
    ("gloriadoeste", "MT"): "5103957",  # Glória D'Oeste
    ("lambaridoeste", "MT"): "5105234",  # Lambari D'Oeste
    ("mirassoldoeste", "MT"): "5105622",  # Mirassol D'Oeste
    ("poxoreu", "MT"): "5107008",  # Poxoréu
    ("eldoradodocarajas", "PA"): "1502954",  # Eldorado do Carajás
    ("mojuidoscampos", "PA"): "1504752",  # Mojuí dos Campos
    ("paudarco", "PA"): "1505551",  # Pau D'Arco
    ("santaizabeldopara", "PA"): "1506500",  # Santa Izabel do Pará
    ("jocaclaudino", "PB"): "2513653",  # Joca Claudino
    ("maedagua", "PB"): "2508703",  # Mãe D'Água
    ("olhodagua", "PB"): "2510402",  # Olho D'Água
    ("saovicentedoserido", "PB"): "2515401",  # São Vicente do Seridó
    ("iguaracy", "PE"): "2606903",  # Iguaracy
    ("lagoadoitaenga", "PE"): "2608503",  # Lagoa do Itaenga -> Lagoa de Itaenga na malha (variante de preposição)
    ("barradalcantara", "PI"): "2201176",  # Barra D'Alcântara
    ("olhodaguadopiaui", "PI"): "2207108",  # Olho D'Água do Piauí
    ("paudarcodopiaui", "PI"): "2207793",  # Pau D'Arco do Piauí
    ("diamantedoeste", "PR"): "4107157",  # Diamante D'Oeste
    ("itapejaradoeste", "PR"): "4111209",  # Itapejara d'Oeste
    ("peroladoeste", "PR"): "4119004",  # Pérola d'Oeste
    ("ranchoalegredoeste", "PR"): "4121356",  # Rancho Alegre d'Oeste
    ("saojorgedoeste", "PR"): "4125209",  # São Jorge D'Oeste
    ("arez", "RN"): "2401206",  # Arez
    ("boasaude", "RN"): "2405306",  # Boa Saúde -> Januário Cicco na malha (nome antigo na malha ibge)
    ("campogrande", "RN"): "2401305",  # Campo Grande
    ("lagoadanta", "RN"): "2406205",  # Lagoa D'Anta
    ("olhodaguadoborges", "RN"): "2408409",  # Olho-D'Água do Borges
    ("serracaiada", "RN"): "2410306",  # Serra Caiada
    ("altaflorestadoeste", "RO"): "1100015",  # Alta Floresta D'Oeste
    ("alvoradadoeste", "RO"): "1100346",  # Alvorada D'Oeste
    ("espigaodoeste", "RO"): "1100098",  # Espigão D'Oeste
    ("machadinhodoeste", "RO"): "1100130",  # Machadinho D'Oeste
    ("novabrasilandiadoeste", "RO"): "1100148",  # Nova Brasilândia D'Oeste
    ("santaluziadoeste", "RO"): "1100296",  # Santa Luzia D'Oeste
    ("saofelipedoeste", "RO"): "1101484",  # São Felipe D'Oeste
    ("pintobandeira", "RS"): "4314548",  # Pinto Bandeira
    ("santanadolivramento", "RS"): "4317103",  # Sant'Ana do Livramento
    ("balneariorincao", "SC"): "4220000",  # Balneário Rincão
    ("hervaldoeste", "SC"): "4206702",  # Herval D'Oeste
    ("lauromuller", "SC"): "4209607",  # Lauro Müller
    ("pescariabrava", "SC"): "4212650",  # Pescaria Brava
    ("gracchocardoso", "SE"): "2802601",  # Graccho Cardoso
    ("itaporangadajuda", "SE"): "2803203",  # Itaporanga D'Ajuda
    ("aparecidadoeste", "SP"): "3502606",  # Aparecida D'Oeste
    ("biritibamirim", "SP"): "3506607",  # Biritiba Mirim
    ("embudasartes", "SP"): "3515004",  # Embu das Artes
    ("estreladoeste", "SP"): "3515202",  # Estrela D'Oeste
    ("florinea", "SP"): "3516101",  # Florínea
    ("guaranidoeste", "SP"): "3518008",  # Guarani D'Oeste
    ("mogimirim", "SP"): "3530805",  # Mogi Mirim
    ("palmeiradoeste", "SP"): "3535200",  # Palmeira D'Oeste
    ("santabarbaradoeste", "SP"): "3545803",  # Santa Bárbara D'Oeste
    ("santaclaradoeste", "SP"): "3546108",  # Santa Clara D'Oeste
    ("santaritadoeste", "SP"): "3547403",  # Santa Rita D'Oeste
    ("saojoaodopaudalho", "SP"): "3549300",  # São João do Pau d'Alho
    ("saoluizdoparaitinga", "SP"): "3550001",  # São Luiz do Paraitinga
    ("coutodemagalhaes", "TO"): "1706001",  # Couto de Magalhães -> Couto Magalhães na malha (variante de preposição)
    ("paudarco", "TO"): "1716307",  # Pau D'Arco
    ("saovaleriodanatividade", "TO"): "1720499",  # São Valério da Natividade -> São Valério na malha (nome antigo na base)
    ("tabocao", "TO"): "1708254",  # Tabocão
}
CHAVES_VARIANTE_GRAFIA = {("amparodaserra", "MG"), ("lagoadoitaenga", "PE"), ("boasaude", "RN"), ("coutodemagalhaes", "TO"), ("saovaleriodanatividade", "TO")}

def normalizar_nome(s):
    """Minúsculas, sem acentos e sem pontuação/espaços: chave nome+UF."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())

def num(v):
    if v is None: return None
    s = str(v).strip().replace(",", ".")
    try: return float(s)
    except ValueError: return None

wb = openpyxl.load_workbook("ceps.xlsx", read_only=True)
ws = wb["LOCALIDADES"]
rows = list(ws.iter_rows(values_only=True))
head = rows[0]; idx = {h: i for i, h in enumerate(head)}
out, problemas = [], []
for r in rows[1:]:
    ini = re.sub(r"\D", "", str(r[idx["CEP_INICIAL"]] or ""))
    fim = re.sub(r"\D", "", str(r[idx["CEP_FINAL"]] or ""))
    ibge = re.sub(r"\D", "", str(r[idx["COD_IBGE"]] or ""))
    uf = str(r[idx["UF"]] or "").strip()
    municipio = str(r[idx["LOCALIDADE"]] or "").strip()
    data_ref, fonte = DATA_REF, FONTE_CEP
    if len(ibge) != 7:
        chave = (normalizar_nome(municipio), uf)
        if chave in CORRECOES_COD_IBGE:
            ibge = CORRECOES_COD_IBGE[chave]
            data_ref = "2027-01-01"
            if chave in CHAVES_VARIANTE_GRAFIA:
                fonte += "; cod_ibge preenchido em 2027-01-01 por chave nome+UF contra a malha municipal IBGE, com aprovação de Rafael; variante de grafia/nome antigo conferida na planilha de decisão de 2026-12-31"
            else:
                fonte += "; cod_ibge preenchido em 2027-01-01 por chave nome+UF (nome idêntico após normalização) contra a malha municipal IBGE, com aprovação de Rafael"
    rec = dict(cod_ibge=ibge, uf=uf,
               municipio=municipio,
               cep_inicial=ini.zfill(8), cep_final=fim.zfill(8),
               tipo_faixa=str(r[idx["TIPO_DE_FAIXA"]] or "").strip(),
               situacao=str(r[idx["SITUACAO"]] or "").strip(),
               categoria=str(r[idx["CATEGORIA"]] or "").strip(),
               latitude=num(r[idx["LATITUDE"]]), longitude=num(r[idx["LONGITUDE"]]),
               data_referencia=data_ref, fonte=fonte)
    if len(ini) != 8 or len(fim) != 8 or ini > fim:
        problemas.append({**rec, "problema": "faixa inválida"})
    if len(ibge) != 7:
        problemas.append({**rec, "problema": f"cod_ibge com {len(ibge)} dígitos"})
    out.append(rec)

# Conferência cruzada: envelope por UF (min/max) e sobreposições entre municípios da mesma UF
env = {}
for uf in sorted({r["uf"] for r in out}):
    rs = [r for r in out if r["uf"] == uf]
    env[uf] = (min(r["cep_inicial"] for r in rs), max(r["cep_final"] for r in rs), len(rs))
with open("faixas_cep_uf_derivadas.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["uf", "cep_inicial", "cep_final", "n_faixas_municipais", "data_referencia", "fonte"])
    for uf, (a, b, n) in env.items():
        w.writerow([uf, a, b, n, DATA_REF, "envelope derivado das faixas municipais limpas; conferir contra tabela oficial de faixas por UF"])

sobre = []
por_uf = defaultdict(list)
for r in out: por_uf[r["uf"]].append(r)
for uf, rs in por_uf.items():
    rs.sort(key=lambda r: r["cep_inicial"])
    for a, b in zip(rs, rs[1:]):
        if b["cep_inicial"] <= a["cep_final"] and a["cod_ibge"] != b["cod_ibge"]:
            sobre.append(dict(uf=uf, municipio_a=a["municipio"], faixa_a=f'{a["cep_inicial"]}-{a["cep_final"]}',
                              municipio_b=b["municipio"], faixa_b=f'{b["cep_inicial"]}-{b["cep_final"]}',
                              problema="sobreposição de faixas entre municípios"))
dups = [k for k, v in __import__("collections").Counter((r["cod_ibge"], r["cep_inicial"], r["cep_final"]) for r in out).items() if v > 1]

out.sort(key=lambda r: (r["uf"], r["cep_inicial"]))
with open("faixas_cep_municipios.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
with open("divergencias_faixas_cep.csv", "w", newline="", encoding="utf-8") as f:
    campos = ["uf", "municipio_a", "faixa_a", "municipio_b", "faixa_b", "problema"]
    w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore"); w.writeheader()
    w.writerows(sobre)
    for p in problemas:
        w.writerow(dict(uf=p["uf"], municipio_a=p["municipio"], faixa_a=f'{p["cep_inicial"]}-{p["cep_final"]}', problema=p["problema"]))
print(f"faixas={len(out)} ufs={len(env)} sobreposicoes={len(sobre)} problemas={len(problemas)} duplicatas={len(dups)}")
print("tipos:", __import__("collections").Counter(r["tipo_faixa"] for r in out))
