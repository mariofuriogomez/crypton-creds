import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.vault import Vault


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "test.ccdb")

    def test_new_entry_persists_optional_fields(self):
        vault = Vault.create(self.path, "master-password-123")
        entry = vault.add_entry(
            next(iter(vault.groups)),
            "GitHub",
            "user",
            "pass",
            "https://github.com",
            "note",
            totp_secret="JBSWY3DPEHPK3PXP",
            expiry_date=1893456000,
            custom_fields={"account": "x"},
            tags=["twofa"],
        )
        vault.save()

        reloaded = Vault.unlock(self.path, "master-password-123")
        loaded = reloaded.get_entry(entry.id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.title, "GitHub")
        self.assertEqual(loaded.totp_secret, "JBSWY3DPEHPK3PXP")
        self.assertEqual(loaded.expiry_date, 1893456000)
        self.assertEqual(loaded.custom_fields, {"account": "x"})
        self.assertEqual(loaded.tags, ["twofa"])

    def test_save_is_atomic_and_restrictive(self):
        vault = Vault.create(self.path, "master-password-123")
        vault.save()
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

        vault.add_entry(next(iter(vault.groups)), "New", "u", "p")
        vault.save()
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

        backups = Path(self.tmp.name, ".backups")
        self.assertTrue(backups.is_dir())
        self.assertEqual(stat.S_IMODE(os.stat(backups).st_mode), 0o700)
        backup_files = list(backups.glob("*.bak"))
        self.assertEqual(len(backup_files), 2)
        self.assertEqual(stat.S_IMODE(os.stat(backup_files[0]).st_mode), 0o600)
        self.assertEqual(list(Path(self.tmp.name).glob("*.tmp")), [])

    def test_failed_save_preserves_old_database(self):
        vault = Vault.create(self.path, "master-password-123")
        vault.add_entry(next(iter(vault.groups)), "Old", "u", "p")
        vault.save()

        vault.add_entry(next(iter(vault.groups)), "Unsaved", "u", "p")
        with patch("core.vault._write_encrypted", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                vault.save()

        reloaded = Vault.unlock(self.path, "master-password-123")
        self.assertEqual([e.title for e in reloaded.entries.values()], ["Old"])

    def test_rekey_updates_memory_key(self):
        vault = Vault.create(self.path, "old-password")
        vault.add_entry(next(iter(vault.groups)), "New", "u", "p")
        vault.save("new-password")
        reloaded = Vault.unlock(self.path, "new-password")
        self.assertEqual(len(reloaded.entries), 1)

    def test_create_existing_database_fails(self):
        Vault.create(self.path, "master-password-123")
        with self.assertRaises(FileExistsError):
            Vault.create(self.path, "other-password")


if __name__ == "__main__":
    unittest.main()