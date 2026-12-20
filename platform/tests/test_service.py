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


@pytest.fixture
def scripted_controller(monkeypatch, tmp_path):
    monkeypatch.setattr(service, 'STATE', tmp_path)
    monkeypatch.setattr(service, 'DB', tmp_path / 'test.sqlite3')
    service.initialize()
    controller = service.Controller()
    controller.sessions['synthetic-device'] = 'session'
    monkeypatch.setattr(controller, 'check_lease', lambda owner, device: None)
    errors = []

    def wda(device, method, path, body=None):
        if errors:
            raise errors.pop(0)
        return {'value': {'displayed': False, 'enabled': True}[path.rsplit('/', 1)[-1]]
                if '/element/' in path else None}

    monkeypatch.setattr(service, 'wda_request', wda)

    def perform(action, params, error=None):
        if error:
            errors.append(error)
        return controller.perform({'hash': 'test-owner'}, 'synthetic-device', action, params)

    return controller, perform


@pytest.mark.parametrize('message', ['WDA: no such alert', 'WDA: no such element',
                                     'WDA: stale element reference', 'WDA: invalid element state'])
def test_element_scoped_wda_errors_keep_the_session(scripted_controller, message):
    controller, perform = scripted_controller
    with pytest.raises(usb.DeviceError, match=message):
        perform('alert_text', {}, usb.DeviceError(message))
    assert controller.sessions['synthetic-device'] == 'session'


def test_element_prechecks_keep_the_session(scripted_controller):
    controller, perform = scripted_controller
    with pytest.raises(usb.DeviceError, match='hidden or disabled'):
        perform('element_click', {'session_id': 'session', 'element_id': 'target'})
    with pytest.raises(usb.DeviceError, match='session has expired'):
        perform('element_state', {'session_id': 'previous', 'element_id': 'target'})
    assert controller.sessions['synthetic-device'] == 'session'


@pytest.mark.parametrize('error', [usb.DeviceError('WDA: invalid session id'),
                                   usb.DeviceError('WebDriverAgent is unavailable: ConnectionResetError')])
def test_session_and_transport_errors_drop_the_session(scripted_controller, error):
    controller, perform = scripted_controller
    with pytest.raises(usb.DeviceError):
        perform('alert_text', {}, error)
    assert 'synthetic-device' not in controller.sessions


def test_new_session_reapplies_task_settings_before_use(scripted_controller, monkeypatch):
    controller, perform = scripted_controller
    controller.session_settings['synthetic-device'] = {'shouldUseCompactResponses': False}
    calls = []

    def wda(device, method, path, body=None):
        calls.append((method, path, body))
        if path == '/session':
            return {'sessionId': 'fresh'}
        return {'value': 'text'}

    monkeypatch.setattr(service, 'wda_request', wda)
    controller.sessions.pop('synthetic-device')
    assert perform('alert_text', {}) == 'text'
    assert perform('alert_text', {}) == 'text'
    assert calls == [('POST', '/session', {'capabilities': {'alwaysMatch': {}}}),
                     ('POST', '/session/fresh/appium/settings', {'settings': {'shouldUseCompactResponses': False}}),
                     ('GET', '/session/fresh/alert/text', None),
                     ('GET', '/session/fresh/alert/text', None)]


def test_new_session_is_not_cached_when_settings_fail(scripted_controller, monkeypatch):
    controller, perform = scripted_controller
    controller.session_settings['synthetic-device'] = {'shouldUseCompactResponses': False}

    def wda(device, method, path, body=None):
        if path == '/session':
            return {'sessionId': 'fresh'}
        raise usb.DeviceError('WDA: invalid argument')

    monkeypatch.setattr(service, 'wda_request', wda)
    controller.sessions.pop('synthetic-device')
    with pytest.raises(usb.DeviceError, match='invalid argument'):
        perform('alert_text', {})
    assert 'synthetic-device' not in controller.sessions


def test_new_session_without_task_settings_changes_nothing(scripted_controller, monkeypatch):
    controller, perform = scripted_controller
    paths = []

    def wda(device, method, path, body=None):
        paths.append(path)
        return {'sessionId': 'fresh'} if path == '/session' else {'value': None}

    monkeypatch.setattr(service, 'wda_request', wda)
    controller.sessions.pop('synthetic-device')
    perform('alert_text', {})
    assert paths == ['/session', '/session/fresh/alert/text']
