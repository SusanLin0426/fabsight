"""FabSight - end-to-end workflow application (Project Part IV).   Author: Susan Lin, CSCI-GA.2433-001

Run:  streamlit run app/streamlit_app.py
All database work goes through the SQLAlchemy ORM (fabsight/orm.py); the ML insights come from the
data-driven module (fabsight/pipeline.py), which writes its results back into the same ODS.
"""
import os, sys, json, datetime as dt
from decimal import Decimal

import pandas as pd
import streamlit as st
from sqlalchemy import select, func, text, and_
from sqlalchemy.orm import selectinload, joinedload, load_only

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from fabsight.orm import (session, Employee, Customer, Product, Quote, WorkOrder, Lot, LotTestResult, LotRiskScore, ProcessRun,
                          WaferMap, Wafer, MLModel, PipelineRun, PipelineEvent, AuditLog, LotReview, WeeklyQuality, DataLakeObject,
                          MaintenanceEvent, DefectPattern)
from fabsight.config import lake_path, QUARANTINE, RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_NOTES, RETRAIN_MIN_NEW_LOTS
from fabsight import pipeline

st.set_page_config(page_title='FabSight', page_icon='🔬', layout='wide')
WAFER_COST = {'D1B-16G': 3200, 'N176-512G': 2800}     # cost to process one wafer (USD)
MARGIN, REF_YIELD, MONTHLY_CAPACITY = 0.25, 90.0, 6000


@st.cache_resource
def get_session():
    return session()


s = get_session()
s.rollback()                                             # fresh transaction on every page view: always shows what is in the database now


def audit(action, etype, eid, detail):
    s.add(AuditLog(EmployeeID=me.EmployeeID, Action=action, EntityType=etype, EntityID=eid, Detail=detail[:300]))


def df(rows, cols):
    return pd.DataFrame(rows, columns=cols)


# ---------------------------------------------------------------------------------------------------- sidebar
st.sidebar.title('🔬 FabSight')
staff = s.scalars(select(Employee).where(Employee.JobRole.in_(['SALES_REP', 'SALES_MGR', 'PLANNER', 'QUALITY_ENG', 'PROCESS_ENG']))
                  .order_by(Employee.JobRole, Employee.EmployeeID)).all()
names = {e.EmployeeID: f'{e.name} ({e.JobRole})' for e in staff}
me = s.get(Employee, st.sidebar.selectbox('Signed in as', list(names), format_func=names.get))
page = st.sidebar.radio('Page', ['Dashboard', 'Quotes & orders', 'Lot risk review', 'Wafer-map review', 'Pipeline & models', 'Audit log'])
st.sidebar.caption('ODS: PostgreSQL · Lake: gs://fabsight-lake-susan (local mirror) · ORM: SQLAlchemy')


