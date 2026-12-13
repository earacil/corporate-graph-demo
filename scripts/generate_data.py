#!/usr/bin/env python3
"""
Synthetic, BORME-like corporate registry data for the demo (no real data).

It reproduces the shape of a company registry graph: people and companies (Entity / Company / Person) linked by
one relationship type, RELATED_TO, that records appointments and ownership. The data has a few very connected
nodes (professional directors, holding companies), relationships that ended (terminations) and some noise
(self-references). Names are random combinations of common Spanish names and words: any resemblance to a real
person or company is coincidental. Tax IDs use the non-existent province code 00.

Modes
  full   Initial dataset.
  delta  One incremental batch ("the latest weekly bulletin"): new nodes, new relationships and terminations
         that close existing relationships (updates). Needs the output of `full` in the same --out folder.

Output (under --out, default ./data)
  csv/      CSV files with a normal header row. Used by LOAD CSV and by python/load_csv.py
  admin/    CSV in neo4j-admin format: separate header files and data files without a header row
  parquet/  Only with --parquet. Used by the Parquet examples
  Each folder gets a delta/ subfolder after running `delta`.

The generator is deterministic (fixed seed): running it again reproduces the same files.

Examples
  python generate_data.py full  --nodes 10000 --parquet
  python generate_data.py delta --new-nodes 500 --terminations 1000 --parquet
"""
import argparse
import csv
import json
import os
from datetime import date, timedelta

import numpy as np

EPOCH = date(1970, 1, 1)
DATE_START, DATE_END = date(2009, 1, 1), date(2026, 11, 30)     # BORME digital era
DELTA_START, DELTA_END = date(2026, 12, 1), date(2026, 12, 8)   # the "latest week"

FIRST_NAMES = ["María", "Antonio", "José", "Manuel", "Carmen", "Francisco", "Juan", "Ana", "David", "Laura",
               "Javier", "Isabel", "Miguel", "Marta", "Carlos", "Elena", "Pedro", "Lucía", "Jesús", "Pilar",
               "Alberto", "Rosa", "Rafael", "Cristina", "Luis", "Paula", "Sergio", "Sara", "Ángel", "Beatriz",
               "Fernando", "Teresa", "Pablo", "Raquel", "Jorge", "Nuria", "Álvaro", "Silvia", "Andrés", "Inés"]
SURNAMES = ["García", "Rodríguez", "González", "Fernández", "López", "Martínez", "Sánchez", "Pérez", "Gómez",
            "Martín", "Jiménez", "Ruiz", "Hernández", "Díaz", "Moreno", "Álvarez", "Muñoz", "Romero", "Alonso",
            "Gutiérrez", "Navarro", "Torres", "Domínguez", "Vázquez", "Ramos", "Gil", "Ramírez", "Serrano",
            "Blanco", "Molina", "Morales", "Suárez", "Ortega", "Delgado", "Castro", "Ortiz", "Rubio", "Marín"]
WORDS_1 = ["Inversiones", "Gestión", "Desarrollos", "Construcciones", "Servicios", "Promociones", "Consultoría",
           "Tecnologías", "Inmobiliaria", "Participaciones", "Capital", "Energías", "Logística", "Alimentación",
           "Financiera", "Patrimonial", "Industrias", "Transportes", "Comunicación", "Proyectos"]
WORDS_2 = ["Iberia", "Mediterráneo", "Castilla", "Levante", "Norte", "Atlántico", "Alfa", "Delta", "Orión", "Cantábrico",
           "Meridiano", "Horizonte", "Ibérica", "del Sur", "Central", "Cuenca", "Sierra", "Ribera", "Costa", "Aurora"]
LEGAL_FORMS, LEGAL_FORMS_P = ["S.L.", "S.A.", "S.L.U.", "S.A.U."], [0.55, 0.20, 0.20, 0.05]
PROVINCES = [("Madrid", 28), ("Barcelona", 8), ("Valencia", 46), ("Sevilla", 41), ("Málaga", 29), ("Alicante", 3),
             ("Bizkaia", 48), ("A Coruña", 15), ("Zaragoza", 50), ("Murcia", 30), ("Illes Balears", 7),
             ("Las Palmas", 35), ("Asturias", 33), ("Cantabria", 39), ("Navarra", 31), ("Granada", 18),
             ("Cádiz", 11), ("Pontevedra", 36), ("Tarragona", 43), ("Girona", 17)]

