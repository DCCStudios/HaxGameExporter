# Hax Game Exporter

An animation exporter for Maya. You list the clips in a scene, choose which joints go out and where, and it exports each clip to FBX. A game plugin can then turn those files into the game's own format.

## Install

1. Download this repository (Code, Download ZIP, then unzip) or clone it.
2. Drag `InstallHaxGameExporter.py` into Maya's viewport.

That copies the exporter into Maya's user scripts folder and adds a HaxGameExporter shelf button. Run it again to update. It asks whether to keep your presets.

## Game plugins

A plugin is a file named `ExportProcess_<Game>.py` in `hax_exporter_data\Process`. The exporter finds every such file by itself and lists it under Settings as an export process.

| Game | What is here | What else it needs |
| --- | --- | --- |
| S.T.A.L.K.E.R. 2 | Joint presets (`hax_exporter_data\Presets`) for FBX export | The [STALKER 2 modding tools](https://github.com/DCCStudios/STALKER2_ModdingTools) for the rig |
| Skyrim | `ExportProcess_Skyrim.py`: FBX to `.hkx`, with an annotation creator and joint presets | The HKX conversion tools it asks for in its settings (`blender-hkx.exe`, optionally `hkanno64.exe` and `hkxconv.exe`) |
| Fallout 4 | `ExportProcess_Fallout4.py`: writes `.hkx` directly | The [F4 Animation Toolkit](https://github.com/DCCStudios/F4AnimationToolkit), which holds the plugin's engine and the rigs |

`skyrim_annotation_presets` holds annotation presets for the Skyrim annotation creator. The installer copies them to `Documents\maya\scripts\skyrim_annotation_presets` and never replaces one you already have.

## Other projects that use this repository

The STALKER 2 modding tools carry this repository as a submodule at `Scripts\Animation Exporter`. The F4 Animation Toolkit's installer downloads it. Both take whatever is on `main`, so `main` should always be a working exporter.

## Writing a plugin

Copy the shape of `ExportProcess_Fallout4.py`: it registers itself with `HaxExporterSettings.register_export_process(id, name, settings_widget, process_exported_files)`. The exporter calls `process_exported_files` with the FBX paths after the export loop. A plugin that needs to read the scene while each clip is set up can also pass `clip_func`, and declares that with a top level `HAX_PROCESS_CLIP_STEP = "<id>"` line.

## Licence

Apache License 2.0, see `LICENSE`.