# ==================================================================================================== DASHBOARD
if page == 'Dashboard':
    st.title('Fab quality dashboard')
    last = s.scalar(select(func.max(LotReview.TestTime)))
    wk = last - dt.timedelta(days=7)
    lots7 = s.scalar(select(func.count()).where(LotReview.TestTime > wk))
    fail7 = s.scalar(select(func.count()).where(LotReview.TestTime > wk, LotReview.InlineFail))
    yld7 = s.scalar(select(func.avg(LotReview.SortYieldPct)).where(LotReview.TestTime > wk))
    open_risk = s.scalar(select(func.count()).select_from(LotRiskScore).join(MLModel)
                         .where(MLModel.Status == 'ACTIVE', LotRiskScore.ActionTaken == 'EXTRA_METRO', LotRiskScore.ReviewDecision.is_(None)))
    open_maps = s.scalar(select(func.count()).where(WaferMap.LabelSource == 'MODEL', WaferMap.ReviewedBy.is_(None), WaferMap.LabelConfidence < 0.6))
    c = st.columns(5)
    c[0].metric('Lots tested (last 7 days)', lots7)
    c[1].metric('In-line fail rate', f'{100 * fail7 / max(lots7, 1):.1f}%')
    c[2].metric('Avg wafer-sort yield', f'{yld7:.1f}%' if yld7 else '–')
    c[3].metric('Flagged lots to review', open_risk)
    c[4].metric('Low-confidence maps to review', open_maps)
    st.caption(f'Data up to {last:%Y-%m-%d %H:%M}. Read from materialized views mv_lot_review and mv_weekly_quality (refreshed by the pipeline).')
    wq = df([(w.WeekStart, w.ProductCode, float(w.FailPct), float(w.AvgYield or 0)) for w in s.scalars(select(WeeklyQuality).order_by(WeeklyQuality.WeekStart))],
            ['Week', 'Product', 'Fail %', 'Avg yield %'])
    a, b = st.columns(2)
    a.subheader('Weekly in-line fail rate (%)'); a.line_chart(wq.pivot(index='Week', columns='Product', values='Fail %'))
    b.subheader('Weekly wafer-sort yield (%)'); b.line_chart(wq.pivot(index='Week', columns='Product', values='Avg yield %'))
    st.subheader('Tool / chamber with the highest fail rate (monitored steps)')
    st.dataframe(pd.DataFrame(s.execute(text('SELECT StepName, EquipmentCode, ChamberCode, Runs, FailLots, FailPct FROM ods.mv_tool_step_fail '
                                             'WHERE Runs >= 30 ORDER BY FailPct DESC LIMIT 8')).all(),
                              columns=['Step', 'Tool', 'Chamber', 'Runs', 'Fail lots', 'Fail %']), hide_index=True, width='stretch')
    st.subheader('Repair-note topics (Model B) by down time')
    st.dataframe(pd.DataFrame(s.execute(select(MaintenanceEvent.SymptomTopic, func.count(),
                              func.round(func.sum(func.extract('epoch', MaintenanceEvent.EndTime - MaintenanceEvent.StartTime) / 3600), 1))
                              .where(MaintenanceEvent.EventType != 'PM').group_by(MaintenanceEvent.SymptomTopic).order_by(func.count().desc())).all(),
                              columns=['Topic', 'Unplanned repairs', 'Down hours']), hide_index=True, width='stretch')