# Roles (the values are Spanish registry terms), their numeric code (GDS only keeps numbers) and base cost
# (lower cost = stronger link).
ROLES = ["ADMINISTRADOR_UNICO", "ADMINISTRADOR_SOLIDARIO", "ADMINISTRADOR_MANCOMUNADO", "CONSEJERO",
         "PRESIDENTE", "SECRETARIO", "APODERADO", "LIQUIDADOR", "SOCIO_UNICO"]
ROLES_P = [0.18, 0.10, 0.05, 0.14, 0.07, 0.07, 0.17, 0.02, 0.20]
BASE_COST = [1.0, 1.2, 1.3, 1.5, 1.5, 2.0, 2.5, 2.5, 1.0]
SOURCES = ["BORME", "INTERNAL_REGISTRY"]    # source_code = index + 1
SOURCES_P = [0.85, 0.15]

ENTITY_COLS = ["entity_id", "name", "kind", "tax_id", "legal_form", "province", "incorporation_date", "degree"]
REL_COLS = ["start_id", "end_id", "rel_id", "role", "role_code", "source", "source_code", "start_date",
            "start_epoch_day", "end_date", "active", "base_cost", "evidence_ref"]
TERMINATION_COLS = ["rel_id", "end_date", "evidence_ref"]

# neo4j-admin headers (one row; the Parquet example adds a second row with the column names)
ENTITY_HEADER = ["entity_id:ID(Ent)", "name", "kind", "tax_id", "legal_form", "province",
                 "incorporation_date:date", "degree:long", ":LABEL"]
REL_HEADER = [":START_ID(Ent)", ":END_ID(Ent)", "rel_id:long", "role", "role_code:long", "source",
              "source_code:long", "start_date:date", "start_epoch_day:long", "end_date:date", "active:long",
              "base_cost:double", "evidence_ref"]


def eid(i):
    return f"E{i:09d}"


def epoch_day(d):
    return (d - EPOCH).days


def from_epoch_day(n):
    return EPOCH + timedelta(days=int(n))


# ----------------------------------------------------------------------------- generation
def make_entities(rng, start, count):
    ids = [eid(i) for i in range(start, start + count)]
    is_company = rng.random(count) < 0.4
    name, tax_id, legal_form, province, incorporated = [], [], [], [], []
    for k in range(count):
        if is_company[k]:
            form = rng.choice(LEGAL_FORMS, p=LEGAL_FORMS_P)
            name.append(f"{rng.choice(WORDS_1)} {rng.choice(WORDS_2)} {form}")
            tax_id.append(f"{'A' if form.startswith('S.A') else 'B'}00{rng.integers(0, 100000):05d}{rng.integers(0, 10)}")
            legal_form.append(form)
            province.append(PROVINCES[rng.integers(0, len(PROVINCES))][0])
            incorporated.append(date(1985, 1, 1) + timedelta(days=int(rng.integers(0, 14000))))
        else:
            name.append(f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)} {rng.choice(SURNAMES)}")
            tax_id.append(None); legal_form.append(None); province.append(None); incorporated.append(None)
    return {"ids": ids, "is_company": is_company, "name": name, "tax_id": tax_id, "legal_form": legal_form,
            "province": province, "incorporated": incorporated}


def pick(rng, pool, n, skew):
    """Pick from pool with a power-law preference for the first elements (this creates the hubs)."""
    return pool[np.minimum((rng.random(n) ** skew * len(pool)).astype(np.int64), len(pool) - 1)]


def make_evidence(fuente_idx, start_days, rel_ids):
    out = []
    for s, d, r in zip(fuente_idx, start_days, rel_ids):
        if s == 0:
            dt = from_epoch_day(d)
            out.append(f"BORME-A-{dt.year}-{dt.timetuple().tm_yday % 250 + 1}-{PROVINCES[r % len(PROVINCES)][1]:02d}/{r}")
        else:
            out.append(f"REG-INT-{r:09d}")
    return out


