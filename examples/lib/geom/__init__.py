"""A folder-shaped pyart word library.

``import.library "examples/lib/geom"!`` (or a bare ``'geom`` when this
folder lives in ``~/.arturo/lib/``) loads the package and binds its public
functions as words.
"""


def area(width: float, height: float) -> float:
    """rectangle area
    ;; returns: :floating
    ;; example: {
    ;;     print area 3.0 4.0                 ; 12.0
    ;; }
    """
    return width * height


def perimeter(width: float, height: float) -> float:
    """rectangle perimeter
    ;; returns: :floating
    ;; example: {
    ;;     print perimeter 3.0 4.0            ; 14.0
    ;; }
    """
    return 2 * (width + height)