# ==================================================================================================== QUOTES & ORDERS
elif page == 'Quotes & orders':
    st.title('Quote-to-order workflow')
    st.caption('UC1 request → UC2 check yield & capacity → UC3 price → UC4 approve & send → UC5 accept = work order → UC6/UC7 track order & quality')
    t1, t2, t3, t4 = st.tabs(['1 · New request', '2 · Price & approve', '3 · Customer response', '4 · Order tracking'])

    with t1:
        with st.form('req'):
            cust = st.selectbox('Customer', s.scalars(select(Customer).order_by(Customer.CustomerName)).all(), format_func=lambda c: f'{c.CustomerName} ({c.Segment})')
            prod = st.selectbox('Product', s.scalars(select(Product)).all(), format_func=lambda p: f'{p.ProductCode} – {p.ProductName}')
            qty = st.number_input('Wafers', min_value=25, max_value=5000, value=500, step=25)
            due = st.date_input('Requested due date', dt.date.today() + dt.timedelta(days=60))
            if st.form_submit_button('Create quote request', disabled=me.JobRole not in ('SALES_REP', 'SALES_MGR')):
                q = Quote(QuoteNumber='TMP', CustomerID=cust.CustomerID, ProductID=prod.ProductID, WaferQty=int(qty), RequestedDueDate=due, Status='REQUESTED')
                s.add(q); s.flush(); q.QuoteNumber = f'Q-2026-{q.QuoteID:04d}'
                audit('QUOTE_REQUESTED', 'Quote', q.QuoteID, f'{cust.CustomerCode} {prod.ProductCode} x{qty}')
                s.commit(); st.success(f'Quote {q.QuoteNumber} created (status REQUESTED)')
        if me.JobRole not in ('SALES_REP', 'SALES_MGR'): st.info('Only sales can create quote requests.')

    with t2:
        qs = s.scalars(select(Quote).options(joinedload(Quote.customer), joinedload(Quote.product))
                       .where(Quote.Status.in_(['REQUESTED', 'PRICED', 'APPROVED'])).order_by(Quote.QuoteID)).all()
        if not qs: st.info('No open quotes.')
        else:
            st.dataframe(df([(q.QuoteNumber, q.customer.CustomerName, q.product.ProductCode, q.WaferQty, q.RequestedDueDate, q.Status,
                              q.PricePerWafer) for q in qs], ['Quote', 'Customer', 'Product', 'Wafers', 'Due', 'Status', 'Price/wafer']),
                         hide_index=True, width='stretch')
            lab = {q.QuoteID: f'{q.QuoteNumber} – {q.customer.CustomerName} – {q.Status}' for q in qs}
            q = s.get(Quote, st.selectbox('Quote', list(lab), format_func=lab.get))     # widgets hold ids; rows come from the session
            # UC2: data-driven inputs - recent yield (materialized view) and model-flagged lot share (insight from Model C)
            since = s.scalar(select(func.max(WeeklyQuality.WeekStart))) - dt.timedelta(weeks=4)
            yld = s.scalar(select(func.avg(WeeklyQuality.AvgYield)).where(WeeklyQuality.ProductCode == q.product.ProductCode, WeeklyQuality.WeekStart >= since))
            n_recent = s.scalar(select(func.count()).where(LotReview.ProductCode == q.product.ProductCode, LotReview.TestTime >= since))
            n_flag = s.scalar(select(func.count()).where(LotReview.ProductCode == q.product.ProductCode, LotReview.TestTime >= since,
                                                         LotReview.ActionTaken == 'EXTRA_METRO'))
            flag_share = n_flag / max(n_recent, 1)
            risk_adj = round(min(10.0, 20 * max(flag_share - 0.10, 0)), 2)          # haircut if more lots than usual are flagged
            exp_yield = round(float(yld or REF_YIELD) - risk_adj, 2)
            backlog = s.scalar(select(func.coalesce(func.sum(WorkOrder.WaferQty), 0)).where(WorkOrder.DueDate >= dt.date.today(), WorkOrder.DueDate <= q.RequestedDueDate))
            months = max((q.RequestedDueDate - dt.date.today()).days / 30, 0.5)
            enough = backlog + q.WaferQty <= MONTHLY_CAPACITY * months
            proposed = None if enough else q.RequestedDueDate + dt.timedelta(days=int(30 * (backlog + q.WaferQty - MONTHLY_CAPACITY * months) / MONTHLY_CAPACITY) + 7)
            price = round(WAFER_COST[q.product.ProductCode] * (1 + MARGIN) * REF_YIELD / exp_yield, 2)
            c = st.columns(4)
            c[0].metric('Recent sort yield (4 wk)', f'{float(yld or 0):.1f}%')
            c[1].metric('Lots flagged by Model C', f'{100 * flag_share:.1f}%', help='share of this product\'s recent lots flagged as unusual')
            c[2].metric('Expected yield used', f'{exp_yield:.1f}%', delta=f'-{risk_adj} risk adj.' if risk_adj else None, delta_color='normal')
            c[3].metric('Price per wafer', f'${price:,.2f}')
            st.caption(f'Price = wafer cost ${WAFER_COST[q.product.ProductCode]:,} × (1 + {MARGIN:.0%} margin) × {REF_YIELD}% / expected yield. '
                       f'Capacity: {backlog:,} wafers already due by {q.RequestedDueDate} + {q.WaferQty:,} requested vs {MONTHLY_CAPACITY:,}/month → '
                       + ('OK' if enough else f'too low, planning proposes {proposed}'))
            b1, b2, b3, b4 = st.columns(4)
            if b1.button('UC3 · Price quote', disabled=q.Status != 'REQUESTED' or me.JobRole not in ('SALES_REP', 'SALES_MGR')):
                q.ExpectedYieldPct, q.RiskAdjustPct, q.PricePerWafer, q.ProposedDueDate, q.Status = exp_yield, risk_adj, price, proposed, 'PRICED'
                audit('QUOTE_PRICED', 'Quote', q.QuoteID, f'${price}/wafer, yield {exp_yield}%'); s.commit(); st.rerun()
            if b2.button('UC4 · Approve', disabled=q.Status != 'PRICED' or me.JobRole != 'SALES_MGR'):
                q.Status, q.ApprovedBy, q.ValidUntil, q.DecidedAt = 'APPROVED', me.EmployeeID, dt.date.today() + dt.timedelta(days=30), dt.datetime.now()
                audit('QUOTE_APPROVED', 'Quote', q.QuoteID, 'valid 30 days'); s.commit(); st.rerun()
            if b3.button('UC4 · Reject (re-price)', disabled=q.Status != 'PRICED' or me.JobRole != 'SALES_MGR'):
                q.Status = 'REQUESTED'; audit('QUOTE_SENT_BACK', 'Quote', q.QuoteID, 'manager asked for a new price'); s.commit(); st.rerun()
            if b4.button('Send to customer', disabled=q.Status != 'APPROVED' or me.JobRole not in ('SALES_REP', 'SALES_MGR')):
                q.Status = 'SENT'; audit('QUOTE_SENT', 'Quote', q.QuoteID, f'sent to {q.customer.CustomerCode}'); s.commit(); st.rerun()
            if me.JobRole != 'SALES_MGR': st.caption('Approval needs a sales manager (sign in as Daniel Park).')

    with t3:
        sent = s.scalars(select(Quote).options(joinedload(Quote.customer), joinedload(Quote.product)).where(Quote.Status == 'SENT')).all()
        if not sent: st.info('No quotes waiting for the customer.')
        for q in sent:
            c = st.columns([4, 1, 1])
            c[0].write(f'**{q.QuoteNumber}** {q.customer.CustomerName} · {q.product.ProductCode} × {q.WaferQty} · ${q.PricePerWafer}/wafer · valid until {q.ValidUntil}')
            if c[1].button('Accept', key=f'a{q.QuoteID}'):
                if q.ValidUntil and q.ValidUntil < dt.date.today():
                    q.Status = 'EXPIRED'; s.commit(); st.warning('Quote expired.'); st.rerun()
                wo = WorkOrder(WorkOrderNumber='TMP', CustomerID=q.CustomerID, ProductID=q.ProductID, WaferQty=q.WaferQty,
                               DueDate=q.ProposedDueDate or q.RequestedDueDate, Priority=5, QuoteID=q.QuoteID)
                s.add(wo); s.flush(); wo.WorkOrderNumber = f'WO-2026-{wo.WorkOrderID:04d}'
                q.Status, q.DecidedAt = 'ACCEPTED', dt.datetime.now()
                audit('QUOTE_ACCEPTED', 'Quote', q.QuoteID, f'work order {wo.WorkOrderNumber} created')
                s.commit(); st.success(f'Work order {wo.WorkOrderNumber} created'); st.rerun()
            if c[2].button('Decline', key=f'd{q.QuoteID}'):
                q.Status, q.DecidedAt = 'DECLINED', dt.datetime.now(); audit('QUOTE_DECLINED', 'Quote', q.QuoteID, 'customer declined'); s.commit(); st.rerun()

    with t4:
        wos = s.scalars(select(WorkOrder).options(joinedload(WorkOrder.customer), joinedload(WorkOrder.quote))
                        .order_by(WorkOrder.QuoteID.is_(None), WorkOrder.WorkOrderID.desc()).limit(40)).all()
        wo = st.selectbox('Work order', wos, format_func=lambda w: f"{w.WorkOrderNumber} – {w.customer.CustomerName if w.customer else 'stock'}"
                          + (f' – from {w.quote.QuoteNumber}' if w.quote else ''))
        # one query for the lots + one for their tests (selectinload) instead of one query per lot (N+1)
        lots = s.scalars(select(Lot).options(selectinload(Lot.tests)).where(Lot.WorkOrderID == wo.WorkOrderID).order_by(Lot.LotID)).all()
        review = {r.LotID: r for r in s.scalars(select(LotReview).where(LotReview.LotID.in_([l.LotID for l in lots])))}
        rows = []
        for l in lots:
            inl = next((t.PassFail for t in l.tests if t.TestType == 'INLINE'), '–')
            srt = next((float(t.YieldPct) for t in l.tests if t.TestType == 'WAFER_SORT'), None)
            r = review.get(l.LotID)
            rows.append((l.LotCode, l.Status, l.WaferCount, inl, srt, float(r.RiskScore) if r and r.RiskScore is not None else None,
                         r.ActionTaken if r else None, r.ReviewDecision if r else None))
        c = st.columns(4)
        c[0].metric('Wafers ordered', wo.WaferQty); c[1].metric('Lots started', len(lots))
        c[2].metric('Due date', str(wo.DueDate)); c[3].metric('Lots failed in-line', sum(1 for r in rows if r[3] == 'FAIL'))
        st.dataframe(df(rows, ['Lot', 'Status', 'Wafers', 'In-line', 'Sort yield %', 'Risk score', 'Model advice', 'Engineer decision']),
                     hide_index=True, width='stretch')
        if not lots: st.info('No lots started yet - new lots are linked to this order when production starts (tools/simulate_new_data.py).')


