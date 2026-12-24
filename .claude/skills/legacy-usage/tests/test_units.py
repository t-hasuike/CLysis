"""設定検証・マスキングの単体テスト。"""
import copy
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401  (bin を import パスに入れる)
from lulib import config, redact
from lulib.common import LUError

EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "config.example.json")


def load_example():
    with open(EXAMPLE, encoding="utf-8") as f:
        return json.load(f)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.cwd = tempfile.mkdtemp()

    def test_example_is_valid_but_has_nothing_enabled(self):
        cfg = load_example()
        effective, probs, unusable = config.validate(cfg, self.cwd)
        self.assertEqual(effective["sources"], [])
        self.assertEqual(len(effective["correlation_pairs"]), 2)

    def test_enabled_example_values_are_rejected(self):
        cfg = load_example()
        for s in cfg["sources"]:
            s["enabled"] = True
        effective, probs, unusable = config.validate(cfg, self.cwd)
        self.assertEqual(effective["sources"], [])
        self.assertEqual({u["id"] for u in unusable}, {"legacy-code", "legacy-runtime", "legacy-usage"})

    def test_valid_sources_pass(self):
        cfg = helpers.make_config(helpers.code_source(), helpers.logs_source(), helpers.metrics_source())
        effective, probs, unusable = config.validate(cfg, self.cwd)
        self.assertEqual(len(effective["sources"]), 3, probs)
        self.assertEqual(unusable, [])
        self.assertEqual(config.config_hash(effective), config.config_hash(copy.deepcopy(effective)))

    def test_bad_values(self):
        bad = [
            helpers.code_source(repository="acme"), helpers.code_source(commit_sha="heads/main"),
            helpers.code_source(commit_sha="c1c1c1c"), helpers.code_source(record="../other.md"),
            helpers.code_source(record="/tmp/x.md"), helpers.code_source(record=".env"),
            helpers.code_source(limits=None), helpers.code_source(limits={"max_requests": 1}),
            helpers.logs_source(account_id="123"), helpers.logs_source(groups=[]),
            helpers.logs_source(window={"start_utc": "2026-11-15T00:00:00Z", "end_utc": "2026-11-08T00:00:00Z"}),
            helpers.logs_source(window={"start_utc": "2026-11-08 00:00", "end_utc": "2026-11-15T00:00:00Z"}),
            helpers.logs_source(limits={"max_pages_per_group": 0, "max_events_per_group": 1, "max_requests": 1}),
            helpers.metrics_source(period_seconds=90),
            helpers.metrics_source(period_seconds=60),  # 想定データポイントが上限超過
        ]
        for src in bad:
            effective, probs, unusable = config.validate(helpers.make_config(src), self.cwd)
            self.assertEqual(effective["sources"], [], src)
            self.assertTrue(unusable)

    def test_fatal_errors(self):
        for change in ({"schema_version": "1.1"}, {"output_root": "../out"}, {"output_root": "/tmp/out"},
                       {"correlation_inputs": ["../x"]},
                       {"correlation_pairs": [{"static_source_id": "legacy-runtime", "dynamic_source_id": "legacy-code"}]}):
            cfg = helpers.make_config(helpers.code_source(), helpers.logs_source(), **change)
            with self.assertRaises(LUError):
                config.validate(cfg, self.cwd)
        dup = helpers.make_config(helpers.code_source(), helpers.code_source())
        with self.assertRaises(LUError):
            config.validate(dup, self.cwd)

    def test_unsupported_type_is_recorded_not_fatal(self):
        cfg = helpers.make_config(helpers.code_source(), {"id": "x-ray", "type": "datadog", "enabled": True})
        effective, probs, unusable = config.validate(cfg, self.cwd)
        self.assertEqual([s["id"] for s in effective["sources"]], ["legacy-code"])
        self.assertEqual(unusable[0]["id"], "x-ray")


class RedactTest(unittest.TestCase):
    def check(self, text, rule, config_like=False):
        out, counts = redact.mask_text(text, config_like)
        self.assertIn(rule, counts, text)
        self.assertEqual(redact.mask_text(out, config_like), (out, {}), "再適用で変わらないこと")
        return out

    def test_secret_rules(self):
        v = helpers.FAKE_VALUE
        self.assertNotIn(v, self.check("'password' => '%s'" % v, "assigned_secret"))
        self.assertNotIn(v, self.check('api_key: "%s"' % v, "assigned_secret"))
        self.assertNotIn(v, self.check("DB_PASSWORD=%s" % v, "assigned_secret", True))
        self.assertNotIn(v, self.check("mysql://root:%s@db.internal/app" % v, "conn_credentials"))
        self.check(helpers.AWS_KEY, "api_key")
        self.check("ghp_" + "a" * 36, "access_token")
        self.check("Authorization: Bearer " + "a1B2" * 8, "bearer")
        dash = "-" * 5
        self.check("%sBEGIN RSA PRIVATE KEY%s\nMIIE\n%sEND RSA PRIVATE KEY%s" % ((dash,) * 4), "private_key")
        self.check("eyJhbGciOiJ.eyJzdWIiOiIx.SflKxwRJSMeKKF", "jwt")

    def test_pii_rules(self):
        self.check("連絡先 taro.yamada@example.co.jp まで", "email")
        self.check("TEL 03-1234-5678", "phone_jp")
        self.check("card 4111 1111 1111 1111", "card_number")

    def test_not_masked(self):
        for text in ("password = getenv('DB_PASSWORD')", "token: ${SECRET_TOKEN}", "password: '<your-password>'",
                     "secretArn: arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:x",
                     "account 123456789012", "2026-11-08T00:00:00.000Z", "version 1.44.4",
                     "    secrets:\n      llm_api_key:\n        description: x",   # YAML の入れ子（実走で見つけた誤検出）
                     "password:\n  'longvalue123'"):
            self.assertEqual(redact.mask_text(text, True)[1], {}, text)

    def test_log_helpers(self):
        self.assertEqual(redact.template_path("/users/12345/orders/550e8400-e29b-41d4-a716-446655440000?t=abc"),
                         "/users/{n}/orders/{uuid}")
        self.assertEqual(redact.template_path("https://x.example/api/a@b.jp/x"), "/api/{email}/x")
        self.assertIsNone(redact.template_path("not a path"))
        self.assertEqual(redact.safe_ident("OrderController@store"), "OrderController@store")
        self.assertEqual(redact.safe_ident("App\\Http\\OrderController"), "App\\Http\\OrderController")
        self.assertIsNone(redact.safe_ident("taro.yamada@example.co.jp"))
        t = redact.template_message("User 42 paid 1,200 yen from 203.0.113.7 name=\"山田 太郎\"")
        self.assertNotIn("42", t)
        self.assertNotIn("山田", t)
        keys = {("GET", "/stores/s%d/items" % i) for i in range(30)} | {("GET", "/health")}
        self.assertEqual(set(redact.generalize_paths(keys).values()),
                         {("GET", "/stores/{var}/items"), ("GET", "/health")})


if __name__ == "__main__":
    unittest.main()
