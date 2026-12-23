SELECT pg_advisory_xact_lock(705337822);
CREATE SCHEMA IF NOT EXISTS yuanshu;
REVOKE ALL ON SCHEMA yuanshu FROM PUBLIC;
CREATE TABLE IF NOT EXISTS yuanshu.students (
    owner text NOT NULL, id text PRIMARY KEY, name text NOT NULL,
    UNIQUE(owner,id)
);
CREATE INDEX IF NOT EXISTS student_owner ON yuanshu.students(owner,name);
CREATE TABLE IF NOT EXISTS yuanshu.records (
    owner text NOT NULL, student text NOT NULL, id text PRIMARY KEY,
    day text NOT NULL, mode text NOT NULL, confirmed integer NOT NULL CHECK (confirmed IN (0,1)),
    version integer NOT NULL CHECK(version>0), body text NOT NULL CHECK(jsonb_typeof(body::jsonb)='object'),
    created text NOT NULL,
    FOREIGN KEY (owner,student) REFERENCES yuanshu.students(owner,id)
);
CREATE INDEX IF NOT EXISTS timeline ON yuanshu.records(owner,student,day,created);
CREATE TABLE IF NOT EXISTS yuanshu.usage (
    owner text NOT NULL, day text NOT NULL, n integer NOT NULL, PRIMARY KEY(owner,day)
);
CREATE TABLE IF NOT EXISTS yuanshu.learner_tokens (
    student text PRIMARY KEY REFERENCES yuanshu.students(id),
    digest text NOT NULL UNIQUE, expires text NOT NULL
);
REVOKE ALL ON ALL TABLES IN SCHEMA yuanshu FROM PUBLIC;
DO $$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon','authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname=role_name) THEN
      EXECUTE format('REVOKE ALL ON SCHEMA yuanshu FROM %I',role_name);
      EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA yuanshu FROM %I',role_name);
    END IF;
  END LOOP;
END $$;
ALTER TABLE yuanshu.students ENABLE ROW LEVEL SECURITY;
ALTER TABLE yuanshu.records ENABLE ROW LEVEL SECURITY;
ALTER TABLE yuanshu.usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE yuanshu.learner_tokens ENABLE ROW LEVEL SECURITY;
