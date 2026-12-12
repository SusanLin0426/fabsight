"""Part III diagrams: use cases, quote-to-order process, refined architecture.   Author: Susan Lin"""
import os, subprocess, shutil
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
FIG = os.path.join(ROOT, 'out', 'fig'); os.makedirs(FIG, exist_ok=True)
def render(name, lines, dpi=170):
    open(f'{FIG}/{name}.dot', 'w').write('\n'.join(lines))
    if not shutil.which('dot'): print('  skip', name, '(Graphviz not installed)'); return
    subprocess.run(['dot', '-Tpng', f'-Gdpi={dpi}', f'{FIG}/{name}.dot', '-o', f'{FIG}/{name}.png'], check=True)

# ---------------- UML use case diagram ----------------
uc = ['digraph UC {', 'graph [rankdir=LR, nodesep=0.25, ranksep=0.9, fontname="Helvetica", pad=0.2];',
      'node [fontname="Helvetica", fontsize=11]; edge [arrowhead=none, color="#52514e"];',
      'node [shape=none, image="", label=""];']
actors = {'cust': 'Customer', 'sales': 'Sales rep', 'mgr': 'Sales manager', 'plan': 'Planning engineer'}
for k, v in actors.items():
    uc.append(f'{k} [shape=plaintext, label=<<TABLE BORDER="0"><TR><TD><FONT POINT-SIZE="26">&#9786;</FONT></TD></TR><TR><TD>{v}</TD></TR></TABLE>>];')
uc.append('subgraph cluster_sys { label=<<B>FabSight Quote &amp; Order application</B>>; style="rounded"; color="#7D3C98"; fontcolor="#7D3C98";')
cases = {'u1': 'UC1 Request a quote', 'u2': 'UC2 Check capacity\nand expected yield', 'u3': 'UC3 Price the quote',
         'u4': 'UC4 Approve and\nsend the quote', 'u5': 'UC5 Accept quote\n= place order', 'u6': 'UC6 Track order\nand lots',
         'u7': 'UC7 Get quality\nreport', 'u8': 'Log in /\nverify customer'}
for k, v in cases.items():
    uc.append(f'{k} [shape=ellipse, style=filled, fillcolor="#F4ECF7", color="#7D3C98", label="{v}"];')
uc.append('}')
uc += ['cust -> u1; cust -> u5; cust -> u6; cust -> u7; sales -> u3; mgr -> u4; plan -> u2;',
       'u1 -> u2 [style=dashed, arrowhead=open, label=" «include»", fontsize=9];',
       'u1 -> u8 [style=dashed, arrowhead=open, label=" «include»", fontsize=9];',
       'u3 -> u2 [style=dashed, arrowhead=open, label=" «include»", fontsize=9];',
       'u5 -> u8 [style=dashed, arrowhead=open, label=" «include»", fontsize=9];', '}']
render('p3_usecase', uc)

# ---------------- process (UML activity diagram, colour = who does the step) ----------------
COL = {'Customer': ('#EAF2F8', '#2E86C1'), 'System': ('#F4ECF7', '#7D3C98'), 'Planning': ('#E8F8F5', '#148F77'), 'Sales': ('#FEF5E7', '#CA6F1E')}
def act(k, who, t):
    f, c = COL[who]
    return f'{k} [shape=box, style="rounded,filled", fillcolor="{f}", color="{c}", label=<<FONT POINT-SIZE="8" COLOR="{c}"><B>{who.upper()}</B></FONT><BR/>{t}>];'
def dec(k, t): return f'{k} [shape=diamond, style=filled, fillcolor="white", color="#52514e", label="{t}", fontsize=9];'
pr = ['digraph P {', 'graph [rankdir=LR, nodesep=0.35, ranksep=0.3, fontname="Helvetica", pad=0.2];',
      'node [fontname="Helvetica", fontsize=10]; edge [color="#52514e", arrowsize=0.7, fontsize=9, fontname="Helvetica"];',
      'start [shape=circle, label="", width=0.22, style=filled, fillcolor="#1E8449"];',
      act('c1', 'Customer', 'Submit quote request<BR/>(product, wafers, due date)'),
      act('s1', 'System', 'Check customer<BR/>and product'),
      act('s2', 'System', 'Read expected yield<BR/>and open capacity'),
      dec('pd', 'Capacity\\nOK?'), act('p1', 'Planning', 'Propose a<BR/>new due date'),
      act('a1', 'Sales', 'Price = wafer cost /<BR/>(dies x expected yield)<BR/>+ margin'),
      dec('ad', 'Manager\\napproves?'), act('a2', 'Sales', 'Send quote<BR/>(valid 30 days)'),
      dec('cd', 'Customer\\naccepts?'), act('c2', 'Customer', 'Accept quote<BR/>(= order)'),
      act('s5', 'System', 'Create WorkOrder,<BR/>plan lots'), act('s6', 'System', 'Track lots, yield,<BR/>quality report'),
      'endn [shape=doublecircle, label="", width=0.18, style=filled, fillcolor="#C0392B"];',
      'endx [shape=doublecircle, label="", width=0.18, style=filled, fillcolor="#C0392B"];',
      'start -> c1 -> s1 -> s2 -> pd; pd -> a1 [label="yes"]; pd -> p1 [label="no"]; p1 -> a1;',
      'a1 -> ad; ad -> a2 [label="yes"]; ad -> a1 [label="no: re-price", constraint=false];',
      'a2 -> cd; cd -> c2 [label="yes"]; cd -> endx [label="no"]; c2 -> s5 -> s6 -> endn;', '}']
