# Project Data

Every Harnice project keeps its design in a few lists. Build instructions write them, and every drawing, BOM, and export is derived from them. This page says what each list is for. The columns of each one are in the data schemas. See [Schema](../getting_started/schema.md).

## Instances

An instances file is a list of every physical or notional item, idea, note, part, instruction, circuit, drawing element, thing, or concept that describes how to build a harness or system.

It is the single source of truth for the project you are working on. Other inputs, especially build instructions (your Python script), build this file, and all output documentation is derived from it.

- Harnesses and systems each have one (`instances.json`).
- Each instance has an `item_type`. Harnice supports a fixed set of item types. An underscore joins two words into one name (`harness_connector`). A hyphen means hierarchy: a `cable-segment` is the part of a `cable` that runs along one `segment`.
- You may add your own columns.
- A system also writes a **post-harness instances file**: the system's instances plus the instances each harness added at the harness level.

## Signals lists

A signals list defines every signal going into or out of a device or disconnect. It is the primary way Harnice stores information about a device.

![The signals list those instructions produce](images/signals-list-table.png)

Signals lists are usually repetitive, long, and deterministic. Harnice helps you write them with build instructions: Python rules that build the list for you.

![Build instructions that write a device signals list](images/signals-list-build-instructions.png)

Harnice checks these rules every time you build the device that owns the list:

{% include-markdown "fragments/signals_list_requirements.md" %}

## Channel maps

A channel map lists the channels on the devices within each group of connected harnesses. Each completed pairing is a mapped channel. Rows that are not paired are unmapped channels. How mapping works is on [Systems](systems.md#channel-and-passthrough-mapping).

## Passthrough maps

A passthrough map lists every passthrough channel in the system: a channel with exactly two endpoints on the same device. A build creates the map, optionally routes required hops through it, then resolves it into the channel map's chains.

## Circuits lists

A circuits list is every individual electrical connection that must be present in your system or harness to satisfy the channel and passthrough maps.

## Networks

A harness has an available network (every path it could take), a chosen network (the one path it takes), and a flattened network (the 2D drawing). See [Networks](networks.md).

## Revision history

A record of every revision of a part and its release status. It lives in the part number folder, next to the revision folders, and it is how Harnice knows what kind of project a folder is.

## Library history

A report of what the most recent build imported from libraries, and which revision of each part it used.
