"""Example ``~/.arturo/repl.py`` - Python preset functions for the REPL.

Copy to ``~/.arturo/repl.py``.  Public functions become words before the
first prompt, so they work on the very first line of input.  ``~/.arturo/repl.art``
(the upstream startup file) is loaded right after this one and still follows
``console.art`` semantics.

Note: this is a *user* file.  The repository's ``arturo/repl.py`` is the REPL
implementation itself.
"""
import os
import time


def pwd() -> str:
    """current working directory
    ;; returns: :string
    ;; example: {
    ;;     print pwd
    ;; }
    """
    return os.getcwd()


def clock() -> str:
    """current local time as HH:MM:SS
    ;; returns: :string
    ;; example: {
    ;;     print clock
    ;; }
    """
    return time.strftime("%H:%M:%S")
