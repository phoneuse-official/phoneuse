import base64
import threading

import pytest

from backend import streaming, usb
from backend.usb import DeviceError


@pytest.mark.parametrize('current_id, attempted_ids', [(1, [1]), (2, [1, 2])])
def test_mjpeg_failure_falls_back_to_usb_webdriver_screenshot(monkeypatch, current_id, attempted_ids):
    frame = b'\xff\xd8test-jpeg\xff\xd9'
    published = threading.Event()
    lookups = []
    connections = []

    def list_usb():
        lookups.append(current_id)
        return [{'SerialNumber': 'device', 'DeviceID': current_id}]

    def connect(device_id, port):
        connections.append((device_id, port))
        raise DeviceError('no MJPEG')

    usb._device_ids.reset(live=True)
    usb._device_ids.put('device', 1, usb._device_ids.snapshot())
    monkeypatch.setattr(usb, 'list_usb', list_usb)
    monkeypatch.setattr(streaming, 'binding_for', lambda device: None)
    monkeypatch.setattr(usb, 'connect', connect)
    monkeypatch.setattr(streaming.controller, '_perform', lambda *args: base64.b64encode(frame).decode())

    original_publish = streaming.FrameSource.publish

    def publish(source, data):
        original_publish(source, data)
        published.set()
        source.stopped.set()

    monkeypatch.setattr(streaming.FrameSource, 'publish', publish)
    source = streaming.FrameSource('device')
    assert published.wait(2)
    source.thread.join(timeout=2)

    assert not source.thread.is_alive()
    assert source.transport == 'wda-screenshot'
    assert source.frame == frame
    assert source.error is None
    assert lookups == [current_id]
    assert connections == [(device_id, 9100) for device_id in attempted_ids]


def test_screenshot_stop_while_waiting_for_lock_skips_capture(monkeypatch):
    source = streaming.FrameSource.__new__(streaming.FrameSource)
    source.device = 'device'
    source.stopped = threading.Event()
    acquired = threading.Event()
    released = threading.Event()
    calls = []

    class StopDuringAcquire:
        def acquire(self, timeout):
            source.stopped.set()
            acquired.set()
            return True

        def release(self):
            released.set()

    monkeypatch.setattr(streaming.controller, 'lock', lambda device: StopDuringAcquire())
    monkeypatch.setattr(streaming.controller, '_perform', lambda *args: calls.append(args))

    source._run_screenshots()

    assert acquired.is_set()
    assert released.is_set()
    assert calls == []
