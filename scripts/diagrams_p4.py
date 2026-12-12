"""Part IV diagrams: use cases, quote process, data pipeline activity, application design, schema additions,
final reference architecture.   Author: Susan Lin, CSCI-GA.2433-001"""
import os, subprocess, shutil
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
FIG = os.path.join(ROOT, 'out', 'fig'); os.makedirs(FIG, exist_ok=True)
H = 'fontname="Helvetica"'


def render(name, lines, dpi=170):
    open(f'{FIG}/{name}.dot', 'w').write('\n'.join(lines))
    if not shutil.which('dot'): print('  skip', name, '(Graphviz not installed)'); return
    subprocess.run(['dot', '-Tpng', f'-Gdpi={dpi}', f'{FIG}/{name}.dot', '-o', f'{FIG}/{name}.png'], check=True)


def box(name, title, lines, fill, stroke, w=None):
    rows = ''.join(f'<TR><TD ALIGN="LEFT"><FONT POINT-SIZE="10">{l}</FONT></TD></TR>' for l in lines)
    return (f'{name} [shape=plaintext, label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="4" COLOR="{stroke}" BGCOLOR="{fill}" STYLE="ROUNDED">'
            f'<TR><TD><B><FONT COLOR="{stroke}" POINT-SIZE="12">{title}</FONT></B></TD></TR>{rows}</TABLE>>];')


BLUE, PURPLE, GREEN, ORANGE, RED, GREY = ('#EAF2F8', '#2E86C1'), ('#F4ECF7', '#7D3C98'), ('#E9F7EF', '#1E8449'), ('#FEF5E7', '#CA6F1E'), ('#FDEDEC', '#C0392B'), ('#F2F3F4', '#52514e')

# ------------------------------------------------------------------------ 1. UML use case diagram
uc = ['digraph UC {', f'graph [rankdir=LR, nodesep=0.18, ranksep=1.0, {H}, pad=0.2];', f'node [{H}, fontsize=11]; edge [arrowhead=none, color="#52514e"];']
actors = {'cust': 'Customer', 'sales': 'Sales rep', 'mgr': 'Sales manager', 'eng': 'Quality / process\nengineer', 'sched': 'Scheduler\n(every hour)',
          'fab': 'Factory systems\n(MES, prober, CMMS)'}
for k, v in actors.items():
    v = v.replace('\n', '<BR/>')
    uc.append(f'{k} [shape=plaintext, label=<<TABLE BORDER="0"><TR><TD><FONT POINT-SIZE="26">&#9786;</FONT></TD></TR><TR><TD>{v}</TD></TR></TABLE>>];')
uc.append('subgraph cluster_sys { label=<<B>FabSight application + data pipeline</B>>; style="rounded"; color="#7D3C98"; fontcolor="#7D3C98";')
cases = {'u1': 'UC1 Request a quote', 'u2': 'UC2 Check capacity and\nexpected yield (data-driven)', 'u3': 'UC3 Price the quote',
         'u4': 'UC4 Approve and send', 'u5': 'UC5 Accept = work order', 'u6': 'UC6 Track order and lots', 'u7': 'UC7 Quality report',
         'u8': 'UC8 Review a flagged lot\n(hold / measure / release)', 'u9': 'UC9 Confirm or correct\na wafer-map label',
         'u10': 'UC10 Run the data pipeline\n(ingest, score, retrain)', 'u11': 'UC11 Approve a new\nmodel version', 'u12': 'Deliver new data\n(files, lots, notes)'}
for k, v in cases.items():
    fill = '#FEF5E7' if k in ('u8', 'u9', 'u10', 'u11', 'u12') else '#F4ECF7'
    uc.append(f'{k} [shape=ellipse, style=filled, fillcolor="{fill}", color="#7D3C98", label="{v}"];')
