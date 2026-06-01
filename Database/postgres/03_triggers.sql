-- Auto keyword_slug and updated_at maintenance

CREATE OR REPLACE FUNCTION fn_keyword_slug()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.keyword_slug IS NULL OR BTRIM(NEW.keyword_slug) = '' THEN
        NEW.keyword_slug := LOWER(
            REGEXP_REPLACE(BTRIM(NEW.keyword_name), '[^a-zA-Z0-9]+', '-', 'g')
        );
        NEW.keyword_slug := TRIM(BOTH '-' FROM NEW.keyword_slug);
        IF NEW.keyword_slug = '' THEN
            NEW.keyword_slug := 'keyword';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_keyword_slug ON keyword;
CREATE TRIGGER trg_keyword_slug
    BEFORE INSERT OR UPDATE ON keyword
    FOR EACH ROW
    EXECUTE FUNCTION fn_keyword_slug();

CREATE OR REPLACE FUNCTION fn_touch_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at := NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['class', 'subject', 'topic', 'lesson', 'chunk', 'keyword'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%s_updated_at ON %I', t, t);
        EXECUTE format(
            'CREATE TRIGGER trg_%s_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION fn_touch_updated_at()',
            t, t
        );
    END LOOP;
END $$;
