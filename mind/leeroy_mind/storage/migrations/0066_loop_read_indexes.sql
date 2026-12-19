-- Avoid scanning large event-origin proofs for a narrow policy. The public
-- timestamp index lets the night select its newest 50 facts before the join.
CREATE INDEX realm_origin_active_policy
    ON realm_fact_origin(policy, assurance, fact) WHERE state='active';
CREATE INDEX realm_fact_public_ts
    ON realm_fact(ts DESC, id DESC) WHERE public=1;
