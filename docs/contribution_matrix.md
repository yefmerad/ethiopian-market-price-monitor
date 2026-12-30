# Group Contribution Matrix

| Member | Main responsibility | Specific contributions | Files / evidence | Testing contribution | Design explanation |
|---|---|---|---|---|---|
| Tolewak Debeli | Database design | Tables, primary and foreign keys, CHECK constraints, ERD and partial unique index | `sql/schema.sql`, `sql/constraints.sql`, `docs/erd_source/erd.dot` | `tests/test_reviews.py` | Why a partial unique index allows only one OPEN review case per observation |
| Bereket Girma | Database theory and documentation | Functional dependencies, attribute closures, candidate keys, normalization and data dictionary | `docs/normalization.md`, `docs/data_dictionary.md` | Reviewed normalization and key proofs | Why the decomposition is lossless and preserves dependencies |
| Kenenisa Dejene | Data import and validation | CSV validation, source identifiers, duplicate handling and import logging | `src/validation.py`, `src/importer.py` | `tests/test_import.py` | Why source keys and repeatable imports prevent duplicate observations |
| Ephrem Adisu | Reporting and analysis | Price history, market comparison, monthly changes, coverage reports and materialized view | `sql/reports.sql`, `sql/materialized_views.sql`, `src/reports.py` | `tests/test_reports.py`, `tests/test_materialized_view.py` | Why monthly changes must not compare across missing months |
| Gelana Amenu | Review workflow and system testing | Review cases, audit trigger, access permissions, concurrency and rollback testing | `src/reviews.py`, `sql/review_workflow.sql`, `sql/audit_trigger.sql`, `sql/roles.sql` | `tests/test_reviews.py`, `evidence/concurrency_results.txt`, `evidence/rollback_results.txt`, `evidence/permission_results.txt` | Why review decisions and audit records must commit or roll back together |

## Team contribution note

All five members contributed to the Ethiopian Market Price Monitor project. The responsibilities above identify the primary areas assigned to each member. The group jointly reviewed the database design, tested the system, checked report results and prepared the final submission.