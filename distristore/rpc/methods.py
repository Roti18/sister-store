"""Registry Method ID (kontrak §6.4) & Status (§6.5)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Status(IntEnum):
    OK = 0
    NOT_FOUND = 1
    BAD_REQUEST = 2
    INTEGRITY_ERROR = 3
    INTERNAL_ERROR = 4
    UNKNOWN_METHOD = 5
    LOOP_DETECTED = 6


@dataclass(frozen=True)
class Method:
    id: int
    name: str
    at_most_once: bool = False


PING = Method(1, "PING")
FIND_SUCCESSOR = Method(2, "FIND_SUCCESSOR")
STORE_FILE = Method(3, "STORE_FILE", True)
RETRIEVE_FILE = Method(4, "RETRIEVE_FILE")
GET_PREDECESSOR = Method(5, "GET_PREDECESSOR")
NOTIFY = Method(6, "NOTIFY")
LIST_FILES = Method(7, "LIST_FILES")
GET_SUCCESSOR_LIST = Method(8, "GET_SUCCESSOR_LIST")
JOB_SUBMIT = Method(9, "JOB_SUBMIT", True)
JOB_STATUS = Method(10, "JOB_STATUS")
DELETE_FILE = Method(11, "DELETE_FILE", True)

ALL = [PING, FIND_SUCCESSOR, STORE_FILE, RETRIEVE_FILE, GET_PREDECESSOR, NOTIFY, LIST_FILES,
       GET_SUCCESSOR_LIST, JOB_SUBMIT, JOB_STATUS, DELETE_FILE]
BY_ID = {m.id: m for m in ALL}
