ALTER TABLE app_user ADD COLUMN ui_lang TEXT NOT NULL DEFAULT 'en' CHECK(ui_lang IN ('en','ta'));
