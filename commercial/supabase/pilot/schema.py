"""Generate the private pilot DDL from this version of the API migrations."""
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def sql():
    # Keep Stripe's public schema and all simulated transactions separate.
    files = sorted(MIGRATIONS.glob("*.sql"))
    assert [f.name.split("_", 1)[0] for f in files] == [
        "20261214152147", "20261214153208", "20261215105919", "20261216210000"
    ], "Review new migrations for the pilot schema"
    statements = ["CREATE SCHEMA liseo_pilot;",
                  "REVOKE ALL ON SCHEMA liseo_pilot FROM PUBLIC, anon, authenticated, service_role;",
                  "CREATE ROLE liseo_pilot_api NOLOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOBYPASSRLS;",
                  "GRANT USAGE ON SCHEMA liseo_pilot TO liseo_pilot_api;"]
    for path in files:
        source = path.read_text().replace("SET LOCAL search_path TO public;",
                                          "SET LOCAL search_path TO liseo_pilot;")
        statements.append(source.replace("public.", "liseo_pilot."))
    statements.append("""
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA liseo_pilot TO liseo_pilot_api;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA liseo_pilot TO liseo_pilot_api;
DO $$
DECLARE t text;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'liseo_pilot' LOOP
        EXECUTE format('CREATE POLICY pilot_backend ON liseo_pilot.%I FOR ALL TO liseo_pilot_api USING (true) WITH CHECK (true)', t);
    END LOOP;
END $$;
""")
    statements.append(Path(__file__).with_name("beta_access.sql").read_text())
    return "\n".join(statements)


if __name__ == "__main__":
    print(sql())