uc.append('}')
uc += ['cust -> u1; cust -> u5; cust -> u6; cust -> u7; sales -> u1; sales -> u3; mgr -> u4; eng -> u8; eng -> u9; eng -> u11; sched -> u10; fab -> u12;',
       'u3 -> u2 [style=dashed, arrowhead=open, label=" «include»", fontsize=9];',
       'u12 -> u10 [style=dashed, arrowhead=open, label=" «trigger»", fontsize=9];',
       'u9 -> u10 [style=dashed, arrowhead=open, label=" «feeds re-training»", fontsize=9];', '}']
render('p4_usecase', uc)

# ------------------------------------------------------------------------ 2. quote-to-order process (UML activity)
COL = {'Customer': BLUE, 'System': PURPLE, 'Planning': GREEN, 'Sales': ORANGE, 'Model C': RED}
def act(k, who, t):
    f, c = COL[who]
    return f'{k} [shape=box, style="rounded,filled", fillcolor="{f}", color="{c}", label=<<FONT POINT-SIZE="8" COLOR="{c}"><B>{who.upper()}</B></FONT><BR/>{t}>];'
def dec(k, t): return f'{k} [shape=diamond, style=filled, fillcolor="white", color="#52514e", label="{t}", fontsize=9];'
pr = ['digraph P {', f'graph [rankdir=LR, nodesep=0.35, ranksep=0.3, {H}, pad=0.2];',
      f'node [{H}, fontsize=10]; edge [color="#52514e", arrowsize=0.7, fontsize=9, {H}];',
      'start [shape=circle, label="", width=0.22, style=filled, fillcolor="#1E8449"];',
      act('c1', 'Sales', 'Enter quote request<BR/>(customer, product,<BR/>wafers, due date)'),
      act('s2', 'System', 'Recent sort yield<BR/>(mv_weekly_quality)'),
      act('m1', 'Model C', 'Share of recent lots<BR/>flagged as unusual<BR/>→ yield risk adjustment'),
      dec('pd', 'Capacity\\nOK?'), act('p1', 'Planning', 'Propose a<BR/>new due date'),
      act('a1', 'Sales', 'Price = wafer cost x<BR/>(1 + margin) x 90% /<BR/>expected yield'),
      dec('ad', 'Manager\\napproves?'), act('a2', 'Sales', 'Send quote<BR/>(valid 30 days)'),
      dec('cd', 'Customer\\naccepts?'), act('s5', 'System', 'Create WorkOrder<BR/>(QuoteID link)'),
      act('s6', 'System', 'New lots linked to the<BR/>order; track yield + risk'),
      'endn [shape=doublecircle, label="", width=0.18, style=filled, fillcolor="#C0392B"];',
      'endx [shape=doublecircle, label="", width=0.18, style=filled, fillcolor="#C0392B"];',
      'start -> c1 -> s2 -> m1 -> pd; pd -> a1 [label="yes"]; pd -> p1 [label="no"]; p1 -> a1;',
      'a1 -> ad; ad -> a2 [label="yes"]; ad -> a1 [label="no: re-price", constraint=false];',
      'a2 -> cd; cd -> s5 [label="yes"]; cd -> endx [label="no"]; s5 -> s6 -> endn;', '}']
render('p4_quote_process', pr)

