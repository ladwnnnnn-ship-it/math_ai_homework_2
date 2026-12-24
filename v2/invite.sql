-- Apply once to the Supabase project. Registration is restricted project-wide.
CREATE TABLE yuanshu.invites (
    digest text PRIMARY KEY,
    issuer text NOT NULL,
    expires timestamptz NOT NULL
);
ALTER TABLE yuanshu.invites ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON yuanshu.invites FROM PUBLIC, anon, authenticated;

CREATE FUNCTION yuanshu.consume_invite() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    DELETE FROM yuanshu.invites
    WHERE digest = encode(sha256(convert_to(NEW.raw_user_meta_data->>'yuanshu_invite','UTF8')), 'hex')
      AND expires > now() AND NEW.email IS NOT NULL AND NEW.email <> '';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Registration requires a valid invitation';
    END IF;
    NEW.raw_user_meta_data := NEW.raw_user_meta_data - 'yuanshu_invite';
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION yuanshu.consume_invite() FROM PUBLIC, anon, authenticated;
CREATE TRIGGER yuanshu_require_invite BEFORE INSERT ON auth.users
FOR EACH ROW EXECUTE FUNCTION yuanshu.consume_invite();
