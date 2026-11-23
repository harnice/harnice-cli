# Appearance

Physical geometry (formboard segments, schematic wires, harness overlays) is plotted from an **engineering appearance** dict:

~~~json
{
    "base_color": "#000000",
    "parallelstripe": ["#000000", "#000000"],
    "perpstripe": ["#000000", "#000000"],
    "twisted": null
}
~~~

The same dict is the optional `channel_default_appearance` cell, and each value inside `signal_default_appearances`, on the channel type's `channel_types.tsv`. See [Channel Types](channel_types.md). An instance `appearance` that already includes `base_color` is the appearance drawn for that trace.

Drafting ink (tables, wirelists, labels, dimension lines) is painted from a **style** dict: `fill_color`, `stroke_color`, `text_color`. Build that dict at the instance from its parsed appearance.

## Keys

**Required**
- `base_color`: exactly one value

**Optional**
- `parallelstripe`: 0+ values (list)
- `perpstripe`: 0+ values (list)
- `twisted`: 0–1 value (`null`, `"RH"`, or `"LH"`)
- `outline_color`: 0–1 value
