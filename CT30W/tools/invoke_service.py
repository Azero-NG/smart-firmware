#!/usr/bin/env python3
from __future__ import annotations
import argparse, asyncio, json
from aioesphomeapi import APIClient

# Services that reboot the device on success (esphome/eboot_migration.h: delay(250); ESP.restart();
# esphome/components/ct30w_stock_ota/ct30w_stock_ota.h: App.reboot() after 500 ms).
REBOOT_ON_SUCCESS_SERVICES = frozenset({'migrate_eboot', 'stock_boot_rollback'})


async def run(args, client_factory=APIClient) -> int:
    client=client_factory(args.host,6053,password=None,noise_psk=None)
    expect_reboot=args.expect_reboot or args.service in REBOOT_ON_SUCCESS_SERVICES
    await client.connect(login=True)
    info, _, services = await client.device_info_and_list_entities()
    print(json.dumps({'name':info.name,'mac':info.mac_address,'esphome_version':getattr(info,'esphome_version',None),'services':[{'name':s.name,'key':s.key,'args':[a.name for a in s.args]} for s in services]},sort_keys=True), flush=True)
    if not args.service:
        await client.disconnect()
        return 0
    service=next((s for s in services if s.name==args.service),None)
    if service is None:
        await client.disconnect()
        raise SystemExit(f'service not found: {args.service}')
    data=json.loads(args.data)
    await client.execute_service(service,data)
    print(json.dumps({'event':'executed','service':service.name,'data':data},sort_keys=True), flush=True)
    await asyncio.sleep(0.25)
    if expect_reboot:
        # The device reboots right after the service runs, so waiting for a graceful
        # DisconnectResponse only times out (and emits a TimeoutAPIError traceback).
        # Force-close the socket instead.
        try:
            await client.disconnect(force=True)
        except Exception:
            pass
        return 0
    try:
        await client.disconnect()
    except Exception:
        pass
    return 0

async def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',required=True)
    parser.add_argument('--service')
    parser.add_argument('--data',default='{}')
    parser.add_argument('--expect-reboot',action='store_true',
                        help='treat connection drop/disconnect timeout after the service call as expected '
                             '(always on for migrate_eboot and stock_boot_rollback)')
    return await run(parser.parse_args())

if __name__=='__main__':
    raise SystemExit(asyncio.run(main()))