def make_rels(rng, n, start_idx, end_idx, rel_id_start, d0, d1, active_p=0.75):
    """start_idx / end_idx: integer arrays of node positions (already skew-picked by the caller)."""
    role_idx = rng.choice(len(ROLES), n, p=ROLES_P)
    source_idx = rng.choice(len(SOURCES), n, p=SOURCES_P)
    start_days = rng.integers(epoch_day(d0), epoch_day(d1) + 1, n)
    rel_id = np.arange(rel_id_start, rel_id_start + n, dtype=np.int64)
    active = (rng.random(n) < active_p).astype(np.int64)
    span = rng.integers(30, 3000, n)
    end_days = np.maximum(np.minimum(start_days + span, epoch_day(d1)), start_days)
    return {"start": start_idx, "end": end_idx, "role_idx": role_idx, "source_idx": source_idx,
            "start_days": start_days, "rel_id": rel_id, "active": active, "end_days": end_days}


def rel_rows(r, id_of):
    cost = np.array(BASE_COST)[r["role_idx"]]
    return {
        "start_id": [id_of(i) for i in r["start"]], "end_id": [id_of(i) for i in r["end"]],
        "rel_id": [int(x) for x in r["rel_id"]],
        "role": [ROLES[i] for i in r["role_idx"]], "role_code": [int(i) + 1 for i in r["role_idx"]],
        "source": [SOURCES[i] for i in r["source_idx"]], "source_code": [int(i) + 1 for i in r["source_idx"]],
        "start_date": [from_epoch_day(d) for d in r["start_days"]],
        "start_epoch_day": [int(d) for d in r["start_days"]],
        "end_date": [from_epoch_day(f) if a == 0 else None for f, a in zip(r["end_days"], r["active"])],
        "active": [int(a) for a in r["active"]], "base_cost": [float(c) for c in cost],
        "evidence_ref": make_evidence(r["source_idx"], r["start_days"], r["rel_id"]),
    }


def entity_rows(e, degree):
    return {"entity_id": e["ids"], "name": e["name"],
            "kind": ["COMPANY" if c else "PERSON" for c in e["is_company"]],
            "tax_id": e["tax_id"], "legal_form": e["legal_form"], "province": e["province"],
            "incorporation_date": e["incorporated"], "degree": [int(x) for x in degree]}


# ----------------------------------------------------------------------------- writers
def cell(v):
    if v is None:
        return ""
    if isinstance(v, date):
        return v.isoformat()
    return v


