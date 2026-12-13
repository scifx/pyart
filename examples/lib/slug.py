"""A one-file pyart word library.

Drop this file into ``~/.arturo/lib/`` (or point ``ARTURO_PATH`` at this
directory), then::

    import.library 'slug!
    print slug "Hello, World!"          ; hello-world
    print slug.sep:"_" "Hello, World!"  ; hello_world

The trailing ``!`` is Arturo's execute marker: it re-compiles the rest in a
``do`` block, so the words installed at run time are visible immediately.
A plain ``import.library 'slug`` is still valid upstream behaviour, but words
used later in the *same* compiled block would not have their arity yet.

There is no pyart import, no decorator and no registration API.  ``;;`` data
comments inside the docstring are the Arturo signature + examples, exactly
like a hand-written ``.art`` function.
"""
import re


def slug(text: str, *, sep: str = "-") -> str:
    """convert TEXT to a url-safe slug
    ;; options: [
    ;;     sep: :string « separator to use instead of a dash
    ;; ]
    ;; returns: :string
    ;; example: {
    ;;     print slug "Hello, World!"            ; hello-world
    ;;     ....
    ;;     print slug.sep:"_" "Hello, World!"    ; hello_world
    ;; }
    """
    return re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)


def double(n: int) -> int:
    """double given integer
    ;; returns: :integer
    ;; example: {
    ;;     print double 3                      ; 6
    ;; }
    """
    return n * 2