# ------------------------------------------------------------------------ 3. data pipeline (UML activity)
pp = ['digraph PL {', f'graph [rankdir=TB, nodesep=0.3, ranksep=0.28, {H}, pad=0.2];',
      f'node [{H}, fontsize=10, shape=box, style="rounded,filled", fillcolor="#F4ECF7", color="#7D3C98"]; edge [color="#52514e", arrowsize=0.7, fontsize=9, {H}];',
      'start [shape=circle, label="", width=0.22, fillcolor="#1E8449", color="#1E8449"];',
      'i [label="1 INGEST  new files in lake/landing/\\n(prober wafer maps, CMMS repair notes)"];',
      'q [shape=diamond, fillcolor=white, color="#52514e", label="2 QUALITY\\nchecks pass?", fontsize=9];',
      'qx [label="move to quarantine/ + reason\\nWARN event in PipelineEvent", fillcolor="#FDEDEC", color="#C0392B"];',
      'c [label="3 CURATE  raw copy + catalog row (checksum, PII flag)\\ncurated copy (PNG / note without names) + lineage\\nODS rows (WaferMap, MaintenanceEvent, sort yield)"];',
      's [label="4 SCORE with the ACTIVE models\\nA labels new maps · C scores new lots · B tags new notes\\n(write-back to the ODS with the model version)"];',
      'r [shape=diamond, fillcolor=white, color="#52514e", label="6 RE-TRAIN\\nrule met?", fontsize=9];',
      't [label="train candidate on external + FabSight data\\nevaluate candidate AND active model on the same test set", fillcolor="#FEF5E7", color="#CA6F1E"];',
      'b [shape=diamond, fillcolor=white, color="#52514e", label="better and\\nchecks pass?", fontsize=9];',
      'p [label="promote: candidate ACTIVE, old RETIRED\\nre-score unreviewed data · AuditLog", fillcolor="#E9F7EF", color="#1E8449"];',
      'k [label="keep active model\\ncandidate waits for an engineer\\n(or REJECTED)", fillcolor="#FDEDEC", color="#C0392B"];',
      'f [label="5 REFRESH materialized views\\n(lot summary, weekly quality, lot review)"];',
      'endn [shape=doublecircle, label="", width=0.18, fillcolor="#C0392B", color="#C0392B"];',
      'start -> i -> q; q -> c [label=" yes"]; q -> qx [label=" no"]; qx -> c [style=dashed, label=" other files"];',
      'c -> s -> r; r -> t [label=" yes"]; r -> f [label=" no"]; t -> b; b -> p [label=" yes"]; b -> k [label=" no"]; p -> f; k -> f; f -> endn;', '}']
render('p4_pipeline', pp)

# ------------------------------------------------------------------------ 4. application design (components and layers)
ad = ['digraph AD {', f'graph [rankdir=LR, nodesep=0.35, ranksep=0.6, {H}, pad=0.2, compound=true];',
      f'node [{H}]; edge [color="#52514e", arrowsize=0.7, {H}, fontsize=9];',
      'subgraph cluster_ui { label=<<B>Presentation – Streamlit (app/streamlit_app.py)</B>>; style="rounded,dashed"; color="#2E86C1";',
      box('ui', 'Pages', ['Dashboard', 'Quotes &amp; orders (UC1-UC7)', 'Lot risk review (UC8)', 'Wafer-map review (UC9)',
                          'Pipeline &amp; models (UC10, UC11)', 'Audit log'], *BLUE), '}',
      'subgraph cluster_dm { label=<<B>Data-driven module (fabsight/)</B>>; style="rounded,dashed"; color="#CA6F1E";',
      box('pl', 'pipeline.py', ['ingest · quality · curate', 'score · refresh', 'retrain rules · promote', 'run log'], *ORANGE),
      box('ml', 'ml.py', ['A random forest', 'B TF-IDF + K-means', 'C isolation forest'], *ORANGE), '}',
      'subgraph cluster_orm { label=<<B>Data access – SQLAlchemy ORM (fabsight/orm.py)</B>>; style="rounded,dashed"; color="#7D3C98";',
      box('orm', 'Mapped classes + Session', ['Quote, WorkOrder, Lot, WaferMap, ...', 'MLModel, LotRiskScore', 'PipelineRun, AuditLog',
                                            'LotReview, WeeklyQuality (views)', 'selectinload / joinedload, bulk insert'], *PURPLE), '}',
      'subgraph cluster_st { label=<<B>Storage</B>>; style="rounded,dashed"; color="#1E8449";',
      box('db', 'PostgreSQL ODS (Cloud SQL)', ['tables + partitions + indexes', 'materialized views'], *GREEN),
      box('lake', 'Data lake (Cloud Storage)', ['landing / raw / curated', 'consumption (features, models)', 'quarantine'], *GREEN), '}',
      box('src', 'Factory systems', ['MES/FDC (simulated)', 'prober files, CMMS notes'], *GREY),
      box('gcp', 'BigQuery + BigQuery ML', ['lin_p4_bigquery.sql'], *GREY),
      'ui -> orm [label="reads / writes"]; ui -> pl [label="run, approve"]; pl -> ml; pl -> orm; orm -> db [label="SQL"];',
      'pl -> lake [label="files + catalog"]; ml -> lake [label="model files", style=dashed]; src -> lake [label="files"]; src -> db [label="lots, runs"];',
      'lake -> gcp [label="export", style=dashed]; db -> gcp [style=dashed];', '}']
