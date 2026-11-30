import os
import tempfile
import unittest

from symbiote import nbt, region

from . import helpers

OLD = "00000000-0000-3007-998f-fd4dd1c8aad4"
NEW = "c83dd4cd-2546-348a-a806-c616745eede9"


class NbtTest(unittest.TestCase):
    def test_roundtrip_level_dat(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "level.dat")
            helpers.write_gzip(path, helpers.level_dat(helpers.player(OLD, 39)))
            data = nbt.load(path)
            self.assertEqual(data["Data"]["LevelName"], "新的世界")
            self.assertEqual(nbt.uuid_of(data["Data"]["Player"]), OLD)

    def test_player_payload_copies_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdat = os.path.join(tmp, "p.dat")
            helpers.write_gzip(pdat, helpers.nbt_root(helpers.player(OLD, 39, inv_slots=5)))
            payload = nbt.player_payload(pdat)
            self.assertEqual(payload[-1], 0)
            self.assertIn(bytes.fromhex(OLD.replace("-", "")), payload)

    def test_splice_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            level = os.path.join(tmp, "level.dat")
            pdat = os.path.join(tmp, "p.dat")
            helpers.write_gzip(level, helpers.level_dat(helpers.player(OLD, 39, inv_slots=1)))
            helpers.write_gzip(pdat, helpers.nbt_root(helpers.player(NEW, 150, inv_slots=7)))

            nbt.splice_player(level, nbt.player_payload(pdat))
            player = nbt.load(level)["Data"]["Player"]
            self.assertEqual(nbt.uuid_of(player), NEW)
            self.assertEqual(player["XpLevel"], 150)
            self.assertEqual(len(player["Inventory"]), 7)

            nbt.remove_player(level)
            self.assertNotIn("Player", nbt.load(level)["Data"])


class RegionTest(unittest.TestCase):
    def _make(self, path, uuids):
        payload = helpers.nbt_root({"Entities": [{"UUID": helpers.IA(
            helpers.uuid_ints(u))} for u in uuids]})
        body = bytes([3]) + payload
        chunk = len(body).to_bytes(4, "big") + body
        blob = bytearray(8192)
        blob += chunk
        blob += b"\x00" * (4096 - len(chunk) % 4096 if len(chunk) % 4096 else 0)
        blob[0:4] = bytes([0, 0, 2, 2])  # sector 2, 2 sectors
        with open(path, "wb") as fh:
            fh.write(blob)

    def test_rewrite_replaces_and_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.0.0.mca")
            self._make(path, [OLD])
            old_bytes = bytes.fromhex(OLD.replace("-", ""))
            new_bytes = bytes.fromhex(NEW.replace("-", ""))

            def transform(data):
                n = data.count(old_bytes)
                return data.replace(old_bytes, new_bytes), n

            result = region.rewrite(path, transform)
            self.assertEqual(result["hits"], 1)
            with open(path, "rb") as fh:
                blob = fh.read()
            found = False
            for _i, ctype, payload in region.read_entries(blob):
                data = region.decompress(ctype, payload)
                self.assertNotIn(old_bytes, data)
                found = found or new_bytes in data
            self.assertTrue(found)

    def test_empty_region_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.0.0.mca")
            open(path, "wb").close()
            result = region.rewrite(path, lambda d: (d, 0))
            self.assertTrue(result["empty"])


if __name__ == "__main__":
    unittest.main()