def write_csv(path, cols, table, header=None, labels=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if header:
            w.writerow(header)
        rows = zip(*[table[c] for c in cols])
        if labels is None:
            w.writerows([cell(v) for v in row] for row in rows)
        else:
            w.writerows([cell(v) for v in row] + [lab] for row, lab in zip(rows, labels))


def write_header(path, header):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow(header)


def write_parquet(path, table, kinds):
    import pyarrow as pa
    import pyarrow.parquet as pq
    os.makedirs(os.path.dirname(path), exist_ok=True)
    types = {"s": pa.string(), "i": pa.int64(), "f": pa.float64(), "d": pa.date32()}
    pq.write_table(pa.table({c: pa.array(table[c], types[kinds[c]]) for c in table}), path, compression="zstd")


ENTITY_KINDS = {"entity_id": "s", "name": "s", "kind": "s", "tax_id": "s", "legal_form": "s", "province": "s",
                "incorporation_date": "d", "degree": "i", "label": "s"}
REL_KINDS = {"start_id": "s", "end_id": "s", "rel_id": "i", "role": "s", "role_code": "i", "source": "s",
             "source_code": "i", "start_date": "d", "start_epoch_day": "i", "end_date": "d", "active": "i",
             "base_cost": "f", "evidence_ref": "s"}
TERMINATION_KINDS = {"rel_id": "i", "end_date": "d", "evidence_ref": "s"}


def emit(out, sub, entities, rels, terminations, parquet):
    """sub = '' for the full set, 'delta' for the incremental one."""
    labels = ["Entity;Company" if k == "COMPANY" else "Entity;Person" for k in entities["kind"]]
    suffix = "_delta" if sub else ""
    folder = lambda kind: os.path.join(out, kind, sub) if sub else os.path.join(out, kind)
    # 1) plain CSV with a header row
    write_csv(os.path.join(folder("csv"), f"entities{suffix}.csv"), ENTITY_COLS, entities, header=ENTITY_COLS)
    write_csv(os.path.join(folder("csv"), f"relationships{suffix}.csv"), REL_COLS, rels, header=REL_COLS)
    if terminations:
        write_csv(os.path.join(folder("csv"), f"terminations{suffix}.csv"), TERMINATION_COLS, terminations,
                  header=TERMINATION_COLS)
    # 2) neo4j-admin format: header file + headerless data file (+ :LABEL column for nodes)
    write_header(os.path.join(folder("admin"), "entities-header.csv"), ENTITY_HEADER)
    write_header(os.path.join(folder("admin"), "relationships-header.csv"), REL_HEADER)
    write_csv(os.path.join(folder("admin"), f"entities{suffix}.csv"), ENTITY_COLS, entities, labels=labels)
    write_csv(os.path.join(folder("admin"), f"relationships{suffix}.csv"), REL_COLS, rels)
    # 3) Parquet (optional)
    if parquet:
        write_parquet(os.path.join(folder("parquet"), f"entities{suffix}.parquet"),
                      {**entities, "label": labels}, ENTITY_KINDS)
        write_parquet(os.path.join(folder("parquet"), f"relationships{suffix}.parquet"), rels, REL_KINDS)
        if terminations:
            write_parquet(os.path.join(folder("parquet"), f"terminations{suffix}.parquet"), terminations,
                          TERMINATION_KINDS)


# ----------------------------------------------------------------------------- modes
def cmd_full(a):
    rng = np.random.default_rng(a.seed)
    n = a.nodes
    ents = make_entities(rng, 0, n)
    persons = np.where(~ents["is_company"])[0]
    companies = np.where(ents["is_company"])[0]
    n_rels = n * a.avg_rels

    role_draw = rng.choice(len(ROLES), n_rels, p=ROLES_P)            # decides who the start node is
    is_owner = role_draw == len(ROLES) - 1                           # SOCIO_UNICO (sole shareholder)
    start_is_company = np.where(is_owner, rng.random(n_rels) < 0.7, rng.random(n_rels) < 0.1)
    start = np.where(start_is_company, pick(rng, companies, n_rels, a.skew), pick(rng, persons, n_rels, a.skew))
    end = pick(rng, companies, n_rels, 2.0)
    n_noise = int(n_rels * 0.002)                                    # self-references (known noise)
    noise_ix = rng.choice(n_rels, n_noise, replace=False)
    start[noise_ix] = end[noise_ix]

    r = make_rels(rng, n_rels, start, end, 1, DATE_START, DATE_END)
    r["role_idx"] = role_draw                                        # keep the role consistent with the start node
    degree = np.bincount(start, minlength=n) + np.bincount(end, minlength=n)
    emit(a.out, "", entity_rows(ents, degree), rel_rows(r, eid), None, a.parquet)
    with open(os.path.join(a.out, "meta.json"), "w") as fh:
        json.dump({"nodes": n, "rels": n_rels, "avg_rels": a.avg_rels, "seed": a.seed}, fh)
    print(f"full: {n:,} nodes ({len(persons):,} persons, {len(companies):,} companies), {n_rels:,} relationships, "
          f"max degree {int(degree.max()):,} ({eid(int(degree.argmax()))}) -> {a.out}/")


def read_csv_cols(path, cols):
    with open(path, newline="", encoding="utf-8") as fh:
        return [[row[c] for c in cols] for row in csv.DictReader(fh)]


def cmd_delta(a):
    with open(os.path.join(a.out, "meta.json")) as fh:
        meta = json.load(fh)
    rng = np.random.default_rng(meta["seed"] + 1)
    base_n, base_r = meta["nodes"], meta["rels"]
    old = read_csv_cols(os.path.join(a.out, "csv", "entities.csv"), ["entity_id", "kind"])
    old_companies = np.array([i for i, (_, k) in enumerate(old) if k == "COMPANY"])
    old_persons = np.array([i for i, (_, k) in enumerate(old) if k == "PERSON"])

    new = make_entities(rng, base_n, a.new_nodes)
    new_idx = np.arange(base_n, base_n + a.new_nodes)
    new_companies, new_persons = new_idx[new["is_company"]], new_idx[~new["is_company"]]
    all_companies = np.concatenate([old_companies, new_companies])

    # (1) every new node gets at least one link; (2) extra relationships between old and new nodes (they touch old hubs)
    first_start = np.where(new["is_company"], pick(rng, old_persons, a.new_nodes, 3.0), new_idx)
    first_end = np.where(new["is_company"], new_idx, pick(rng, old_companies, a.new_nodes, 2.0))
    extra = a.new_nodes * max(a.avg_rels - 1, 0)
    extra_start = np.concatenate([pick(rng, old_persons, extra // 2, 3.0),
                                  pick(rng, np.concatenate([old_persons, new_persons]), extra - extra // 2, 3.0)])
    extra_end = pick(rng, all_companies, extra, 2.0)
    start, end = np.concatenate([first_start, extra_start]), np.concatenate([first_end, extra_end])
    r = make_rels(rng, len(start), start, end, base_r + 1, DELTA_START, DELTA_END, active_p=1.0)

    names = [o[0] for o in old] + new["ids"]
    zero_degree = np.zeros(a.new_nodes, dtype=np.int64)               # unknown until loaded: recompute afterwards
    emit(a.out, "delta", entity_rows(new, zero_degree), rel_rows(r, lambda i: names[i]), None, a.parquet)

    # terminations: close existing relationships that are still active (updates, not inserts)
    old_rels = read_csv_cols(os.path.join(a.out, "csv", "relationships.csv"), ["rel_id", "active", "start_epoch_day"])
    live = [(int(x[0]), int(x[2])) for x in old_rels if x[1] == "1"]
    chosen = rng.choice(len(live), size=min(a.terminations, len(live)), replace=False)
    t_rel = [live[i][0] for i in chosen]
    t_end = [from_epoch_day(max(live[i][1], epoch_day(DELTA_START)) + int(rng.integers(0, 8))) for i in chosen]
    terminations = {"rel_id": t_rel, "end_date": t_end,
                    "evidence_ref": [f"BORME-A-2026-{240 + int(rng.integers(0, 8))}-28/termination-{x}" for x in t_rel]}
    write_csv(os.path.join(a.out, "csv", "delta", "terminations_delta.csv"), TERMINATION_COLS, terminations,
              header=TERMINATION_COLS)
    if a.parquet:
        write_parquet(os.path.join(a.out, "parquet", "delta", "terminations_delta.parquet"), terminations,
                      TERMINATION_KINDS)
    print(f"delta: {a.new_nodes:,} new nodes, {len(start):,} new relationships, {len(t_rel):,} terminations "
          f"-> {a.out}/*/delta/")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)
    f = sub.add_parser("full")
    f.add_argument("--out", default="data")
    f.add_argument("--nodes", type=int, default=10_000)
    f.add_argument("--avg-rels", type=int, default=18, help="relationships per node")
    f.add_argument("--skew", type=float, default=3.0, help="higher = bigger hubs")
    f.add_argument("--seed", type=int, default=42)
    f.add_argument("--parquet", action="store_true", help="also write Parquet (needs pyarrow)")
    f.set_defaults(fn=cmd_full)
    d = sub.add_parser("delta")
    d.add_argument("--out", default="data")
    d.add_argument("--new-nodes", type=int, default=500)
    d.add_argument("--avg-rels", type=int, default=6, help="new relationships per new node")
    d.add_argument("--terminations", type=int, default=1000, help="existing relationships to close")
    d.add_argument("--parquet", action="store_true")
    d.set_defaults(fn=cmd_delta)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
