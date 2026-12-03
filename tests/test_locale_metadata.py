import unittest
from unittest.mock import patch

from wsldu import i18n


class LocaleMetadataTests(unittest.TestCase):
    def test_invalid_metadata_falls_back_to_locale_code(self):
        for meta in (["Deutsch"], "Deutsch", 42, True, {"name": 42}, {"name": []}):
            with self.subTest(meta=meta), \
                    patch.object(i18n, "_builtin_files", return_value={}), \
                    patch.object(i18n, "_user_files", return_value={"de": "unused"}), \
                    patch.object(i18n, "_read", return_value={"_meta": meta}):
                self.assertEqual(i18n.available(), {"en": "English", "de": "de"})
                self.assertEqual(i18n.resolve("de_DE.UTF-8"), "de")

    def test_invalid_override_preserves_builtin_name(self):
        with patch.object(i18n, "_builtin_files", return_value={"de": "builtin"}), \
                patch.object(i18n, "_user_files", return_value={"de": "user"}), \
                patch.object(i18n, "_read", side_effect=[
                    {"_meta": {"name": "Deutsch"}}, {"_meta": {"name": 42}},
                ]):
            self.assertEqual(i18n.available()["de"], "Deutsch")