render('p4_app_design', ad)

# ------------------------------------------------------------------------ 5. schema additions of Part IV (ER excerpt)
def ent(n, cols, color):
    rows = ''.join(f'<TR><TD ALIGN="LEFT"><FONT POINT-SIZE="9">{c}</FONT></TD></TR>' for c in cols)
    return (f'{n} [shape=plaintext, label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" COLOR="{color[1]}" BGCOLOR="{color[0]}">'
            f'<TR><TD BGCOLOR="{color[1]}"><B><FONT COLOR="white" POINT-SIZE="10">{n}</FONT></B></TD></TR>{rows}</TABLE>>];')
NEW, OLD = ORANGE, ('#F2F3F4', '#898781')
er = ['digraph ER {', f'graph [rankdir=LR, nodesep=0.3, ranksep=0.7, {H}, pad=0.2];', f'node [{H}]; edge [color="#52514e", arrowsize=0.6, fontsize=8, {H}];',
      ent('Quote', ['<B>QuoteID</B> PK', 'CustomerID FK, ProductID FK', 'WaferQty, RequestedDueDate', 'ExpectedYieldPct, <I>RiskAdjustPct</I>', 'PricePerWafer, Status', 'ApprovedBy FK, ValidUntil, <I>DecidedAt</I>'], NEW),
      ent('WorkOrder', ['<B>WorkOrderID</B> PK', '... ', 'QuoteID FK'], OLD),
      ent('MLModel', ['<B>ModelID</B> PK', 'ModelName, ModelVersion', 'Purpose (+ NOTE_TOPIC)', 'MetricsJSON, ApprovedBy', '<I>Status</I> (CANDIDATE / ACTIVE / ...)', '<I>ParentModelID</I> FK', '<I>ArtifactObjectID</I> FK', '<I>TrainReason, PromotedAt</I>'], NEW),
      ent('LotRiskScore', ['<B>LotID, ModelID</B> PK', 'RiskScore, TopSensors, ActionTaken', '<I>ReviewDecision, ReviewedBy, ReviewedAt</I>'], NEW),
      ent('WaferMap', ['<B>WaferMapID</B> PK', 'PatternCode, LabelSource', '<I>LabelModelID</I> FK', '<I>ReviewedBy, ReviewedAt</I>'], NEW),
      ent('MaintenanceEvent', ['<B>MaintEventID</B> PK', 'LogObjectID FK', '<I>SymptomTopic, TopicModelID</I> FK'], NEW),
      ent('DataLakeObject', ['<B>ObjectID</B> PK', 'ObjectURI, Zone, Checksum', 'ContainsPII, DerivedFromObjectID'], OLD),
      ent('PipelineRun', ['<B>PipelineRunID</B> PK', 'StartedAt, FinishedAt, TriggeredBy', 'FilesFound / Loaded / Rejected', 'MapsLabeled, LotsScored, NotesTagged', 'ModelsTrained, Status'], NEW),
      ent('PipelineEvent', ['<B>EventID</B> PK', 'PipelineRunID FK', 'At, Level, Step, Message'], NEW),
      ent('AuditLog', ['<B>AuditID</B> PK', 'At, EmployeeID FK', 'Action, EntityType, EntityID', 'Detail'], NEW),
      ent('mv_lot_review', ['materialized view (denormalized)', 'lot + yield + latest risk score', '+ review decision'], ('#E9F7EF', '#1E8449')),
      'Quote -> WorkOrder [label="becomes"]; MLModel -> LotRiskScore [label="scores"]; MLModel -> WaferMap [label="labels"];',
      'MLModel -> MaintenanceEvent [label="tags"]; MLModel -> DataLakeObject [label="artifact,\\ntraining data"]; MLModel -> MLModel [label="retrained from"];',
      'PipelineRun -> PipelineEvent [label="logs"]; LotRiskScore -> mv_lot_review [style=dashed];', '}']
