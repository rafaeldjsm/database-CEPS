"""Gera bases públicas de CEP/coordenadas (fontes públicas apenas).

Item 2: faixas de CEP por município limpas a partir de ceps.xlsx
(repo rafaeldjsm/database-CEPS), com conferência cruzada por UF.
Item 1: bbox de municípios a partir da malha municipal do IBGE.
"""
import csv, json, re
from collections import defaultdict
import openpyxl

DATA_REF = "2026-12-25"
FONTE_CEP = "ceps.xlsx do repositório rafaeldjsm/database-CEPS (origem não declarada no arquivo; limpeza e conferência em 2026-12-25)"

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
    rec = dict(cod_ibge=ibge, uf=str(r[idx["UF"]] or "").strip(),
               municipio=str(r[idx["LOCALIDADE"]] or "").strip(),
               cep_inicial=ini.zfill(8), cep_final=fim.zfill(8),
               tipo_faixa=str(r[idx["TIPO_DE_FAIXA"]] or "").strip(),
               situacao=str(r[idx["SITUACAO"]] or "").strip(),
               categoria=str(r[idx["CATEGORIA"]] or "").strip(),
               latitude=num(r[idx["LATITUDE"]]), longitude=num(r[idx["LONGITUDE"]]),
               data_referencia=DATA_REF, fonte=FONTE_CEP)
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
