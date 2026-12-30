-- ============================================================================
-- Additional integrity constraints that cannot be written as a table constraint.
-- ============================================================================

BEGIN;

-- Only ONE open review case is allowed for each source observation.
-- A partial unique index enforces the rule for every writer, including direct SQL.
CREATE UNIQUE INDEX uq_one_open_case_per_observation
    ON review_cases (observation_id)
    WHERE status = 'OPEN';

-- A review case can be resolved once, so it has at most one audit record.
CREATE UNIQUE INDEX uq_review_audit_case
    ON review_audit (case_id);

-- A resolved case must have produced exactly one audit record. This is checked
-- at the end of the transaction by a deferred constraint trigger.
CREATE OR REPLACE FUNCTION fn_check_resolved_case_has_audit()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_audit_count INTEGER;
BEGIN
    IF NEW.status = 'RESOLVED' THEN
        SELECT count(*) INTO v_audit_count
        FROM review_audit
        WHERE case_id = NEW.case_id;

        IF v_audit_count <> 1 THEN
            RAISE EXCEPTION 'Resolved review case % must have exactly one audit record (found %)',
                NEW.case_id, v_audit_count
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_resolved_case_has_audit ON review_cases;
CREATE CONSTRAINT TRIGGER trg_resolved_case_has_audit
    AFTER UPDATE OF status ON review_cases
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    WHEN (NEW.status = 'RESOLVED')
    EXECUTE FUNCTION fn_check_resolved_case_has_audit();

COMMIT;
