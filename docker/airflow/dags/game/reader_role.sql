-- The login role of the game app: it may read the game views (dbt grants them) and nothing else.
-- The password comes in a transaction-local setting, never formatted into SQL by Python.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'game_reader') THEN
        CREATE ROLE game_reader LOGIN;
    END IF;
    EXECUTE format('ALTER ROLE game_reader PASSWORD %L', current_setting('game.reader_password'));
END
$$;