# ==================================================================================================== LOT RISK REVIEW
elif page == 'Lot risk review':
    st.title('Lot risk review (Model C advises, the engineer decides)')
    q = (select(LotRiskScore).join(MLModel).options(joinedload(LotRiskScore.lot), joinedload(LotRiskScore.model))
         .where(MLModel.Status == 'ACTIVE', LotRiskScore.ActionTaken == 'EXTRA_METRO', LotRiskScore.ReviewDecision.is_(None))
         .order_by(LotRiskScore.RiskScore.desc()))
    items = s.scalars(q.limit(50)).all()
    total = s.scalar(select(func.count()).select_from(q.subquery()))
    st.caption(f'{total} lots flagged by the active model and not reviewed yet (showing the 50 riskiest).')
    if not items: st.success('Nothing to review.')
    else:
        inline = dict(s.execute(select(LotTestResult.LotID, LotTestResult.PassFail).where(
            LotTestResult.TestType == 'INLINE', LotTestResult.LotID.in_([i.LotID for i in items]))).all())
        st.dataframe(df([(i.lot.LotCode, float(i.RiskScore), i.TopSensors, f'{i.model.ModelName} {i.model.ModelVersion}', inline.get(i.LotID), i.ScoredAt)
                         for i in items], ['Lot', 'Risk score', 'Most unusual sensors', 'Model', 'In-line result', 'Scored at']),
                     hide_index=True, width='stretch')
        lab = {(i.LotID, i.ModelID): f'{i.lot.LotCode} (risk {float(i.RiskScore):.2f})' for i in items}
        it = s.get(LotRiskScore, st.selectbox('Lot to review', list(lab), format_func=lab.get))
        lot = s.scalars(select(Lot).options(selectinload(Lot.runs).joinedload(ProcessRun.equipment)).where(Lot.LotID == it.LotID)).one()
        a, b = st.columns([3, 2])
        a.write('**Route history of the lot** (tools used)')
        a.dataframe(df([(r.StepSeq, r.equipment.EquipmentCode, r.ChamberCode, r.TrackInTime) for r in sorted(lot.runs, key=lambda r: r.RunID)],
                       ['Step', 'Tool', 'Chamber', 'Track-in']), hide_index=True, height=260)
        feats = [f for f in (it.TopSensors or '').split(';') if f]
        vals = s.execute(text("""SELECT s.SensorName, e.EquipmentCode, round(v.Value::numeric, 3), round(sp.LCL::numeric, 3), round(sp.UCL::numeric, 3)
                                 FROM ods.SensorReading v JOIN ods.ProcessRun r ON r.RunID = v.RunID JOIN ods.Sensor s ON s.SensorID = v.SensorID
                                 JOIN ods.Equipment e ON e.EquipmentID = r.EquipmentID
                                 LEFT JOIN ods.SensorSpec sp ON sp.SensorID = v.SensorID AND sp.RecipeID = r.RecipeID
                                 WHERE r.LotID = :l AND s.SecomFeature = ANY(:k)"""), {'l': it.LotID, 'k': [int(f[1:]) for f in feats]}).all()
        b.write('**Why the model flagged it** (top sensors vs. SPC limits)')
        b.dataframe(df(vals, ['Sensor', 'Tool', 'Value', 'LCL', 'UCL']), hide_index=True)
        dec = st.radio('Decision', ['EXTRA_METRO', 'HOLD', 'RELEASE'], horizontal=True,
                       captions=['measure again before next step', 'stop the lot', 'continue normally'])
        if st.button('Save decision', type='primary', disabled=me.JobRole not in ('QUALITY_ENG', 'PROCESS_ENG')):
            it.ReviewDecision, it.ReviewedBy, it.ReviewedAt = dec, me.EmployeeID, dt.datetime.now()
            if dec == 'HOLD': lot.Status = 'HOLD'
            audit('LOT_DECISION', 'Lot', it.LotID, f'{dec} (model {it.model.ModelVersion} risk {float(it.RiskScore):.2f})')
            s.commit(); st.success(f'{lot.LotCode}: {dec}'); st.rerun()
        if me.JobRole not in ('QUALITY_ENG', 'PROCESS_ENG'): st.info('Only quality / process engineers can decide.')


