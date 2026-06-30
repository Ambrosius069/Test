"""Core georeferencing read / write logic for the IFC relocator.

The public entry points are:

* :func:`read_georeference` -- extract the location + rotation of a model,
* :func:`apply_georeference` -- write that location + rotation onto a model,
* :func:`relocate_file` -- the high level "relocate file A so it matches the
  location stored in file B" operation used by both the CLI and the GUI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

import ifcopenshell
import ifcopenshell.api.georeference
import ifcopenshell.util.element
import ifcopenshell.util.geolocation as geolocation

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class ProjectedCRS:
    """Metadata describing the projected coordinate reference system.

    Mirrors the attributes of ``IfcProjectedCRS`` (and the equivalent
    ``ePSet_ProjectedCRS`` used by IFC2X3).
    """

    name: Optional[str] = None
    description: Optional[str] = None
    geodetic_datum: Optional[str] = None
    vertical_datum: Optional[str] = None
    map_projection: Optional[str] = None
    map_zone: Optional[str] = None
    map_unit: Optional[str] = None  # e.g. "METRE"

    def is_empty(self) -> bool:
        return not any(
            getattr(self, f) for f in (
                "name", "description", "geodetic_datum", "vertical_datum",
                "map_projection", "map_zone", "map_unit",
            )
        )

    def as_edit_dict(self) -> dict[str, Any]:
        """Return only the populated attributes, keyed for ``edit_georeferencing``."""
        mapping = {
            "Name": self.name,
            "Description": self.description,
            "GeodeticDatum": self.geodetic_datum,
            "VerticalDatum": self.vertical_datum,
            "MapProjection": self.map_projection,
            "MapZone": self.map_zone,
            "MapUnit": self.map_unit,
        }
        return {k: v for k, v in mapping.items() if v not in (None, "")}


@dataclass
class Georeference:
    """A model's location and orientation in a projected CRS.

    ``eastings`` / ``northings`` / ``orthogonal_height`` are the X, Y and Z
    coordinates of the model's local origin in the projected CRS.

    ``x_axis_abscissa`` / ``x_axis_ordinate`` encode the rotation of the
    model relative to grid north (they are the unitised direction of the
    local +X axis expressed in the map grid).  ``rotation`` exposes that same
    rotation as an angle in decimal degrees (anticlockwise positive).
    """

    eastings: float = 0.0
    northings: float = 0.0
    orthogonal_height: float = 0.0
    x_axis_abscissa: float = 1.0
    x_axis_ordinate: float = 0.0
    scale: float = 1.0
    true_north: Optional[float] = None  # rotation in degrees, anticlockwise +
    crs: ProjectedCRS = field(default_factory=ProjectedCRS)
    source: str = "none"  # "map_conversion" | "site" | "none"
    schema: str = ""

    # -- rotation helpers ---------------------------------------------------

    @property
    def rotation(self) -> float:
        """Rotation of the model relative to grid north, in decimal degrees."""
        return geolocation.xaxis2angle(self.x_axis_abscissa, self.x_axis_ordinate)

    @rotation.setter
    def rotation(self, degrees: float) -> None:
        self.x_axis_abscissa, self.x_axis_ordinate = geolocation.angle2xaxis(degrees)

    @classmethod
    def from_rotation(
        cls,
        eastings: float = 0.0,
        northings: float = 0.0,
        orthogonal_height: float = 0.0,
        rotation: float = 0.0,
        scale: float = 1.0,
        true_north: Optional[float] = None,
        crs: Optional[ProjectedCRS] = None,
    ) -> "Georeference":
        x, y = geolocation.angle2xaxis(rotation)
        return cls(
            eastings=eastings,
            northings=northings,
            orthogonal_height=orthogonal_height,
            x_axis_abscissa=x,
            x_axis_ordinate=y,
            scale=scale,
            true_north=true_north,
            crs=crs or ProjectedCRS(),
        )

    def is_located(self) -> bool:
        """True if any meaningful location / rotation information is present."""
        return self.source != "none"

    def summary(self) -> str:
        """Human readable multi-line description."""
        lines = [
            f"Source           : {self.source}" + (f" ({self.schema})" if self.schema else ""),
            f"Eastings  (X)    : {self.eastings:.6f}",
            f"Northings (Y)    : {self.northings:.6f}",
            f"Height    (Z)    : {self.orthogonal_height:.6f}",
            f"Grid rotation    : {self.rotation:.6f} deg",
            f"Scale            : {self.scale:g}",
        ]
        if self.true_north is not None:
            lines.append(f"True north       : {self.true_north:.6f} deg")
        else:
            lines.append("True north       : (not set / = grid north)")
        if not self.crs.is_empty():
            lines.append("Projected CRS    :")
            for label, value in (
                ("Name", self.crs.name),
                ("Geodetic datum", self.crs.geodetic_datum),
                ("Vertical datum", self.crs.vertical_datum),
                ("Map projection", self.crs.map_projection),
                ("Map zone", self.crs.map_zone),
                ("Map unit", self.crs.map_unit),
            ):
                if value:
                    lines.append(f"    {label:<14}: {value}")
        return "\n".join(lines)


@dataclass
class RelocationResult:
    """Outcome of a :func:`relocate_file` call."""

    before: Georeference
    applied: Georeference
    after: Georeference
    output_path: str
    schema: str
    messages: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _unit_name(unit: Any) -> Optional[str]:
    """Best effort human/unit name for an ``IfcNamedUnit`` (or a plain string)."""
    if unit is None:
        return None
    if isinstance(unit, str):
        return unit
    name = getattr(unit, "Name", None)
    if name:
        return str(name)
    return getattr(unit, "is_a", lambda: None)()


def _read_projected_crs(model: ifcopenshell.file) -> ProjectedCRS:
    crs = ProjectedCRS()
    try:
        data = geolocation.get_crs(model)
    except Exception:
        data = None
    if data:
        crs.name = data.get("Name")
        crs.description = data.get("Description")
        crs.geodetic_datum = data.get("GeodeticDatum")
        crs.vertical_datum = data.get("VerticalDatum")
        crs.map_projection = data.get("MapProjection")
        crs.map_zone = data.get("MapZone")
        crs.map_unit = _unit_name(data.get("MapUnit"))
    return crs


def _read_map_conversion(model: ifcopenshell.file) -> Optional[Georeference]:
    """Read an explicit ``IfcMapConversion`` (IFC4+) if present."""
    conversions = model.by_type("IfcMapConversion") if model.schema != "IFC2X3" else []
    if not conversions:
        return None
    mc = conversions[0]
    geo = Georeference(
        eastings=_f(mc.Eastings),
        northings=_f(mc.Northings),
        orthogonal_height=_f(mc.OrthogonalHeight),
        x_axis_abscissa=_f(mc.XAxisAbscissa, 1.0),
        x_axis_ordinate=_f(mc.XAxisOrdinate, 0.0),
        scale=_f(mc.Scale, 1.0),
        crs=_read_projected_crs(model),
        source="map_conversion",
        schema=model.schema,
    )
    geo.true_north = _safe_true_north(model)
    return geo


def _read_ifc2x3_map_conversion(model: ifcopenshell.file) -> Optional[Georeference]:
    """Read the ``ePSet_MapConversion`` pset used to georeference IFC2X3 files."""
    if model.schema != "IFC2X3":
        return None
    projects = model.by_type("IfcProject")
    if not projects:
        return None
    psets = ifcopenshell.util.element.get_psets(projects[0])
    mc = psets.get("ePSet_MapConversion")
    if not mc:
        return None
    geo = Georeference(
        eastings=_f(mc.get("Eastings")),
        northings=_f(mc.get("Northings")),
        orthogonal_height=_f(mc.get("OrthogonalHeight")),
        x_axis_abscissa=_f(mc.get("XAxisAbscissa"), 1.0),
        x_axis_ordinate=_f(mc.get("XAxisOrdinate"), 0.0),
        scale=_f(mc.get("Scale"), 1.0),
        crs=_read_projected_crs(model),
        source="map_conversion",
        schema=model.schema,
    )
    geo.true_north = _safe_true_north(model)
    return geo


def _read_site_placement(model: ifcopenshell.file) -> Optional[Georeference]:
    """Fallback: derive a location from the ``IfcSite`` placement + true north.

    Used when a model is not formally georeferenced with a map conversion.
    The site's local placement translation is taken as the X, Y, Z position
    and the model's true north as the rotation.
    """
    sites = model.by_type("IfcSite")
    if not sites:
        return None
    site = sites[0]
    x = y = z = 0.0
    placement = getattr(site, "ObjectPlacement", None)
    rel = getattr(placement, "RelativePlacement", None) if placement else None
    location = getattr(rel, "Location", None) if rel else None
    coords = getattr(location, "Coordinates", None) if location else None
    if coords:
        x = _f(coords[0]) if len(coords) > 0 else 0.0
        y = _f(coords[1]) if len(coords) > 1 else 0.0
        z = _f(coords[2]) if len(coords) > 2 else 0.0

    true_north = _safe_true_north(model)
    geo = Georeference(
        eastings=x,
        northings=y,
        orthogonal_height=z,
        crs=_read_projected_crs(model),
        source="site",
        schema=model.schema,
    )
    geo.rotation = true_north or 0.0
    geo.true_north = true_north
    return geo


def read_georeference(model: ifcopenshell.file) -> Georeference:
    """Read the location + rotation of *model*.

    Resolution order:

    1. an explicit ``IfcMapConversion`` (IFC4+),
    2. the ``ePSet_MapConversion`` pset (IFC2X3),
    3. the ``IfcSite`` placement + true north (any schema), used as a
       best-effort fallback when the model is not formally georeferenced.

    Always returns a :class:`Georeference`; ``source == "none"`` means no
    usable location information was found.
    """
    for reader in (
        _read_map_conversion,
        _read_ifc2x3_map_conversion,
        _read_site_placement,
    ):
        geo = reader(model)
        if geo is not None:
            return geo
    return Georeference(schema=model.schema, source="none")


def read_georeference_from_path(path: str) -> Georeference:
    """Open *path* and read its georeference."""
    return read_georeference(ifcopenshell.open(path))


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def apply_georeference(
    model: ifcopenshell.file,
    geo: Georeference,
    *,
    include_true_north: bool = True,
    include_crs: bool = True,
) -> list[str]:
    """Write *geo* onto *model* as map-conversion based georeferencing.

    This is non-destructive: it only touches the georeferencing entities
    (``IfcMapConversion`` / ``IfcProjectedCRS`` / true north) and never moves
    the actual geometry.  The georeferencing entities are created if the model
    does not have them yet.

    Returns a list of human readable messages describing what changed.
    """
    messages: list[str] = []

    # Ensure the georeferencing entities exist.
    if not _has_georeferencing(model):
        ifcopenshell.api.georeference.add_georeferencing(model)
        messages.append("Created georeferencing entities (none existed).")

    coordinate_operation = {
        "Eastings": float(geo.eastings),
        "Northings": float(geo.northings),
        "OrthogonalHeight": float(geo.orthogonal_height),
        "XAxisAbscissa": float(geo.x_axis_abscissa),
        "XAxisOrdinate": float(geo.x_axis_ordinate),
        "Scale": float(geo.scale),
    }

    projected_crs = None
    if include_crs and not geo.crs.is_empty():
        projected_crs = geo.crs.as_edit_dict()

    ifcopenshell.api.georeference.edit_georeferencing(
        model,
        coordinate_operation=coordinate_operation,
        projected_crs=projected_crs,
    )
    messages.append(
        "Set map conversion to E={Eastings:.3f} N={Northings:.3f} "
        "H={OrthogonalHeight:.3f}, rotation={rot:.4f} deg, scale={Scale:g}.".format(
            rot=geo.rotation, **coordinate_operation
        )
    )
    if projected_crs:
        messages.append(f"Set projected CRS: {projected_crs.get('Name', '(unnamed)')}.")

    if include_true_north and geo.true_north is not None:
        ifcopenshell.api.georeference.edit_true_north(model, true_north=float(geo.true_north))
        messages.append(f"Set true north to {geo.true_north:.4f} deg.")

    return messages


def relocate_file(
    target_path: str,
    reference_path: str,
    output_path: str,
    *,
    include_true_north: bool = True,
    include_crs: bool = True,
    override: Optional[Georeference] = None,
) -> RelocationResult:
    """Relocate *target_path* to match the georeference of *reference_path*.

    The reference model is read for its location + rotation, which is then
    written onto a copy of the target model.  The original target file is left
    untouched; the result is written to *output_path*.

    If *override* is supplied it is applied instead of the reference's
    georeference (used when the user edits the values in the UI before
    running).  ``reference_path`` may be empty in that case.
    """
    target_model = ifcopenshell.open(target_path)
    before = read_georeference(target_model)

    if override is not None:
        applied = override
    else:
        applied = read_georeference_from_path(reference_path)

    messages: list[str] = []
    if not applied.is_located():
        messages.append(
            "Warning: the reference model has no usable georeferencing; "
            "applying its (empty) values anyway."
        )

    messages += apply_georeference(
        target_model,
        applied,
        include_true_north=include_true_north,
        include_crs=include_crs,
    )

    target_model.write(output_path)
    after = read_georeference(ifcopenshell.open(output_path))
    messages.append(f"Wrote relocated model to {output_path}.")

    return RelocationResult(
        before=before,
        applied=applied,
        after=after,
        output_path=output_path,
        schema=target_model.schema,
        messages=messages,
    )


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_true_north(model: ifcopenshell.file) -> Optional[float]:
    try:
        return geolocation.get_true_north(model)
    except Exception:
        return None


def _has_georeferencing(model: ifcopenshell.file) -> bool:
    if model.schema != "IFC2X3":
        if model.by_type("IfcMapConversion") or model.by_type("IfcProjectedCRS"):
            return True
        return False
    projects = model.by_type("IfcProject")
    if not projects:
        return False
    psets = ifcopenshell.util.element.get_psets(projects[0])
    return "ePSet_MapConversion" in psets or "ePSet_ProjectedCRS" in psets
