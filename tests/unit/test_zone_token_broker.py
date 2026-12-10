import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import requests

BROKER_DIR = Path(__file__).resolve().parents[2] / "images" / "mid" / "zone-token-broker"
with patch.object(sys, "path", [str(BROKER_DIR), *sys.path]):
    import zone_token_broker as broker


class TestBrokerTransientFailures(unittest.TestCase):
    def setUp(self):
        self.scope = "test-scope"
        self.credential = broker.credential(self.scope)
        self.session = Mock(spec=requests.Session)
        self.credential.client._session = self.session

    @patch.object(broker.time, "sleep")
    def test_read_timeout_recovers_and_caches_token(self, sleep):
        expires_on = int(time.time()) + 3600
        response = Mock(text=f'{{"access_token": "test-token", "expires_on": {expires_on}}}')
        self.session.get.side_effect = [requests.exceptions.ReadTimeout(), response]

        self.assertEqual(self.credential.get_token().token, "test-token")
        self.assertEqual(self.credential.get_token().token, "test-token")
        client = self.credential.client
        url = f"{client.broker_url}/{client.token_path.lstrip('/')}"
        expected = call(url, params={"scope": self.scope}, timeout=30)
        self.assertEqual(self.session.get.call_args_list, [expected, expected])
        sleep.assert_called_once()

    @patch.object(broker.time, "sleep")
    def test_dropped_connection_recovers(self, sleep):
        expires_on = int(time.time()) + 3600
        response = Mock(text=f'{{"access_token": "test-token", "expires_on": {expires_on}}}')
        reset = requests.exceptions.ConnectionError(
            "Connection aborted.", ConnectionResetError(104, "Connection reset by peer")
        )
        self.session.get.side_effect = [reset, response]

        self.assertEqual(self.credential.get_token().token, "test-token")
        self.assertEqual(self.session.get.call_count, 2)
        sleep.assert_called_once()

    @patch.object(broker.time, "sleep")
    def test_connect_timeout_recovers(self, sleep):
        expires_on = int(time.time()) + 3600
        response = Mock(text=f'{{"access_token": "test-token", "expires_on": {expires_on}}}')
        self.session.get.side_effect = [requests.exceptions.ConnectTimeout(), response]

        self.assertEqual(self.credential.get_token().token, "test-token")
        self.assertEqual(self.session.get.call_count, 2)

    @patch.object(broker.time, "sleep")
    def test_persistent_read_timeout_stops_at_attempt_limit(self, sleep):
        self.session.get.side_effect = requests.exceptions.ReadTimeout()

        with self.assertRaises(requests.exceptions.ReadTimeout):
            self.credential.get_token()
        self.assertEqual(self.session.get.call_count, broker.MAX_TOKEN_ATTEMPTS)
        self.assertEqual(sleep.call_count, broker.MAX_TOKEN_ATTEMPTS - 1)

    @patch.object(broker.time, "sleep")
    def test_persistent_dropped_connection_stops_at_attempt_limit(self, sleep):
        self.session.get.side_effect = requests.exceptions.ConnectionError("Connection aborted.")

        with self.assertRaises(requests.exceptions.ConnectionError):
            self.credential.get_token()
        self.assertEqual(self.session.get.call_count, broker.MAX_TOKEN_ATTEMPTS)
        self.assertEqual(sleep.call_count, broker.MAX_TOKEN_ATTEMPTS - 1)

    def test_auth_rejection_is_reported_immediately(self):
        response = Mock(text="access denied")
        response.raise_for_status.side_effect = requests.exceptions.HTTPError("403")
        self.session.get.return_value = response

        with self.assertRaisesRegex(broker.TokenBrokerError, "access denied"):
            self.credential.get_token()
        self.session.get.assert_called_once()
