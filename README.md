# IFC Relocator

Relocate one IFC model so that it shares the **location and orientation** of
another IFC model.

You give the tool two IFC files:

* a **reference** model — the one whose location you want to copy, and
* a **target** model — the one you want to move.

The tool reads the reference model's **X / Y / Z coordinates** and its
**rotation against true north**, then writes those values onto a copy of the
target model. The result is a new IFC file that is georeferenced exactly like
the reference, so the two models line up when they are federated in a
coordination tool.

The geometry is **never modified** — only the georeferencing metadata is
written, which is the standard, reversible way to position an IFC model.

The graphical interface is built with **PySide6** and all IFC handling is done
with **ifcopenshell**.

---

## How it works

IFC models are georeferenced with a *map conversion* (`IfcMapConversion`),
which stores:

| Value | Meaning |
| --- | --- |
| `Eastings`, `Northings`, `OrthogonalHeight` | the **X, Y, Z** position of the model's local origin in the projected coordinate system |
| `XAxisAbscissa`, `XAxisOrdinate` | the **rotation** of the model relative to grid north |
| `Scale` | the map scale factor (usually `1.0`) |

In addition the model may declare a **projected CRS** (`IfcProjectedCRS`, e.g.
`EPSG:25832`) and a **true north** direction. The relocator reads all of these
from the reference model and applies them to the target model.

When the reference model is not formally georeferenced, the tool falls back to
reading the `IfcSite` placement (X/Y/Z) and the true north direction, so it can
still produce a sensible result.

Both **IFC4** (and IFC4X3) and the older **IFC2X3** schema are supported —
IFC2X3 stores the same information in the `ePSet_MapConversion` /
`ePSet_ProjectedCRS` property sets.

---

## Installation

```bash
python -m pip install -r requirements.txt
# or install the package itself:
python -m pip install .
```

Requirements:

* Python ≥ 3.9
* [`ifcopenshell`](https://ifcopenshell.org/) ≥ 0.8
* [`PySide6`](https://doc.qt.io/qtforpython/) ≥ 6.5

> On a headless Linux machine the Qt libraries need a few system packages
> (`libegl1`, `libgl1`, `libxkbcommon0`, `libdbus-1-3`). The command line
> interface works without them.

---

## Usage

### Graphical interface

```bash
python -m ifc_relocator
```

1. **Model to relocate** — pick the IFC file you want to move.
2. **Read location from** — pick the IFC file whose location you want to copy.
   The location and rotation fields are filled in automatically.
3. Review (and optionally edit) the values, choose whether to copy the true
   north and the projected CRS.
4. Choose an **output** file (a sensible default is suggested).
5. Click **Relocate**.

The window is laid out top to bottom:

```
┌ IFC Relocator ─────────────────────────────────────────────┐
│ 1. Input models                                            │
│    Model to relocate : [ …/target.ifc        ] [Browse…]   │
│      current location: E=0.000 N=0.000 H=0.000 …  [site]   │
│    Read location from: [ …/reference.ifc     ] [Browse…]   │
│      location: E=548120.500 N=5804512.250 … [map_conversion]│
│                                                            │
│ 2. Location and rotation to apply   (read, editable)       │
│    Eastings (X) [548120.5]   Northings (Y) [5804512.25]    │
│    Height   (Z) [36.75]      Scale         [1]             │
│    Grid rotation (°) [20.0]  ☑ True north (°) [18]         │
│                                                            │
│ 3. Projected CRS (optional)   ☑ copy onto relocated model  │
│    Name [EPSG:25832]  Geodetic datum [ETRS89]  …           │
│                                                            │
│ 4. Output                                                  │
│    Save relocated model as: [ …/target_relocated.ifc ] […] │
│                                              [ Relocate ]   │
│ Log ────────────────────────────────────────────────────  │
│   Set map conversion to E=548120.500 N=5804512.250 …       │
└────────────────────────────────────────────────────────────┘
```

### Command line

```bash
# Inspect the location stored in a model
python -m ifc_relocator.cli read reference.ifc

# Relocate target.ifc to match reference.ifc
python -m ifc_relocator.cli relocate target.ifc reference.ifc -o relocated.ifc
```

Options for `relocate`:

* `-o, --output` — output path (default `<target>_relocated.ifc`)
* `--no-true-north` — do not copy the true north direction
* `--no-crs` — do not copy the projected CRS metadata

### From Python

```python
from ifc_relocator import core

# Read the location of a model
geo = core.read_georeference_from_path("reference.ifc")
print(geo.summary())

# Relocate one model to match another
result = core.relocate_file("target.ifc", "reference.ifc", "relocated.ifc")
print(result.after.summary())
```

---

## Project layout

```
ifc_relocator/
    __init__.py     package exports
    core.py         georeferencing read / write logic (ifcopenshell)
    app.py          PySide6 graphical interface
    cli.py          command line interface
    __main__.py     `python -m ifc_relocator` launches the GUI
tests/
    test_core.py    round-trip tests
    make_samples.py generates sample reference / target IFC files
requirements.txt
pyproject.toml
```

---

## Trying it out with the sample models

```bash
# create samples/reference.ifc and samples/target.ifc
python tests/make_samples.py

# relocate the target to match the reference
python -m ifc_relocator.cli relocate samples/target.ifc samples/reference.ifc \
    -o samples/relocated.ifc
```

---

## Running the tests

```bash
python tests/test_core.py
# or, with pytest:
python -m pytest tests/test_core.py
```

---

## Notes and limitations

* Relocation is implemented as **georeferencing metadata**, not by baking new
  coordinates into the geometry. This is the recommended, non-destructive
  approach: the local coordinates in the file stay the same, and the map
  conversion describes where that local origin sits in the real world.
* Getting georeferencing right is a genuinely tricky topic. Always validate the
  result in your BIM/coordination software. See the
  [Bonsai georeferencing guide](https://docs.bonsaibim.org/guides/authoring/georeferencing.html)
  for background.
* Grid north and true north are **not** the same thing; the tool keeps them
  separate and copies both.
