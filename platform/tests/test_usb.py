import plistlib
import socket
import struct

import pytest

from backend import usb


RESPONSE = b'HTTP/1.1 200 OK\r\nContent-Length: 13\r\nConnection: close\r\n\r\n{"value": []}'


@pytest.fixture(autouse=True)
def mux(monkeypatch):
    state = {'devices': [{'SerialNumber': 'synthetic-device', 'DeviceID': 1}], 'listed': 0,
             'open': {1}, 'connects': [], 'peers': []}

    def list_usb():
        state['listed'] += 1
        return list(state['devices'])

    def connect(device_id, port):
        assert port == 8100
        state['connects'].append(device_id)
        if device_id not in state['open']:
            raise usb.DeviceError('Device port not open; start WebDriverAgent on the iPhone first')
        ours, peer = socket.socketpair()
        peer.sendall(RESPONSE)
        state['peers'].append(peer)
        return ours

    usb._device_ids.reset(live=True)
    monkeypatch.setattr(usb, 'list_usb', list_usb)
    monkeypatch.setattr(usb, 'connect', connect)
    yield state
    for peer in state['peers']:
        peer.close()


def test_repeated_requests_reuse_the_usb_device_lookup(mux):
    for _ in range(3):
        assert usb.wda_request('synthetic-device', 'GET', '/status') == {'value': []}
    assert mux['listed'] == 1
    assert mux['connects'] == [1, 1, 1]


def test_reattached_phone_is_found_again(mux):
    usb.wda_request('synthetic-device', 'GET', '/status')
    mux['devices'] = [{'SerialNumber': 'synthetic-device', 'DeviceID': 2}]
    mux['open'] = {2}
    assert usb.wda_request('synthetic-device', 'GET', '/status') == {'value': []}
    assert mux['listed'] == 2
    assert mux['connects'] == [1, 1, 2]
    usb.wda_request('synthetic-device', 'GET', '/status')
    assert mux['listed'] == 2


def test_unplugged_phone_is_reported_offline(mux):
    usb.wda_request('synthetic-device', 'GET', '/status')
    mux['devices'] = []
    mux['open'] = set()
    with pytest.raises(usb.DeviceError, match='offline'):
        usb.wda_request('synthetic-device', 'GET', '/status')
    with pytest.raises(usb.DeviceError, match='offline'):
        usb.wda_request('synthetic-device', 'GET', '/status')


def test_closed_wda_port_is_not_retried_on_the_same_device(mux):
    usb.wda_request('synthetic-device', 'GET', '/status')
    mux['open'] = set()
    with pytest.raises(usb.DeviceError, match='start WebDriverAgent'):
        usb.wda_request('synthetic-device', 'GET', '/status')
    assert mux['connects'] == [1, 1]
    assert mux['listed'] == 2


def test_unknown_phone_is_offline_without_connecting(mux):
    with pytest.raises(usb.DeviceError, match='offline'):
        usb.wda_request('other-device', 'GET', '/status')
    assert mux['connects'] == []


def test_lookup_is_not_cached_without_a_live_listener(mux):
    usb._device_ids.reset(live=False)
    usb.wda_request('synthetic-device', 'GET', '/status')
    usb.wda_request('synthetic-device', 'GET', '/status')
    assert mux['listed'] == 2


def mux_message(payload):
    body = plistlib.dumps(payload)
    return struct.pack('<IIII', len(body) + 16, 1, 8, 1) + body


def test_mux_events_and_daemon_loss_drop_cached_ids(mux):
    cache = usb._device_ids
    ours, daemon = socket.socketpair()
    seen = []
    original_reset = cache.reset

    def reset(live):
        original_reset(live)
        seen.append(live)
        if len(seen) == 1:
            cache.put('synthetic-device', 1, cache.snapshot())
            daemon.sendall(mux_message({'MessageType': 'Attached', 'DeviceID': 1}))
        elif len(seen) == 2:
            assert cache.get('synthetic-device') is None
            cache.put('synthetic-device', 1, cache.snapshot())
            daemon.close()

    cache.reset = reset
    try:
        cache.listen(ours, {'Number': 0})
    finally:
        ours.close()
    assert seen == [True, True, False]
    assert cache.get('synthetic-device') is None
    usb.wda_request('synthetic-device', 'GET', '/status')
    usb.wda_request('synthetic-device', 'GET', '/status')
    assert mux['listed'] == 2


def test_lookup_started_before_an_event_is_not_cached(mux):
    cache = usb._device_ids
    generation = cache.snapshot()
    cache.reset(live=True)
    cache.put('synthetic-device', 1, generation)
    assert cache.get('synthetic-device') is None
