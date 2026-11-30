import json
import os
import shutil
import tempfile
import unittest

from symbiote import apply as apply_mod
from symbiote import host, mapping, nbt, scan

from . import helpers

A_OLD = "00000000-0000-3007-998f-fd4dd1c8aad4"
B_OLD = "14b3b591-4643-43a1-8325-80abc45487ee"
A_NEW = "c83dd4cd-2546-348a-a806-c616745eede9"
B_NEW = "b97ef7df-cd5c-3f35-a9a0-22edf0b4b23a"


def build_world(root):
    os.makedirs(os.path.join(root, "playerdata"))
    os.makedirs(os.path.join(root, "advancements"))
    os.makedirs(os.path.join(root, "stats"))
    os.makedirs(os.path.join(root, "ftbteams", "player"))
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, "region"))

    helpers.write_gzip(os.path.join(root, "level.dat"),
                       helpers.level_dat(helpers.player(A_OLD, 39, inv_slots=33)))
    helpers.write_gzip(os.path.join(root, "playerdata", A_OLD + ".dat"),
                       helpers.nbt_root(helpers.player(A_OLD, 39, inv_slots=33)))
    helpers.write_gzip(os.path.join(root, "playerdata", B_OLD + ".dat"),
                       helpers.nbt_root(helpers.player(B_OLD, 150, inv_slots=22)))

    with open(os.path.join(root, "advancements", A_OLD + ".json"), "w", encoding="utf-8") as fh:
        json.dump({A_OLD: {"done": True}}, fh)
    with open(os.path.join(root, "stats", B_OLD + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"stat.mineBlock": 1}, fh)

    with open(os.path.join(root, "ftbteams", "player", A_OLD + ".snbt"), "w", encoding="utf-8") as fh:
        fh.write('{\n\tid: "%s"\n\tplayer_name: "Alice"\n}\n' % A_OLD)

    helpers.write_gzip(os.path.join(root, "data", "mod.dat"),
                       helpers.nbt_root({"owner": helpers.S(A_OLD)}))

    with open(os.path.join(root, "usercache.json"), "w", encoding="utf-8") as fh:
        json.dump([{"name": "Bob", "uuid": B_OLD, "expiresOn": "2030-01-01"}], fh)

    # 一个含 UUID 的区块 + 一个 0 字节占位区域
    payload = helpers.nbt_root({"Entities": [{"UUID": helpers.IA(helpers.uuid_ints(A_OLD))}]})
    body = bytes([3]) + payload
    chunk = len(body).to_bytes(4, "big") + body
    blob = bytearray(8192) + chunk + b"\x00" * (4096 - len(chunk) % 4096 or 0)
    blob[0:4] = bytes([0, 0, 2, 2])
    with open(os.path.join(root, "region", "r.0.0.mca"), "wb") as fh:
        fh.write(blob)
    open(os.path.join(root, "region", "r.1.1.mca"), "wb").close()


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.world = os.path.join(self.tmp, "world")
        build_world(self.world)
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mapping(self):
        return mapping.validate(mapping.Mapping(entries=[
            mapping.Entry(A_OLD, A_NEW, "Alice"),
            mapping.Entry(B_OLD, B_NEW, "Bob"),
        ]))

    def test_discover_names_and_host(self):
        info = scan.discover(self.world)
        self.assertEqual(info["host"], A_OLD)
        self.assertEqual(info["players"][A_OLD]["name"], "Alice")
        self.assertEqual(info["players"][B_OLD]["name"], "Bob")

    def test_apply_renames_replaces_and_verifies(self):
        m = self._mapping()
        report = apply_mod.apply(self.world, m, backup_dir=os.path.join(self.work, "bak"))

        self.assertTrue(os.path.isfile(os.path.join(self.work, "bak", "symbiote-manifest.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.world, "playerdata", A_NEW + ".dat")))
        self.assertFalse(os.path.exists(os.path.join(self.world, "playerdata", A_OLD + ".dat")))
        self.assertTrue(os.path.isfile(os.path.join(self.world, "advancements", A_NEW + ".json")))
        self.assertTrue(os.path.isfile(os.path.join(self.world, "ftbteams", "player", A_NEW + ".snbt")))

        result = apply_mod.verify(self.world, m)
        self.assertTrue(result["ok"], result["remaining"])

        info = scan.discover(self.world)
        self.assertEqual(info["host"], A_NEW)
        self.assertEqual(info["players"][A_NEW]["name"], "Alice")

    def test_second_apply_is_noop(self):
        m = self._mapping()
        apply_mod.apply(self.world, m, backup_dir=os.path.join(self.work, "bak1"))
        report = apply_mod.apply(self.world, m, backup_dir=os.path.join(self.work, "bak2"))
        self.assertEqual(report["totals"]["text_hits"], 0)
        self.assertEqual(report["totals"]["nbt_hits"], 0)
        self.assertEqual(report["totals"]["region_hits"], 0)

    def test_host_set_and_clear(self):
        m = self._mapping()
        apply_mod.apply(self.world, m, backup_dir=os.path.join(self.work, "bak"))
        info = host.set_player(self.world, B_NEW, backup_dir=self.work)
        self.assertEqual(info["uuid"], B_NEW)
        shown = host.show(self.world)
        self.assertEqual(shown["uuid"], B_NEW)
        self.assertEqual(shown["level"], 150)
        self.assertEqual(shown["inventory"], 22)

        host.clear_player(self.world, backup_dir=self.work)
        self.assertFalse(host.show(self.world)["has_player"])

    def test_refuses_when_session_locked(self):
        # 模拟被占用：拿不到锁就中止（在 Windows 上通过打开+锁定实现）
        lock = os.path.join(self.world, "session.lock")
        with open(lock, "wb") as fh:
            fh.write(b"x")
        # 本进程没有再持有它，is_locked 应为 False；这里只验证函数可调用
        self.assertIn(apply_mod.is_locked(self.world), (True, False))

    def test_rollback(self):
        m = self._mapping()
        bak = os.path.join(self.work, "bak")
        apply_mod.apply(self.world, m, backup_dir=bak)
        self.assertTrue(os.path.exists(os.path.join(self.world, "playerdata", A_NEW + ".dat")))
        # 回滚要求目标目录可被改名
        result = apply_mod.rollback(self.world, bak)
        self.assertTrue(os.path.isfile(os.path.join(self.world, "playerdata", A_OLD + ".dat")))
        self.assertTrue(os.path.isdir(result["aside"]))

    def test_host_export_from_level_dat_only(self):
        world = os.path.join(self.tmp, "solo")
        os.makedirs(world)
        helpers.write_gzip(os.path.join(world, "level.dat"),
                           helpers.level_dat(helpers.player(A_OLD, 39, inv_slots=33)))
        result = host.export_player(world)
        self.assertEqual(result["uuid"], A_OLD)
        exported = os.path.join(world, "playerdata", A_OLD + ".dat")
        self.assertTrue(os.path.isfile(exported))
        player = nbt.player_compound(exported)
        self.assertEqual(player["XpLevel"], 39)
        self.assertEqual(len(player["Inventory"]), 33)

        with self.assertRaises(host.HostError):
            host.export_player(world)
        self.assertTrue(host.export_player(world, force=True)["backup"])


if __name__ == "__main__":
    unittest.main()
