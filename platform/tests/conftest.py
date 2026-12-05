import pytest

from backend import usb


@pytest.fixture(autouse=True)
def no_usbmuxd_listener(monkeypatch):
    monkeypatch.setattr(usb, '_device_ids', usb.DeviceIdCache())
    monkeypatch.setattr(usb.DeviceIdCache, 'ensure_listener', lambda self: None)
