"""Generate DDL (PostgreSQL), DBML (dbdiagram.io) and Graphviz ER diagram for stage 1 or 2.
usage: python3 gen.py <stage> <outdir> <prefix>      Author: Susan Lin"""
import sys, os, html, subprocess, shutil
sys.path.insert(0, os.path.dirname(__file__))
from model import entities, AREAS

stage, OUT, PFX = int(sys.argv[1]), sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
ES = entities(stage)
def T(x): return x if isinstance(x, tuple) else (x,)
def low(s): return s.lower()

# ---------------- DDL ----------------
title = 'Conceptual model (Part I level)' if stage == 1 else 'Optimized logical schema (Part II)'
ddl = [f'-- FabSight - semiconductor fab data model - {title}',
       '-- Author: Susan Lin, Database Systems CSCI-GA.2433-001',
       '-- Target: PostgreSQL 15+ (Google Cloud SQL for PostgreSQL). Generated from scripts/model.py.', '']
if stage == 2:
    ddl += ['CREATE SCHEMA IF NOT EXISTS ods;', 'SET search_path TO ods;', '']
fk_lines, ix_lines = [], []
for e in ES:
    lines = []
    for n, t, f, d in e['cols']:
        if 'D' in f: null = " NOT NULL DEFAULT ''"
        elif 'N' in f and 'P' not in f: null = ''
        else: null = ' NOT NULL'
        lines.append(f'    {n:<24} {t}{null}')
    pk = [c[0] for c in e['cols'] if 'P' in c[2]]
    lines.append(f'    CONSTRAINT pk_{low(e["name"])} PRIMARY KEY ({", ".join(pk)})')
    ak = [c[0] for c in e['cols'] if 'A' in c[2]]
    if ak: lines.append(f'    CONSTRAINT ak_{low(e["name"])} UNIQUE ({", ".join(ak)})')
    for i, c in enumerate(e['checks'], 1):
        lines.append(f'    CONSTRAINT ck_{low(e["name"])}_{i} CHECK ({c})')
    ddl.append(f'-- {e["name"]}: {e["desc"]}')
    ddl.append(f'CREATE TABLE {e["name"]} (\n' + ',\n'.join(lines) + '\n);\n')
    for i, fk in enumerate(e['fks'], 1):
        fk_lines.append(f'ALTER TABLE {e["name"]} ADD CONSTRAINT fk_{low(e["name"])}_{i} FOREIGN KEY ({", ".join(T(fk[0]))}) '
                        f'REFERENCES {fk[1]} ({", ".join(T(fk[2]))});')
        pk_lead = pk[:len(T(fk[0]))]
        if stage == 2 and list(T(fk[0])) != pk_lead:
            ix_lines.append(f'CREATE INDEX ix_{low(e["name"])}_{"_".join(low(c) for c in T(fk[0]))} ON {e["name"]} ({", ".join(T(fk[0]))});')
    if stage == 2:
        for name, cols in e['indexes']:
            ix_lines.append(f'CREATE INDEX {low(name)} ON {e["name"]} ({", ".join(cols)});')
ddl += ['-- ===== Foreign keys (added after all tables so creation order does not matter) ====='] + fk_lines
if stage == 2:
    ddl += ['', '-- ===== Indexes (optimization step O13) ====='] + sorted(set(ix_lines))
open(f'{OUT}/{PFX}_schema.sql', 'w').write('\n'.join(ddl) + '\n')

# ---------------- DBML ----------------
db = ['// FabSight - Susan Lin. Paste into https://dbdiagram.io (Import > DBML) to view or edit the diagram', '']
for e in ES:
    db.append(f'Table {e["name"]} [headercolor: {AREAS[e["area"]][2]}] {{')
    pk = [c[0] for c in e['cols'] if 'P' in c[2]]
    for n, t, f, d in e['cols']:
        s = []
        if 'P' in f and len(pk) == 1: s.append('pk')
        s.append('null' if ('N' in f and 'P' not in f) else 'not null')
        s.append(f"note: '{d.replace(chr(39), '')}'")
        db.append(f'  {n} {t.replace(" ", "_")} [{", ".join(s)}]')
    ak = [c[0] for c in e['cols'] if 'A' in c[2]]
    idx = []
    if len(pk) > 1: idx.append(f'    ({", ".join(pk)}) [pk]')
    if ak: idx.append(f'    ({", ".join(ak)}) [unique, name: "ak_{low(e["name"])}"]')
    if idx: db += ['  indexes {'] + idx + ['  }']
    db.append(f"  Note: '{e['desc'].replace(chr(39), '')}'")
    db.append('}\n')
