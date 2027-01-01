#!/usr/bin/env python3
import asyncio
import contextlib
import importlib.util
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from aioesphomeapi.core import TimeoutAPIError

ROOT = Path(__file__).resolve().parent
IMPL = ROOT / "invoke_service.py"
SPEC = importlib.util.spec_from_file_location("invoke_service", IMPL)
mod = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(mod)


class FakeClient:
    def __init__(self, host, port, password=None, noise_psk=None, services=(), fail_graceful_disconnect=False):
        self.services = list(services)
        self.fail_graceful_disconnect = fail_graceful_disconnect
        self.executed = []
        self.disconnect_forces = []

    async def connect(self, login=True):
        return None

    async def device_info_and_list_entities(self):
        info = SimpleNamespace(name="ct30w-open", mac_address="C8:C9:A3:0B:35:EA", esphome_version="2026.7.4")
        return info, [], self.services

    async def execute_service(self, service, data):
        self.executed.append((service.name, dict(data)))

    async def disconnect(self, force=False):
        self.disconnect_forces.append(force)
        if self.fail_graceful_disconnect and not force:
            raise TimeoutAPIError("Timeout waiting for DisconnectResponse after 10.0s")


def make_service(name, args=()):
    return SimpleNamespace(name=name, key=abs(hash(name)) % 1000000, args=[SimpleNamespace(name=a) for a in args])


def make_args(service=None, data="{}", expect_reboot=False):
    return SimpleNamespace(host="192.0.2.10", service=service, data=data, expect_reboot=expect_reboot)


def run_with_fake(args, fake):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = asyncio.run(mod.run(args, client_factory=lambda *a, **kw: fake))
    return rc, out.getvalue().splitlines()


class InvokeServiceTests(unittest.TestCase):
    def test_migrate_eboot_force_disconnects_without_flag(self):
        fake = FakeClient(None, None, services=[make_service("migrate_eboot", ["expected_size", "expected_crc"])],
                          fail_graceful_disconnect=True)
        rc, lines = run_with_fake(
            make_args("migrate_eboot", '{"expected_size":460544,"expected_crc":"b5b2e9f7"}'), fake
        )
        self.assertEqual(rc, 0)
        self.assertEqual(fake.disconnect_forces, [True])
        self.assertEqual(fake.executed, [("migrate_eboot", {"expected_size": 460544, "expected_crc": "b5b2e9f7"})])
        self.assertEqual(json.loads(lines[-1])["event"], "executed")

    def test_stock_boot_rollback_force_disconnects(self):
        fake = FakeClient(None, None, services=[make_service("stock_boot_rollback", ["url"])],
                          fail_graceful_disconnect=True)
        rc, _ = run_with_fake(make_args("stock_boot_rollback", '{"url":"http://192.0.2.1/a.bin"}'), fake)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.disconnect_forces, [True])

    def test_explicit_expect_reboot_flag_for_custom_service(self):
        fake = FakeClient(None, None, services=[make_service("custom_reboot")], fail_graceful_disconnect=True)
        rc, _ = run_with_fake(make_args("custom_reboot", expect_reboot=True), fake)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.disconnect_forces, [True])

    def test_regular_service_still_disconnects_gracefully(self):
        fake = FakeClient(None, None, services=[make_service("run_sweep")])
        rc, _ = run_with_fake(make_args("run_sweep"), fake)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.disconnect_forces, [False])

    def test_list_only_does_not_execute_service(self):
        fake = FakeClient(None, None, services=[make_service("run_sweep")])
        rc, lines = run_with_fake(make_args(None), fake)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.executed, [])
        self.assertEqual(fake.disconnect_forces, [False])
        self.assertEqual(len(lines), 1)


if __name__ == "__main__":
    unittest.main()
