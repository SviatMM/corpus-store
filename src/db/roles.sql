-- PostgreSQL 18 Ролі найменших привілеїв (Least Privilege RBAC на рівні СУБД)
-- SUPERUSER (DBA / власник сервера) залишається для міграцій і бекапів.
-- Застосунок FastAPI працює під corpus_app (NOSUPERUSER, лише DML).
-- Аналітика / перегляд звітів працює під corpus_readonly (лише SELECT).

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corpus_app') THEN
        CREATE ROLE corpus_app LOGIN PASSWORD 'corpus_app_dev_pass'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corpus_readonly') THEN
        CREATE ROLE corpus_readonly LOGIN PASSWORD 'corpus_ro_dev_pass'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;

-- Права для застосунку (corpus_app): тільки читання/запис даних, без DROP/ALTER TABLE
GRANT CONNECT ON DATABASE store_db TO corpus_app;
GRANT USAGE ON SCHEMA public TO corpus_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO corpus_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO corpus_app;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLE
        lookbook_subjects,
        lookbook_subject_items,
        stock_transfer_items,
        media_templates,
        media_assets,
        media_asset_sources,
        brand_models,
        model_reference_assets,
        model_looks,
        model_look_items,
        media_production_briefs
    TO corpus_app;
GRANT USAGE, SELECT
    ON SEQUENCE
        lookbook_subjects_id_seq,
        lookbook_subject_items_id_seq,
        stock_transfer_items_id_seq,
        media_templates_id_seq,
        media_assets_id_seq,
        media_asset_sources_id_seq,
        brand_models_id_seq,
        model_reference_assets_id_seq,
        model_looks_id_seq,
        model_look_items_id_seq,
        media_production_briefs_id_seq
    TO corpus_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO corpus_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO corpus_app;

-- Права для аналітики (corpus_readonly): тільки читання
GRANT CONNECT ON DATABASE store_db TO corpus_readonly;
GRANT USAGE ON SCHEMA public TO corpus_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO corpus_readonly;
GRANT SELECT
    ON TABLE
        lookbook_subjects,
        lookbook_subject_items,
        stock_transfer_items,
        media_templates,
        media_assets,
        media_asset_sources,
        brand_models,
        model_reference_assets,
        model_looks,
        model_look_items,
        media_production_briefs
    TO corpus_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO corpus_readonly;
