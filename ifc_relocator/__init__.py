"""IFC Relocator.

Relocate one IFC model so that it shares the georeferencing (position +
rotation) of another IFC model.

The package is built on top of :mod:`ifcopenshell`. The georeferencing
information that is read and written is:

* the map conversion translation ``Eastings`` / ``Northings`` /
  ``OrthogonalHeight`` (the X, Y, Z location of the local origin in the
  projected coordinate reference system),
* the map conversion rotation (``XAxisAbscissa`` / ``XAxisOrdinate`` /
  ``Scale``) which encodes the rotation of the model relative to grid north,
* the optional ``TrueNorth`` direction, and
* the projected CRS metadata (``IfcProjectedCRS``).

The graphical interface lives in :mod:`ifc_relocator.app` and is built with
PySide6.
"""

from .core import (
    Georeference,
    ProjectedCRS,
    RelocationResult,
    apply_georeference,
    read_georeference,
    relocate_file,
)

__all__ = [
    "Georeference",
    "ProjectedCRS",
    "RelocationResult",
    "apply_georeference",
    "read_georeference",
    "relocate_file",
]

__version__ = "1.0.0"
