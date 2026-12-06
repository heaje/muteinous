import unittest

from check_privacy import match_counts


class PrivacyCheckTests(unittest.TestCase):
    def test_detects_json_escaped_drive_paths_for_any_letter(self):
        escaped_separator = bytes((92, 92))
        content = b"prefix " + b"Q:" + escaped_separator + b"folder"
        self.assertEqual(match_counts(content, []), (0, 1))
        self.assertEqual(match_counts(b"https://example.invalid/path", []), (0, 0))

    def test_preserves_deny_list_and_existing_backstop_patterns(self):
        self.assertEqual(match_counts(b"private token", [b"private token"]), (1, 0))
        path = b"C:" + bytes((92,)) + b"Users"
        self.assertEqual(match_counts(path, []), (0, 1))


if __name__ == "__main__":
    unittest.main()
