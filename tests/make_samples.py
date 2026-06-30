"""Generate small sample IFC files for manual testing of the relocator.

Running this module writes two files into ``samples/`` (relative to the
repository root):

* ``reference.ifc`` -- a georeferenced model (the "read location from" model),
* ``target.ifc``    -- a model placed at the origin (the "model to relocate").

These are deliberately tiny: a project, a site, a building and a single wall,
which is enough to exercise the georeferencing read / write paths.
"""

from __future__ import annotations

import os

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.georeference
import ifcopenshell.api.project
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit


def _new_model(name: str) -> ifcopenshell.file:
    model = ifcopenshell.api.project.create_file(version="IFC4")
    ifcopenshell.api.root.create_entity(model, ifc_class="IfcProject", name=name)
    ifcopenshell.api.unit.assign_unit(model)
    ctx = ifcopenshell.api.context.add_context(model, context_type="Model")
    ifcopenshell.api.context.add_context(
        model, context_type="Model", context_identifier="Body",
        target_view="MODEL_VIEW", parent=ctx,
    )

    site = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSite", name="Site")
    building = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcBuilding", name="Building"
    )
    storey = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcBuildingStorey", name="Ground floor"
    )
    project = model.by_type("IfcProject")[0]
    # Spatial structure is nested with aggregation relationships.
    ifcopenshell.api.aggregate.assign_object(model, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(model, products=[building], relating_object=site)
    ifcopenshell.api.aggregate.assign_object(model, products=[storey], relating_object=building)

    # The wall is *contained* in the storey.
    wall = ifcopenshell.api.root.create_entity(model, ifc_class="IfcWall", name="Wall")
    ifcopenshell.api.spatial.assign_container(model, products=[wall], relating_structure=storey)
    return model


def make_reference(path: str) -> None:
    model = _new_model("Reference model")
    ifcopenshell.api.georeference.add_georeferencing(model)
    ifcopenshell.api.georeference.edit_georeferencing(
        model,
        coordinate_operation={
            "Eastings": 548120.5,
            "Northings": 5804512.25,
            "OrthogonalHeight": 36.75,
            "XAxisAbscissa": 0.9396926,   # cos(20 deg)
            "XAxisOrdinate": -0.3420201,  # sin(-20 deg)  -> 20 deg grid rotation
            "Scale": 1.0,
        },
        projected_crs={
            "Name": "EPSG:25832",
            "GeodeticDatum": "ETRS89",
            "MapProjection": "UTM",
            "MapZone": "32N",
        },
    )
    ifcopenshell.api.georeference.edit_true_north(model, true_north=18.0)
    model.write(path)


def make_target(path: str) -> None:
    model = _new_model("Target model")
    # Intentionally NOT georeferenced -- it sits at the local origin.
    model.write(path)


def main() -> None:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(here, "samples")
    os.makedirs(out_dir, exist_ok=True)
    ref = os.path.join(out_dir, "reference.ifc")
    tgt = os.path.join(out_dir, "target.ifc")
    make_reference(ref)
    make_target(tgt)
    print(f"Wrote {ref}")
    print(f"Wrote {tgt}")


if __name__ == "__main__":
    main()