# ==================================================================================================== WAFER-MAP REVIEW
elif page == 'Wafer-map review':
    st.title('Wafer-map review (engineers confirm or correct Model A)')
    A = pipeline.active(s, 'MAP_PATTERN')
    used = json.loads(A.MetricsJSON).get('own_labels', 0) if A else 0
    now_labels = s.scalar(select(func.count()).where(WaferMap.LabelSource == 'MANUAL'))
    st.progress(min((now_labels - used) / RETRAIN_MIN_NEW_LABELS, 1.0),
                text=f'{now_labels - used} new confirmed maps since {A.ModelVersion if A else "-"} · re-training starts at {RETRAIN_MIN_NEW_LABELS}')
    maps = s.scalars(select(WaferMap).options(joinedload(WaferMap.image), joinedload(WaferMap.wafer))
                     .where(WaferMap.LabelSource == 'MODEL', WaferMap.ReviewedBy.is_(None)).order_by(WaferMap.LabelConfidence, WaferMap.WaferMapID).limit(8)).all()
    pats = [p.PatternCode for p in s.scalars(select(DefectPattern).order_by(DefectPattern.PatternCode))]
    if not maps: st.success('All model labels reviewed.')
    cols = st.columns(4)
    for i, m in enumerate(maps):
        with cols[i % 4]:
            st.image(lake_path(m.image.ObjectURI), width=150)
            st.caption(f'{m.wafer.ScribeID} · model: **{m.PatternCode}** ({float(m.LabelConfidence):.2f})')
            new = st.selectbox('Pattern', pats, index=pats.index(m.PatternCode), key=f'p{m.WaferMapID}', label_visibility='collapsed')
            if st.button('Confirm' if new == m.PatternCode else 'Correct', key=f'b{m.WaferMapID}',
                         disabled=me.JobRole not in ('QUALITY_ENG', 'PROCESS_ENG')):
                audit('LABEL_CONFIRMED' if new == m.PatternCode else 'LABEL_CORRECTED', 'WaferMap', m.WaferMapID,
                      f'model said {m.PatternCode} ({m.LabelConfidence}), engineer: {new}')
                m.PatternCode, m.LabelSource, m.ReviewedBy, m.ReviewedAt = new, 'MANUAL', me.EmployeeID, dt.datetime.now()
                s.commit(); st.rerun()


