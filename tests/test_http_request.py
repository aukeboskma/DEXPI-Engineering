"""Check the bounded rejection-body handling used by both local editors."""
import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from dexpi_engineering.http_request import read_body, discard_body


def handler(length, body):
    return SimpleNamespace(headers={"Content-Length": str(length)},
                           rfile=io.BytesIO(body), connection=Mock())


class RequestTests(unittest.TestCase):
    def test_discard_bounded_body_without_parsing(self):
        request = handler(8, b"not-json")
        discard_body(request, 32)
        self.assertEqual(request.rfile.tell(), 8)
        request.connection.settimeout.assert_called_once_with(5)

    def test_oversized_and_invalid_lengths_are_not_drained(self):
        for length in (33, 0, -1, "invalid"):
            with self.subTest(length=length):
                request = handler(length, b"anything")
                discard_body(request, 32)
                self.assertEqual(request.rfile.tell(), 0)

    def test_incomplete_body_refused(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            read_body(handler(5, b"ab"), 32)
