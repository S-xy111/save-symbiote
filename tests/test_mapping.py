import unittest

from symbiote import mapping, uuidutil


def make(entries):
    m = mapping.Mapping(entries=[mapping.Entry(old=a, new=b, player=p) for a, b, p in entries])
    return mapping.validate(m)


class MappingTest(unittest.TestCase):
    def test_duplicate_new_uuid_rejected(self):
        target = uuidutil.offline_uuid("Alice")
        m = make([("11111111-1111-3111-8111-111111111111", target, "a"),
                  ("22222222-2222-3222-8222-222222222222", target, "b")])
        self.assertTrue(any("重复" in p for p in m.problems))

    def test_duplicate_old_uuid_rejected(self):
        m = make([("11111111-1111-3111-8111-111111111111",
                   "33333333-3333-4333-8333-333333333333", "a"),
                  ("11111111-1111-3111-8111-111111111111",
                   "44444444-4444-3444-8444-444444444444", "b")])
        self.assertTrue(any("重复" in p for p in m.problems))

    def test_invalid_format_rejected(self):
        m = make([("not-a-uuid", "33333333-3333-4333-8333-333333333333", "a")])
        self.assertTrue(m.problems)

    def test_build_offline(self):
        players = {"14b3b591-4643-43a1-8325-80abc45487ee": {"name": "XiLuo987", "sources": []}}
        m = mapping.build(players, "offline")
        self.assertEqual(len(m), 1)
        self.assertEqual(m.entries[0].new, uuidutil.offline_uuid("XiLuo987"))
        self.assertFalse(m.problems)

    def test_build_offline_without_name_fails(self):
        players = {"14b3b591-4643-43a1-8325-80abc45487ee": {"name": None, "sources": []}}
        m = mapping.build(players, "offline")
        self.assertTrue(m.problems)

    def test_csv_roundtrip(self):
        import os
        import tempfile
        m = make([("11111111-1111-3111-8111-111111111111",
                   "33333333-3333-4333-8333-333333333333", "a")])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.csv")
            m.to_csv(path)
            again = mapping.Mapping.from_csv(path)
            self.assertEqual(len(again), 1)
            self.assertEqual(again.entries[0].new, "33333333-3333-4333-8333-333333333333")


class NamesFileTest(unittest.TestCase):
    """记事本名单：一行一个玩家，只改“新名字”列。"""

    def test_roundtrip_keeps_names(self):
        import os
        import tempfile
        players = {"14b3b591-4643-43a1-8325-80abc45487ee": {"name": "XiLuo987"}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "players.txt")
            self.assertEqual(mapping.write_names(path, players), 1)
            rows = mapping.load_names(path)
            self.assertEqual(rows[0].old, "14b3b591-4643-43a1-8325-80abc45487ee")
            self.assertEqual(rows[0].effective_name, "XiLuo987")
            m = mapping.build_from_names(rows, "offline")
            self.assertEqual(m.entries[0].new, uuidutil.offline_uuid("XiLuo987"))
            self.assertFalse(m.problems)

    def test_edited_name_changes_uuid(self):
        import os
        import tempfile
        players = {"14b3b591-4643-43a1-8325-80abc45487ee": {"name": "旧名字"}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "players.txt")
            mapping.write_names(path, players)
            text = open(path, encoding="utf-8-sig").read().replace("\t旧名字\t旧名字", "\t旧名字\t新名字")
            open(path, "w", encoding="utf-8").write(text)
            rows = mapping.load_names(path)
            m = mapping.build_from_names(rows, "offline")
            self.assertEqual(m.entries[0].new, uuidutil.offline_uuid("新名字"))
            self.assertIn("renamed", m.entries[0].note)

    def test_skip_mode(self):
        import os
        import tempfile
        players = {"14b3b591-4643-43a1-8325-80abc45487ee": {"name": "XiLuo987"}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "players.txt")
            mapping.write_names(path, players, header=False)
            text = open(path, encoding="utf-8-sig").read().replace("\n", "\tskip\n")
            open(path, "w", encoding="utf-8").write(text)
            rows = mapping.load_names(path)
            m = mapping.build_from_names(rows, "offline")
            self.assertEqual(len(m.entries), 0)

    def test_unknown_placeholder_must_be_filled(self):
        import os
        import tempfile
        players = {"14b3b591-4643-43a1-8325-80abc45487ee": {"name": None}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "players.txt")
            mapping.write_names(path, players, header=False)
            rows = mapping.load_names(path)
            m = mapping.build_from_names(rows, "offline")
            self.assertTrue(m.problems)


if __name__ == "__main__":
    unittest.main()
