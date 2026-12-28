"""Local structured technical logs and separate non-rotating audit events.

No source payloads, drawing identifiers, tag values, tokens or CLI arguments
are written. Events contain bounded, caller-selected metadata. The audit
file is append-only by this application, not tamper-proof storage.
"""
from datetime import datetime, timezone
from functools import wraps
import csv
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time
import uuid

LEVELS=("DEBUG","INFO","WARNING","ERROR","CRITICAL")
_LOG=logging.getLogger("dexpi_engineering.events")
_LOG.propagate=False
_LOG.addHandler(logging.NullHandler())
_DIR=None
_SESSION=None
# Only numeric counters, enums and revision digests may be supplied by callers.
_FIELDS={"duration_ms","exit_code","error_type","action","outcome","revision","base_sha256",
         "result_sha256","actions","cases","findings","routes","found","coverage_complete",
         "output_written","status_code","kind","count","tool"}


def default_dir():
    return Path(os.environ.get("DEXPI_LOG_DIR") or Path.home()/".dexpi-engineering"/"logs")


class PrivateRotatingHandler(RotatingFileHandler):
    def _open(self):
        return open(self.baseFilename,self.mode,encoding=self.encoding,errors=self.errors,
                    opener=lambda path,flags:os.open(path,flags,0o600))


def configure(directory=None,level="INFO",max_bytes=2*1024*1024,backups=5):
    """Use one rotating technical stream per process; keep audit separate."""
    global _DIR,_SESSION
    if level not in LEVELS or type(max_bytes) is not int or max_bytes<128 or type(backups) is not int or backups<1:
        raise ValueError("Invalid logging settings")
    d=Path(directory) if directory is not None else default_dir()
    d.mkdir(parents=True,exist_ok=True,mode=0o700)
    for h in list(_LOG.handlers):
        _LOG.removeHandler(h);h.close()
    _DIR=d
    _SESSION=uuid.uuid4().hex[:16]
    path=d/f"technical-{_SESSION}.jsonl"
    # Private creation, also for the first file. Rotated backups retain mode.
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
    handler=PrivateRotatingHandler(path,maxBytes=max_bytes,backupCount=backups,encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    _LOG.addHandler(handler);_LOG.setLevel(getattr(logging,level))
    return d


def close():
    """Close the current process stream (useful for embedded hosts and tests)."""
    global _DIR,_SESSION
    for h in list(_LOG.handlers):
        _LOG.removeHandler(h);h.close()
    _LOG.addHandler(logging.NullHandler())
    _DIR=None;_SESSION=None


def directory():
    return _DIR if _DIR is not None else default_dir()


def record(event,level,fields):
    # Event names are fixed by callers; never copy arbitrary request paths.
    safe={k:v for k,v in fields.items() if k in _FIELDS and
          (v is None or type(v) in (str,int,float,bool))}
    return {"timestamp":datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level":level,"event":event,"session":_SESSION,**safe}


def emit(event,level="INFO",**fields):
    if level not in LEVELS:
        raise ValueError("Unknown log level")
    if _DIR is not None:
        _LOG.log(getattr(logging,level),json.dumps(record(event,level,fields),ensure_ascii=False,allow_nan=False))


def audit(event,**fields):
    if _DIR is None:
        return
    row=record(event,"INFO",fields)
    row["stream"]="audit"
    # One append syscall per bounded event; no rotation/deletion by application.
    data=(json.dumps(row,ensure_ascii=False,allow_nan=False)+"\n").encode()
    fd=os.open(_DIR/"audit.jsonl",os.O_APPEND|os.O_CREAT|os.O_WRONLY,0o600)
    try:
        if os.write(fd,data)!=len(data):
            raise OSError("Incomplete audit append")
    finally:
        os.close(fd)


def traced(name):
    """Track fixed operation names, duration and exception class, not arguments."""
    def decorate(fn):
        @wraps(fn)
        def wrapper(*args,**kwargs):
            t=time.perf_counter()
            emit("operation_started","DEBUG",action=name)
            try:
                result=fn(*args,**kwargs)
                emit("operation_completed",action=name,duration_ms=round((time.perf_counter()-t)*1000,3))
                return result
            except Exception as exc:
                emit("operation_failed","ERROR",action=name,error_type=type(exc).__name__,
                     duration_ms=round((time.perf_counter()-t)*1000,3))
                raise
        return wrapper
    return decorate


def read_events(kind="technical",level=None,limit=200,*,path=None):
    if kind not in ("technical","audit") or level not in (None,*LEVELS) or type(limit) is not int or not 1<=limit<=5000:
        raise ValueError("Invalid log query")
    d=Path(path) if path is not None else directory()
    files=list(d.glob("technical-*.jsonl*")) if kind=="technical" else [d/"audit.jsonl"]
    # Read a bounded tail per stream and limit total files to prevent an
    # unbounded interactive query. Corrupt/incomplete lines are skipped.
    files=[f for f in files if f.is_file() and not f.is_symlink()]
    files.sort(key=lambda f:f.stat().st_mtime,reverse=True)
    records=[]
    skipped=0
    for f in files[:100]:
        with f.open("rb") as stream:
            size=f.stat().st_size
            stream.seek(max(0,size-4*1024*1024))
            if size>4*1024*1024:
                stream.readline()
            for line in stream:
                try:
                    row=json.loads(line)
                    if isinstance(row,dict) and isinstance(row.get("timestamp"),str) and (level is None or row.get("level")==level):
                        records.append(row)
                except (ValueError,UnicodeError):
                    skipped+=1
    records.sort(key=lambda r:r["timestamp"],reverse=True)
    return {"kind":kind,"records":records[:limit],"skipped_invalid_lines":skipped,
            "limited":len(records)>limit or len(files)>100 or any(f.stat().st_size>4*1024*1024 for f in files[:100])}


def as_csv(result):
    fields=["timestamp","level","event","session",*sorted(_FIELDS)]
    f=io.StringIO();w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore");w.writeheader()
    for r in result["records"]:
        # Protect spreadsheet applications from formula interpretation.
        w.writerow({k:("'"+v if isinstance(v,str) and v[:1] in ("=","+","-","@","\t","\r") else v) for k,v in r.items()})
    return f.getvalue()