render('p4_schema_additions', er)

# ------------------------------------------------------------------------ 6. final end-to-end reference architecture
ar = ['digraph A {', f'graph [rankdir=LR, nodesep=0.3, ranksep=0.5, {H}, pad=0.2];', f'node [{H}]; edge [color="#52514e", arrowsize=0.7, {H}, fontsize=9];',
      'subgraph cluster_src { label=<<B>Sources (business)</B>>; style="rounded,dashed"; color="#898781";',
      box('mes', 'MES / FDC', ['lots, runs, tool sensors'], *BLUE), box('prb', 'Prober', ['wafer-map files'], *BLUE),
      box('cmms', 'CMMS', ['repair notes (PII)'], *BLUE), box('ext', 'External data', ['SECOM, WM-811K'], *BLUE), '}',
      'subgraph cluster_lake { label=<<B>Data lake – Cloud Storage (Data)</B>>; style="rounded,dashed"; color="#1E8449";',
      box('lake', 'landing → raw → curated → consumption', ['quarantine for bad files', 'catalog + lineage = DataLakeObject', 'external zone (training only)'], *GREEN), '}',
      'subgraph cluster_pl { label=<<B>Data-driven module (Knowledge)</B>>; style="rounded,dashed"; color="#CA6F1E";',
      box('pl', 'Pipeline (hourly)', ['quality checks, curate', 'score with ACTIVE models', 'retrain rules, champion/challenger'], *ORANGE),
      box('reg', 'Model registry', ['MLModel versions, metrics,', 'artifact + training data links'], *ORANGE), '}',
      'subgraph cluster_ods { label=<<B>ODS – Cloud SQL PostgreSQL (Information)</B>>; style="rounded,dashed"; color="#7D3C98";',
      box('ods', 'OLTP / ODS', ['partitioned SensorReading, indexes', 'Quote → WorkOrder → Lot', 'LotRiskScore, WaferMap labels', 'materialized views (read models)',
                                'PipelineRun, AuditLog'], *PURPLE), '}',
      'subgraph cluster_app { label=<<B>Application + people (Wisdom)</B>>; style="rounded,dashed"; color="#C0392B";',
      box('app', 'Streamlit app (SQLAlchemy ORM)', ['quote-to-order', 'lot risk + wafer-map review', 'pipeline &amp; model approval'], *RED),
      box('ppl', 'Sales, engineers', ['decide; model only advises'], *RED), '}',
      box('bq', 'BigQuery + BQML', ['DW, partitioned / clustered', 'K-means anomaly check'], *GREY),
      'mes -> ods; prb -> lake [label="files"]; cmms -> lake [label="files"]; ext -> lake [label="raw/external"];',
      'lake -> pl; pl -> lake [label="curated, features,\\nmodel files", style=dashed]; pl -> ods [label="rows, labels, scores"]; pl -> reg; reg -> ods [style=dashed];',
      'ods -> app; app -> ods; app -> ppl [dir=both]; ods -> pl [label="feedback →\\nretraining", style=dashed, constraint=false];',
      'lake -> bq [style=dashed]; ods -> bq [style=dashed];', '}']
render('p4_architecture', ar)
print('ok')