render('p3_process', pr)

# ---------------- refined reference architecture ----------------
def box(name, title, lines, fill, stroke):
    rows = ''.join(f'<TR><TD ALIGN="LEFT"><FONT POINT-SIZE="10">{l}</FONT></TD></TR>' for l in lines)
    return (f'{name} [shape=plaintext, label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="4" COLOR="{stroke}" BGCOLOR="{fill}" STYLE="ROUNDED">'
            f'<TR><TD><B><FONT COLOR="{stroke}" POINT-SIZE="12">{title}</FONT></B></TD></TR>{rows}</TABLE>>];')
ar = ['digraph A {', 'graph [rankdir=LR, nodesep=0.3, ranksep=0.5, fontname="Helvetica", pad=0.2];',
      'node [fontname="Helvetica"]; edge [color="#52514e", arrowsize=0.7, fontname="Helvetica", fontsize=9];',
      'subgraph cluster_src { label=<<B>Sources</B>>; style="rounded,dashed"; color="#898781";',
      box('fdc', 'Tool sensors (FDC)', ['streaming, every second'], '#EAF2F8', '#2E86C1'),
      box('mes', 'MES + Quote app', ['lots, runs, orders, quotes'], '#EAF2F8', '#2E86C1'),
      box('prb', 'Prober', ['wafer maps'], '#EAF2F8', '#2E86C1'), box('cmms', 'CMMS', ['repair notes'], '#EAF2F8', '#2E86C1'), '}',
      'subgraph cluster_ing { label=<<B>Ingest</B>>; style="rounded,dashed"; color="#898781";',
      box('ps', 'Pub/Sub + Dataflow', ['stream: SPC check', 'on every reading'], '#F2F3F4', '#52514e'),
      box('bt', 'Batch loads', ['files every hour'], '#F2F3F4', '#52514e'), '}',
      'subgraph cluster_lake { label=<<B>Data lake – Cloud Storage (Data)</B>>; style="rounded,dashed"; color="#1E8449";',
      box('lake', 'raw / curated / consumption', ['+ models/ and predictions/', 'catalog = DataLakeObject'], '#E9F7EF', '#1E8449'), '}',
      'subgraph cluster_ods { label=<<B>ODS – Cloud SQL (Information)</B>>; style="rounded,dashed"; color="#7D3C98";',
      box('ods', 'PostgreSQL (physical design)', ['partitioned SensorReading', 'indexes, clustering', 'materialized views', 'Quote, WorkOrder, LotRiskScore'], '#F4ECF7', '#7D3C98'), '}',
      'subgraph cluster_an { label=<<B>Analytics – BigQuery + Vertex AI (Knowledge)</B>>; style="rounded,dashed"; color="#CA6F1E";',
      box('bq', 'BigQuery DW', ['partitioned by day,', 'clustered by tool'], '#FEF5E7', '#CA6F1E'),
      box('ml', 'ML models', ['A wafer-map classifier', 'B repair-note topics', 'C abnormal-lot detector'], '#FEF5E7', '#CA6F1E'), '}',
      'subgraph cluster_use { label=<<B>Decisions (Wisdom)</B>>; style="rounded,dashed"; color="#C0392B";',
      box('dash', 'Looker Studio', ['yield, topics, alerts'], '#FDEDEC', '#C0392B'),
      box('eng', 'Engineers / Sales', ['hold, repair, quote price'], '#FDEDEC', '#C0392B'), '}',
      'fdc -> ps; mes -> ods [label="CDC"]; prb -> bt; cmms -> bt; ps -> lake; ps -> ods [label="alerts"]; bt -> lake;',
      'lake -> ods [label="load + catalog"]; ods -> bq; lake -> bq [label="external tables"]; bq -> ml; lake -> ml;',
      'ml -> ods [label="labels, scores", style=dashed, constraint=false]; bq -> dash; ml -> dash; dash -> eng; ods -> eng [label="quote app"];', '}']
render('p3_architecture', ar)
print('ok')
