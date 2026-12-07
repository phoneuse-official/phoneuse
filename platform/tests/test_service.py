import pytest

from backend import service, usb


def test_lease_acquire_reuses_lookup_until_usb_event(monkeypatch, tmp_path):
    monkeypatch.setattr(service, 'STATE', tmp_path)
    monkeypatch.setattr(service, 'DB', tmp_path / 'test.sqlite3')
    service.initialize()
    controller = service.Controller()
    device = 'synthetic-device'
    owner = {'hash': 'test-owner', 'devices': [device]}
    lookups = []
    devices = [{'SerialNumber': device, 'DeviceID': 1}]

    def list_usb():
        lookups.append(True)
        return devices

    monkeypatch.setattr(usb, 'list_usb', list_usb)
    usb._device_ids.reset(live=True)

    assert controller.acquire(owner, device)['device'] == device
    assert controller.acquire(owner, device)['device'] == device
    assert len(lookups) == 1

    devices.clear()
    usb._device_ids.reset(live=True)
    with pytest.raises(usb.DeviceError, match='The phone is offline'):
        controller.acquire(owner, device)
    assert len(lookups) == 2
