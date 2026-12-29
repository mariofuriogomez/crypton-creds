import json
import unittest
from pathlib import Path

LOCALES = Path(__file__).resolve().parents[1] / "i18n" / "locales"

NEW_ENTRY_KEYS = {
    "dialog.entry.custom_fields",
    "dialog.entry.add_custom_field",
    "dialog.entry.custom_field_key",
    "dialog.entry.custom_field_value",
    "dialog.entry.totp_label",
    "dialog.entry.totp_hint",
    "dialog.entry.gen_totp",
    "dialog.entry.expiry_label",
    "dialog.entry.expiry_hint",
    "dialog.entry.tags_label",
    "dialog.entry.tags_hint",
    "dialog.entry.err_expiry_format",
}


class I18nTests(unittest.TestCase):
    def test_new_entry_keys_exist_in_every_locale(self):
        for locale_path in sorted(LOCALES.glob("*.json")):
            with self.subTest(locale=locale_path.stem):
                data = json.loads(locale_path.read_text(encoding="utf-8"))
                for key in NEW_ENTRY_KEYS:
                    self.assertIn(key, data, msg=f"{locale_path.name} lacks {key}")
                    value = data[key]
                    self.assertTrue(value)
                    self.assertNotEqual(value, key)


if __name__ == "__main__":
    unittest.main()