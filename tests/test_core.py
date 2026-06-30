"""Round-trip tests for ifc_relocator.core.

Run with::

    python -m pytest tests/test_core.py
    # or, without pytest installed:
    python tests/test_core.py
"""

from __future__ import annotations

import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ifcopenshell  # noqa: E402
import ifcopenshell.api.georeference  # noqa: E402
import ifcopenshell.api.owner  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from ifc_relocator import core  # noqa: E402
from tests.make_samples import make_reference, make_target  # noqa: E402


def _build_pair(tmp):
    ref = os.path.join(tmp, "reference.ifc")
    tgt = os.path.join(tmp, "target.ifc")
    make_reference(ref)
    make_target(tgt)
    return ref, tgt


def test_read_reference_values():
    with tempfile.TemporaryDirectory() as tmp:
        ref, _ = _build_pair(tmp)
        geo = core.read_georeference_from_path(ref)
        assert geo.source == "map_conversion"
        assert math.isclose(geo.eastings, 548120.5, abs_tol=1e-6)
        assert math.isclose(geo.northings, 5804512.25, abs_tol=1e-6)
        assert math.isclose(geo.orthogonal_height, 36.75, abs_tol=1e-6)
        assert math.isclose(geo.rotation, 20.0, abs_tol=1e-4)
        assert math.isclose(geo.true_north, 18.0, abs_tol=1e-6)
        assert geo.crs.name == "EPSG:25832"
        assert geo.crs.map_zone == "32N"


def test_target_starts_unlocated():
    with tempfile.TemporaryDirectory() as tmp:
        _, tgt = _build_pair(tmp)
        geo = core.read_georeference_from_path(tgt)
        assert geo.source in ("none", "site")
        # A non-georeferenced model at the origin has no map conversion.
        assert geo.source != "map_conversion"


def test_relocate_copies_location():
    with tempfile.TemporaryDirectory() as tmp:
        ref, tgt = _build_pair(tmp)
        out = os.path.join(tmp, "relocated.ifc")
        result = core.relocate_file(tgt, ref, out)

        assert os.path.exists(out)
        after = result.after
        assert after.source == "map_conversion"
        assert math.isclose(after.eastings, 548120.5, abs_tol=1e-6)
        assert math.isclose(after.northings, 5804512.25, abs_tol=1e-6)
        assert math.isclose(after.orthogonal_height, 36.75, abs_tol=1e-6)
        assert math.isclose(after.rotation, 20.0, abs_tol=1e-4)
        assert math.isclose(after.true_north, 18.0, abs_tol=1e-6)
        assert after.crs.name == "EPSG:25832"

        # Original target file must be untouched.
        original = core.read_georeference_from_path(tgt)
        assert original.source != "map_conversion"


def test_relocate_with_override():
    with tempfile.TemporaryDirectory() as tmp:
        ref, tgt = _build_pair(tmp)
        out = os.path.join(tmp, "relocated.ifc")
        override = core.Georeference.from_rotation(
            eastings=10.0, northings=20.0, orthogonal_height=5.0, rotation=45.0,
            true_north=45.0, crs=core.ProjectedCRS(name="EPSG:2154"),
        )
        result = core.relocate_file(tgt, "", out, override=override)
        after = result.after
        assert math.isclose(after.eastings, 10.0, abs_tol=1e-6)
        assert math.isclose(after.rotation, 45.0, abs_tol=1e-4)
        assert after.crs.name == "EPSG:2154"


def test_rotation_property_roundtrip():
    geo = core.Georeference()
    for ang in (-120.0, -45.0, 0.0, 33.3, 90.0, 175.0):
        geo.rotation = ang
        assert math.isclose(((geo.rotation - ang + 180) % 360) - 180, 0.0, abs_tol=1e-6)


def test_ifc2x3_roundtrip():
    """Georeferencing must also work on the older IFC2X3 schema."""
    with tempfile.TemporaryDirectory() as tmp:
        model = ifcopenshell.file(schema="IFC2X3")
        model.create_entity("IfcProject", ifcopenshell.guid.new(), Name="P")
        # IFC2X3 stores georeferencing in psets, which require an owner.
        person = ifcopenshell.api.owner.add_person(model)
        application = ifcopenshell.api.owner.add_application(model)
        ifcopenshell.api.owner.settings.get_user = lambda f: person
        ifcopenshell.api.owner.settings.get_application = lambda f: application
        ref = os.path.join(tmp, "ref23.ifc")
        ifcopenshell.api.georeference.add_georeferencing(model)
        ifcopenshell.api.georeference.edit_georeferencing(
            model,
            coordinate_operation={
                "Eastings": 100.0, "Northings": 200.0, "OrthogonalHeight": 3.0,
                "XAxisAbscissa": 1.0, "XAxisOrdinate": 0.0, "Scale": 1.0,
            },
            projected_crs={"Name": "EPSG:2154"},
        )
        model.write(ref)

        geo = core.read_georeference_from_path(ref)
        assert geo.source == "map_conversion"
        assert math.isclose(geo.eastings, 100.0, abs_tol=1e-6)
        assert math.isclose(geo.northings, 200.0, abs_tol=1e-6)
        assert geo.crs.name == "EPSG:2154"


def _run_all():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failures = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {fn.__name__}: {exc!r}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return failures


if __name__ == "__main__":
    sys.exit(1 if _run_all() else 0)
