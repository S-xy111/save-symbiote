import unittest

from symbiote import uuidutil


class UuidTest(unittest.TestCase):
    def test_offline_vector_28540(self):
        # 真实存档里验证过的向量
        self.assertEqual(
            uuidutil.offline_uuid("28540"),
            "8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4",
        )

    def test_offline_is_case_sensitive(self):
        self.assertNotEqual(uuidutil.offline_uuid("Samsara"),
                            uuidutil.offline_uuid("SamsaRa"))

    def test_normalize(self):
        u = "00000000-0000-3007-998F-FD4DD1C8AAD4"
        self.assertEqual(uuidutil.normalize(u), "00000000-0000-3007-998f-fd4dd1c8aad4")
        self.assertEqual(uuidutil.normalize("{0000000000003007998ffd4dd1c8aad4}"),
                         "00000000-0000-3007-998f-fd4dd1c8aad4")

    def test_validate(self):
        self.assertEqual(uuidutil.validate("8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4"), [])
        self.assertTrue(uuidutil.validate("not-a-uuid"))
        self.assertTrue(uuidutil.validate("8c483fd9-ea46-9ec2-987b-d6e3bc5d1bd4"))  # 版本位 9

    def test_variant_and_kind(self):
        self.assertEqual(uuidutil.variant("8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4"), "RFC4122")
        self.assertEqual(uuidutil.kind("8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4"), "offline-v3")
        self.assertEqual(uuidutil.kind("14b3b591-4643-43a1-8325-80abc45487ee"), "online-v4")


if __name__ == "__main__":
    unittest.main()