for area, (label, fill, stroke) in AREAS.items():
    names = [e['name'] for e in ES if e['area'] == area]
    if names: db.append(f'TableGroup "{label}" {{\n  ' + '\n  '.join(names) + '\n}\n')
for e in ES:
    for fk in e['fks']:
        c, r = T(fk[0]), T(fk[2])
        l = f'{e["name"]}.({", ".join(c)})' if len(c) > 1 else f'{e["name"]}.{c[0]}'
        rr = f'{fk[1]}.({", ".join(r)})' if len(r) > 1 else f'{fk[1]}.{r[0]}'
        db.append(f'Ref: {l} > {rr}')
open(f'{OUT}/{PFX}_model.dbml', 'w').write('\n'.join(db) + '\n')

# ---------------- DOT ----------------
def esc(s): return html.escape(s)
dot = ['digraph ER {',
       'graph [rankdir=LR, splines=true, nodesep=0.35, ranksep=1.0, pad=0.3, fontname="Helvetica", bgcolor="white", newrank=true];',
       'node [shape=plaintext, fontname="Helvetica"];',
       'edge [fontname="Helvetica", fontsize=9, color="#555555", arrowsize=0.8];']
for area, (label, fill, stroke) in AREAS.items():
    ents = [e for e in ES if e['area'] == area]
    if not ents: continue
    dot.append(f'subgraph cluster_{area} {{ label=<<B>{esc(label)}</B>>; fontsize=16; style="rounded,dashed"; color="{stroke}"; fontcolor="{stroke}";')
    for e in ents:
        fkcols = set()
        for fk in e['fks']: fkcols |= set(T(fk[0]))
        pk = [c for c in e['cols'] if 'P' in c[2]]
        rest = [c for c in e['cols'] if 'P' not in c[2]]
        def row(c):
            tag = (['PK'] if 'P' in c[2] else []) + (['FK'] if c[0] in fkcols else []) + (['AK'] if 'A' in c[2] else [])
            t = f'<FONT POINT-SIZE="9" COLOR="#666666"> {",".join(tag)}</FONT>' if tag else ''
            nm = esc(c[0])
            if 'P' in c[2]: nm = f'<B>{nm}</B>'
            if stage == 1 and 'R' in c[2]: nm = f'<I><FONT COLOR="#999999">{nm}</FONT></I>'
            if stage == 2 and 'L' in c[2]: nm = f'<FONT COLOR="#1E8449"><B>{nm}</B></FONT>'
            return f'<TR><TD ALIGN="LEFT" BALIGN="LEFT">{nm}{t}</TD></TR>'
        ident = any(set(T(fk[0])) <= {c[0] for c in pk} for fk in e['fks'])
        lab = (f'<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" COLOR="{stroke}" BGCOLOR="{fill}" STYLE="{"ROUNDED" if ident else ""}">'
               f'<TR><TD BGCOLOR="{stroke}"><FONT COLOR="white" POINT-SIZE="13"><B>{esc(e["name"])}</B></FONT></TD></TR>'
               f'<TR><TD><TABLE BORDER="0" CELLSPACING="0" CELLPADDING="1">{"".join(row(c) for c in pk)}</TABLE></TD></TR>'
               f'<HR/><TR><TD><TABLE BORDER="0" CELLSPACING="0" CELLPADDING="1">{"".join(row(c) for c in rest)}</TABLE></TD></TR></TABLE>>')
        dot.append(f'"{e["name"]}" [label={lab}];')
    dot.append('}')
for e in ES:
    for fk in e['fks']:
        tail = 'teetee' if fk[4] == '1' else 'teeodot'
        head = {'0..N': 'crowodot', '1..N': 'crowtee'}[fk[5]]
        dot.append(f'"{fk[1]}" -> "{e["name"]}" [dir=both, arrowtail={tail}, arrowhead={head}, style={"solid" if fk[6] else "dashed"}, xlabel="{esc(fk[3])}"];')
dot.append('}')
open(f'{OUT}/{PFX}_er.dot', 'w').write('\n'.join(dot) + '\n')
for fmt in (('png', 'pdf', 'svg') if shutil.which('dot') else ()):
    args = ['dot', f'-T{fmt}', f'{OUT}/{PFX}_er.dot', '-o', f'{OUT}/{PFX}_er.{fmt}']
    if fmt == 'png': args.insert(1, '-Gdpi=110')
    subprocess.run(args, check=True)
if not shutil.which('dot'): print('(Graphviz not installed - ER picture skipped)')
print('stage', stage, 'entities', len(ES), 'relationships', sum(len(e['fks']) for e in ES))
