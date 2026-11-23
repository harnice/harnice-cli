# Harnesses
A physical assembly that contains a set of electrical circuits that satisfies a channel map. Can also contain other parts and instructions about how to be built. 

---

## How to define a new harness

1. Make a folder for the part number of your harness somewhere on your computer. Click **Build** in Harnice, which will generate an example harness that you can then edit.

    ??? info "Building a project"

        {% include-markdown "fragments/how-to-build.md" %}

1. Edit the attributes of your new harness.

    ??? info "Editing the Attributes of a Project"

        {% include-markdown "fragments/editing_attributes.md" %}

If the harness was created from a system position, build instructions already import that harness. Connector and M85049 backshell policy belong on the system as ``connector_chooser`` and ``m85049_chooser``; the harness default build rules call them after the import.

The default harness build instructions ship with Harnice as `harnice/defaults/harness_default_build_instructions.py`. The first build copies them into `build.py`.

??? note "Default harness build instructions"
    ```python
    {% include "../../src/harnice/defaults/harness_default_build_instructions.py" %}
    ```
