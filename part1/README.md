# Part I – FabSight conceptual data model

Conceptual ER model of the FabSight fab data platform: **22 entities, 37 relationships**, in six subject areas
(Organization & Customers, Product & Process Definition, Production & Sensor Data, Equipment & Maintenance,
Quality/Test & Excursions, and the hybrid data-lake links).

| File | Content |
|---|---|
| `lin_p1_fabsight_er.png` / `.pdf` | ER diagram (crow's-foot notation). Gray italic attributes are the redundant ones removed in Part II |
| `lin_p1_fabsight_model.dbml` | the same model in DBML – paste into dbdiagram.io to view and edit |
| `lin_p1_fabsight_schema.sql` | PostgreSQL DDL of the conceptual model |

All files are generated from `scripts/model.py` (`python3 scripts/gen.py 1 part1 lin_p1_fabsight`), the single source of the
data model. Part II normalizes and optimizes this model into 27 tables (`docs/lin_p2_er.png`); Part IV adds the tables in
`sql/lin_p4_schema.sql`.

Note: the Part I assignment was first done on the course's shared insurance-company example; this folder holds the
FabSight version of the Part I deliverable, which the later parts build on.
