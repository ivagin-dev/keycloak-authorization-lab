-- Disposable, offline test database only. The server must be stopped.
\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
 IF current_database() <> 'keycloak' OR
    (SELECT count(*) FROM user_entity WHERE realm_id = (SELECT id FROM realm WHERE name='university')) <> 3
 THEN RAISE EXCEPTION 'Expected a fresh lab realm'; END IF;
END $$;
CREATE TEMP TABLE source_student AS
 SELECT * FROM user_entity WHERE username='student' AND realm_id=(SELECT id FROM realm WHERE name='university');
CREATE TEMP TABLE fixture AS
 SELECT gen_random_uuid()::text AS uid, 'lab' || lpad(i::text,6,'0') AS uname
 FROM generate_series(1,100000) AS i;

-- Reuse the synthetic student fixture, including its password policy and role mappings.
INSERT INTO user_entity
 SELECT x.* FROM source_student s CROSS JOIN fixture f
 CROSS JOIN LATERAL jsonb_populate_record(NULL::user_entity, to_jsonb(s) ||
   jsonb_build_object('id', f.uid, 'username', f.uname, 'email', f.uname || '@example.org',
                      'email_constraint', f.uname || '@example.org')) AS x;
INSERT INTO credential
 SELECT x.* FROM credential c JOIN source_student s ON s.id=c.user_id CROSS JOIN fixture f
 CROSS JOIN LATERAL jsonb_populate_record(NULL::credential, to_jsonb(c) ||
   jsonb_build_object('id', gen_random_uuid()::text, 'user_id', f.uid)) AS x
 WHERE c.type='password';
INSERT INTO user_role_mapping (user_id,role_id)
 SELECT f.uid,m.role_id FROM user_role_mapping m JOIN source_student s ON s.id=m.user_id CROSS JOIN fixture f;
DO $$
BEGIN
 IF (SELECT count(distinct c.user_id) FROM credential c JOIN fixture f ON f.uid=c.user_id) <> 100000
 THEN RAISE EXCEPTION 'Missing test accounts'; END IF;
END $$;
SELECT count(*) AS synthetic_accounts FROM user_entity u JOIN fixture f ON u.id=f.uid;
SELECT c.credential_data FROM credential c JOIN source_student s ON s.id=c.user_id WHERE c.type='password';
COMMIT;
ANALYZE user_entity;
ANALYZE credential;
ANALYZE user_role_mapping;
