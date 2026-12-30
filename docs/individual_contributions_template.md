# Individual Database Contribution Template

Every group member must make an individual database contribution with test
evidence. Fill one copy of this template per member and add the entry to
`docs/contribution_matrix.md`. Do not invent names or results: use your real
name, the real files you changed, and the real output of the test you ran.

---
## Member: `<Full Name>`   Student ID: `<ID>`   Section A, Group 3

### 1. Contribution summary (2–4 sentences)
`<What you designed, implemented or verified, and why it was needed.>`

### 2. Database component
`<For example: normalization analysis; market import validation; Report 3 LAG window query;
review queue view; audit trigger and immutability; role privileges; EXPLAIN ANALYZE index test;
backup and restore test; ERD; data ethics section.>`

### 3. SQL / Python files created or modified
| File | What you changed |
| --- | --- |
| `sql/<file>.sql` or `src/<file>.py` | `<short description>` |

### 4. Test performed (real command and real output)
Command:
```
<exact command, e.g. python -m pytest -v tests/test_reports.py>
```
Observed result (copy from your terminal or `evidence/`):
```
<number passed / failed, or the key query output>
```
Where the output is stored: `evidence/<file>.txt` or `tests/<file>.py::<test name>`

### 5. Design decision explained
`<One design decision you made and the reason, e.g. "I used a partial unique index
(WHERE status='OPEN') so that the rule 'one open case per observation' also holds for
concurrent filers; the second filer waits and then reads the existing open case.">`

### 6. Evidence checklist
- [ ] My files are committed / present in the repository.
- [ ] My test was run on the real course snapshot (or on clearly marked synthetic fixtures).
- [ ] My evidence file is in `evidence/` (or the test output is in `evidence/test_results.txt`).
- [ ] I did not invent data, test results or database output.
