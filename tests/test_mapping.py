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


if __name__ == "__main__":
    unittest.main()
