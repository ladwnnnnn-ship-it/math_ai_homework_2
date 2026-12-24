-- Supabase Auth can rewrite metadata after inserting the user.
CREATE FUNCTION yuanshu.strip_invite() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    NEW.raw_user_meta_data := NEW.raw_user_meta_data - 'yuanshu_invite';
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION yuanshu.strip_invite() FROM PUBLIC, anon, authenticated;
CREATE TRIGGER yuanshu_strip_invite BEFORE UPDATE OF raw_user_meta_data ON auth.users
FOR EACH ROW WHEN (NEW.raw_user_meta_data ? 'yuanshu_invite')
EXECUTE FUNCTION yuanshu.strip_invite();
UPDATE auth.users SET raw_user_meta_data = raw_user_meta_data - 'yuanshu_invite'
WHERE raw_user_meta_data ? 'yuanshu_invite';
