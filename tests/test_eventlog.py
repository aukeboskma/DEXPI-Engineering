"""Local logging, rotation, audit separation and privacy tests."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from dexpi_engineering import eventlog
from dexpi_engineering.cli import main
from unittest.mock import patch

@contextmanager
def configured_log(directory, *args, **kwargs):
    eventlog.configure(directory, *args, **kwargs)
    try:
        yield
    finally:
        eventlog.close()


class LoggingTests(unittest.TestCase):
    def tearDown(self):
        eventlog.close()
    def test_log_levels_and_audit_separation(self):
        with tempfile.TemporaryDirectory() as t, configured_log(t,"WARNING"):
            eventlog.emit("ignored_information","INFO")
            eventlog.emit("fictional_warning","WARNING",action="test",raw_payload="PRIVATE_SENTINEL")
            eventlog.emit("fictional_error","ERROR",error_type="ValueError")
            eventlog.audit("fictional_revision",revision=2,output_written=True)
            technical=eventlog.read_events(path=t)
            self.assertEqual({r["event"] for r in technical["records"]},{"fictional_warning","fictional_error"})
            self.assertEqual(len(eventlog.read_events(level="ERROR",path=t)["records"]),1)
            self.assertEqual(eventlog.read_events("audit",path=t)["records"][0]["revision"],2)
            self.assertNotIn("PRIVATE_SENTINEL",str(technical))
    def test_rotation_does_not_remove_audit(self):
        with tempfile.TemporaryDirectory() as t, configured_log(t,"DEBUG",max_bytes=350,backups=2):
            eventlog.audit("keep_revision",revision=1)
            for i in range(25):
                eventlog.emit("rotation_test","DEBUG",count=i)
            self.assertLessEqual(len(list(Path(t).glob("technical-*.jsonl*"))),3)
            self.assertGreater(len(list(Path(t).glob("technical-*.jsonl*"))),1)
            self.assertEqual(eventlog.read_events("audit",path=t)["records"][0]["event"],"keep_revision")
    def test_cli_logs_error_without_raw_path(self):
        with tempfile.TemporaryDirectory() as t:
            fake=Path(t)/"PRIVATE_SENTINEL.dxf"
            self.assertEqual(main(["--log-dir",t,"inspect",str(fake)]),1)
            r=eventlog.read_events(path=t,level="ERROR")
            self.assertTrue(any(x["event"]=="command_failed" for x in r["records"]))
            self.assertNotIn("PRIVATE_SENTINEL",str(r))
            # The command must release the log file, even on failure.
            technical = next(Path(t).glob("technical-*.jsonl"))
            technical.rename(technical.with_suffix(".closed"))
    def test_cli_closes_logs_on_unexpected_exception(self):
        with tempfile.TemporaryDirectory() as t:
            with patch("dexpi_engineering.cli.execute", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    main(["--log-dir", t, "inspect", "fictional.dxf"])
            technical = next(Path(t).glob("technical-*.jsonl"))
            technical.rename(technical.with_suffix(".closed"))
    def test_trace_logs_type_without_exception_message(self):
        with tempfile.TemporaryDirectory() as t, configured_log(t):
            @eventlog.traced("fictional_test")
            def fail():
                raise ValueError("PRIVATE_SENTINEL")
            with self.assertRaises(ValueError):fail()
            r=eventlog.read_events(path=t)
            self.assertEqual(r["records"][0]["error_type"],"ValueError")
            self.assertNotIn("PRIVATE_SENTINEL",str(r))
    def test_filtered_csv_and_invalid_query(self):
        with tempfile.TemporaryDirectory() as t, configured_log(t):
            eventlog.emit("fictional_event",action="=example")
            self.assertIn("'=example",eventlog.as_csv(eventlog.read_events(path=t)))
            with self.assertRaises(ValueError):eventlog.read_events(kind="../other",path=t)
