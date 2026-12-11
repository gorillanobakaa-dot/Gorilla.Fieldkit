"""Wi-Fi Direct probe: is a device's Wi-Fi radio on the air *right now*?

Used to tell 'TV Wi-Fi hardware dead' from 'TV Wi-Fi software/settings problem':
if the laptop discovers the TV over Wi-Fi Direct (screen-mirroring radio),
the TV's Wi-Fi chip and antenna work.
"""

import asyncio
import time

PROPS = ["System.Devices.Aep.IsPresent", "System.Devices.Aep.SignalStrength", "System.Devices.Aep.IsPaired",
         "System.Devices.Aep.DeviceAddress"]


async def _find():
    from winrt.windows.devices.enumeration import DeviceInformation, DeviceInformationKind
    from winrt.windows.devices.wifidirect import WiFiDirectDevice, WiFiDirectDeviceSelectorType
    from winrt.system import unbox_boolean, unbox_int32, unbox_string
    sel = WiFiDirectDevice.get_device_selector(WiFiDirectDeviceSelectorType.ASSOCIATION_ENDPOINT)
    coll = await DeviceInformation.find_all_async_with_kind_aqs_filter_and_additional_properties(
        sel, PROPS, DeviceInformationKind.ASSOCIATION_ENDPOINT)
    out = []
    for d in coll:
        p = d.properties

        def g(k, unbox):
            try:
                v = p.lookup(k) if p.has_key(k) else None
                return unbox(v) if v is not None else None
            except Exception:
                return None
        out.append({"name": d.name, "id": d.id, "present": g(PROPS[0], unbox_boolean),
                    "signal": g(PROPS[1], unbox_int32), "paired": g(PROPS[2], unbox_boolean),
                    "address": g(PROPS[3], unbox_string)})
    return out


def devices():
    return asyncio.run(_find())


def is_on_air(mac, seconds=20):
    """(present, info) for a Wi-Fi Direct MAC like '02:00:5e:00:00:02'."""
    mac = mac.lower()
    end = time.time() + seconds
    last = None
    while time.time() < end:
        for d in devices():
            if mac in d["id"].lower():
                last = d
                if d["present"]:
                    return True, d
        time.sleep(2)
    return False, last