# ==================================================================================================== PIPELINE & MODELS
elif page == 'Pipeline & models':
    st.title('Data pipeline and model registry')
    if st.button('▶ Run pipeline now', type='primary'):
        with st.spinner('ingest → quality → curate → score → retrain check → refresh ...'):
            rid = pipeline.run('APP_USER')
        st.success(f'Pipeline run {rid} finished')
    runs = s.scalars(select(PipelineRun).order_by(PipelineRun.PipelineRunID.desc()).limit(10)).all()
    st.subheader('Last runs')
    st.dataframe(df([(r.PipelineRunID, r.StartedAt, r.TriggeredBy, r.Status, f'{r.FilesLoaded}/{r.FilesFound}', r.FilesRejected, r.MapsLabeled,
                      r.LotsScored, r.NotesTagged, r.ModelsTrained) for r in runs],
                    ['Run', 'Started', 'Trigger', 'Status', 'Files loaded', 'Rejected', 'Maps labeled', 'Lots scored', 'Notes tagged', 'Models trained']),
                 hide_index=True, width='stretch')
    sel = st.selectbox('Run log', runs, format_func=lambda r: f'run {r.PipelineRunID} ({r.TriggeredBy}, {r.StartedAt:%Y-%m-%d %H:%M})')
    if sel:
        st.dataframe(df([(e.At.strftime('%H:%M:%S'), e.Level, e.Step, e.Message) for e in s.scalars(
            select(PipelineEvent).where(PipelineEvent.PipelineRunID == sel.PipelineRunID).order_by(PipelineEvent.EventID))],
            ['Time', 'Level', 'Step', 'Message']), hide_index=True, width='stretch')

    st.subheader('Model registry (versions, metrics, lineage)')
    ms = s.scalars(select(MLModel).options(joinedload(MLModel.training_data), joinedload(MLModel.artifact)).order_by(MLModel.Purpose, MLModel.ModelID)).all()
    st.dataframe(df([(m.ModelName, m.ModelVersion, m.Status, m.Algorithm, json.loads(m.MetricsJSON).get('metric'), json.loads(m.MetricsJSON).get('score'),
                      m.TrainReason, m.ApprovedBy, m.TrainedAt, m.training_data.ObjectURI.split('/')[-1]) for m in ms],
                    ['Model', 'Ver.', 'Status', 'Algorithm', 'Metric', 'Score', 'Why trained', 'Approved by', 'Trained', 'Training data']),
                 hide_index=True, width='stretch')
    cands = [m for m in ms if m.Status == 'CANDIDATE']
    if cands:
        lab = {m.ModelID: f'{m.ModelName} {m.ModelVersion}' for m in cands}
        c = s.get(MLModel, st.selectbox('Candidate waiting for approval', list(lab), format_func=lab.get))
        st.json(json.loads(c.MetricsJSON), expanded=False)
        if st.button('Approve and make ACTIVE', disabled=me.JobRole != 'QUALITY_ENG'):
            pipeline.approve_candidate(c.ModelID, me.EmployeeID); st.success('Promoted'); st.rerun()
        if me.JobRole != 'QUALITY_ENG': st.caption('Only a quality engineer can approve a model.')

    st.subheader('Re-training rules (checked after every run)')
    A, B, C = (pipeline.active(s, p) for p in ('MAP_PATTERN', 'NOTE_TOPIC', 'LOT_FAIL_RISK'))
    m = lambda x, k: json.loads(x.MetricsJSON).get(k, 0) if x else 0
    nl = s.scalar(select(func.count()).where(WaferMap.LabelSource == 'MANUAL')) - m(A, 'own_labels')
    nn = len(pipeline.note_texts(s)) - m(B, 'notes')
    nt = s.scalar(select(func.count()).where(LotTestResult.TestType == 'INLINE')) - m(C, 'lots_total')
    for label, v, lim in [('Model A – new confirmed wafer maps', nl, RETRAIN_MIN_NEW_LABELS), ('Model B – new repair notes', nn, RETRAIN_MIN_NEW_NOTES),
                          ('Model C – new tested lots', nt, RETRAIN_MIN_NEW_LOTS)]:
        st.progress(min(max(v, 0) / lim, 1.0), text=f'{label}: {v} / {lim}')

    st.subheader('Data lake catalog')
    st.dataframe(pd.DataFrame(s.execute(select(DataLakeObject.Zone, DataLakeObject.DataDomain, DataLakeObject.FileFormat, func.count(),
                              func.round(func.sum(DataLakeObject.SizeBytes) / 1000000, 2), func.bool_or(DataLakeObject.ContainsPII))
                              .group_by(DataLakeObject.Zone, DataLakeObject.DataDomain, DataLakeObject.FileFormat).order_by(DataLakeObject.Zone)).all(),
                              columns=['Zone', 'Domain', 'Format', 'Files', 'MB', 'Personal data']), hide_index=True, width='stretch')
    if os.path.isdir(QUARANTINE):
        reasons = [(f[:-11], open(os.path.join(QUARANTINE, f)).read().strip()) for f in sorted(os.listdir(QUARANTINE)) if f.endswith('.reason.txt')]
        if reasons:
            st.subheader('Quarantine (files that failed the quality checks)')
            st.dataframe(df(reasons, ['File', 'Reason']), hide_index=True, width='stretch')


# ==================================================================================================== AUDIT LOG
elif page == 'Audit log':
    st.title('Audit log (who decided what)')
    groups = {'All': None, 'Quotes and orders': 'QUOTE%', 'Lot decisions': 'LOT%', 'Wafer-map labels': 'LABEL%', 'Models': 'MODEL%'}
    g = st.radio('Show', list(groups), horizontal=True)
    q = select(AuditLog).options(joinedload(AuditLog.employee))
    if groups[g]: q = q.where(AuditLog.Action.like(groups[g]))
    st.caption(f"{s.scalar(select(func.count()).select_from(q.subquery()))} entries (newest first, at most 200 shown)")
    rows = s.scalars(q.order_by(AuditLog.AuditID.desc()).limit(200)).all()
    st.dataframe(df([(a.At, a.employee.name if a.employee else 'pipeline', a.Action, a.EntityType, a.EntityID, a.Detail) for a in rows],
                    ['When', 'Who', 'Action', 'Entity', 'ID', 'Detail']), hide_index=True, width='stretch')
